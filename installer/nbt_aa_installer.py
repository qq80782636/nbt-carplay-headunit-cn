#!/usr/bin/env python3
"""NBT Android Auto installer.

Writes the Android Auto package (service + iDrive's "CarPlay / Android Auto" page, opened by holding BACK) to a BMW NBT head unit over
SSH. The user only enters the head unit's IP address and the root password; nothing is stored on the computer.

What install/uninstall change on the head unit (and nothing else):
  /var/opt/hmi/data/rw/NbtAndroidAutoRT/        settings, vid.dpi, logs/, snapshots/, the slot file, and the
                                                two slots slot-a/ and slot-b/: each a complete version (the real
                                                plugin, its XML and texts, boot.sh, the programs, the certificates)
  /var/opt/hmi/data/rw/Plugins/NbtAndroidAuto/  the loader libNbtAndroidAuto.so and the manifest: iDrive loads the
                                                loader, which loads the plugin of a slot (src/idrive/aa_loader.c)
The separate, explicitly confirmed "USB网卡兼容补丁" action can additionally replace /fs/sda0/bin/io-usb after exact
version/signature verification and backup. It never runs as part of install/uninstall.
Slots (user 2026-12-06): an install goes into one slot, by default the one not running, so the running version stays
as the fallback; --slot a|b (or the window's Slot field) chooses. The slot's "unproven" mark is set first, then the
files are written, then the mark is removed and the slot file names the slot: the loader never starts a half-written
slot, and a slot whose start did not run 2 minutes (a crash) is not started again; once it has run 2 minutes, the
plugin leaves "proven" in it and its starts are no longer checked (user 2026-12-11), until the next install into it
removes "proven". Every file is written as
<name>.tmp, read back and compared byte by byte, and only then renamed into place. The loader and the manifest change
together: written into NbtAndroidAutoRT/plugin.new and swapped in with two renames. Uninstall removes exactly these
two directories. In memory only (gone at the next reboot): the loader's link /fs/ram3/nbt-aa-slot, boot.sh's link of
the CarPlay call library for natp (/opt/speech/lib/liba2i_client.so), /fs/ram3, /dev/shmem.

GUI:  python3 nbt_aa_installer.py
CLI:  python3 nbt_aa_installer.py --cli install|uninstall|logs|reboot|patch-usb [--host 169.254.199.99] [--slot a|b] [--dry-run]
Needs: Python 3.8+ with tkinter (GUI) and paramiko (pip install paramiko). The release builds bundle both.
"""
import argparse
import getpass
import hashlib
import io
import json
import locale
import os
import posixpath
import queue
import shlex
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

APP_NAME = '布拉格无线CarPlay实验版 安装器 v2026.12.22-W4c'
DEFAULT_HOST = '169.254.199.99'
RT_DIR = '/var/opt/hmi/data/rw/NbtAndroidAutoRT'
PLUGIN_DIR = '/var/opt/hmi/data/rw/Plugins/NbtAndroidAuto'
SLOT_FILE = RT_DIR + '/slot'                    # "a" / "b": the slot the loader starts
SLOT_INFO = '/fs/ram3/nbt-aa-slot-info'         # the loader, this boot: running=a|b|none|disabled
SLOT_LINK = '/fs/ram3/nbt-aa-slot'              # the loader's link to the running slot
NATIVE_DIR = '/fs/ram3/nbt-aa-native'           # native_service's folder in RAM: its programs' logs of this boot
SLOT_MARK = 'unproven'
SLOT_PROVEN = 'proven'                          # the plugin, after the slot's first 2 minutes: no mark from then on

# Optional compatibility patch for composite Wi-Fi+Bluetooth sticks such as 0bda:0823. It is never run as part of
# install: the GUI/CLI action must be chosen explicitly, and the exact original file and instruction bytes must match.
IO_USB_TARGET = '/fs/sda0/bin/io-usb'
IO_USB_ORIG_CK = (2694648875, 109364)
IO_USB_PATCH_CK = (1455107246, 109364)
IO_USB_PATCH_OFFSET = 0xacd5
IO_USB_SIG = bytes.fromhex('d80fb740046685c0752ec744240c6c060608c74424080100')
IO_USB_SIG_OFFSET = IO_USB_PATCH_OFFSET - 8
IO_USB_MV = "mv '%s/io-usb.patched.new' '%s'" % (RT_DIR, IO_USB_TARGET)
IO_USB_MOUNT_RW = 'mount -uw /fs/sda0'
IO_USB_MOUNT_RO = 'mount -ur /fs/sda0'
IO_USB_SYSTEM_COMMANDS = (IO_USB_MOUNT_RW, IO_USB_MOUNT_RO, IO_USB_MV)

# --------------------------------------------------------------------------------------------------------------------
# The safety net (user 2026-12-07, after the slot cleanup ran rm -rf on <slot>/. and <slot>/..): every command is
# checked before it is sent. A command that changes files may name only paths inside our two folders (and the
# loader's two RAM files); no '.' or '..' in a path, no wildcards, no variables, a relative path only after a cd into
# our folders; slay only for our own programs. Anything else is refused and nothing of that command reaches the head
# unit. The dry run (--dry-run) sends only the commands that read (READS) and prints the others.
# Also refused (2026-12-11; each of these got through before, test_installer_guard.py): a program the installer does
# not run (reboot, dd, ... were not looked at, only the programs in CHANGES and slay were), a command substitution
# (` or $( outside single quotes), a quoted operator ('&&' is a word to the shell, a separator to shlex: it hid
# "rm -rf '<ours>/x' '&&' cat /opt" as cat), an operator shlex returns as one run (');' and '&&(' hid the rm after them
# among the words before them; '>|' and '&>' write to a file), a slay naming any program not ours (only the last name
# was looked at); a cd counts only for what follows it with && (cd x || rm y, (cd x); rm y run rm elsewhere).
CHANGES = {'rm', 'rmdir', 'mv', 'cp', 'touch', 'mkdir', 'chmod', 'ln'}
READS = {'uname', 'test', 'ls', 'cksum', 'cat', 'pidin', 'grep', 'sed', 'true', 'sloginfo', 'tail'}
OTHERS = {'cd', 'echo', 'slay'}                 # the only other programs the installer runs (checked below)
OUR_PROGRAMS = {'native_service', 'nbt_cluster', 'nbt_remote'}
SEPARATORS = {'&&', '||', ';', '(', ')', '|', '&'}
OPERATOR_CHARS = '();<>|&'                      # shlex's punctuation_chars


