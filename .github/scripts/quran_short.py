"""Render a vertical Quran Short (1080x1920): nature video background + recitation of whole ayahs
+ synced Uthmani text with English translation.

usage: python3 quran_short.py '<spec json>' <outdir>
spec: {
  "folder": "Saood_ash-Shuraym_128kbps",      # everyayah.com reciter folder
  "reciterAr": "سعود الشريم", "reciterEn": "Saud Al-Shuraim",
  "surah": 67, "from": 1, "to": 5,             # 'to' = last allowed ayah (the clip may stop earlier)
  "surahName": "الملك", "surahEn": "Al-Mulk",
  "target": 20, "maxDur": 58,                  # seconds of recitation
  "bgUrl": "https://cdn.pixabay.com/....mp4"
}
env AIB_LOCAL_TEST=1 : use local files (test/ayah_SSSAAA.mp3, test/bg.mp4, test/text.json) instead of downloading.
Outputs: short.mp4, cover.jpg, info.json
"""
import math
import json
import os
import subprocess
import sys
import urllib.request

def mushaf(t):
    """نص «تنزيل» يكتب التنوين المتتابع (إدغام/إخفاء) تنوين + ميم صغيرة، وخط Amiri Quran يرسم الميم حرفياً.
    هنا نحوله لرمز التنوين المتتابع الصحيح، والإقلاب إلى حركة واحدة + ميم مثل المصحف. الرسم فقط، بدون تغيير أي حرف."""
    import re
    for a, b in (('\u064b\u06ed', '\u08f0'), ('\u064c\u06ed', '\u08f1'), ('\u064d\u06e2', '\u08f2')):
        t = re.sub(a + '(\u0654?)', lambda m, b=b: m.group(1) + b, str(t))
    for a, b in (('\u064b\u06e2', '\u064e\u06e2'), ('\u064c\u06e2', '\u064f\u06e2'), ('\u064d\u06ed', '\u0650\u06ed')):
        t = t.replace(a, b)
    return t


spec = json.loads(sys.argv[1])
out = os.path.abspath(sys.argv[2])
os.makedirs(out, exist_ok=True)
work = os.path.join(out, 'work')
os.makedirs(work, exist_ok=True)
LOCAL = os.environ.get('AIB_LOCAL_TEST') == '1'
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.environ.get('AIB_FONTS', os.path.join(os.getcwd(), 'fonts'))
S = int(spec['surah'])
A0, A1 = int(spec['from']), int(spec.get('to') or spec['from'])
TARGET, MAXDUR = float(spec.get('target', 20)), float(spec.get('maxDur', 58))
LEAD, TAIL, XF = 0.0, 0.55, 0.45  # XF = crossfade back into the first frame (loop)
BIG = spec.get('style') == 'big'  # نص أكبر وصورة أفتح (تجربة نصف الشورتس)
HOOK_AR, HOOK_EN = str(spec.get('hook') or ''), str(spec.get('hookEn') or '')


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def get(url, dest, tries=4):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (AIB quran shorts)'})
            with urllib.request.urlopen(req, timeout=120) as r, open(dest, 'wb') as f:
                f.write(r.read())
            if os.path.getsize(dest) > 0:
                return dest
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError('download failed: %s (%s)' % (url, last))


def dur(path):
    return float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path]).stdout.strip())


# ---------------- 1) recitation: whole ayahs until ~target seconds
ayahs, t = [], 0.0
for a in range(A0, A1 + 1):
    f = os.path.join(work, 'a%03d%03d.mp3' % (S, a))
    if LOCAL:
        src = os.path.join(HERE, 'test', 'ayah_%03d%03d.mp3' % (S, a))
        if not os.path.exists(src):
            break
        f = src
    else:
        try:
            get('https://everyayah.com/data/%s/%03d%03d.mp3' % (spec['folder'], S, a), f)
        except RuntimeError:
            if ayahs:
                break
            raise
    d = dur(f)
    if ayahs and t + d > MAXDUR:
        break
    ayahs.append({'n': a, 'file': f, 'dur': d})
    t += d
    if t >= TARGET:
        break
if not ayahs:
    raise SystemExit('no ayah audio')
if t > MAXDUR + 30:
    raise SystemExit('ayah too long for a short (%.1fs)' % t)

# trim only true silence at the very start / very end of the recitation (a safety margin is always kept)
import re


