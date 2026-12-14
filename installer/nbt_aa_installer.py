#!/usr/bin/env python3
"""NBT Android Auto installer.

Writes the CarPlay / Android Auto package (service + iDrive entry "CarPlay / Android Auto" under ConnectedDrive) to a
BMW NBT head unit over SSH. The user only enters the head unit's IP address and the root password (and, if the search does
not find it, the address of the car's gateway); nothing is stored on the computer.

What it changes on the head unit (and nothing else):
  /var/opt/hmi/data/rw/NbtAndroidAutoRT/        service binaries, certificates, boot.sh, restart.sh, vid.dpi, gateway
                                                (the car's gateway address for "Restart system", if found), the
                                                settings files of the iDrive page, logs/, snapshots/,
                                                carplay/ (iPhone pairing)
  /var/opt/hmi/data/rw/Plugins/NbtAndroidAuto/  HMI plugin (menu entry)
Every file is written as <name>.tmp, read back and compared byte by byte, and only then renamed into place, so a
running HMI never sees a half-written file. Uninstall removes exactly these two directories.

GUI:  python3 nbt_aa_installer.py
CLI:  python3 nbt_aa_installer.py --cli install|uninstall|logs|restart [--host 169.254.199.99] [--gateway 169.254.x.x]
Needs: Python 3.8+ with tkinter (GUI) and paramiko (pip install paramiko). The release builds bundle both.
"""
import argparse
import getpass
import hashlib
import io
import ipaddress
import json
import locale
import os
import posixpath
import queue
import re
import socket
import struct
import sys
import threading
import time
import zipfile
from pathlib import Path

try:
    import paramiko
except ImportError:  # shown nicely by the GUI / CLI below
    paramiko = None

APP_NAME = '布拉格基于valinet的12.14深度优化版 安装器 v2026.12.14.44'
DEFAULT_HOST = '169.254.199.99'
RT_DIR = '/var/opt/hmi/data/rw/NbtAndroidAutoRT'
PLUGIN_DIR = '/var/opt/hmi/data/rw/Plugins/NbtAndroidAuto'
PAYLOAD_OVERRIDE = None     # development: --payload <dir>


def payload_dir():
    if PAYLOAD_OVERRIDE:
        return Path(PAYLOAD_OVERRIDE)
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    return base / 'payload'


# --------------------------------------------------------------------------------------------------------------------
# texts
def _is_german():
    names = [os.environ.get(k, '') for k in ('LC_ALL', 'LC_MESSAGES', 'LANG')]
    try:
        names.append(locale.getlocale()[0] or '')
    except ValueError:
        pass
    if sys.platform == 'win32':
        try:
            import ctypes
            if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x07:
                return True
        except Exception:
            pass
    return any(n.lower().startswith(('de', 'german')) for n in names)