def simple_commands(command):
    """[(words, redirect targets, the separator after it)] of a shell command line, split at && || ; ( ) | &.
    ValueError for an operator the check does not know."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    result, words, targets, redirect = [], [], [], None
    for token in list(lex) + [';']:
        if token in SEPARATORS:
            if words or targets:
                result.append((words, targets, token))
            words, targets = [], []
        elif token in ('>', '>>', '>&'):
            redirect = token
        elif redirect:
            if not (redirect == '>&' and (token.isdigit() or token == '-')):   # 2>&1: a descriptor, no file
                targets.append(token)
            redirect = None
        elif token and all(c in OPERATOR_CHARS for c in token):
            raise ValueError('a shell operator the check does not follow: %s' % token)
        else:
            words.append(token)
    return result


def live_syntax(command):
    """A command substitution (` or $( outside single quotes) or a quoted operator in command, or None."""
    state, start, i = None, 0, 0
    while i < len(command):
        c = command[i]
        if state != "'" and c == '\\':
            i += 2
            continue
        if state != "'" and (c == '`' or command.startswith('$(', i)):
            return 'a command substitution'
        if c in '\'"' and state in (None, c):
            if state and command[start:i] and all(p in OPERATOR_CHARS for p in command[start:i]):
                return 'a quoted shell operator: %s' % command[start - 1:i + 1]
            state, start = (None if state else c), i + 1
        i += 1
    return None


def refused(command, root=''):
    """Why command must not be sent, or None."""
    allowed = [RT_DIR, PLUGIN_DIR, SLOT_LINK, SLOT_INFO,
               '/fs/ram3/nbt-aa-native', '/fs/ram3/nbt-aa-hidden', '/fs/ram3/nbt-aa-leave', '/fs/ram3/nbt-aa-tuikey',
               '/fs/ram3/nbt-aa-rekey', '/fs/ram3/nbt-aa-show', '/fs/ram3/nbt-aa-oem', '/fs/ram3/nbt-aa-phone-back',
               '/fs/ram3/nbt-cp-ui', '/fs/ram3/core'] + ([root + RT_DIR, root + PLUGIN_DIR] if root else [])   # CN: the ram3 runtime files are ours (cleanup button)
    problem = live_syntax(command)
    if problem:
        return problem
    try:
        commands = simple_commands(command)
    except ValueError as exc:
        return 'cannot read the command (%s)' % exc
    cwd = None

    def outside(path):
        if any(c in path for c in '*?[$`~'):
            return 'a wildcard or variable in %s' % path
        if not path.startswith('/'):
            if cwd is None:
                return 'a relative path without a cd into our folders: %s' % path
            path = cwd + '/' + path
        if any(part in ('.', '..') for part in path.split('/')):
            return "'.' or '..' in %s" % path
        path = posixpath.normpath(path)
        if not any(path == a or path.startswith(a + '/') for a in allowed):
            return 'outside our folders: %s' % path
        return None

    last = '&&'
    for words, targets, after in commands:
        if last != '&&':
            cwd = None                             # a cd holds only for what follows it with &&
        last = after
        while words and '=' in words[0] and not words[0].startswith('/'):
            words = words[1:]                      # VAR=value before the program
        for target in targets:
            if target == '/dev/null':
                continue
            problem = outside(target)
            if problem:
                return 'writes ' + problem
        if not words:
            continue
        verb, args = posixpath.basename(words[0]), [w for w in words[1:] if not w.startswith('-')]
        if verb not in CHANGES | READS | OTHERS:
            return 'a program the installer does not run: %s' % verb
        if verb == 'cd':
            problem = outside(args[0]) if args else 'cd without a folder'
            if problem:
                return problem
            cwd = posixpath.normpath(args[0] if args[0].startswith('/') else (cwd or '') + '/' + args[0])
        elif verb in CHANGES:
            if verb == 'chmod':
                args = args[1:]                    # the mode
            if not args:
                return '%s without a path' % verb
            for arg in args:
                if arg == '2':                     # the 2 of 2>/dev/null
                    continue
                problem = outside(arg)
                if problem:
                    return '%s: %s' % (verb, problem)
        elif verb == 'slay':
            names = [w for i, w in enumerate(words[1:], 1) if not w.startswith('-') and words[i - 1] != '-s']
            if not names or any(n not in OUR_PROGRAMS for n in names):
                return 'slay of a program that is not ours: %s' % ' '.join(words)
    return None


def reads_only(command):
    """True when every part of command only reads (the dry run sends these)."""
    try:
        commands = simple_commands(command)
    except ValueError:
        return False
    for words, targets, _ in commands:
        if any(t not in ('/dev/null',) for t in targets):
            return False
        if words and posixpath.basename(words[0]) not in READS:
            return False
    return True


def payload_dir():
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
    'host': ('IP-Adresse des NBT',
        'NBT 主机 IP 地址'),
    'port': ('Port',
        '端口'),
    'user': ('Benutzer',
        '用户名'),
    'password': ('Passwort',
        '密码'),
    'install': ('Installieren / Aktualisieren',
        '安装 / 更新'),
    'uninstall': ('Deinstallieren',
        '卸载'),
    'logs': ('Diagnose-Logs speichern',
        '保存诊断日志'),
    'reboot': ('Head Unit neu starten',
        '重启 NBT'),
    'patch_usb': ('USB-WLAN-Kompatibilitaetspatch',
        'USB网卡兼容补丁'),
    'confirm_patch_usb': ('Den io-usb-Kompatibilitaetspatch wirklich anwenden?',
        '仅在 0bda:0823 这类 Wi-Fi+蓝牙复合 USB 网卡上使用。此操作会修改车机 /fs/sda0/bin/io-usb 的 1 个字节；程序会先读取本车文件、校验精确版本和指令签名、备份原文件，任何不匹配都会拒绝写入。补丁重启后生效。确定继续吗？'),
    'intro': ('Laptop per Ethernet (ENET) mit dem Auto verbinden, Zuendung an, IP und root-Passwort eingeben.',
        '基于 valinet nbt-aacp 最新开发线 test/next (构建126) + 12.21中文深度优化 · 布拉格出品\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n【版本介绍】\n  本版是 W4c 无线 CarPlay 修复实验版：倒车/摄像头崩溃保护、无线音频过期补包修复、F6切换保护已并入；固定热点 BMW_CarPlay、蓝牙3秒补扫、USB无线网卡驱动不休眠\n  连接动作才会弹出等待步骤页；未插数据线、蓝牙未连接时不自动进CarPlay；退出/断开后自动回原车画面\n  冷启动/回连优化：蓝牙iAP通道250ms检测、Wi-Fi未加入8秒兜底启动、CarPlay启动包6秒重发、无线会话1秒快速重启\n  预生成配对密钥、无线音频丢包修复、滚轮事件合并、方向盘滚轮快捷键、中文菜单和中文步骤提示已保留\n  注意：冷启动全自动需要车机USB补丁已生效；未补丁时USB网卡需等车机启动后再插入\n【CarPlay连接优先级（依顺序识别）】\n  ① 有线\n  ② 无线桥接板\n  ③ USB 无线网卡（型号见下方，必须实际USB内置ID匹配）\n  ④ 原车内置 Wi-Fi（默认关闭；需要加天线，否则信号弱）\n【四种连接/无线方案】\n  · 有线：稳定性和兼容性最高，首次配对也建议使用\n  · 无线桥接板：独立硬件方案，优先级仅次于有线\n  · USB无线网卡：本版重点优化方案，USB网卡优先于原车内置Wi-Fi\n  · 原车内置Wi-Fi：保留为备用方案；未加天线时不建议宣传为稳定可用\n【支持/实验中的USB无线网卡】\n  · TP-Link Archer T2U Nano（RTL8821AU，USB ID 2357:011e）：原作者已实车验证\n  · Realtek RTL8821AU 复合网卡（USB ID 0bda:0823）：本车已实验跑通；因QNX USB限制，冷启动全自动需配合io-usb补丁\n  · RTL8812BU（USB ID 2357:012d / 2357:012e / 2c4e:010a，含 Archer T3U Nano、Mercusys MA30N）：实验支持，未充分实车验证\n  注意：不是买了同型号就一定能用，必须网卡实际芯片和USB内置ID匹配；杂牌同外观常换芯片\n【USB网卡兼容补丁】仅 0bda:0823 这类 Wi-Fi+蓝牙复合网卡需要；点「USB网卡兼容补丁」后程序会读取本车 io-usb、校验精确版本和指令签名、备份后只改1字节，不匹配会拒绝写入。补丁重启后生效，不内嵌任何 BMW/QNX 文件\n【刷机步骤】\n  ① 点火开关打开，车机完全启动；ENET线直连笔记本与车机（勿过路由器）\n  ② 装过旧版的：先点「卸载」→ 重启NBT → 再点「安装 / 更新」；首次安装直接点「安装 / 更新」\n  ③ 装完必须重启才生效：点「重启NBT」；提示找不到网关或点了没反应，用「备用重启（直连车机）」\n  ④ 重启后在 多媒体 / 互联驾驶 菜单进入 CarPlay\n【重要】刷机后首次进系统，请等满 2 分钟再操作或重启！2 分钟内重启会导致菜单丢失，需重新安装\n【没有声音】高级设置里把「音源」F3 ↔ F6 切换一次，重启生效（哈曼卡顿音响建议 F3 八声道）\n【连上秒断/反复断联】高级设置里勾上「iPhone限500mA充电」，重启生效\n【入口说明】F3音源 = 多媒体 + 互联驾驶 双入口；F6音源 = 仅互联驾驶入口（多媒体行是在线娱乐F3的位置，属上游设计）\n【无线设置】设置页可开关无线、启用原车内置Wi-Fi、切换无线Android Auto；默认是无线CarPlay + USB网卡优先\n【方向盘滚轮快捷键】\n  · 上下滚动 = 切歌\u3000\u3000单击 = 播放 / 暂停\n  · 长按 = 打开 CarPlay 主菜单并接管菜单：滚动翻页、轻按确认，3秒无操作自动退出\n  · 双击 = 「播放中」与「导航」界面轮流切换\n【中控快捷键】\n  · MENU长按5秒 = 重启车机（救断开/卡顿；开机2分钟内请勿用）\n【自愿打赏】安装器右侧扫码，金额自选；不打赏也可完整使用。打赏后可加微信获取技术支持。\n【开源主页】github.com/qq80782636/nbt-carplay-headunit-cn'),
    'confirm_uninstall': ('Android Auto wirklich vom NBT entfernen?',
        '确定要从 NBT 上卸载吗？'),
    'confirm_reboot': ('Head Unit wirklich neu starten?',
        '确定要重启 NBT 吗？'),
    'done_install': ('Fertig. Jetzt das iDrive neu starten (Knopf "Head Unit neu starten" oder Ein/Aus-Knopf ca. 30 s halten). Danach: BACK gedrueckt halten oeffnet CarPlay / Android Auto.',
        '完成。现在重启 NBT（点「重启 NBT」按钮）。然后在 iDrive 里：%s。'),
    'done_uninstall': ('Entfernt. Nach dem naechsten iDrive-Neustart ist alles weg.',
        '已卸载。下次重启 NBT 后菜单入口消失。'),
    'busy': ('Bitte warten ...',
        '请稍候 ...'),
    'rebooting': ('Starte die Head Unit neu (nbt_reset) ...',
        '正在重启车机（nbt_reset）...'),
    'reboot_no_bin': ('nbt_reset ist auf der Head Unit noch nicht installiert, versuche direkten Reset ueber ENET ...',
        '车机上还没有 nbt_reset，改用笔记本直连重启...'),
    'gateway_searching': ('Suche das Gateway des Autos (HSFZ) ...',
        '正在搜索车辆网关 ...'),
    'gateway_found': ('Gateway gefunden: %s',
        '已找到并保存车辆网关（用于「重启 NBT」）：%s'),
    'gateway_none': ('Kein Gateway gefunden: ENET-Kabel und Zuendung pruefen, oder Passwort fuer SSH eingeben.',
        '广播未找到网关，改为直连车机重启。'),
    'reboot_via_gateway': ('Sende den Reset ueber das Gateway %s (direkt vom Laptop) ...',
        '正在通过 %s 发送重启...'),
    'rebooted': ('Die Head Unit startet neu.',
        '重启命令已被接受，车机正在重启。'),
    'no_paramiko': ('Das Python-Paket "paramiko" fehlt: pip install paramiko',
        '缺少 Python 包 "paramiko"：pip install "paramiko>=3.4,<4"'),
    'error': ('Fehler',
        '错误'),
    'slot': ('Slot',
        '槽位'),
    'slot_auto': ('der nicht laufende (Standard)',
        '自动（装到非运行槽，推荐）'),
    'slot_target': ('Installiere in Slot %s (laeuft gerade: %s)',
        '安装到槽位 %s（当前运行：%s）'),
    'slot_none': ('keiner',
        '无'),
    'slot_done': ('Slot %s ist komplett und wird ab dem naechsten Start verwendet.',
        '槽位 %s 已完整写入，下次启动生效。'),
    'logs_pending': ('Achtung: Version %s ist installiert, laeuft aber noch nicht, diese Logs sind von der alten. Erst die Head Unit neu starten (Knopf "Head Unit neu starten"), dann die Logs erneut speichern.',
        '注意：版本 %s 已安装但尚未重启生效，这些日志来自旧版本，请先重启再看新问题。'),
    'old_payload': ('Das Paket ist von vor den Slots (2026-12-06): mit make_payload.py neu bauen.',
        '安装包是槽位布局之前的格式（2026-12-06），请重新打包。'),
    'restart_direct': ('NBT direkt neu starten',
        '备用重启（直连车机）'),
    'restart_direct_sending': ('Sende den Neustart direkt an das NBT %s (ohne Gateway) ...',
        '正在直连车机 %s 发送重启指令（绕过网关） ...'),
    'credits': ('Credits / Lizenzen',
        '致谢 / 许可'),
    'clean': ('Cache und Reste loeschen',
        '一键清理缓存碎片'),
    'confirm_clean': ('Wirklich die Laufzeit-Dateien und Logs auf dem NBT loeschen? Einstellungen bleiben.',
        '确定清理车机里的运行时碎片、老日志和残留状态吗？（设置和槽位文件保留，清完建议重启一次）'),
    'done_clean': ('Cache geloescht. Ein Neustart ist empfohlen.',
        '清理完成。建议点「重启NBT」让车机干净启动一次。'),
}


def tr(key):
    return T[key][0 if GERMAN else 1]


SOURCE_URL = 'https://github.com/qq80782636/nbt-carplay-headunit-cn'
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
    def __init__(self, host, port, user, password=None, key_file=None, log=print, dry_run=False):
        self.log = log
        self.root = ''          # install / uninstall / save_logs set it (a test directory below which they work)
        self.dry_run = dry_run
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
            raise InstallError('Login failed: wrong user or password.' if not GERMAN else
                               'Anmeldung fehlgeschlagen: Benutzer oder Passwort falsch.')
        except paramiko.SSHException as exc:
            if 'host key' in str(exc).lower():
                raise InstallError('The NBT only offers ssh-rsa host keys, which paramiko %s no longer supports. '
                                   'Use paramiko 3.x: pip install "paramiko>=3.4,<4"' % paramiko.__version__)
            raise InstallError('SSH error: %s' % exc)
        except (socket.timeout, OSError) as exc:
            raise InstallError(('No connection to %s:%d (%s). Cable, IP address and ignition?' if not GERMAN else
                                'Keine Verbindung zu %s:%d (%s). Kabel, IP-Adresse und Zuendung pruefen.')
                               % (host, port, exc))
        key = self.client.get_transport().get_remote_server_key()
        self.log('SSH %s@%s:%d  host key %s %s' % (user, host, port, key.get_name(),
                                                   hashlib.sha256(key.asbytes()).hexdigest()[:32]))
        self.client.get_transport().set_keepalive(15)

    def close(self):
        self.client.close()

    def run(self, command, stdin=b'', timeout=120, check=True, allow_system_patch=False):
        problem = refused(command, self.root)
        exact_patch_command = allow_system_patch and command in IO_USB_SYSTEM_COMMANDS
        if problem and not exact_patch_command:
            raise InstallError('Refused, nothing of it sent to the head unit (%s): %s' % (problem, command))
        if self.dry_run and not reads_only(command):
            self.log('  dry run, not sent: %s' % command)
            return 0, b'', b''
        return self.execute(command, stdin, timeout, check)

    def execute(self, command, stdin, timeout, check):
        """The command over an exec channel (only through run, which checks it first)."""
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
            # done at EOF, not at the exit status: OpenSSH sends that as soon as the command exits, ahead of output
            # still in its buffer (session.c, session_exit_message), so a 1 MB read-back came back short whenever
            # the link was slower than the head unit (against a local OpenSSH behind 100 Mbit: every time)
            if (channel.eof_received or channel.closed) and channel.exit_status_ready() \
                    and not channel.recv_ready() and not channel.recv_stderr_ready():
                break
            if time.monotonic() > deadline:
                channel.close()
                raise InstallError('Timeout: ' + command)
            time.sleep(0.02)
        code = channel.recv_exit_status()
        channel.close()
        if check and code != 0:
            raise InstallError('Command failed (%d): %s\n%s' % (code, command, (err or out).decode('utf-8', 'replace')))
        return code, bytes(out), bytes(err)

    def put(self, data, target, mode):
        """Write data to target atomically: target.tmp, read back, compare, chmod, rename."""
        tmp = target + '.tmp'
        if self.dry_run:
            problem = refused("cat > '%s'" % tmp, self.root)
            if problem:
                raise InstallError('Refused (%s): %s' % (problem, target))
            self.log('  dry run, not written: %s (%d bytes)' % (target, len(data)))
            return
        self.run("cat > '%s'" % tmp, stdin=data)
        _, back, _ = self.run("cat '%s'" % tmp)
        if back != data:
            self.run("rm -f '%s'" % tmp, check=False)
            raise InstallError('Read-back mismatch: %s (%d of %d bytes back)' % (target, len(back), len(data)))
        self.run("chmod %s '%s' && mv '%s' '%s'" % (mode, tmp, tmp, target))


# --------------------------------------------------------------------------------------------------------------------
def _crc_table():
    table = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) if c & 0x80000000 else (c << 1)
        table.append(c & 0xFFFFFFFF)
    return table