def edges(path, d):
    err = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', path, '-af', 'silencedetect=noise=-48dB:d=0.12', '-f', 'null', '-'], capture_output=True, text=True).stderr
    ev = [(k, float(v)) for k, v in re.findall(r'silence_(start|end): (-?[0-9.]+)', err)]
    a = b = 0.0
    if len(ev) > 1 and ev[0][0] == 'start' and ev[0][1] <= 0.05:
        a = max(0.0, ev[1][1] - 0.10)
    starts = [v for k, v in ev if k == 'start']
    ends = [v for k, v in ev if k == 'end']
    if starts and starts[-1] > a + 0.5 and (not ends or ends[-1] < starts[-1] or ends[-1] >= d - 0.06):
        b = max(0.0, d - starts[-1] - 0.35)
    return min(a, 2.0), min(b, 3.0)


CUT_A = edges(ayahs[0]['file'], ayahs[0]['dur'])[0]
CUT_B = edges(ayahs[-1]['file'], ayahs[-1]['dur'])[1]
print('trimmed silence: start %.2fs end %.2fs' % (CUT_A, CUT_B))

# ---------------- 2) text: Uthmani + Saheeh International
BASM = 'بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ'
if LOCAL:
    texts = json.load(open(os.path.join(HERE, 'test', 'text.json'), encoding='utf-8'))
else:
    texts = {}
    for a in ayahs:
        u = 'https://api.alquran.cloud/v1/ayah/%d:%d/editions/quran-uthmani,en.sahih' % (S, a['n'])
        p = os.path.join(work, 't%d.json' % a['n'])
        get(u, p)
        dd = json.load(open(p, encoding='utf-8'))['data']
        texts[str(a['n'])] = {'ar': dd[0]['text'], 'en': dd[1]['text']}
for a in ayahs:
    tx = texts[str(a['n'])]
    ar = tx['ar'].strip()
    if a['n'] == 1 and S not in (1, 9) and ar.startswith(BASM[:5]):
        w = ar.split(' ')
        ar = ' '.join(w[4:]).strip() or ar
    en = tx['en'].strip()
    while en.endswith(' -') or en.endswith('-') or en.endswith(' –'):
        en = en.rstrip(' -–').strip()
    a['ar'], a['en'] = ar, en

# ---------------- 3) audio track (lead + ayahs + tail)
lst = os.path.join(work, 'list.txt')
with open(lst, 'w') as fh:
    for a in ayahs:
        fh.write("file '%s'\n" % a['file'].replace("'", "'\\''"))
run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-ac', '2', '-ar', '44100', os.path.join(work, 'rec.wav')])
full = dur(os.path.join(work, 'rec.wav'))
run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-ss', '%.3f' % CUT_A, '-i', os.path.join(work, 'rec.wav'), '-t', '%.3f' % (full - CUT_A - CUT_B), os.path.join(work, 'rec2.wav')])
rec = dur(os.path.join(work, 'rec2.wav'))
scale = full / sum(a['dur'] for a in ayahs)  # keep text timing exact even if encoder padding differs
total = LEAD + rec + TAIL
pos = LEAD - CUT_A
for a in ayahs:
    a['start'] = round(max(0.0, pos), 3)
    pos += a['dur'] * scale
    a['end'] = round(pos, 3)

# ---------------- 4) overlays rendered by Chrome (transparent PNGs)
def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def font_face():
    def ff(name, file):
        p = os.path.join(FONTS, file)
        return "@font-face{font-family:%s;src:url('file://%s')}" % (name, p) if os.path.exists(p) else ''
    return ff('Quran', 'AmiriQuran-Regular.ttf') + ff('Amiri', 'Amiri-Bold.ttf') + ff('Ruqaa', 'ArefRuqaa-Bold.ttf') + ff('Lora', 'Lora-VF.ttf')


def logo_img(size, top, right):
    """Channel logo (semi-transparent, top-right). Never blocks the video if the file is missing/broken."""
    try:
        import base64
        with open(os.path.join(HERE, 'channel_logo.png'), 'rb') as fh:
            data = fh.read()
        if data[:8] != b'\x89PNG\r\n\x1a\n':
            raise ValueError('not a PNG')
        return ('<img alt="" src="data:image/png;base64,%s" style="position:absolute;top:%dpx;right:%dpx;width:%dpx;height:%dpx;opacity:.4">'
                % (base64.b64encode(data).decode(), top, right, size, size))
    except Exception as e:  # noqa: BLE001
        print('logo skipped:', e)
        return ''