GERMAN = _is_german()
T = {
    'host': ('IP-Adresse des NBT', 'NBT 主机 IP 地址'),
    'port': ('Port', '端口'),
    'user': ('Benutzer', '用户名'),
    'password': ('Passwort', '密码'),
    'install': ('Installieren / Aktualisieren', '安装 / 更新'),
    'uninstall': ('Deinstallieren', '卸载'),
    'logs': ('Diagnose-Logs speichern', '保存诊断日志'),
    'credits': ('Credits / Lizenzen', '致谢 / 许可'),
    'restart': ('NBT neu starten', '重启 NBT'),
    'restart_direct': ('NBT direkt neu starten', '备用重启（直连车机）'),
    'restart_direct_sending': ('Sende den Neustart direkt an das NBT %s (ohne Gateway) ...',
                               '正在直连车机 %s 发送重启指令（绕过网关） ...'),
    'restart_fallback': ('Gateway nicht erreichbar, versuche es direkt am NBT %s ...',
                         '网关不通，改为直连车机 %s 重试 ...'),
    'confirm_restart': ('Das NBT jetzt neu starten? Der Bildschirm wird kurz schwarz, Radio und Navigation sind etwa '
                        'eine Minute weg.',
                        '现在重启 NBT 吗？屏幕会黑屏片刻，收音机和导航大约一分钟不可用。'),
    'ask_restart': ('Installiert. Der Menuepunkt erscheint erst nach einem Neustart des NBT. Jetzt neu starten?',
                    '安装完成。菜单入口要等 NBT 重启后才会出现。现在重启吗？'),
    'ask_restart_removed': ('Entfernt. Der Menuepunkt verschwindet erst nach einem Neustart des NBT. Jetzt neu starten?',
                            '已卸载。菜单入口要等 NBT 重启后才会消失。现在重启吗？'),
    'restart_sending': ('Sende den Neustart direkt an das Gateway %s ...',
                        '正在向网关 %s 直接发送重启指令 ...'),
    'restart_no_gateway': ('Das Gateway %s ist nicht erreichbar (%s). Stimmt die Adresse, ist die Zuendung an?',
                           '无法连接网关 %s（%s）。地址对吗？点火开关打开了吗？'),
    'restart_refused': ('Das NBT hat den Neustart abgelehnt (Antwort 7F 11 %02X).',
                        'NBT 拒绝了重启（应答 7F 11 %02X）。'),
    'restart_no_answer': ('Das Gateway %s hat den Neustart nicht bestaetigt.',
                          '网关 %s 没有确认重启。'),
    'done_restart': ('Das NBT startet neu.', 'NBT 正在重启。'),
    'guard_was': ('HINWEIS: Der Neustart-Schutz hatte den automatischen Start abgeschaltet (%s). Das NBT war mehrmals '
                  'kurz nach dem Start des Dienstes neu gestartet. Der Schutz ist jetzt zurueckgesetzt. Tritt es wieder '
                  'auf: Telefon abstecken und die Diagnose-Logs melden.',
                  '注意：重启保护曾关闭服务的自动启动（%s）——车机曾在服务启动后短时间内多次重启。保护现在已重置。如果再次出现：拔掉手机并把诊断日志发给作者。'),
    'version_unknown': ('unbekannt (steht nicht mehr im Systemlog; nach einem NBT-Neustart steht sie wieder drin)',
                        '未知（系统日志里已没有；NBT 重启后会重新出现）'),
    'clock_wrong': ('WARNUNG: Die Uhr des NBT steht auf %s. Mit falschem Datum bricht Android Auto die Verbindung zum '
                    'Telefon ab. Bitte Datum und Uhrzeit im iDrive einstellen.',
                    '警告：NBT 的时钟是 %s。日期错误会导致连接失败。请在 iDrive 里设置正确的日期和时间。'),
    'intro': ('Laptop per Ethernet (ENET) mit dem Auto verbinden, Zuendung an, IP und root-Passwort eingeben.',
              '【重要】装过旧版本的：先点「卸载」，重启 NBT 之后再安装！\n使用步骤：① 点火开关打开、车机完全启动 ② ENET 线直连笔记本和车机（不要过路由器） ③ IP、密码已预填并锁定，无需改动 ④ 点「安装 / 更新」等文件写完 ⑤ 点「重启 NBT」，之后在多媒体或互联驾驶菜单进入 CarPlay。前提：车机已 root 解锁 SSH（没解锁的先看仓库完整教程）。开源主页：github.com/qq80782636/nbt-carplay-headunit-cn\n【注意】① 装过旧版本必须先点「卸载」→ 重启 NBT → 再点「安装 / 更新」，顺序不能反！② 刷机后要关闭蓝牙使用！③ 不要改高级设置（已按最优配置封装，改动会导致快捷键等功能失效）！④ 刷完没声音的：在高级设置里把「音源」切成 F6（兼容模式），重启即恢复出声！\n【本版修复】基于 valinet 12.14.44 最新版深度汉化优化：① 修复通话中途对方声音消失 ② 修复偶发短启动后 CarPlay 入口丢失（proven 机制，老用户最大的痛点）③ 修复配对偶发卡死（栈溢出）④ 修复 iPhone 重连偶发失败 ⑤ 仪表中文路名原生支持（不再乱码）⑥ 中文定制：步数汉化、已连接/未连接动态标签、音量弹窗中文、MODE 暂停续播、断开自动切音乐收藏、方向盘快捷键。\n【12.13.43 新增】① 服务异常死掉不再卡死到重启（死锁自动清理）② 0dB 下音乐 bit-perfect 无损传输，音质再提升 ③ 高级设置可直接选 F3/F6 音源 ④ 收音机面板切歌键直接切手机歌 ⑤ 来电铃声挂断后才接通音频（修通话杂音）⑥ 倒车影像/泊车显示卡住修复 ⑦ 滚轮手势：长按进 CarPlay 主菜单接管滚动、轻按确认、3 秒释放，双击轮流切换播放中/导航 ⑧ 冷启动/断线回连自动弹出连接进度页，步数全程可视化（开机画面保护仍在，视频到安全时间才显示）。\n【12.14.44 新增】① 离开CarPlay再返回不再闪一下底层页面 ② 仪表导航距离条最后300米实时倒计时缩短。'),
    'confirm_uninstall': ('Android Auto wirklich vom NBT entfernen?', '确定要从 NBT 上卸载吗？'),
    'old_package': ('Auf dem NBT liegt ein Paket von 2026.11.28 oder aelter (%s). Dieses Paket hat andere Dateien und '
                    'einen anderen Menueplatz: bitte zuerst "Deinstallieren", das NBT neu starten und dann noch einmal '
                    '"Installieren / Aktualisieren". Es wurde nichts geschrieben.',
                    '车机上装有 2026.11.28 或更旧的版本（%s），文件和菜单位置都不同：请先点「卸载」，重启 NBT，然后再点「安装 / 更新」。本次没有写入任何内容。'),
    'done_install': ('Fertig. Jetzt das NBT neu starten (Knopf "NBT neu starten"). Danach im iDrive: %s.',
                     '完成。现在重启 NBT（点「重启 NBT」按钮）。然后在 iDrive 里：%s。'),
    'done_uninstall': ('Entfernt. Nach dem naechsten Neustart des NBT ist der Menuepunkt weg.',
                       '已卸载。下次重启 NBT 后菜单入口消失。'),
    'busy': ('Bitte warten ...', '请稍候 ...'),
    'gateway_found': ('Gateway des Autos gefunden und gespeichert (fuer "NBT neu starten"): %s',
                      '已找到并保存车辆网关（用于「重启 NBT」）：%s'),
    'gateway_missing': ('Gateway des Autos nicht gefunden: "NBT neu starten" auf der Seite geht erst, wenn seine '
                        'IP-Adresse eingetragen ist. Dazu die Adresse oben ins Feld "Gateway" schreiben (zeigen z. B. '
                        'ISTA oder der SSH-Patcher an) und noch einmal installieren.',
                        '没有找到车辆网关：页面上的「重启 NBT」要填入它的 IP 地址才能用。把地址写到上面的「网关」栏（ISTA 或 SSH 补丁工具会显示），然后再装一次。'),
    'gateway': ('Gateway (fuer "NBT neu starten")', '网关（用于「重启 NBT」）'),
    'gateway_search': ('Suchen', '搜索'),
    'gateway_searching': ('Suche das Gateway des Autos ...', '正在搜索车辆网关 ...'),
    'gateway_search_found': ('Gateway gefunden: %s', '找到网关：%s'),
    'gateway_search_none': ('Kein Gateway gefunden. Ist das Kabel am Auto und die Zuendung an? Die Adresse kann auch '
                            'von Hand eingetragen werden.',
                            '没有找到网关。网线插到车上了吗？点火开关打开了吗？也可以手动填写。'),
    'gateway_bad': ('Die Gateway-Adresse ist keine IPv4-Adresse: %s', '网关地址不是合法的 IPv4 地址：%s'),
    'gateway_stored': ('Gateway gespeichert (fuer "NBT neu starten"): %s', '已保存网关（用于「重启 NBT」）：%s'),
    'no_paramiko': ('Das Python-Paket "paramiko" fehlt: pip install paramiko',
                    '缺少 Python 包 "paramiko"：pip install "paramiko>=3.4,<4"'),
    'error': ('Fehler', '错误'),
}