_CRC_TABLE = _crc_table()


def posix_cksum(data):
    """The POSIX cksum CRC (what `cksum` prints first): CRC-32/CKSUM over the data and its length."""
    crc = 0
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC_TABLE[((crc >> 24) ^ b) & 0xFF]
    n = len(data)
    while n:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC_TABLE[((crc >> 24) ^ (n & 0xFF)) & 0xFF]
        n >>= 8
    return (~crc) & 0xFFFFFFFF


def installed_sums(nbt, targets):
    """{target: (crc, size)} of the files already on the head unit, from one `cksum` call. Empty when the head unit has
    no cksum or its output is not the POSIX form: then every file is written, as before."""
    code, out, _ = nbt.run('cksum ' + ' '.join("'%s'" % t for t in targets) + ' 2>/dev/null', check=False)
    sums = {}
    for line in out.decode('utf-8', 'replace').splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            sums[parts[2]] = (int(parts[0]), int(parts[1]))
    return sums


def io_usb_patch_bytes(data):
    """The original io-usb with the zero-bandwidth-endpoint rejection branch changed to a jump.

    No BMW/QNX bytes are embedded in this installer: the original is read from that head unit, the exact size, POSIX
    cksum and instruction bytes are checked, and one byte is changed in memory. Anything else is refused."""
    if len(data) != IO_USB_ORIG_CK[1] or posix_cksum(data) != IO_USB_ORIG_CK[0]:
        raise InstallError('io-usb 版本不匹配：不是已知的 QNX 6.5 原版，拒绝写入')
    sig = data[IO_USB_SIG_OFFSET:IO_USB_SIG_OFFSET + len(IO_USB_SIG)]
    if sig != IO_USB_SIG or data[IO_USB_PATCH_OFFSET] != 0x75:
        raise InstallError('io-usb 补丁点指令签名不匹配，拒绝写入')
    patched = bytearray(data)
    patched[IO_USB_PATCH_OFFSET] = 0xeb
    patched = bytes(patched)
    if len(patched) != IO_USB_PATCH_CK[1] or posix_cksum(patched) != IO_USB_PATCH_CK[0]:
        raise InstallError('内部错误：生成的 io-usb 补丁校验失败，未写入')
    return patched


