import calendar
import hashlib
import hmac
import os
import re
import sys
import time
from datetime import datetime

try:
    from generated_activation_secret import SECRET
except ImportError:
    SECRET = b''

APP_DIR = 'BMW_NBT_CarPlay_24h'
LICENSE_NAME = 'license.txt'
UNIVERSAL_KEY = 'KK80782636'
UNIVERSAL_LICENSE = 'UNIVERSAL-KK80782636'


def _clean(text):
    return re.sub(r'[^0-9A-Za-z]', '', text or '').upper()


def _windows_machine_guid():
    if sys.platform != 'win32':
        return os.environ.get('NBT_MACHINE_GUID', 'linux-test-machine')
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r'SOFTWARE\Microsoft\Cryptography', 0,
                            winreg.KEY_READ | getattr(winreg, 'KEY_WOW64_64KEY', 0)) as key:
            return str(winreg.QueryValueEx(key, 'MachineGuid')[0])
    except Exception:
        return os.environ.get('COMPUTERNAME', 'unknown-windows')


def machine_code():
    raw = _windows_machine_guid().strip().upper()
    digest = hashlib.sha256(SECRET + b'|' + raw.encode('utf-8', 'replace')).hexdigest()[:16].upper()
    return '-'.join(digest[i:i + 4] for i in range(0, 16, 4))


def _utc_expiry_text(expiry):
    return datetime.utcfromtimestamp(expiry).strftime('%y%m%d%H%M')


def _signature(machine, expiry_text, mode='0'):
    msg = (_clean(machine) + '|' + expiry_text + '|' + mode).encode('ascii')
    return hmac.new(SECRET, msg, hashlib.sha256).hexdigest()[:10].upper()


def _now(now):
    if now is not None:
        return int(now)
    override = os.environ.get('NBT_NOW_EPOCH', '')
    return int(override) if override else int(time.time())


def make_activation(machine, hours=24, now=None, selfdestruct=False):
    machine = _clean(machine)
    if not machine:
        raise ValueError('machine code required')
    hours = max(1, min(8760, int(hours)))
    expiry = int(_now(now) + hours * 3600)
    expiry = expiry - (expiry % 60)
    expiry_text = _utc_expiry_text(expiry)
    mode = '1' if selfdestruct else '0'
    sig = _signature(machine, expiry_text, mode)
    return '%s-%s-%s-%s-%s' % (expiry_text[:6], expiry_text[6:], mode, sig[:5], sig[5:]), expiry


def activation_details(machine, code, now=None):
    clean = _clean(code)
    if len(clean) == 20:
        expiry_text, mode, sig = clean[:10], '0', clean[10:]
    elif len(clean) == 21:
        expiry_text, mode, sig = clean[:10], clean[10], clean[11:]
    else:
        return 'invalid', None, False
    if mode not in ('0', '1'):
        return 'invalid', None, False
    try:
        dt = datetime.strptime(expiry_text, '%y%m%d%H%M')
        expiry = calendar.timegm(dt.timetuple())
    except ValueError:
        return 'invalid', None, False
    expected = _signature(machine, expiry_text, mode)
    if not hmac.compare_digest(sig, expected):
        return 'invalid', expiry, mode == '1'
    return ('valid' if _now(now) < expiry else 'expired'), expiry, mode == '1'


def activation_status(machine, code, now=None):
    status, expiry, _ = activation_details(machine, code, now)
    return status, expiry


def is_universal_key(text):
    return _clean(text) == UNIVERSAL_KEY


def license_path():
    override = os.environ.get('NBT_LICENSE_PATH')
    if override:
        return override
    if sys.platform == 'win32':
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser(r'~\AppData\Local')
    else:
        base = os.path.join(os.path.expanduser('~'), '.local', 'share')
    return os.path.join(base, APP_DIR, LICENSE_NAME)


def save_license(machine, code):
    path = license_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='ascii') as fp:
        fp.write(code.strip() + '\n' + machine.strip() + '\n')
    return path


def load_license():
    try:
        with open(license_path(), 'r', encoding='ascii') as fp:
            lines = [line.strip() for line in fp.readlines()]
    except Exception:
        return 'missing', None, False
    if len(lines) < 2 or _clean(lines[1]) != _clean(machine_code()):
        return 'missing', None, False
    return activation_details(machine_code(), lines[0])