def tr(key):
    return T[key][0 if GERMAN else 1]


# Who wrote what. Valentin Radu's permission for binary releases wants his notice, the full text of the permission and
# the link to the source wherever the software shows such information: at the start and under "Credits".
SOURCE_URL = 'https://github.com/JayJay3071/nbt-android-auto'
CREDITS = ('Since 2026.12.08 this package is built on Valentin Radu\'s fork, https://github.com/valinet/nbt-android-auto: '
           'the picture (nbt_decoder), CarPlay (nbt_carplay), the sound through the car, calls, the instrument '
           'cluster\'s lists, the iDrive pages and the head unit reset (nbt_reset) are his work. '
           'Copyright (c) 2026 Valentin Radu <valentin.radu@valinet.ro>\n'
           'Android Auto core and controller code: NBT-AAD, Copyright (c) 2026 nanaisu, '
           'https://github.com/Sq00ky/Supra-iDrive6-Android-Auto\n'
           'Source of everything, licenses: ' + SOURCE_URL)


def credits_text():
    """CREDITS plus the full text of Valentin Radu's permission from the payload."""
    path = payload_dir() / 'rt' / 'PERMISSION-valinet-binary-releases.txt'
    try:
        permission = path.read_text(encoding='utf-8')
    except OSError:
        permission = '(PERMISSION-valinet-binary-releases.txt is missing in the payload; see %s)' % SOURCE_URL
    return ('%s\n\nRequired Notice: Copyright (c) 2026 Valentin Radu <valentin.radu@valinet.ro>\n\n%s\n'
            'Source: %s (his programs in source form under GPL-3.0-only)' % (CREDITS, permission, SOURCE_URL))


class InstallError(Exception):
    pass


# --------------------------------------------------------------------------------------------------------------------
# SSH access (exec channels only: the NBT's sshd has no reliable SFTP)
class Nbt:
    def __init__(self, host, port, user, password=None, key_file=None, log=print):
        self.log = log
        self.client = paramiko.SSHClient()
        # Lay users cannot verify host keys; the link is a direct cable to the car. The fingerprint is logged.
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            pkey = paramiko.RSAKey.from_private_key_file(key_file) if key_file else None
            self.client.connect(host, port=port, username=user, password=password, pkey=pkey,
                                disabled_algorithms={'pubkeys': ['rsa-sha2-512', 'rsa-sha2-256']} if pkey else None,
                                look_for_keys=False, allow_agent=False, timeout=20, banner_timeout=60,
                                auth_timeout=60)
        except paramiko.AuthenticationException:
            raise InstallError('登录失败：用户名或密码错误。' if not GERMAN else
                               'Anmeldung fehlgeschlagen: Benutzer oder Passwort falsch.')
        except paramiko.SSHException as exc:
            if 'host key' in str(exc).lower():
                raise InstallError('NBT 只提供 ssh-rsa 主机密钥，paramiko %s 已不再支持。'
                                   '请使用 paramiko 3.x：pip install "paramiko>=3.4,<4"' % paramiko.__version__)
            raise InstallError('SSH 错误：%s' % exc)
        except (socket.timeout, OSError) as exc:
            raise InstallError(('无法连接 %s:%d（%s）。检查网线、IP 地址和点火开关。' if not GERMAN else
                                'Keine Verbindung zu %s:%d (%s). Kabel, IP-Adresse und Zuendung pruefen.')
                               % (host, port, exc))
        key = self.client.get_transport().get_remote_server_key()
        self.log('SSH %s@%s:%d  host key %s %s' % (user, host, port, key.get_name(),
                                                   hashlib.sha256(key.asbytes()).hexdigest()[:32]))
        self.client.get_transport().set_keepalive(15)

    def close(self):
        self.client.close()

    def run(self, command, stdin=b'', timeout=120, check=True):
        channel = self.client.get_transport().open_session(timeout=20)
        channel.settimeout(timeout)
        channel.exec_command(command)
        if stdin:
            view = memoryview(stdin)
            for offset in range(0, len(view), 32768):
                channel.sendall(view[offset:offset + 32768])
        channel.shutdown_write()
        out, err = bytearray(), bytearray()
        deadline = time.monotonic() + timeout
        while True:
            while channel.recv_ready():
                out.extend(channel.recv(65536))
            while channel.recv_stderr_ready():
                err.extend(channel.recv_stderr(65536))
            # 按EOF判断完成而非exit status：OpenSSH在命令退出时立刻发exit status，但输出还堆在缓冲区
            #（session.c session_exit_message），慢链路上1MB回读会读短（上游2026-12-12修复，CN合并）
            if (channel.eof_received or channel.closed) and channel.exit_status_ready()                     and not channel.recv_ready() and not channel.recv_stderr_ready():
                break
            if time.monotonic() > deadline:
                channel.close()
                raise InstallError('超时：' + command)
            time.sleep(0.02)
        code = channel.recv_exit_status()
        channel.close()
        if check and code != 0:
            raise InstallError('命令失败（%d）：%s\n%s' % (code, command, (err or out).decode('utf-8', 'replace')))
        return code, bytes(out), bytes(err)

    def put(self, data, target, mode):
        """Write data to target atomically: target.tmp, read back, compare, chmod, rename.
        Retries up to 3 times: ENET links occasionally corrupt large transfers (CN 2026-12-12)."""
        tmp = target + '.tmp'
        # timeout scales with size: a slow or lossy ENET link must still make it (CN 2026-12-12)
        write_timeout = 120 + len(data) // 10240
        for attempt in range(3):
            try:
                self.run("cat > '%s'" % tmp, stdin=data, timeout=write_timeout)
                _, back, _ = self.run("cat '%s'" % tmp, timeout=write_timeout)
            except InstallError as exc:
                self.run("rm -f '%s'" % tmp, check=False)
                self.log('  传输失败（%s），重传（%d/3）……' % (exc, attempt + 1))
                continue
            if back == data:
                self.run("chmod %s '%s' && mv '%s' '%s'" % (mode, tmp, tmp, target))
                return
            self.run("rm -f '%s'" % tmp, check=False)
            self.log('  回读校验不符，重传（%d/3）……' % (attempt + 1))
        raise InstallError('写入失败（重传3次仍失败，检查网线质量/换网口）：' + target)