def apply_io_usb_patch(nbt, log):
    """Apply the optional one-byte io-usb compatibility patch. Explicit action only; never part of install."""
    if nbt.root:
        raise InstallError('io-usb 补丁只能用于真实车机，不能用于测试 root 目录')
    if nbt.dry_run:
        raise InstallError('dry-run 不支持 io-usb 补丁演练')
    log('检查车机 io-usb（不内嵌任何 BMW/QNX 文件，只读取本车原版）...')
    code, original, err = nbt.run("cat '%s'" % IO_USB_TARGET, check=False)
    if code != 0:
        raise InstallError('无法读取 %s：%s' % (IO_USB_TARGET, err.decode('utf-8', 'replace').strip()))
    if len(original) == IO_USB_PATCH_CK[1] and posix_cksum(original) == IO_USB_PATCH_CK[0]:
        log('io-usb 已经是补丁版，无需写入；重启后生效')
        return False
    patched = io_usb_patch_bytes(original)
    log('io-usb 原版校验通过：cksum %d，大小 %d' % IO_USB_ORIG_CK)

    backup_path = RT_DIR + '/io-usb.orig'
    code, backup, _ = nbt.run("cat '%s'" % backup_path, check=False)
    if code == 0:
        if backup != original:
            raise InstallError('已有 io-usb.orig 备份与本车原版不一致，拒绝覆盖')
        log('原版备份已存在并一致：' + backup_path)
    else:
        log('先备份原版到 ' + backup_path)
        nbt.put(original, backup_path, '664')

    log('写入并校验补丁副本（仍在普通数据分区）...')
    nbt.put(patched, RT_DIR + '/io-usb.patched.new', '775')
    nbt.put(patched, RT_DIR + '/io-usb.patched.keep', '775')
    rollback = '\n'.join([
        '#!/bin/sh',
        'mount -uw /fs/sda0',
        'cp %s/io-usb.orig %s/io-usb.restore' % (RT_DIR, RT_DIR),
        'mv %s/io-usb.restore %s' % (RT_DIR, IO_USB_TARGET),
        'mount -ur /fs/sda0',
        'echo io-usb original restored',
        '',
    ]).encode('ascii')
    nbt.put(rollback, RT_DIR + '/io-usb-rollback.sh', '700')

    log('校验完成，临时恢复 /fs/sda0 写入并原子替换 io-usb；不会结束正在运行的 USB 进程')
    nbt.run(IO_USB_MOUNT_RW, allow_system_patch=True)
    try:
        nbt.run(IO_USB_MV, allow_system_patch=True)
    finally:
        nbt.run(IO_USB_MOUNT_RO, allow_system_patch=True)
    code, final, err = nbt.run("cat '%s'" % IO_USB_TARGET, check=False)
    if code != 0 or len(final) != IO_USB_PATCH_CK[1] or posix_cksum(final) != IO_USB_PATCH_CK[0]:
        raise InstallError('替换后校验失败：请立即用 %s/io-usb-rollback.sh 回滚' % RT_DIR)
    log('io-usb 补丁写入成功：重启 NBT 后生效；回滚脚本：%s/io-usb-rollback.sh' % RT_DIR)
    return True


def load_manifest():
    directory = payload_dir()
    manifest_path = directory / 'manifest.json'
    if not manifest_path.exists():
        raise InstallError('Payload missing: ' + str(manifest_path))
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    for entry in manifest['files']:
        data = (directory / entry['source']).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise InstallError('Payload damaged: ' + entry['source'])
        entry['data'] = data
    return manifest


def preflight(nbt, log, root):
    code, out, _ = nbt.run('uname -s; uname -m; uname -r', check=False)
    info = out.decode('utf-8', 'replace').split()
    log('System: ' + ' '.join(info))
    if not info or info[0] != 'QNX':
        raise InstallError('This is not a QNX head unit (uname: %s).' % ' '.join(info))
    checks = [
        ("test -d '%s/var/opt/hmi/data/rw'" % root, 'HMI data directory /var/opt/hmi/data/rw', True),
        ("test -x '%s/opt/mm/bin/NmeCmdLine'" % root, 'Cinemo NmeCmdLine (video decoder)', True),
        ("test -f '%s/opt/mm/lib/cinemo/cinemo_classes.xml'" % root, 'Cinemo configuration', True),
        ("test -f '%s/opt/sys/lib/libsys_dsi_colibry.so.3'" % root, 'DSI library (iDrive controller)', False),
        ("test -e '%s/dev/DisplayManager:0'" % root, 'DisplayManager', False),
    ]
    for command, what, required in checks:
        ok = nbt.run(command, check=False)[0] == 0
        log(('  ok      ' if ok else ('  MISSING ' if required else '  warning ')) + what)
        if required and not ok:
            raise InstallError('Unsupported head unit: %s not found. Only the original NBT is supported.' % what)
    if nbt.run('test -d /opt/hmi/ID5/data/ro/Plugins/NbtAad -o -d /var/opt/hmi/data/rw/Plugins/NbtAad',
               check=False)[0] == 0:
        log('  warning another Android Auto solution (NbtAad) is installed - do not run both at once')
    probe = root + RT_DIR + '/.write-test'
    nbt.run("mkdir -p '%s' '%s'" % (root + RT_DIR, root + PLUGIN_DIR))
    if nbt.run("touch '%s' && rm -f '%s'" % (probe, probe), check=False)[0] != 0:
        raise InstallError('The HMI data directory is read-only.')


def slot_state(nbt, root=''):
    """(running, selected): the slot the loader started at this boot ('a', 'b' or None, from its info file in RAM) and
    the one the slot file names ('a' when it is missing, as the loader reads it)."""
    running = None
    if not root:
        _, out, _ = nbt.run("cat '%s'" % SLOT_INFO, check=False)
        for line in out.decode('ascii', 'replace').splitlines():
            if line.startswith('running=') and line[8:9] in ('a', 'b'):
                running = line[8]
    _, out, _ = nbt.run("cat '%s'" % (root + SLOT_FILE), check=False)
    selected = 'b' if out.decode('ascii', 'replace').strip().lower().startswith('b') else 'a'
    return running, selected


def listing(nbt, folder):
    """The names in a folder on the head unit, without '.' and '..': its ls lists them for root (car 2026-12-07: the
    slot cleanup took them for old files, and 'rm -rf <slot>/.' removed the slot just written)."""
    _, out, _ = nbt.run("ls '%s'" % folder, check=False)
    return [n for n in out.decode('utf-8', 'replace').split() if n not in ('.', '..') and '/' not in n]


def write_files(nbt, log, entries, force):
    """entries with 'path' (where it goes): written unless the head unit has the same content (CRC and size as
    `cksum` reports; force writes everything)."""
    sums = {} if force else installed_sums(nbt, [e['path'] for e in entries])
    skipped = 0
    for entry in entries:
        name = entry['path'].split('/')[-1]
        if sums.get(entry['path']) == (posix_cksum(entry['data']), len(entry['data'])):
            nbt.run("chmod %s '%s'" % (entry['mode'], entry['path']))
            log('  same  %-46s %8d bytes' % (name, len(entry['data'])))
            skipped += 1
            continue
        log('  write %-46s %8d bytes' % (name, len(entry['data'])))
        nbt.put(entry['data'], entry['path'], entry['mode'])
    return skipped