# ---------------- 5) background video
bg = os.path.join(work, 'bg.mp4')
if LOCAL:
    bg = os.path.join(HERE, 'test', 'bg.mp4')
else:
    get(spec['bgUrl'], bg)


def center_luma():
    try:
        d = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', bg, '-an', '-t', '12', '-vf', 'fps=1,crop=iw*0.8:ih*0.4,scale=1:1:flags=area,format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout
        return max(d) / 255.0 if d else 0.5
    except Exception:  # noqa: BLE001
        return 0.5


def frame_luma():
    try:
        d = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', bg, '-an', '-t', '12', '-vf', 'fps=1,scale=1:1:flags=area,format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout
        return sum(d) / len(d) / 255.0 if d else 0.42
    except Exception:  # noqa: BLE001
        return 0.42


# الخلفية الغامقة تتفتح على قد الحاجة، والفاتحة تبقى مثل ما هي (سماء الليل ما تنقلب نهار: الحد 1.55)
GAMMA = 1.0
if BIG:
    _m = min(max(frame_luma(), 0.02), 0.95)
    GAMMA = round(min(1.55, max(1.0, math.log(_m) / math.log(0.42))), 3)
CENTER_LUMA = center_luma() ** (1 / GAMMA) if BIG else 0.5

BASE_CSS = font_face() + """
*{margin:0;padding:0;box-sizing:border-box}html,body{width:1080px;height:1920px;background:transparent;overflow:hidden}
body{position:relative;font-family:Amiri,serif;color:#fff}
.sh{text-shadow:0 3px 14px rgba(0,0,0,.75),0 1px 3px rgba(0,0,0,.9)}
"""
HEAD_BIG = """.top{top:140px}.sura{font-size:64px}.ref{font-size:32px;margin-top:2px}.line{width:280px;margin-top:14px}.rec{font-size:40px}.recen{font-size:26px;opacity:.95}
"""
header_html = """<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>%s
.top{position:absolute;top:150px;left:0;right:0;text-align:center}
.sura{font-family:Ruqaa,Amiri;font-size:96px;color:#f3dca0;line-height:1.2}
.ref{font-size:40px;color:#fff;opacity:.92;margin-top:6px}
.line{width:420px;height:2px;margin:26px auto 0;background:linear-gradient(90deg,transparent,#f3dca0,transparent)}
.bot{position:absolute;bottom:250px;left:0;right:0;text-align:center}
.rec{font-size:46px;color:#fff}
.recen{font-family:Lora,serif;font-size:30px;color:#f3dca0;opacity:.9;margin-top:4px;letter-spacing:1px}
%s</style></head><body>
<div class="top sh"><div class="sura">سورة %s</div><div class="ref">%s</div><div class="line"></div></div>
<div class="bot sh"><div class="rec">بصوت الشيخ %s</div><div class="recen" dir="ltr">%s</div></div>
%s%s</body></html>""" % (BASE_CSS, HEAD_BIG if BIG else '', esc(spec['surahName']),
                     ('الآية %d' % ayahs[0]['n']) if len(ayahs) == 1 else ('الآيات %d – %d' % (ayahs[0]['n'], ayahs[-1]['n'])),
                     esc(spec['reciterAr']), esc(spec.get('reciterEn', '')), logo_img(240, 96, 36),
                     ('<div class="sh" style="position:absolute;top:%dpx;left:0;right:0;text-align:center;font-size:40px;color:#f3dca0">%s</div>' % (330 if BIG else 392, esc(spec['note']))) if spec.get('note') else '')

ayah_tpl = """<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>%s
.box{position:absolute;left:70px;right:70px;top:%dpx;height:%dpx;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center}
.ar{font-family:Quran,Amiri,serif;font-size:%dpx;line-height:1.95;color:#fff;text-shadow:0 0 34px rgba(0,0,0,.75),0 3px 14px rgba(0,0,0,.85),0 1px 3px rgba(0,0,0,.95)}
.num{font-family:Amiri;color:#f3dca0}
.en{font-family:Lora,serif;font-size:%dpx;line-height:1.45;color:#f6edd6;margin-top:34px;max-width:900px;font-style:italic}
</style></head><body><div class="box sh" id="b"><div class="ar" id="ar">%s <span class="num">﴿%s﴾</span></div><div class="en" id="en" dir="ltr">%s</div></div>
</body></html>"""