# --------------------------------------------------------------------------------------------------------------------
def load_manifest():
    directory = payload_dir()
    manifest_path = directory / 'manifest.json'
    if not manifest_path.exists():
        raise InstallError('安装包缺失：' + str(manifest_path))
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    for entry in manifest['files']:
        data = (directory / entry['source']).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise InstallError('安装包损坏：' + entry['source'])
        entry['data'] = data
    return manifest


def preflight(nbt, log, root):
    code, out, _ = nbt.run('uname -s; uname -m; uname -r', check=False)
    info = out.decode('utf-8', 'replace').split()
    log('系统：' + ' '.join(info))
    if not info or info[0] != 'QNX':
        raise InstallError('这不是 QNX 车机（uname：%s）。' % ' '.join(info))
    checks = [
        ("test -d '%s/var/opt/hmi/data/rw'" % root, 'HMI 数据目录 /var/opt/hmi/data/rw', True),
        ("test -x '%s/opt/mm/bin/NmeCmdLine'" % root, 'Cinemo NmeCmdLine（视频解码器）', True),
        ("test -f '%s/opt/mm/lib/cinemo/cinemo_classes.xml'" % root, 'Cinemo 配置', True),
        ("test -f '%s/opt/sys/lib/libsys_dsi_colibry.so.3'" % root, 'DSI 库（iDrive 控制器）', False),
        ("test -e '%s/dev/DisplayManager:0'" % root, 'DisplayManager', False),
    ]
    for command, what, required in checks:
        ok = nbt.run(command, check=False)[0] == 0
        log(('  正常    ' if ok else ('  缺失    ' if required else '  警告    ')) + what)
        if required and not ok:
            raise InstallError('不支持的车机：未找到 %s。仅支持原厂 NBT。' % what)
    if nbt.run('test -d /opt/hmi/ID5/data/ro/Plugins/NbtAad -o -d /var/opt/hmi/data/rw/Plugins/NbtAad',
               check=False)[0] == 0:
        log('  警告    检测到另一套 Android Auto 方案（NbtAad）——不要两套同时运行')
    probe = root + RT_DIR + '/.write-test'
    nbt.run("mkdir -p '%s' '%s'" % (root + RT_DIR, root + PLUGIN_DIR))
    if nbt.run("touch '%s' && rm -f '%s'" % (probe, probe), check=False)[0] != 0:
        raise InstallError('HMI 数据目录是只读的。')


def versions(nbt, log, root=''):
    """What the head unit is: software versions and its clock, logged and returned as text for the diagnostic zip.
    Only reads. Most "menu entry missing" reports came without the NBT version, and a clock at 1 January 2000 (two
    users) makes Android Auto's TLS fail."""
    _, out, _ = nbt.run("echo \"@date `date`\"; echo \"@year `date +%%Y`\"; echo '--- sloginfo: Application Version'; "
                        "sloginfo 2>/dev/null | grep 'Application Version' | sed 3q; "
                        "echo '--- %s/opt/hmi/data/ro/version.txt'; cat '%s/opt/hmi/data/ro/version.txt' 2>&1; "
                        "echo '--- ls %s/opt/hmi'; ls '%s/opt/hmi' 2>&1; echo '--- uname -a'; uname -a"
                        % (root, root, root, root), check=False)
    text = out.decode('utf-8', 'replace')
    found = re.search(r'Application Version:\s*(\S+)', text)
    hmi = re.search(r'version\.txt\n(.*?)\n--- ls', text, re.S)
    hmi = ' '.join(hmi.group(1).split())[:160] if hmi else '?'
    date = re.search(r'^@date (.*)$', text, re.M)
    year = re.search(r'^@year (\d{4})', text, re.M)
    lines = ['NBT 版本：' + (found.group(1) if found else tr('version_unknown')),
             'HMI 版本：' + hmi,
             'NBT 时钟：' + (date.group(1).strip() if date else '?')]
    if year and int(year.group(1)) < 2020:
        lines.append(tr('clock_wrong') % date.group(1).strip())
    for line in lines:
        log(line)
    return '\n'.join(lines) + '\n\n' + text