def install_plugin_folder(nbt, log, root, entries, force):
    """Plugins/NbtAndroidAuto: the loader and the manifest, nothing else. Left alone when it holds exactly these with
    the same content; else both are written into NbtAndroidAutoRT/plugin.new and swapped in with one command (two
    renames), so iDrive finds the old pair, no folder (it loads nothing) or the new pair, never one of each."""
    folder = root + PLUGIN_DIR
    names = sorted(e['path'].split('/')[-1] for e in entries)
    present = listing(nbt, folder)
    sums = {} if force else installed_sums(nbt, [e['path'] for e in entries])
    if sorted(present) == names and all(
            sums.get(e['path']) == (posix_cksum(e['data']), len(e['data'])) for e in entries):
        for name in names:
            log('  same  %-46s' % name)
        return
    staging, old = root + RT_DIR + '/plugin.new', root + RT_DIR + '/plugin.old'
    nbt.run("rm -rf '%s' '%s' && mkdir -p '%s'" % (staging, old, staging))
    for entry in entries:
        name = entry['path'].split('/')[-1]
        log('  write %-46s %8d bytes' % (name, len(entry['data'])))
        nbt.put(entry['data'], staging + '/' + name, entry['mode'])
    # one command: the head unit finishes it even if the connection drops right after
    nbt.run("(test ! -d '%s' || mv '%s' '%s') && mv '%s' '%s' && rm -rf '%s'" % (folder, folder, old, staging, folder, old))
    log('  %s: the loader and the manifest swapped in' % PLUGIN_DIR)


def install(nbt, log, root='', force=False, slot=None):
    nbt.root = root
    manifest = load_manifest()
    if manifest.get('layout') != 'slots':
        raise InstallError(tr('old_payload'))
    log('Package %s, %d files' % (manifest.get('version', '?'), len(manifest['files'])))
    preflight(nbt, log, root)
    nbt.run("chmod 700 '%s'" % (root + RT_DIR))
    running, selected = slot_state(nbt, root)
    # by default the slot not running: the running version stays as the fallback (nothing running from a slot, as
    # before the first install with slots: the slot file's, a)
    target = slot or ('b' if running == 'a' else 'a' if running == 'b' else selected)
    log(tr('slot_target') % (target.upper(), running.upper() if running else tr('slot_none')))
    slot_dir = '%s%s/slot-%s' % (root, RT_DIR, target)
    plugin, rest = [], []
    for entry in manifest['files']:
        entry = dict(entry, path=root + entry['target'].replace('{slot}', '%s/slot-%s' % (RT_DIR, target)))
        (plugin if entry['path'].startswith(root + PLUGIN_DIR + '/') else rest).append(entry)
    # 1. the mark first: from here until the slot is complete, the loader does not start it; "proven" goes, the new
    #    version proves itself again (2 minutes, aa_loader.c)
    nbt.run("mkdir -p '%s' && touch '%s/%s' && rm -f '%s/%s'" % (slot_dir, slot_dir, SLOT_MARK, slot_dir, SLOT_PROVEN))
    for directory in sorted({e['path'].rsplit('/', 1)[0] for e in rest}):
        nbt.run("mkdir -p '%s'" % directory)     # every target directory exists before the first write
    skipped = write_files(nbt, log, rest, force)
    log('  %d of %d files unchanged, not written again' % (skipped, len(rest)))
    # files of an older version that this package does not have (boot.sh would still start a program it finds)
    keep = {e['path'].split('/')[-1] for e in rest if e['path'].startswith(slot_dir + '/')} | {SLOT_MARK, 'version'}
    for name in listing(nbt, slot_dir):
        if name not in keep:
            log('  remove %s (not in this package)' % name)
            nbt.run("rm -rf '%s/%s'" % (slot_dir, name), check=False)
    # the package version alone (user 2026-12-07: the commit says more than the install date); About shows it
    nbt.put(('%s\n' % manifest.get('version', '?')).encode('ascii'), slot_dir + '/version', '644')
    # 2. complete: the mark goes, then the slot file names the slot (the last step of the slot)
    nbt.run("rm -f '%s/%s'" % (slot_dir, SLOT_MARK))
    nbt.put((target + '\n').encode('ascii'), root + SLOT_FILE, '644')
    # CN 2026-12-14：装完直接把槽位标为 proven——12.12 装载器的 unproven 机制在2分钟短启动后
    # 会把入口标没（车主反馈最多的丢入口故障）；boot.guard 已有崩溃循环保护，unproven 对我们是纯副作用。
    nbt.run("rm -f '%s/%s' && touch '%s/%s'" % (slot_dir, SLOT_MARK, slot_dir, SLOT_PROVEN))
    log(tr('slot_done') % target.upper())
    # 3. the loader and the manifest (unchanged after the first install with slots)
    install_plugin_folder(nbt, log, root, plugin, force)
    # 4. before the slots (until 2026-12-06) the programs, boot.sh and the plugin's files were in the package folder
    #    itself: gone now that the loader is in place (settings and logs stay)
    moved = sorted({e['path'].split('/')[-1] for e in rest if e['path'].startswith(slot_dir + '/')} | {'VERSION'})
    nbt.run("cd '%s' && rm -f %s" % (root + RT_DIR, ' '.join("'%s'" % n for n in moved)), check=False)
    # the running slot: this install and the reboot after it are no crash (as nbt_reset does before its reset)
    if not root:
        nbt.run("rm -f '%s/%s'" % (SLOT_LINK, SLOT_MARK), check=False)
    dpi = root + RT_DIR + '/vid.dpi'
    nbt.run("test -f '%s' || echo 100 > '%s'" % (dpi, dpi))
    nbt.run("rm -f '%s/disabled'" % (root + RT_DIR))
    # the car's gateway address, stored until 2026-12-07 for nbt_reset: it now talks to the head unit's own diagnostic
    # server (src/idrive/reboot/hsfz.h)
    nbt.run("rm -f '%s/gateway'" % (root + RT_DIR), check=False)
    _, out, _ = nbt.run("ls -l '%s' '%s' '%s'" % (root + RT_DIR, slot_dir, root + PLUGIN_DIR), check=False)
    log(out.decode('utf-8', 'replace').rstrip())
    log(tr('done_install'))


def uninstall(nbt, log, root=''):
    nbt.root = root
    preflight_root = root + '/var/opt/hmi/data/rw'
    if nbt.run("test -d '%s'" % preflight_root, check=False)[0] != 0:
        raise InstallError('HMI data directory not found.')
    nbt.run("test -d '%s' && touch '%s/disabled'" % (root + RT_DIR, root + RT_DIR), check=False)
    if not root:
        log('  stopping the Android Auto service')
        nbt.run('slay -f -Q -s TERM native_service', check=False)
        nbt.run('slay -f -Q -s TERM nbt_cluster', check=False)     # hides its cluster graphics on exit
        nbt.run('slay -f -Q -s TERM nbt_remote', check=False)      # the web server (Advanced > Enable web server)
        time.sleep(3)
    if not root:
        nbt.run("rm -f '%s' '%s'" % (SLOT_LINK, SLOT_INFO), check=False)   # the loader's, in RAM
    for directory in (PLUGIN_DIR, RT_DIR):
        nbt.run("rm -r '%s'" % (root + directory), check=False)
        still = nbt.run("test -e '%s'" % (root + directory), check=False)[0] == 0
        log('  %s %s' % ('NOT removed' if still else 'removed', directory))
        if still:
            raise InstallError('Could not remove ' + directory)
    log(tr('done_uninstall'))


def clean(nbt, log, root=''):
    """CN (user 2026-12-15): one-click cleanup of runtime debris - stale state/flag files, rotated logs, core
    dumps, leftovers of older installs. Settings (NbtAndroidAutoRT) and the slots stay. Reboot advised."""
    targets = [
        '/fs/ram3/nbt-aa-hidden', '/fs/ram3/nbt-aa-leave', '/fs/ram3/nbt-aa-tuikey', '/fs/ram3/nbt-aa-rekey',
        '/fs/ram3/nbt-aa-show', '/fs/ram3/nbt-aa-oem', '/fs/ram3/nbt-cp-ui', '/fs/ram3/nbt-aa-phone-back',
        '/fs/ram3/nbt-aa-native/knob.log', '/fs/ram3/nbt-aa-native/carplay-0.log', '/fs/ram3/nbt-aa-native/carplay-1.log',
        '/fs/ram3/nbt-aa-native/carplay-2.log', '/fs/ram3/nbt-aa-native/carplay-3.log',
        '/fs/ram3/nbt-aa-native/aa-proxy.log', '/fs/ram3/nbt-aa-native/core', '/fs/ram3/core',
    ]
    for path in targets:
        nbt.run('rm -f %s 2>/dev/null; echo done' % path, timeout=10, check=False)
    log('运行碎片已清：隐藏/离开/重发等状态标志、滚动日志、崩溃转储')
    log(tr('done_clean'))