if BIG:
    ayah_tpl = ayah_tpl.replace('left:70px;right:70px', 'left:48px;right:48px').replace('line-height:1.95', 'line-height:1.72').replace(
        'rgba(0,0,0,.75),0 3px 14px rgba(0,0,0,.85),0 1px 3px', 'rgba(0,0,0,.85),0 5px 22px rgba(0,0,0,.9),0 2px 5px').replace(
        '.num{font-family:Amiri;color:#f3dca0}', '.num{font-family:Amiri;color:#ffd977;font-size:.62em;white-space:nowrap}').replace(
        'color:#f6edd6;margin-top:34px;max-width:900px;font-style:italic', 'color:#fff;margin-top:26px;max-width:960px;font-weight:600;text-shadow:0 0 18px rgba(0,0,0,.8),0 3px 10px rgba(0,0,0,.95)')


def ar_digits(n):
    return str(n).translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩'))


try:
    from playwright.sync_api import sync_playwright
except ImportError:
    run([sys.executable, '-m', 'pip', 'install', '--quiet', 'playwright'])
    from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = None
    for opt in ({'channel': 'chrome'}, {}):
        try:
            browser = p.chromium.launch(**opt)
            break
        except Exception:  # noqa: BLE001
            continue
    if browser is None:
        raise SystemExit('no chromium')
    page = browser.new_page(viewport={'width': 1080, 'height': 1920})

    def shot(html, path):
        hp = os.path.join(work, 'o.html')
        open(hp, 'w', encoding='utf-8').write(html)
        page.goto('file://' + hp)
        page.evaluate('document.fonts.ready')
        page.wait_for_timeout(150)
        page.screenshot(path=path, omit_background=True)

    shot(header_html, os.path.join(work, 'header.png'))
    shade = ('<!doctype html><html><head><style>%s.s{position:absolute;inset:0;background:'
             'radial-gradient(ellipse 760px 620px at 540px 960px,rgba(0,0,0,.46),rgba(0,0,0,.26) 55%%,transparent 100%%),'
             'linear-gradient(180deg,rgba(0,0,0,.50),transparent 24%%,transparent 74%%,rgba(0,0,0,.52))}</style></head><body><div class="s"></div></body></html>') % BASE_CSS
    shot(shade, os.path.join(work, 'shade.png'))
    if BIG:  # الظل خلف الآية بس، ودرجته على حسب سطوع الخلفية
        k = round(0.34 + 0.26 * CENTER_LUMA, 3)
        shot(('<!doctype html><html><head><style>%s.s{position:absolute;inset:0;background:'
              'radial-gradient(ellipse 820px 640px at 540px 930px,rgba(0,0,0,%s),rgba(0,0,0,%s) 58%%,transparent 100%%),'
              'linear-gradient(180deg,rgba(0,0,0,.42),transparent 22%%,transparent 78%%,rgba(0,0,0,.44))}</style></head><body><div class="s"></div></body></html>') % (BASE_CSS, k, round(k * .62, 3)), os.path.join(work, 'shade.png'))
    if HOOK_AR:
        shot(('<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>%s.h{position:absolute;top:418px;left:0;right:0;text-align:center}'
              '.p{display:inline-block;padding:10px 46px 14px;border-radius:60px;background:rgba(10,12,20,.55);border:2px solid rgba(243,220,160,.75)}'
              '.a{font-family:Amiri;font-size:56px;line-height:1.35;color:#f3dca0}.e{font-family:Lora,serif;font-size:28px;color:#fff;opacity:.92}</style></head>'
              '<body><div class="h"><div class="p"><div class="a">%s</div><div class="e" dir="ltr">%s</div></div></div></body></html>') % (BASE_CSS, esc(HOOK_AR), esc(HOOK_EN)), os.path.join(work, 'hook.png'))
    for a in ayahs:
        n = len(a['ar'])
        fs = 86 if n < 60 else 76 if n < 110 else 66 if n < 170 else 58 if n < 240 else 50 if n < 330 else 44
        fe = 38 if len(a['en']) < 160 else 34 if len(a['en']) < 260 else 30 if len(a['en']) < 380 else 26
        if BIG:
            fs = 200 if n < 16 else 172 if n < 32 else 142 if n < 60 else 122 if n < 110 else 102 if n < 170 else 86 if n < 240 else 72 if n < 330 else 60
            fe = 54 if len(a['en']) < 70 else 48 if len(a['en']) < 160 else 42 if len(a['en']) < 260 else 37 if len(a['en']) < 380 else 32
        html = ayah_tpl % (BASE_CSS, (446 if spec.get('note') else 400) if BIG else 560 if HOOK_AR else 520, (1024 if spec.get('note') else 1070) if BIG else 840 if HOOK_AR else 880, fs, fe, esc(mushaf(a['ar'])), ar_digits(a['n']), esc(a['en']))
        hp = os.path.join(work, 'o.html')
        open(hp, 'w', encoding='utf-8').write(html)
        page.goto('file://' + hp)
        page.evaluate('document.fonts.ready')
        # shrink until the text block fits its box
        page.evaluate("""() => { const b = document.getElementById('b'), ar = document.getElementById('ar'), en = document.getElementById('en');
          let a = parseFloat(getComputedStyle(ar).fontSize), e = parseFloat(getComputedStyle(en).fontSize), i = 0;
          while ((b.scrollHeight > b.clientHeight + 2 || ar.scrollWidth > b.clientWidth + 2) && i++ < 40) { a *= 0.94; e *= 0.95; ar.style.fontSize = a + 'px'; en.style.fontSize = e + 'px'; } }""")
        page.wait_for_timeout(100)
        a['png'] = os.path.join(work, 'ay%d.png' % a['n'])
        page.screenshot(path=a['png'], omit_background=True)
    browser.close()