def reset_head_unit(gateway, timeout=5.0):
    """Restart of the head unit from this computer: UDS 11 01 (hardReset) to the head unit (0x63) through the HSFZ port
    6801 of the car's gateway. The same request as the page's "Restart NBT" (nbt_reset on the head unit,
    src/idrive/reboot/nbt_reset.c) and Tool32's STEUERGERAETE_RESET; nothing has to be installed on the head unit for
    it, and no login is needed. Never /sbin/shutdown: that locks the boot until the battery is disconnected."""
    def exact(sock, count):
        data = b''
        while len(data) < count:
            piece = sock.recv(count - len(data))
            if not piece:
                raise ConnectionError('connection closed')
            data += piece
        return data

    request = struct.pack('>IH', 4, 0x0001) + bytes((0xF4, 0x63, 0x11, 0x01))   # tester F4 -> head unit 63
    try:
        with socket.create_connection((gateway, 6801), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(request)
            for _ in range(8):
                length, control = struct.unpack('>IH', exact(sock, 6))
                if length < 2 or length > 256:
                    break
                body = exact(sock, length)
                if control == 0x0002:                       # the gateway's ack of our request
                    continue
                if length >= 4 and body[2:4] == b'\x51\x01':
                    return                                  # accepted, the head unit reboots
                if length >= 5 and body[2:4] == b'\x7f\x11':
                    if body[4] == 0x78:                     # responsePending
                        continue
                    raise InstallError(tr('restart_refused') % body[4])
                break
    except OSError as exc:                                  # no route, refused, timeout, closed
        raise InstallError(tr('restart_no_gateway') % (gateway, exc))
    raise InstallError(tr('restart_no_answer') % gateway)


def stored_gateway(nbt, root=''):
    """The gateway address the installer stored on the head unit, '' if there is none."""
    _, out, _ = nbt.run("cat '%s/gateway'" % (root + RT_DIR), check=False)
    try:
        return checked_gateway(out.decode('ascii', 'replace'))
    except InstallError:
        return ''


def restart(host, log, gateway='', stored=None):
    """"Restart NBT": the gateway from the field, else searched from this computer, else stored() (the address kept
    on the head unit, which needs the login), then the reset straight to the gateway. Works with nothing installed."""
    if not gateway:
        log(tr('gateway_searching'))
        gateway = find_gateway(host)
    if not gateway and stored:
        gateway = stored()
    if not gateway:
        log(tr('restart_fallback') % host)
        log(tr('restart_direct_sending') % host)
        reset_head_unit(host)
        log(tr('done_restart'))
        return
    log(tr('restart_sending') % gateway)
    try:
        reset_head_unit(gateway)
    except InstallError:
        # CN (user 2026-12-13): some cars never answer the gateway search / the gateway does not relay - the head
        # unit itself listens on the same HSFZ port, so the reset works straight against it
        log(tr('restart_fallback') % host)
        log(tr('restart_direct_sending') % host)
        reset_head_unit(host)
    log(tr('done_restart'))


def restart_direct(host, log):
    """Backup button (user 2026-12-13): the reset straight to the head unit's own HSFZ port, no gateway, no login,
    nothing installed. For cars whose gateway never answers."""
    log(tr('restart_direct_sending') % host)
    reset_head_unit(host)
    log(tr('done_restart'))


def find_gateway(nbt_host, timeout=3.0):
    """IP address of the car's gateway (ZGW), or None: HSFZ vehicle identification, a UDP broadcast to port 6811 on
    the ENET link. The page's "Restart NBT" sends its reset through the gateway, and the head unit cannot find it
    itself (it has no route to the broadcast address), so the installer asks from the laptop."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect((nbt_host, 9))            # no packet is sent: only picks the interface towards the car
        local = probe.getsockname()[0]
        probe.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return None
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind((local, 0))
        sock.sendto(struct.pack('>IH', 0, 0x0011),
                    ('169.254.255.255' if local.startswith('169.254.') else '255.255.255.255', 6811))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            sock.settimeout(max(0.1, deadline - time.monotonic()))
            data, sender = sock.recvfrom(512)
            # the answer: u32 length, u16 control, then "DIAGADR..BMWMAC..BMWVIN.."
            if len(data) >= 6 and b'DIAGADR' in data and sender[0] != nbt_host:
                return sender[0]
    except OSError:                             # timeout, no route, blocked by a firewall
        pass
    finally:
        sock.close()
    return None


def install(nbt, log, root='', gateway=''):
    manifest = load_manifest()
    log('安装包 %s，共 %d 个文件' % (manifest.get('version', '?'), len(manifest['files'])))
    preflight(nbt, log, root)
    versions(nbt, log, root)
    nbt.run("chmod 700 '%s'" % (root + RT_DIR))
    # The package up to 2026.11.28 (sound as a Bluetooth music device: iap.sh) has other programs, settings files and
    # another menu place. This one has only been installed on a head unit without it, so it does not go on top of it.
    if nbt.run("test -f '%s/iap.sh'" % (root + RT_DIR), check=False)[0] == 0:
        _, old, _ = nbt.run("cat '%s/VERSION'" % (root + RT_DIR), check=False)
        raise InstallError(tr('old_package') % (old.decode('ascii', 'replace').strip() or '?'))
    # the manifest of the plugin goes last: the HMI must never see a half package
    files = sorted(manifest['files'], key=lambda e: e['target'].endswith('.manifest'))
    # every target directory once (the slot layout has slot-a / slot-b under the package folder)
    dirs = sorted(set(posixpath.dirname(root + e['target']) for e in files))
    nbt.run('; '.join("mkdir -p '%s'" % d for d in dirs) if len('; '.join(dirs)) < 1800 else 'true')
    for entry in files:
        target = root + entry['target']
        log('  写入 %-46s %8d 字节' % (entry['target'].split('/')[-1], len(entry['data'])))
        nbt.put(entry['data'], target, entry['mode'])
    dpi = root + RT_DIR + '/vid.dpi'
    nbt.run("test -f '%s' || echo 100 > '%s'" % (dpi, dpi))
    nbt.run("rm -f '%s/disabled'" % (root + RT_DIR))
    # CN 2026-12-13：装哪个槽就直接给哪个槽写 proven——12.12 装载器的 unproven 机制会在2分钟
    # 短启动后把入口标没（车主反馈最多的丢入口故障）；boot.guard 本身已有崩溃循环保护，
    # unproven 对我们是纯副作用。同时清掉残留的 unproven 标记。
    slots_written = sorted(set(
        sl for sl in ('slot-a', 'slot-b')
        if any(('/' + sl + '/') in e['target'] or e['target'].startswith(sl + '/') for e in files)
    ))
    for sl in slots_written:
        sd = root + RT_DIR + '/' + sl
        nbt.run("rm -f '%s/unproven' && touch '%s/proven'" % (sd, sd))
    if slots_written:
        log('  已写入槽位 %s 并标记为已验证（防短启动丢入口）' % '/'.join(slots_written))
    # the restart guard of boot.sh ("<fast starts> <starts skipped>"): an install / update gives it a fresh start
    _, guard, _ = nbt.run("cat '%s/boot.guard'" % (root + RT_DIR), check=False)
    guard = guard.decode('ascii', 'replace').split()
    if len(guard) == 2 and guard[1].isdigit() and int(guard[1]) > 0:
        log(tr('guard_was') % ' '.join(guard))
    nbt.run("rm -f '%s/boot.guard'" % (root + RT_DIR))
    if any(e['target'].endswith('/nbt_reset') for e in files) and not root:
        # an address the user gave wins (it also replaces a stored one); else a stored one stays; else the search
        gateway_file = RT_DIR + '/gateway'
        if gateway:
            nbt.put((gateway + '\n').encode('ascii'), gateway_file, '644')
            log(tr('gateway_stored') % gateway)
        elif nbt.run("test -s '%s'" % gateway_file, check=False)[0] != 0:
            gateway = find_gateway(nbt.client.get_transport().getpeername()[0])
            if gateway:
                nbt.put((gateway + '\n').encode('ascii'), gateway_file, '644')
                log(tr('gateway_found') % gateway)
            else:
                log(tr('gateway_missing'))
    nbt.run("echo '%s' > '%s/VERSION'" % (manifest.get('version', '?'), root + RT_DIR))
    _, out, _ = nbt.run("ls -l '%s' '%s'" % (root + RT_DIR, root + PLUGIN_DIR), check=False)
    log(out.decode('utf-8', 'replace').rstrip())
    log(tr('done_install') % menu_place(files))


def menu_place(files):
    """Where iDrive shows the entry, from the plugin description in the package: its menu and its name."""
    for entry in files:
        if entry['target'].endswith('/NbtAndroidAuto.xml'):
            text = entry['data'].decode('utf-8', 'replace')
            found = re.search(r'<pluginApp applicationType="(\w+)"[^>]*\btext="([^"]+)"', text)
            if found:
                menu = {'OnlineServices': 'ConnectedDrive'}.get(found.group(1), found.group(1))
                return '%s -> %s' % (menu, found.group(2))
    return 'ConnectedDrive -> CarPlay / Android Auto'


def uninstall(nbt, log, root=''):
    """Removes the two folders. Returns the gateway address that was stored there ('' if none), for a restart."""
    preflight_root = root + '/var/opt/hmi/data/rw'
    if nbt.run("test -d '%s'" % preflight_root, check=False)[0] != 0:
        raise InstallError('未找到 HMI 数据目录。')
    gateway = stored_gateway(nbt, root)
    nbt.run("test -d '%s' && touch '%s/disabled'" % (root + RT_DIR, root + RT_DIR), check=False)
    if not root:
        log('  正在停止 CarPlay 服务')
        nbt.run('slay -f -Q -s TERM native_service', check=False)
        nbt.run('slay -f -Q -s TERM nbt_cluster', check=False)     # hides its cluster graphics on exit
        time.sleep(3)
        # iPod-over-Bluetooth helpers (iap.sh ends them itself when the service is gone; this is the safety net)
        for name in ('nbt_aa_ipod', 'nbt_ipod_tap', 'nbt_a2i_play'):
            nbt.run('slay -f -Q -s KILL %s' % name, check=False)
    for directory in (PLUGIN_DIR, RT_DIR):
        nbt.run("rm -r '%s'" % (root + directory), check=False)
        still = nbt.run("test -e '%s'" % (root + directory), check=False)[0] == 0
        log('  %s %s' % ('未删除' if still else '已删除', directory))
        if still:
            raise InstallError('无法删除 ' + directory)
    log(tr('done_uninstall'))
    return gateway


def save_logs(nbt, log, target_zip, root=''):
    sources = []
    for directory in (root + RT_DIR + '/logs', root + RT_DIR + '/logs.prev', root + RT_DIR + '/snapshots'):
        code, out, _ = nbt.run("ls '%s'" % directory, check=False)
        if code == 0:
            sources += [directory + '/' + name for name in out.decode('utf-8', 'replace').split()]
    sources += ['/fs/ram3/nbt-aa-plugin.log', '/fs/ram3/nbt-aa-boot.log', '/fs/ram3/nbt-aa-state', '/fs/ram3/nbt-cluster.log',
                '/fs/ram3/nbt-aa-native/iap.log', '/fs/ram3/nbt-aa-native/btipod.log',
                '/fs/ram3/nbt-aa-native/sound.log', root + RT_DIR + '/iap.off',
                '/fs/ram3/nbt-aa-native/native.log', '/fs/ram3/nbt-a2i-shim.log', '/fs/ram3/nbt-cp-bt-mode',
                '/fs/ram3/nbt-aa-native/decoder.notes', '/fs/ram3/nbt-reboot.log', root + RT_DIR + '/gateway',
                root + RT_DIR + '/VERSION', root + RT_DIR + '/vid.dpi',
                root + RT_DIR + '/sessions.log', root + RT_DIR + '/sessions.log.1',
                root + RT_DIR + '/boot.guard', root + RT_DIR + '/boot.guard.log']
    count = 0
    with zipfile.ZipFile(target_zip, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('versions.txt', versions(nbt, log, root))
        for path in sources:
            code, data, _ = nbt.run("cat '%s'" % path, check=False)
            if code == 0:
                archive.writestr(path.lstrip('/'), data)
                count += 1
        _, data, _ = nbt.run('uname -a; ls -l %s %s; pidin 2>&1 | grep -e native_service -e nbt_ -e NmeCmdLine'
                             % (root + RT_DIR, root + PLUGIN_DIR), check=False)
        archive.writestr('overview.txt', data)
    log('已保存 %d 个文件：%s' % (count, target_zip))


def checked_gateway(text):
    """The gateway field as an IPv4 address, '' if empty; InstallError if it is something else (it goes into a file
    the head unit's page passes to a program)."""
    text = text.strip()
    if not text:
        return ''
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        raise InstallError(tr('gateway_bad') % text)


# --------------------------------------------------------------------------------------------------------------------
def run_cli(args):
    if args.cli == 'credits':
        print(credits_text())
        return
    if args.cli == 'restart':
        def stored():   # only when the gateway is neither given nor found: ask the head unit, which needs the login
            if paramiko is None:
                return ''
            secret = None if args.key else getpass.getpass('%s %s@%s: ' % (tr('password'), args.user, args.host))
            nbt = Nbt(args.host, args.port, args.user, password=secret, key_file=args.key)
            try:
                return stored_gateway(nbt)
            finally:
                nbt.close()
        restart(args.host, print, checked_gateway(args.gateway), stored)
        return
    if paramiko is None:
        sys.exit(tr('no_paramiko'))
    password = None if args.key else getpass.getpass('%s %s@%s: ' % (tr('password'), args.user, args.host))
    nbt = Nbt(args.host, args.port, args.user, password=password, key_file=args.key)
    try:
        if args.cli == 'logs':
            save_logs(nbt, print, args.output or 'nbt-aa-logs-%s.zip' % time.strftime('%Y%m%d-%H%M%S'),
                      args.root)
        elif args.cli == 'install':
            install(nbt, print, args.root, checked_gateway(args.gateway))
        else:
            uninstall(nbt, print, args.root)
    finally:
        nbt.close()


def run_gui(args):
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    root = tk.Tk()
    root.title(APP_NAME)
    root.minsize(640, 460)
    tk.Label(root, text='布拉格基于valinet的12.14深度优化版  v2026.12.14.44', font=('Segoe UI', 13, 'bold'), pady=8).pack(fill='x')
    frame = ttk.Frame(root, padding=12)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text=tr('intro'), wraplength=600).grid(row=0, column=0, columnspan=4, sticky='w', pady=(0, 10))
    fields = {}
    for row, (key, default, show) in enumerate([('host', args.host, ''), ('port', str(args.port), ''),
                                                 ('user', args.user, ''), ('password', 'ts&SK412', '')], start=1):
        ttk.Label(frame, text=tr(key)).grid(row=row, column=0, sticky='w', pady=2)
        var = tk.StringVar(value=default)
        ttk.Entry(frame, textvariable=var, show=show, width=32).grid(row=row, column=1, sticky='w', pady=2)
        fields[key] = var
    # the car's gateway for the page's "Restart NBT": empty = the installer searches while installing
    ttk.Label(frame, text=tr('gateway')).grid(row=5, column=0, sticky='w', pady=2)
    fields['gateway'] = tk.StringVar(value=args.gateway)
    ttk.Entry(frame, textvariable=fields['gateway'], width=32).grid(row=5, column=1, sticky='w', pady=2)
    buttons = ttk.Frame(frame)
    buttons.grid(row=6, column=0, columnspan=4, sticky='w', pady=10)
    output = scrolledtext.ScrolledText(frame, height=16, state='disabled', font=('Courier', 9))
    output.grid(row=7, column=0, columnspan=4, sticky='nsew')
    frame.rowconfigure(7, weight=1)
    frame.columnconfigure(3, weight=1)
    messages = queue.Queue()
    widgets = []

    def log(text):
        messages.put(str(text))

    def pump():
        while not messages.empty():
            item = messages.get()
            if item == '\0done':
                for widget in widgets:
                    widget.configure(state='normal')
                continue
            if item.startswith('\0gateway '):
                fields['gateway'].set(item.split(' ', 1)[1])
                continue
            if item.startswith('\0askrestart '):
                if messagebox.askyesno(APP_NAME, tr(item.split(' ', 1)[1])):
                    start('restart')
                continue
            output.configure(state='normal')
            output.insert('end', item + '\n')
            output.see('end')
            output.configure(state='disabled')
        root.after(100, pump)

    def start(action, extra=None):
        if paramiko is None and action not in ('restart', 'restart_direct'):
            messagebox.showerror(tr('error'), tr('no_paramiko'))
            return
        try:
            port = int(fields['port'].get())
        except ValueError:
            messagebox.showerror(tr('error'), 'Port?')
            return
        host, user, password = fields['host'].get().strip(), fields['user'].get().strip(), fields['password'].get()
        try:
            gateway = checked_gateway(fields['gateway'].get())
        except InstallError as exc:
            messagebox.showerror(tr('error'), str(exc))
            return
        for widget in widgets:
            widget.configure(state='disabled')
        log('--- ' + time.strftime('%H:%M:%S') + ' ' + tr('busy'))

        def stored():   # "Restart NBT" with no gateway given or found: the address kept on the head unit
            if paramiko is None or not (password or args.key):
                return ''
            try:
                connection = Nbt(host, port, user, password=password or None, key_file=args.key, log=log)
            except InstallError:
                return ''
            try:
                return stored_gateway(connection)
            finally:
                connection.close()

        def work():
            nbt = None
            ask = ''
            try:
                if action == 'restart':   # straight to the gateway: no login, nothing installed needed
                    restart(host, log, gateway, stored)
                    return
                if action == 'restart_direct':   # backup: straight to the head unit, no gateway, no login
                    restart_direct(host, log)
                    return
                nbt = Nbt(host, port, user, password=password or None, key_file=args.key, log=log)
                if action == 'logs':
                    save_logs(nbt, log, extra, args.root)
                elif action == 'install':
                    install(nbt, log, args.root, gateway)
                    ask = '' if args.root else 'ask_restart'
                else:
                    kept = uninstall(nbt, log, args.root)
                    if kept and not gateway:
                        messages.put('\0gateway ' + kept)   # the folder with it is gone: keep it in the field
                    ask = '' if args.root else 'ask_restart_removed'
            except InstallError as exc:
                log('%s: %s' % (tr('error'), exc))
            except Exception as exc:  # unexpected: show it instead of dying silently
                log('%s: %s: %s' % (tr('error'), type(exc).__name__, exc))
            finally:
                if nbt:
                    nbt.close()
                messages.put('\0done')
                if ask:
                    messages.put('\0askrestart ' + ask)

        threading.Thread(target=work, daemon=True).start()

    def do_search():
        host = fields['host'].get().strip()
        for widget in widgets:
            widget.configure(state='disabled')
        log(tr('gateway_searching'))

        def work():
            found = find_gateway(host)
            if found:
                messages.put('\0gateway ' + found)
                log(tr('gateway_search_found') % found)
            else:
                log(tr('gateway_search_none'))
            messages.put('\0done')

        threading.Thread(target=work, daemon=True).start()

    search = ttk.Button(frame, text=tr('gateway_search'), command=do_search)
    search.grid(row=5, column=2, sticky='w', padx=(8, 0), pady=2)
    widgets.append(search)

    def do_uninstall():
        if messagebox.askyesno(APP_NAME, tr('confirm_uninstall')):
            start('uninstall')

    def do_restart():
        if messagebox.askyesno(APP_NAME, tr('confirm_restart')):
            start('restart')

    def do_restart_direct():
        if messagebox.askyesno(APP_NAME, tr('confirm_restart')):
            start('restart_direct')

    def do_logs():
        target = filedialog.asksaveasfilename(defaultextension='.zip',
                                              initialfile='nbt-aa-logs-%s.zip' % time.strftime('%Y%m%d-%H%M%S'))
        if target:
            start('logs', target)

    for column, (key, command) in enumerate([('install', lambda: start('install')), ('uninstall', do_uninstall),
                                             ('restart', do_restart), ('restart_direct', do_restart_direct),
                                             ('logs', do_logs), ('credits', lambda: log(credits_text()))]):
        button = ttk.Button(buttons, text=tr(key), command=command)
        button.grid(row=0, column=column, padx=(0, 8))
        widgets.append(button)
    try:
        manifest = json.loads((payload_dir() / 'manifest.json').read_text(encoding='utf-8'))
        log('安装包：%s（%d 个文件）' % (manifest.get('version', '?'), len(manifest['files'])))
    except Exception as exc:
        log('%s: payload: %s' % (tr('error'), exc))
    log(CREDITS)
    if paramiko is None:
        log(tr('no_paramiko'))
    pump()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument('--cli', choices=['install', 'uninstall', 'logs', 'restart', 'credits'], help='run without a window')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=22)
    parser.add_argument('--user', default='root')
    parser.add_argument('--output', help='logs: target zip file')
    parser.add_argument('--gateway', default='', help='install, restart: IP address of the car\'s gateway for "Restart NBT" '
                                                      '(default: searched)')
    parser.add_argument('--payload', help=argparse.SUPPRESS)
    # development only: key login and installing below a test directory (e.g. in a QNX build VM)
    parser.add_argument('--key', help=argparse.SUPPRESS)
    parser.add_argument('--root', default='', help=argparse.SUPPRESS)
    args = parser.parse_args()
    global PAYLOAD_OVERRIDE
    PAYLOAD_OVERRIDE = args.payload
    if args.cli:
        try:
            run_cli(args)
        except InstallError as exc:
            sys.exit('%s: %s' % (tr('error'), exc))
    else:
        run_gui(args)


if __name__ == '__main__':
    main()