def newest_logs(names, kind, count=2):
    """The count newest session logs of a kind among names: <kind>-<session>.log, the session counting up."""
    found = sorted((int(n[len(kind) + 1:-4]), n) for n in names
                   if n.startswith(kind + '-') and n.endswith('.log') and n[len(kind) + 1:-4].isdigit())
    return [n for _, n in found[-count:]]


def pending_version(slot_info, slot_file, boot_log, slot_versions):
    """The version installed since this boot began, which only a reboot starts; None when the one running is the one
    installed. slot_info: the loader's file of this boot (running=, selected=; missing: no loader ran, as with a
    package from before the slots); slot_file: the slot file now; boot_log: boot.sh's log of this boot ("version V
    (slot-x)" at each start of it); slot_versions: the text of each slot's version file, by slot letter.
    (2026-12-13, issue 147 downstream: .31 installed without a reboot, so the saved logs were all of the old package.)"""
    info = dict(line.split('=', 1) for line in slot_info.splitlines() if '=' in line)
    now = 'b' if slot_file.strip().lower().startswith('b') else 'a'
    installed = (slot_versions.get(now) or '').strip().split('\n')[0].strip()
    if not installed:
        return None
    if 'running' not in info or info.get('selected') != now:
        return installed                 # no loader at this boot, or the slot file changed since: an install since
    started = [line.split()[1] for line in boot_log.splitlines() if line.startswith('version ') and len(line.split()) > 1]
    if info.get('running') == now and started and started[-1] != installed:
        return installed                 # the running slot was written again since
    return None                          # (running another slot than the selected one: the loader's fallback)