# ---------------- 6) compose: brighter picture, no black intro/outro, last frame flows back into the first one
FPS30 = 30
GRADE = 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,eq=saturation=1.05:brightness=0.0,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.16:t=fill,format=yuv420p'
if BIG:
    GRADE = GRADE.replace('eq=saturation=1.05:brightness=0.0,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.16:t=fill', 'eq=saturation=%.2f:contrast=1.04:brightness=0.02:gamma=%.3f' % (1.22 + (GAMMA - 1) * 0.3, GAMMA))
need = total + XF + 0.2
bd = dur(bg)
bgn = os.path.join(work, 'bgn.mp4')
if bd >= need + 0.2:
    run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-i', bg, '-an', '-t', '%.3f' % need, '-vf', GRADE, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', bgn])
else:  # short clip: make it loop on itself with a soft crossfade, then repeat it
    one = os.path.join(work, 'bg1.mp4')
    k = min(1.0, bd / 4)
    L = int((bd - k - 0.1) * 30) / 30.0
    run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-i', bg, '-an', '-filter_complex',
         '[0:v]%s,split=2[a][b];[a]trim=%.3f:%.3f,setpts=PTS-STARTPTS[m];[b]trim=0:%.3f,setpts=PTS-STARTPTS[h];[m][h]xfade=transition=fade:duration=%.3f:offset=%.3f,format=yuv420p[v]' % (GRADE, k, L + k, k, k - 0.04, L - k),
         '-map', '[v]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', one])
    run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-stream_loop', '-1', '-i', one, '-t', '%.3f' % need, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', bgn])
nf = int(round(total * FPS30))
total = nf / float(FPS30)
xs = total - XF


def still(p, st=0.0, en=None):  # a picture that exists only while it is on screen (much faster than looping it all along)
    st = int(st * FPS30) / float(FPS30)
    en = total + 0.2 if en is None else min(en + 0.1, total + 0.2)
    return ['-loop', '1', '-framerate', '30', '-t', '%.3f' % max(0.1, en - st), '-itsoffset', '%.5f' % st, '-i', p]


# static layers: one frame each, the overlay filter keeps repeating it
inputs = ['-i', bgn, '-i', os.path.join(work, 'rec2.wav'), '-i', os.path.join(work, 'shade.png'), '-i', os.path.join(work, 'header.png')]
F = 0.3
# background: play from XF, and during the last XF seconds melt into 0..XF -> ends exactly where it began
fc = ['[0:v]split=2[b1][b2]',
      '[b1]trim=start=%.4f:end=%.4f,setpts=PTS-STARTPTS[main]' % (XF, XF + total),
      '[b2]trim=start=0:end=%.4f,setpts=PTS-STARTPTS+%.4f/TB,format=yuva420p,fade=t=in:st=%.4f:d=%.3f:alpha=1[headbg]' % (XF, xs, xs, XF),
      "[main][headbg]overlay=0:0:eof_action=pass:enable='gte(t,%.4f)'[bg]" % xs,
      '[bg][2:v]overlay=0:0:eof_action=repeat[s0]', '[s0][3:v]overlay=0:0:eof_action=repeat[v0]']
