# Build CN resources for 12.13.43: XML (translations by element id) + texts zip (add 192-195)
import io, re, zipfile, os
import xml.etree.ElementTree as ET

REPO = r'C:\Users\Administrator\repos\nbt-carplay-headunit-cn'
OLDXML = REPO + r'\installer\payload\slot\NbtAndroidAuto.xml'
NEWXML_IN = REPO + r'\src\idrive\NbtAndroidAuto.xml'   # upstream 12.13.43
OUTDIR = r'C:\Users\Administrator\cnres1313'
os.makedirs(OUTDIR, exist_ok=True)

old = io.open(OLDXML, encoding='utf-8').read()
idtext = {}
for m in re.finditer(r'<(button|checkbox|label|radiobutton|hmiState|textIdModel)\b[^>]*\bid="(\d+)"[^>]*>', old):
    tag = m.group(0)
    tm = re.search(r'\btext="([^"]*)"', tag)
    if tm and any(ord(c) > 127 for c in tm.group(1)):
        idtext[m.group(2)] = tm.group(1)
print('cn translations extracted:', len(idtext))

new = io.open(NEWXML_IN, encoding='utf-8').read()
new = new.replace('applicationType="CarSharing"', 'applicationType="OnlineServices"', 1)
assert '<raDataModel id="1086"/>' in new
new = new.replace('<raDataModel id="1086"/>', '<textIdModel id="1086" textId="299" preinst="false"/>', 1)

applied = set()
def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')

def repl(m):
    tag = m.group(0)
    idm = re.search(r'\bid="(\d+)"', tag)
    if not idm or idm.group(1) not in idtext:
        return tag
    eid = idm.group(1)
    if 'text="' not in tag:
        return tag
    newtag = re.sub(r'\btext="[^"]*"', lambda mm: 'text="' + esc(idtext[eid]) + '"', tag, count=1)
    applied.add(eid)
    return newtag

new = re.sub(r'<(?:button|checkbox|label|radiobutton|hmiState)\b[^>]*?/?>', repl, new)

newtexts = {
    '1118': '音源 *：F3（在线娱乐）',
    '1123': 'CarPlay/AA声音输出音源',
    '1124': 'F3（在线娱乐）',
    '1125': 'F6（兼容模式）',
}
for eid, t in newtexts.items():
    pat = re.compile(r'(<(?:button|label|radiobutton)\b[^>]*\bid="%s"[^>]*?)\btext="[^"]*"' % eid)
    new, n = pat.subn(lambda m: m.group(1) + 'text="' + esc(t) + '"', new)
    print('element', eid, 'translated' if n else 'NOT FOUND')
new = re.sub(r'(<hmiState\b[^>]*\bid="57"[^>]*?)\btext="[^"]*"', lambda m: m.group(1) + 'text="音源"', new)

io.open(OUTDIR + r'\NbtAndroidAuto.xml', 'w', encoding='utf-8').write(new)
print('xml written, translations applied:', len(applied), '/', len(idtext))
missing = set(idtext) - applied
print('ids in cn-old but not applied:', sorted(missing, key=int)[:20])
ET.parse(OUTDIR + r'\NbtAndroidAuto.xml')
print('xml parses OK')

src_zip = REPO + r'\installer\payload\slot\NbtAndroidAuto_ALL_Texts.zip'
zin = zipfile.ZipFile(src_zip)
outzip = OUTDIR + r'\NbtAndroidAuto_ALL_Texts.zip'
add = {
    192: '音源 *：F3（在线娱乐）',
    193: '音源 *：F6（兼容模式）',
    194: '音源',
    195: '将CarPlay/AA声音播放为音源',
}
with zipfile.ZipFile(outzip, 'w', zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        d = zin.read(item.filename).decode('utf-8')
        have = set()
        for line in d.splitlines():
            if '=' in line:
                k = line.split('=', 1)[0]
                if k.strip().isdigit():
                    have.add(int(k))
        extra = ''.join('%d=%s\n' % (k, v) for k, v in sorted(add.items()) if k not in have)
        d2 = d if not extra else (d if d.endswith('\n') else d + '\n') + extra
        zout.writestr(item, d2.encode('utf-8'))
print('texts zip written')