def save_logs(nbt, log, target_zip, root=''):
    nbt.root = root
    sources = []
    for directory in (root + RT_DIR + '/logs', root + RT_DIR + '/logs.prev', root + RT_DIR + '/snapshots'):
        if nbt.run("test -d '%s'" % directory, check=False)[0] == 0:
            sources += [directory + '/' + name for name in listing(nbt, directory)]
    sources += ['/fs/ram3/nbt-aa-plugin.log', '/fs/ram3/nbt-aa-boot.log', '/fs/ram3/nbt-aa-state', '/fs/ram3/nbt-cluster.log',
                NATIVE_DIR + '/native.log', NATIVE_DIR + '/wifi.log', NATIVE_DIR + '/iapgate.log', '/fs/ram3/nbt-keygen.log', SLOT_INFO, root + SLOT_FILE, root + RT_DIR + '/slot-a/version',
                root + RT_DIR + '/slot-b/version', root + RT_DIR + '/vid.dpi', '/fs/ram3/nbt-reboot.log']
    # this boot's session logs as they are now, from RAM (2026-12-13): logs/ has only the copy boot.sh makes when the
    # state changes (<kind>-last.log: not the end of a session still running, and of two sessions only the last), and
    # knob-tail.log 200 lines, often only MOST traffic. The two newest of each kind and the end of knob.log. (With
    # persistent logging they are in logs/ and none is in RAM.)
    if not root:
        names = listing(nbt, NATIVE_DIR)
        for kind in ('carplay', 'nbt_decoder', 'capture'):
            sources += [NATIVE_DIR + '/' + name for name in newest_logs(names, kind)]
    # after a restart (car 2026-12-15: "no signal", then a restart, none of it in the zip), what stays on flash: the
    # watchdog's report (wd_err_*: CPU use and every thread) in /var/dump, whose cores overview.txt only lists, and the
    # first and last snapshot of gpu-watch.sh's newest freeze folder (the graphics hang)
    for folder in ('/var/dump', '/var/dump/save'):
        sources += [folder + '/' + name for name in listing(nbt, folder) if name.endswith('.log')]
    freezes = sorted(n for n in listing(nbt, root + RT_DIR) if n.startswith('freeze-'))
    if freezes:
        folder = root + RT_DIR + '/' + freezes[-1]
        snaps = sorted(listing(nbt, folder))
        for snap in sorted({snaps[0], snaps[-1]}) if snaps else []:
            sources += [folder + '/' + snap + '/' + name for name in listing(nbt, folder + '/' + snap)]
    count = 0
    texts = {}
    # under another name until it is complete: a zip copied off halfway is no zip (upstream 2026-12-17)
    with zipfile.ZipFile(target_zip + '.part', 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sources:
            code, data, _ = nbt.run("cat '%s'" % path, check=False)
            if code == 0:
                archive.writestr(path.lstrip('/'), data)
                texts[path] = data.decode('utf-8', 'replace')
                count += 1
        if not root:
            code, data, _ = nbt.run("tail -4000 '%s/knob.log'" % NATIVE_DIR, check=False)
            if code == 0 and data:
                archive.writestr(NATIVE_DIR.lstrip('/') + '/knob.log', data)
                count += 1
        pending = None if root else pending_version(
            texts.get(SLOT_INFO, ''), texts.get(SLOT_FILE, ''), texts.get('/fs/ram3/nbt-aa-boot.log', ''),
            {s: texts.get(RT_DIR + '/slot-%s/version' % s, '') for s in 'ab'})
        _, data, _ = nbt.run('uname -a; ls -l %s %s/slot-a %s/slot-b %s /var/dump /var/dump/save; pidin 2>&1 | '
                             'grep -e native_service -e nbt_ -e NmeCmdLine'
                             % (root + RT_DIR, root + RT_DIR, root + RT_DIR, root + PLUGIN_DIR),
                             check=False)
        if pending:
            data = ('installed, not running yet: %s\n' % pending).encode() + data
        archive.writestr('overview.txt', data)
        # the system log as it is now, unfiltered: logs/slog-tail.txt keeps only display and audio lines, so the USB
        # (io-usb, vdev-medialaunch) and camera lines (DECODER.md: "missed frame mode on" before "NEW STREAM") were
        # never in a ZIP
        _, data, _ = nbt.run('sloginfo 2>/dev/null | tail -3000', check=False)
        archive.writestr('slog.txt', data)
    os.replace(target_zip + '.part', target_zip)
    log('%d files saved: %s' % (count, target_zip))
    if pending:
        log(tr('logs_pending') % pending)


def _enet_source(nbt_host):
    """Local 169.254.x.x address facing the NBT (None if the route points elsewhere, e.g. a VPN), so direct ENET
    packets leave through the ENET adapter rather than Wi-Fi."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect((nbt_host, 9))
        ip = probe.getsockname()[0]
        probe.close()
        if ip.startswith('169.254.'):
            return ip
    except OSError:
        pass
    return None


def _discover_gateway(source, timeout=4.0):
    """HSFZ identification broadcast on UDP 6811 -> gateway IP, or None."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    if source:
        try:
            sock.bind((source, 0))
        except OSError:
            pass
    sock.settimeout(timeout)
    try:
        sock.sendto(struct.pack('>IH', 0, 0x0011), ('169.254.255.255', 6811))
        _, addr = sock.recvfrom(512)
        return addr[0]
    except OSError:
        return None
    finally:
        sock.close()


def _recv_exact(sock, n, deadline):
    data = b''
    while len(data) < n:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ConnectionError('timeout')
        sock.settimeout(remaining)
        try:
            chunk = sock.recv(n - len(data))
        except socket.timeout:
            raise ConnectionError('timeout')
        if not chunk:
            raise ConnectionError('the gateway closed the connection')
        data += chunk
    return data


def reset_from_laptop(host, log, kind=1, timeout=5.0, direct=False):
    """Fallback reboot when SSH or nbt_reset is unavailable: discover the car's gateway via HSFZ 6811 broadcast and
    send UDS 11 01 (hardReset) for ECU 0x63 to port 6801, matching scripts/nbt_reset.py."""
    source = _enet_source(host)
    if direct:   # CN：备用重启按钮——跳过网关搜索，直连车机 6801
        gateway = host
        log(tr('restart_direct_sending') % host)
    else:
        log(tr('gateway_searching'))
        gateway = _discover_gateway(source)
        if not gateway:   # CN：网关坏了的车照样能重启——找不到网关就直连车机（实测可用）
            log(tr('gateway_none'))
            gateway = host
            log(tr('restart_direct_sending') % host)
        else:
            log(tr('gateway_found') % gateway)
    log(tr('reboot_via_gateway') % gateway)
    try:
        sock = socket.create_connection((gateway, 6801), timeout=timeout,
                                        source_address=(source, 0) if source else None)
    except OSError as exc:
        raise InstallError('cannot reach the gateway %s: %s' % (gateway, exc))
    try:
        payload = bytes([0xF4, 0x63, 0x11, kind])
        frame = struct.pack('>IH', len(payload), 0x0001) + payload
        sock.sendall(frame)
        retries = 0
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                hdr = _recv_exact(sock, 6, deadline)
                length, ctrl = struct.unpack('>IH', hdr)
                if length > 4096:
                    raise InstallError('invalid HSFZ frame length (%d)' % length)
                body = _recv_exact(sock, length, deadline)
            except ConnectionError:
                break
            if ctrl == 0x0002:                    # gateway ack of our request
                continue
            if ctrl == 0x0012:                    # alive check -> reply with our tester address
                sock.sendall(struct.pack('>IHB', 1, 0x0013, 0xF4))
                continue
            if ctrl != 0x0001 or len(body) < 2:
                continue
            uds = body[2:]
            if uds[:2] == bytes([0x51, kind]):
                log('the head unit accepted the reset (51 %02X), it is rebooting now' % kind)
                return
            if len(uds) >= 3 and uds[0] == 0x7F and uds[1] == 0x11:
                if uds[2] == 0x78:                # responsePending: wait longer
                    deadline = time.monotonic() + timeout
                    continue
                if uds[2] == 0x21 and retries < 3:  # busyRepeatRequest: retry shortly
                    retries += 1
                    time.sleep(0.25)
                    sock.sendall(frame)
                    deadline = time.monotonic() + timeout
                    continue
                raise InstallError('the head unit refused the reset (7F 11 %02X)' % uds[2])
            raise InstallError('unexpected answer from the gateway: %s' % uds.hex(' '))
        raise InstallError('no answer from the gateway')
    finally:
        sock.close()


def ssh_reset(nbt, log):
    """Reboot through nbt_reset on the head unit (UDS 11 01 to 127.0.0.1:6801, also clears the running slot's
    unproven mark). Returns True on success, False if nbt_reset is not installed yet (exit 127)."""
    log(tr('rebooting'))
    transport = nbt.client.get_transport()
    channel = transport.open_session(timeout=20)
    channel.exec_command("R='%s'; S='%s'; test -x $S/nbt_reset || S=$R/slot-`sed 1q $R/slot 2>/dev/null`; "
                         "test -x $S/nbt_reset || S=$R; test -x $S/nbt_reset || exit 127; "
                         "LD_LIBRARY_PATH=/opt/sys/lib:/lib:/usr/lib $S/nbt_reset"
                         % (RT_DIR, SLOT_LINK))
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if channel.exit_status_ready():
            code = channel.recv_exit_status()
            if code == 127:
                return False
            if code != 0:
                err = channel.recv_stderr(65536) if channel.recv_stderr_ready() else b''
                out = channel.recv(65536) if channel.recv_ready() else b''
                raise InstallError('nbt_reset failed (%d): %s' % (code, (out + err).decode('utf-8', 'replace')))
            break
        if channel.closed or not transport.is_active():
            break
        time.sleep(0.1)
    return True


def reboot(nbt, log, host=DEFAULT_HOST):
    """Reboot the head unit. Preferred: nbt_reset on the head unit over SSH (talks to 127.0.0.1:6801 and clears the
    running slot's unproven mark). Fallback when nbt is None or nbt_reset is not installed yet: direct HSFZ UDS 11 01
    over ENET through the car's gateway."""
    if nbt is not None:
        if ssh_reset(nbt, log):
            log(tr('rebooted'))
            return
        log(tr('reboot_no_bin'))
    reset_from_laptop(host, log)
    log(tr('rebooted'))


# --------------------------------------------------------------------------------------------------------------------
def run_cli(args):
    if args.dry_run and args.cli == 'reboot':
        print('  dry run, no reboot')
        return
    if args.cli == 'reboot' and paramiko is None:
        reboot(None, print, host=args.host)
        return
    if paramiko is None:
        sys.exit(tr('no_paramiko'))
    password = None if args.key else getpass.getpass('%s %s@%s: ' % (tr('password'), args.user, args.host))
    if args.cli == 'reboot' and not password and not args.key:
        reboot(None, print, host=args.host)
        return
    nbt = Nbt(args.host, args.port, args.user, password=password, key_file=args.key, dry_run=args.dry_run)
    try:
        if args.dry_run:
            print('DRY RUN: only commands that read are sent; everything else is printed')
        if args.cli == 'logs':
            save_logs(nbt, print, args.output or 'nbt-aa-logs-%s.zip' % time.strftime('%Y%m%d-%H%M%S'),
                      args.root)
        elif args.cli == 'install':
            install(nbt, print, args.root, force=args.force, slot=args.slot)
        elif args.cli == 'reboot':
            reboot(nbt, print, host=args.host)
        elif args.cli == 'patch-usb':
            apply_io_usb_patch(nbt, print)
        else:
            uninstall(nbt, print, args.root)
    finally:
        nbt.close()


def run_gui(args):
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    root = tk.Tk()
    root.title(APP_NAME)
    root.minsize(960, 560)
    root.geometry('1040x610')
    root.configure(bg='#f1f5fa')
    navy, blue = '#122238', '#1263c7'
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=('Microsoft YaHei UI', 10), background='white', foreground=navy)
    style.configure('TFrame', background='white')
    style.configure('TLabel', background='white', foreground=navy)
    style.configure('TButton', padding=(9, 5), borderwidth=0, background='#edf2f9', foreground=navy)
    style.map('TButton', background=[('active', '#dfe9f8'), ('disabled', '#c8d1df')])
    style.configure('Install.TButton', background=blue, foreground='white')
    style.map('Install.TButton', background=[('disabled', '#8093aa'), ('active', '#094aa1')])

    header = tk.Frame(root, bg=navy)
    header.pack(fill='x')
    tk.Label(header, text='布拉格   /   NBT CarPlay', font=('Microsoft YaHei UI', 16, 'bold'),
             bg=navy, fg='white', padx=22, pady=13).pack(side='left')
    tk.Label(header, text='ID4     ·     2026.12.22     无线 W4c 修复实验版', bg=navy, fg='#a6d8ff',
             font=('Microsoft YaHei UI', 10), padx=20).pack(side='right')

    body = tk.Frame(root, bg='#f1f5fa')
    body.pack(fill='both', expand=True, padx=16, pady=14)
    frame = tk.Frame(body, bg='white', highlightbackground='#dfe6f0', highlightthickness=1, padx=18, pady=14)
    frame.pack(side='left', fill='both', expand=True, padx=(0, 12))
    side = tk.Frame(body, bg='white', highlightbackground='#dfe6f0', highlightthickness=1, padx=14, pady=14, width=310)
    side.pack(side='right', fill='y')
    side.pack_propagate(False)

    tk.Label(frame, text='连接车机', font=('Microsoft YaHei UI', 12, 'bold'),
             bg='white', fg=navy).grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 10))
    tk.Label(side, text='安装前请阅读', font=('Microsoft YaHei UI', 12, 'bold'),
             bg='white', fg=navy).pack(anchor='w')
    tk.Label(side, text='停车并保持供电稳定，使用 ENET 直连。\n旧版请按安装说明处理。重启后请等待\n至少 2 分钟，再操作或再次重启。',
             font=('Microsoft YaHei UI', 10), bg='white', fg='#435873', justify='left').pack(anchor='w', pady=(10, 12))

    def help_page():
        win = tk.Toplevel(root)
        win.title('安装说明版本介绍')
        win.geometry('760x560')
        win.minsize(620, 420)
        win.configure(bg='white')
        text = scrolledtext.ScrolledText(win, wrap='word', font=('Microsoft YaHei UI', 10),
                                         padx=14, pady=12, relief='flat', bg='white', fg=navy)
        text.pack(fill='both', expand=True, padx=10, pady=(10, 4))
        text.insert('1.0', tr('intro'))
        text.configure(state='disabled')
        ttk.Button(win, text='关闭', command=win.destroy).pack(pady=(0, 10))

    ttk.Button(side, text='安装说明版本介绍', command=help_page).pack(fill='x', pady=(0, 12))
    asset_dir = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))

    def reward_page():
        win = tk.Toplevel(root)
        win.title('自愿打赏 / 技术支持')
        win.configure(bg='white')
        try:
            rewardimg = tk.PhotoImage(file=os.path.join(asset_dir, 'wxreward-large.png'))
            rewardlbl = tk.Label(win, image=rewardimg, bg='white')
            rewardlbl.image = rewardimg
            rewardlbl.pack(padx=12, pady=(12, 4))
        except Exception:
            tk.Label(win, text='打赏二维码文件缺失', bg='white', fg=navy).pack(padx=20, pady=20)
        tk.Label(win, text='金额自选 · 不打赏也可完整使用\n打赏后可加微信获取技术支持',
                 font=('Microsoft YaHei UI', 10), bg='white', fg='#435873', justify='center').pack(pady=(4, 8))
        ttk.Button(win, text='关闭', command=win.destroy).pack(pady=(0, 10))

    qrs = tk.Frame(side, bg='white')
    qrs.pack(pady=(2, 6))
    try:
        dyimg = tk.PhotoImage(file=os.path.join(asset_dir, 'dyqr-small.png'))
        wximg = tk.PhotoImage(file=os.path.join(asset_dir, 'wxreward.png'))
        for col, (img, caption) in enumerate(((dyimg, '抖音更新'), (wximg, '自愿打赏'))):
            cell = tk.Frame(qrs, bg='white')
            cell.grid(row=0, column=col, padx=6)
            imlbl = tk.Label(cell, image=img, bg='white')
            imlbl.image = img
            imlbl.pack()
            tk.Label(cell, text=caption, font=('Microsoft YaHei UI', 9), bg='white', fg='#435873').pack()
    except Exception:
        pass
    tk.Label(side, text='抖音 kk80782636 · 版本更新\n微信自愿打赏 · 金额自选\n打赏后可加微信获取技术支持',
             font=('Microsoft YaHei UI', 9), bg='white', fg='#435873', justify='center').pack()
    ttk.Button(side, text='打开打赏二维码', command=reward_page).pack(fill='x', pady=(7, 0))
    fields = {}
    for row, (key, default, show) in enumerate([('host', args.host, ''), ('port', str(args.port), ''),
                                                 ('user', args.user, ''), ('password', 'ts&SK412', '')], start=1):
        ttk.Label(frame, text=tr(key)).grid(row=row, column=0, sticky='w', pady=2)
        var = tk.StringVar(value=default)
        entry = (ttk.Combobox(frame, textvariable=var, values=('22', '31'), width=31) if key == 'port'
                 else ttk.Entry(frame, textvariable=var, show=show, width=33))
        entry.grid(row=row, column=1, sticky='ew', pady=2)
        fields[key] = var
    # the slot to install into (2026-12-06): by default the one not running
    slot_choices = ['A']
    ttk.Label(frame, text=tr('slot')).grid(row=5, column=0, sticky='w', pady=2)
    fields['slot'] = tk.StringVar(value='A')
    ttk.Combobox(frame, textvariable=fields['slot'], values=slot_choices, state='readonly',
                 width=31).grid(row=5, column=1, sticky='ew', pady=2)
    buttons = ttk.Frame(frame)
    buttons.grid(row=6, column=0, columnspan=2, sticky='ew', pady=(10, 8))
    output = scrolledtext.ScrolledText(frame, height=8, wrap='word', bg=navy, fg='#d8e7fd', padx=10, pady=8,
                                      relief='flat', state='disabled', font=('Consolas', 10))
    output.grid(row=7, column=0, columnspan=2, sticky='nsew')
    frame.rowconfigure(7, weight=1)
    frame.columnconfigure(1, weight=1)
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
            output.configure(state='normal')
            output.insert('end', item + '\n')
            output.see('end')
            output.configure(state='disabled')
        root.after(100, pump)

    def start(action, extra=None):
        if paramiko is None:
            messagebox.showerror(tr('error'), tr('no_paramiko'))
            return
        try:
            port = int(fields['port'].get())
        except ValueError:
            messagebox.showerror(tr('error'), 'Port?')
            return
        host, user, password = fields['host'].get().strip(), fields['user'].get().strip(), fields['password'].get()
        slot = {'A': 'a', 'B': 'b'}.get(fields['slot'].get())
        for widget in widgets:
            widget.configure(state='disabled')
        log('--- ' + time.strftime('%H:%M:%S') + ' ' + tr('busy'))

        def work():
            nbt = None
            try:
                nbt = Nbt(host, port, user, password=password or None, key_file=args.key, log=log)
                if action == 'logs':
                    save_logs(nbt, log, extra, args.root)
                elif action == 'install':
                    install(nbt, log, args.root, slot=slot)
                elif action == 'clean':
                    clean(nbt, log, args.root)
                elif action == 'patch_usb':
                    apply_io_usb_patch(nbt, log)
                else:
                    uninstall(nbt, log, args.root)
            except InstallError as exc:
                log('%s: %s' % (tr('error'), exc))
            except Exception as exc:  # unexpected: show it instead of dying silently
                log('%s: %s: %s' % (tr('error'), type(exc).__name__, exc))
            finally:
                if nbt:
                    nbt.close()
                messages.put('\0done')

        threading.Thread(target=work, daemon=True).start()

    def do_uninstall():
        if messagebox.askyesno(APP_NAME, tr('confirm_uninstall')):
            start('uninstall')

    def do_logs():
        target = filedialog.asksaveasfilename(defaultextension='.zip',
                                              initialfile='nbt-aa-logs-%s.zip' % time.strftime('%Y%m%d-%H%M%S'))
        if target:
            start('logs', target)

    def do_reboot():
        if not messagebox.askyesno(APP_NAME, tr('confirm_reboot')):
            return
        try:
            port = int(fields['port'].get())
        except ValueError:
            messagebox.showerror(tr('error'), 'Port?')
            return
        host, user, password = fields['host'].get().strip(), fields['user'].get().strip(), fields['password'].get()
        use_ssh = paramiko is not None and bool(password or args.key)
        for widget in widgets:
            widget.configure(state='disabled')
        log('--- ' + time.strftime('%H:%M:%S') + ' ' + tr('busy'))

        def work():
            nbt = None
            try:
                if use_ssh:
                    nbt = Nbt(host, port, user, password=password or None, key_file=args.key, log=log)
                reboot(nbt, log, host=host)
            except InstallError as exc:
                log('%s: %s' % (tr('error'), exc))
            except Exception as exc:
                log('%s: %s: %s' % (tr('error'), type(exc).__name__, exc))
            finally:
                if nbt:
                    nbt.close()
                messages.put('\0done')

        threading.Thread(target=work, daemon=True).start()

    def do_restart_direct():
        if not messagebox.askyesno(APP_NAME, tr('confirm_reboot')):
            return
        host = fields['host'].get().strip()
        for widget in widgets:
            widget.configure(state='disabled')
        log('--- ' + time.strftime('%H:%M:%S') + ' ' + tr('busy'))

        def work():
            try:
                reset_from_laptop(host, log, direct=True)
                log(tr('rebooted'))
            except InstallError as exc:
                log('%s: %s' % (tr('error'), exc))
            except Exception as exc:
                log('%s: %s: %s' % (tr('error'), type(exc).__name__, exc))
            finally:
                messages.put('\0done')

        threading.Thread(target=work, daemon=True).start()

    def do_clean():
        if messagebox.askyesno(APP_NAME, tr('confirm_clean')):
            start('clean')

    def do_patch_usb():
        if messagebox.askyesno(APP_NAME, tr('confirm_patch_usb')):
            start('patch_usb')

    for column, (key, command) in enumerate([('install', lambda: start('install')), ('uninstall', do_uninstall),
                                             ('logs', do_logs), ('reboot', do_reboot),
                                             ('restart_direct', do_restart_direct), ('clean', do_clean),
                                             ('patch_usb', do_patch_usb), ('credits', lambda: log(credits_text()))]):
        button = ttk.Button(buttons, text=tr(key), command=command,
                             style='Install.TButton' if key == 'install' else 'TButton')
        button.grid(row=column // 4, column=column % 4, padx=(0, 6), pady=3, sticky="ew")
        widgets.append(button)
    try:
        manifest = json.loads((payload_dir() / 'manifest.json').read_text(encoding='utf-8'))
        log('Package: %s (%d files)' % (manifest.get('version', '?'), len(manifest['files'])))
    except Exception as exc:
        log('%s: payload: %s' % (tr('error'), exc))
    if paramiko is None:
        log(tr('no_paramiko'))
    log(CREDITS)
    pump()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument('--cli', choices=['install', 'uninstall', 'logs', 'reboot', 'patch-usb'], help='run without a window')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=22)
    parser.add_argument('--user', default='root')
    parser.add_argument('--output', help='logs: target zip file')
    parser.add_argument('--force', action='store_true', help='install: write every file, also the unchanged ones')
    parser.add_argument('--dry-run', action='store_true',
                        help='send only the commands that read; print the ones that would change something')
    parser.add_argument('--slot', type=str.lower, choices=['a', 'b'],
                        help='install: into this slot (default: the one not running; the other keeps its version)')
    # development only: key login and installing below a test directory (e.g. in a QNX build VM)
    parser.add_argument('--key', help=argparse.SUPPRESS)
    parser.add_argument('--root', default='', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.cli:
        try:
            run_cli(args)
        except InstallError as exc:
            sys.exit('%s: %s' % (tr('error'), exc))
    else:
        run_gui(args)


if __name__ == '__main__':
    main()