last = 'v0'
n = len(ayahs)
for i, a in enumerate(ayahs):
    k = 4 + i
    st = 0.0 if i == 0 else a['start']
    en = xs + F if i == n - 1 else a['end']
    fades = []
    if i:
        fades.append('fade=t=in:st=%.3f:d=%.2f:alpha=1' % (st, F))
    if not (n == 1):
        if i == n - 1:
            en = xs + 0.16
            fades.append('fade=t=out:st=%.3f:d=0.20:alpha=1' % (xs - 0.04))
        else:
            fades.append('fade=t=out:st=%.3f:d=%.2f:alpha=1' % (max(st + F, en - F), F))
    fc.append('[%d:v]%s[t%d]' % (k, ','.join(['format=rgba'] + fades), i))
    lo, hi = st, (total + 1 if n == 1 else en)
    inputs += still(a['png'], lo, hi)
    fc.append("[%s][t%d]overlay=0:0:eof_action=pass:enable='between(t,%.3f,%.3f)'[v%d]" % (last, i, lo, hi, i + 1))
    last = 'v%d' % (i + 1)
extra = 4 + n
if n > 1:  # the first ayah returns for the last moments, so the replay starts on the same picture
    inputs += still(ayahs[0]['png'], xs)
    fc.append('[%d:v]format=rgba,fade=t=in:st=%.3f:d=0.20:alpha=1[ret]' % (extra, xs + 0.18))
    fc.append("[%s][ret]overlay=0:0:eof_action=pass:enable='gte(t,%.3f)'[vr]" % (last, xs + 0.17))
    last = 'vr'
    extra += 1
if HOOK_AR:
    HK = 3.6
    inputs += still(os.path.join(work, 'hook.png')) + still(os.path.join(work, 'hook.png'))
    fc.append('[%d:v]format=rgba,fade=t=out:st=%.2f:d=0.5:alpha=1[h1]' % (extra, HK - 0.5))
    fc.append("[%s][h1]overlay=0:0:enable='lt(t,%.2f)'[vh1]" % (last, HK))
    fc.append('[%d:v]format=rgba,fade=t=in:st=%.3f:d=%.3f:alpha=1[h2]' % (extra + 1, xs, XF - 0.07))
    fc.append("[vh1][h2]overlay=0:0:enable='gte(t,%.3f)'[vh2]" % xs)
    last = 'vh2'
fc.append('[%s]trim=end_frame=%d,format=yuv420p[vout]' % (last, nf))
fc.append('[1:a]afade=t=in:st=0:d=0.02,apad,atrim=0:%.3f,afade=t=out:st=%.3f:d=0.10[aout]' % (total, total - 0.10))
video = os.path.join(out, 'short.mp4')
run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error'] + inputs + ['-filter_complex', ';'.join(fc), '-map', '[vout]', '-map', '[aout]',
     '-t', '%.2f' % total, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-maxrate', '4200k', '-bufsize', '8400k', '-profile:v', 'high', '-r', '30',
     '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', video])
# cover: a frame where the first ayah is fully visible
run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-ss', '%.2f' % min(total - 0.1, 1.0), '-i', video, '-frames:v', '1', '-q:v', '3', os.path.join(out, 'cover.jpg')])
info = {'style': 'big' if BIG else 'normal', 'surah': S, 'from': ayahs[0]['n'], 'to': ayahs[-1]['n'], 'duration': round(total, 2), 'recitation': round(rec, 2),
        'ayahs': [{'n': a['n'], 'ar': a['ar'], 'en': a['en'], 'start': a['start'], 'end': a['end']} for a in ayahs]}
json.dump(info, open(os.path.join(out, 'info.json'), 'w', encoding='utf-8'), ensure_ascii=False)
print('short ok: %d:%d-%d %.1fs %d bytes' % (S, info['from'], info['to'], total, os.path.getsize(video)))
