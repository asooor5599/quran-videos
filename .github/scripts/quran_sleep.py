"""Render a long calm recitation video (1920x1080): several full surahs, title card, clear ayahs for the first minutes,
then a dark starry screen where the ayahs stay faint until the end. Uploads straight to a YouTube resumable session.

usage: python3 quran_sleep.py '<spec json>' <outdir>
spec: {"read":31,"audioBase":"https://...mp3quran.net/.../","reciterAr","reciterEn","title","titleEn","line","lineEn",
       "surahs":[{"n":18,"name":"الكهف","en":"Al-Kahf"},...],"lightMin":10,"bgDay":"https://cdn.pixabay.com/..","bgNight":"..","maxAyah":0}
env UPLOAD_URL (optional), AIB_LOCAL_TEST=1
"""
import base64, json, os, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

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
work = os.path.join(out, 'work')
os.makedirs(work, exist_ok=True)
LOCAL = os.environ.get('AIB_LOCAL_TEST') == '1'
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.environ.get('AIB_FONTS', os.path.join(os.getcwd(), 'fonts'))
FPS, TF, FADE, GAP, INTRO = 24, 12, 0.4, 3.0, 6.0
T0 = time.time()
J = lambda *a: os.path.join(work, *a)
FF = ['ffmpeg', '-nostdin', '-y', '-loglevel', 'error']


def log(*a):
    print('[%5.0fs]' % (time.time() - T0), *a, flush=True)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit('command failed: %s\n%s' % (' '.join(cmd)[:400], r.stderr[-1500:]))
    return r


def get(url, dest, tries=5):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (AIB quran)'})
            with urllib.request.urlopen(req, timeout=300) as r, open(dest, 'wb') as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
            if os.path.getsize(dest) > 0:
                return dest
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(4 * (i + 1))
    raise SystemExit('download failed: %s (%s)' % (url, last))


dur = lambda p: float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p]).stdout)
esc = lambda s: str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
AR = lambda n: str(n).translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩'))
BASM = ('بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ', 'In the name of Allah, the Entirely Merciful, the Especially Merciful')
SUR = spec['surahs']
CUT = int(spec.get('maxAyah') or 0)      # test runs only: stop each surah after this ayah


# ---------------- 1) audio + timings + text (each surah complete, a calm pause between them)
def silence(sec, name):
    run(FF + ['-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo', '-t', '%.3f' % sec, '-c:a', 'pcm_s16le', J(name)])
    return J(name)


def load(P):
    n = int(P['n'])
    if LOCAL:
        k = 6
        return n, os.path.join(HERE, 'test', 'long_audio.mp3'), [{'ayah': a, 'start_time': a * 6000, 'end_time': (a + 1) * 6000} for a in range(0, k + 1)], [(('ٱلْحَمْدُ لِلَّهِ ٱلَّذِىٓ أَنزَلَ عَلَىٰ عَبْدِهِ ٱلْكِتَٰبَ وَلَمْ يَجْعَل لَّهُۥ عِوَجَا ' * (1 + 7 * (a == 4))).strip(), 'All praise is due to Allah, who has sent down upon His Servant the Book. ' * (1 + 6 * (a == 4))) for a in range(1, k + 1)]
    mp3 = get(spec['audioBase'] + '%03d.mp3' % n, J('s%d.mp3' % n))
    tm = json.load(open(get('https://www.mp3quran.net/api/v3/ayat_timing?surah=%d&read=%d' % (n, int(spec['read'])), J('t%d.json' % n))))
    d = json.load(open(get('https://api.alquran.cloud/v1/surah/%d/editions/quran-uthmani,en.sahih' % n, J('x%d.json' % n)), encoding='utf-8'))['data']
    tx = []
    for i, (x, y) in enumerate(zip(d[0]['ayahs'], d[1]['ayahs']), 1):
        a, e = x['text'].strip(), y['text'].strip()
        if i == 1 and n not in (1, 9) and a.startswith('بِسْمِ'):
            a = ' '.join(a.split(' ')[4:]).strip() or a
        while e.endswith('-') or e.endswith('–'):
            e = e.rstrip(' -–').strip()
        tx.append((a, e))
    if not isinstance(tm, list) or len([z for z in tm if int(z['ayah']) > 0]) < len(tx):
        raise SystemExit('no complete ayah timings for surah %d' % n)
    return n, mp3, tm, tx


wavs, segs, chapters, t = [silence(INTRO, 'i.wav')], [], [], INTRO
with ThreadPoolExecutor(max_workers=3) as ex:
    data = list(ex.map(load, SUR))
for k, (P, (n, mp3, tm, tx)) in enumerate(zip(SUR, data)):
    T = sorted((int(z['ayah']), float(z['start_time']) / 1000, float(z['end_time']) / 1000) for z in tm)
    T = [z for z in T if 0 <= z[0] <= len(tx) and z[2] > z[1]]
    w = J('w%02d.wav' % k)
    cut = ['-t', '%.3f' % [z[2] for z in T if z[0] == min(CUT, len(tx))][0]] if CUT and CUT < len(tx) else []
    run(FF + ['-i', mp3] + cut + ['-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', w])
    L = dur(w)
    T = [z for z in T if z[1] < L - 0.05]
    chapters.append((0.0 if k == 0 else t, P['name'], P.get('en', ''), t, t + L))
    first = [z for z in T if z[0] >= 1][0]
    if n != 9 and first[1] > 1.2:
        segs.append([t, t + first[1], k, 0, BASM])
    ay = [z for z in T if z[0] >= 1]
    for i, z in enumerate(ay):
        e = ay[i + 1][1] if i + 1 < len(ay) else L
        segs.append([t + z[1], t + e, k, z[0], tx[z[0] - 1]])
    wavs.append(w)
    t += L
    if k < len(SUR) - 1:
        wavs.append(silence(GAP, 'g%02d.wav' % k))
        t += GAP
wavs.append(silence(4.0, 'e.wav'))
total = t + 4.0
open(J('a.txt'), 'w').write(''.join("file '%s'\n" % w for w in wavs))
run(FF + ['-f', 'concat', '-safe', '0', '-i', J('a.txt'), '-c:a', 'aac', '-b:a', '128k', J('a.m4a')])
for w in wavs:
    os.remove(w)
log('audio', round(total / 60, 1), 'min,', len(segs), 'text segments')

# the light part ends on an ayah boundary
LIGHT = float(spec.get('lightMin', 10)) * 60
DIM0 = min([s[1] for s in segs if s[1] >= INTRO + LIGHT] or [INTRO + LIGHT])
DIMD = 20.0 if LIGHT >= 120 else 8.0
DIM0 = min(DIM0, total * 0.6)

# ---------------- 2) pictures
ff_ = lambda n, f: "@font-face{font-family:%s;src:url('file://%s')}" % (n, os.path.join(FONTS, f))
CSS = ff_('Quran', 'AmiriQuran-Regular.ttf') + ff_('Amiri', 'Amiri-Bold.ttf') + ff_('Ruqaa', 'ArefRuqaa-Bold.ttf') + ff_('Lora', 'Lora-VF.ttf') + (
    '*{margin:0;padding:0;box-sizing:border-box}html,body{width:1280px;height:720px;background:transparent;overflow:hidden}'
    'body{position:relative;font-family:Amiri,serif;color:#fff}.sh{text-shadow:0 2px 12px rgba(0,0,0,.85),0 1px 3px rgba(0,0,0,.9)}'
    '.c{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}')
logo = ''
try:
    logo = 'data:image/png;base64,' + base64.b64encode(open(os.path.join(HERE, 'channel_logo.png'), 'rb').read()).decode()
except Exception as e:  # noqa: BLE001
    log('logo skipped', e)
img = lambda st: '<img alt="" src="%s" style="%s">' % (logo, st) if logo else ''
page = lambda b: '<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>%s</style></head><body>%s</body></html>' % (CSS, b)
names = ' <span style="color:#f3dca0;opacity:.8">•</span> '.join(esc(P['name']) for P in SUR)
H = {}
H['title'] = ('<div class="c sh">%s<div style="font-family:Ruqaa;font-size:78px;color:#f3dca0;line-height:1.25">%s</div>'
              '<div style="font-size:33px;margin-top:4px">%s</div>'
              '<div style="width:420px;height:2px;margin:16px 0 12px;background:linear-gradient(90deg,transparent,#f3dca0,transparent)"></div>'
              '<div style="font-size:30px">بصوت الشيخ %s</div>'
              '<div style="font-size:%dpx;line-height:1.7;max-width:980px;margin-top:10px;color:#f6edd6">%s</div>'
              '<div style="font-family:Lora,serif;font-size:21px;color:#f6edd6;margin-top:10px;opacity:.95" dir="ltr">%s</div></div>') % (
    img('width:128px;margin-bottom:12px;opacity:.96'), esc(spec['title']), esc(spec['line']), esc(spec['reciterAr']), 24 if len(SUR) < 16 else 17, names, esc(spec['titleEn']))
H['shade'] = '<div style="position:absolute;inset:0;background:radial-gradient(ellipse 760px 340px at 640px 370px,rgba(0,0,0,.50),transparent 100%),linear-gradient(180deg,rgba(0,0,0,.45),transparent 26%,transparent 76%,rgba(0,0,0,.45))"></div>'
H['blank'] = ''
H['foot'] = img('position:absolute;top:14px;right:24px;width:104px;opacity:.6') + '<div class="sh" style="position:absolute;bottom:22px;left:0;right:0;text-align:center;font-size:24px">بصوت الشيخ %s</div>' % esc(spec['reciterAr'])
for k, P in enumerate(SUR):
    H['nl%02d' % k] = '<div class="sh" style="position:absolute;top:26px;left:0;right:0;text-align:center;font-family:Ruqaa;font-size:46px;color:#f3dca0">سورة %s</div>' % esc(P['name'])
    H['nd%02d' % k] = '<div style="position:absolute;top:30px;left:0;right:0;text-align:center;font-family:Ruqaa;font-size:40px;color:#d9c48c;opacity:.36">سورة %s</div>' % esc(P['name'])
AY = ('<div id="b" class="c %s" style="top:96px;bottom:70px;left:90px;right:90px;inset:96px 90px 70px 90px;opacity:%s"><div id="ar" style="font-family:Quran,Amiri;font-size:%dpx;line-height:1.9">%s%s</div>'
      '<div id="en" style="font-family:Lora,serif;font-style:italic;font-size:%dpx;line-height:1.4;color:#f6edd6;margin-top:16px;max-width:1000px;opacity:%s" dir="ltr">%s</div></div>')
FIT = """() => { const b = document.getElementById('b'); if (!b) return; const ar = document.getElementById('ar'), en = document.getElementById('en');
  let a = parseFloat(getComputedStyle(ar).fontSize), e = parseFloat(getComputedStyle(en).fontSize), i = 0;
  while (b.scrollHeight > b.clientHeight + 2 && i++ < 60) { a *= 0.94; e = Math.max(11, e * 0.95); ar.style.fontSize = a + 'px'; en.style.fontSize = e + 'px'; } }"""
for i, s in enumerate(segs):
    dark = s[0] >= DIM0 - 0.05
    n = len(s[4][0])
    fs = 52 if n < 80 else 46 if n < 160 else 40 if n < 260 else 34 if n < 400 else 28 if n < 650 else 22
    fe = 23 if len(s[4][1]) < 200 else 20 if len(s[4][1]) < 380 else 17 if len(s[4][1]) < 650 else 14
    num = ' <span style="font-family:Amiri;color:#f3dca0">﴿%s﴾</span>' % AR(s[3]) if s[3] else ''
    H['ay%05d' % i] = AY % ('' if dark else 'sh', '.42' if dark else '1', fs, esc(mushaf(s[4][0])), num, fe, '.8' if dark else '1', esc(s[4][1]))
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    run([sys.executable, '-m', 'pip', 'install', '--quiet', 'playwright'])
    from playwright.sync_api import sync_playwright


def shots(pg, name, html, fit=False):
    hp = J('o.html')
    open(hp, 'w', encoding='utf-8').write(page(html))
    pg.goto('file://' + hp)
    pg.evaluate('document.fonts.ready')
    if fit:
        pg.evaluate(FIT)
    pg.screenshot(path=J(name + '.png'), omit_background=True)


def browser(p):
    for o in ({'channel': 'chrome'}, {}):
        try:
            return p.chromium.launch(**o)
        except Exception:  # noqa: BLE001
            continue
    raise SystemExit('no chromium')


with sync_playwright() as p:
    br = browser(p)
    pg = br.new_page(viewport={'width': 1280, 'height': 720}, device_scale_factor=1.5)
    for k, h in H.items():
        shots(pg, k, h, k.startswith('ay'))
    br.close()
log('pictures', len(H))


# ---------------- 3) backgrounds: one soft loop for the light part, one dark starry loop for the rest
def loop(u, name, grade, pre='', slow=1.35):
    raw = os.path.join(HERE, 'test', 'bg.mp4') if LOCAL else get(u, J(name + '_raw.mp4'))
    a, b = J(name + '0.mp4'), J(name + '.mp4')
    run(FF + ['-i', raw, '-an', '-t', '45', '-vf', '%sscale=1920:1080:force_original_aspect_ratio=increase:flags=bicubic,crop=1920:1080,setsar=1,setpts=%s*PTS,fps=%d,%s,format=yuv420p' % (pre, slow, FPS, grade),
              '-t', '60', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', a])
    d, k = dur(a), 1.5
    run(FF + ['-i', a, '-filter_complex', '[0:v]split[a][b];[a]trim=%f,setpts=PTS-STARTPTS[m];[b]trim=0:%f,setpts=PTS-STARTPTS[h];[m][h]xfade=transition=fade:duration=%f:offset=%f,format=yuv420p[v]' % (k, k, k - .1, d - 2 * k),
              '-map', '[v]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-g', '48', b])
    return b


day = loop(spec['bgDay'], 'day', 'eq=saturation=0.95,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.22:t=fill')
night = loop(spec['bgNight'], 'night', 'eq=saturation=0.7,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.66:t=fill', spec.get('nightCrop', 'crop=iw*0.60:ih*0.60:iw*0.18:ih*0.03,'), 2.0)
log('backgrounds')

# thumbnail
run(FF + ['-ss', '1', '-i', day, '-frames:v', '1', '-vf', 'scale=1280:720,eq=brightness=-0.08', J('th.jpg')])
hours = spec.get('thumbBig') or spec['title']
with sync_playwright() as p:
    br = browser(p)
    pg = br.new_page(viewport={'width': 1280, 'height': 720})
    bgd = 'data:image/jpeg;base64,' + base64.b64encode(open(J('th.jpg'), 'rb').read()).decode()
    open(J('o.html'), 'w', encoding='utf-8').write(page(
        '<div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(4,8,22,.35),rgba(4,8,22,.72)),url(%s) center/cover"></div><div class="c sh">'
        '<div style="font-family:Ruqaa;font-size:190px;line-height:1.15;color:#f7dc94">%s</div><div style="font-size:84px;line-height:1.3;margin-top:-8px">%s</div>'
        '<div style="font-size:44px;color:#f6edd6;margin-top:6px">%s</div><div style="font-size:40px;margin-top:12px;color:#f7dc94">%s</div></div>%s' % (
            bgd, esc(hours), esc(spec.get('thumbMid', 'تلاوة هادئة')), esc(spec.get('thumbLine', 'للنوم والسفر والراحة')), esc(spec['reciterAr']), img('position:absolute;top:26px;right:30px;width:140px;opacity:.95'))))
    pg.goto('file://' + J('o.html'))
    pg.evaluate('document.fonts.ready')
    pg.wait_for_timeout(200)
    pg.screenshot(path=os.path.join(out, 'cover.jpg'), type='jpeg', quality=90)
    br.close()


# ---------------- 4) text tracks (transparent)
def clip(job):
    png, d, fade, dst = job
    d = max(d, 1.0 / TF)
    vf = 'fps=%d,format=rgba' % TF
    if fade and d > 2 * fade + 0.2:
        vf += ',fade=t=in:st=0:d=%.2f:alpha=1,fade=t=out:st=%.3f:d=%.2f:alpha=1' % (fade, d - fade, fade)
    run(FF + ['-loop', '1', '-framerate', str(TF), '-t', '%.3f' % d, '-i', png, '-vf', vf, '-t', '%.3f' % d, '-c:v', 'qtrle', '-g', '600', '-pix_fmt', 'argb', dst])


def track(items, name):
    """items: (png or None, start, end, fade) -> one transparent track, frame-exact on a TF grid so nothing drifts over hours"""
    jobs, pos = [], 0
    for png, st, en, fade in items:
        a, b = int(round(st * TF)), int(round(en * TF))
        a = max(a, pos)
        if b <= a:
            continue
        if a > pos:
            jobs.append((J('blank.png'), (a - pos) / float(TF), 0))
        jobs.append((png, (b - a) / float(TF), fade))
        pos = b
    end = int(round(total * TF))
    if end > pos:
        jobs.append((J('blank.png'), (end - pos) / float(TF), 0))
    jobs = [(p_, d, f, J('%s%05d.mov' % (name, i))) for i, (p_, d, f) in enumerate(jobs)]
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        list(ex.map(clip, jobs))
    open(J(name + '.txt'), 'w').write(''.join("file '%s'\nduration %.6f\n" % (x[3], x[1]) for x in jobs))
    return J(name + '.txt')


tx = track([(J('ay%05d.png' % i), s[0], s[1], FADE) for i, s in enumerate(segs)], 'tx')
nm = []
for k, c in enumerate(chapters):
    a, b = c[3], c[4]
    if b <= DIM0 + 1:
        nm.append((J('nl%02d.png' % k), a, b, 1.0))
    elif a >= DIM0 - 1:
        nm.append((J('nd%02d.png' % k), a, b, 1.5))
    else:
        nm += [(J('nl%02d.png' % k), a, DIM0 + DIMD * .5, 1.5), (J('nd%02d.png' % k), DIM0 + DIMD * .5, b, 1.5)]
nt = track(nm, 'nm')
log('text tracks')

# ---------------- 5) compose
LE = DIM0 + DIMD
still = lambda n, a, b: ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % (b - a), '-itsoffset', '%.4f' % a, '-i', J(n + '.png')]
inp = (['-stream_loop', '-1', '-t', '%.2f' % (LE + .5), '-i', day, '-stream_loop', '-1', '-t', '%.2f' % (total - DIM0 + 1), '-i', night, '-f', 'concat', '-safe', '0', '-i', nt, '-f', 'concat', '-safe', '0', '-i', tx]
       + still('title', 0, INTRO - .1) + still('foot', int(INTRO * FPS - 8) / float(FPS), LE) + ['-loop', '1', '-framerate', str(FPS), '-t', '%.3f' % LE, '-i', J('shade.png'), '-i', J('a.m4a')])
fo = LE - DIMD * .6
fc = ';'.join([
    '[0:v]settb=AVTB[d]', '[1:v]settb=AVTB[n]', '[d][n]xfade=transition=fade:duration=%.2f:offset=%.2f[bg]' % (DIMD, DIM0),
    '[6:v]format=rgba,fade=t=out:st=%.2f:d=%.2f:alpha=1[sh]' % (DIM0, DIMD), '[bg][sh]overlay=0:0:eof_action=pass[v0]',
    '[4:v]format=rgba,fade=t=in:st=0:d=0.5:alpha=1,fade=t=out:st=%.2f:d=0.7:alpha=1[ti]' % (INTRO - .8), '[v0][ti]overlay=0:0:eof_action=pass[v1]',
    '[5:v]format=rgba,fade=t=in:st=%.2f:d=0.8:alpha=1,fade=t=out:st=%.2f:d=%.2f:alpha=1[ft]' % (INTRO - .3, DIM0, DIMD * .6), '[v1][ft]overlay=0:0:eof_action=pass[v2]',
    '[2:v]format=yuva420p,fps=%d[nm]' % FPS, '[v2][nm]overlay=0:0:eof_action=pass[v3]', '[3:v]format=yuva420p,fps=%d[tx]' % FPS,
    '[v3][tx]overlay=0:0:eof_action=pass,fade=t=in:d=0.5,fade=t=out:st=%.2f:d=3,format=yuv420p[v]' % (total - 3)])
video = os.path.join(out, 'video.mp4')
run(FF + inp + ['-filter_complex', fc, '-map', '[v]', '-map', '7:a', '-t', '%.2f' % total, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24', '-maxrate', '3000k', '-bufsize', '6000k',
                '-r', str(FPS), '-g', str(FPS * 5), '-c:a', 'copy', '-movflags', '+faststart', video])
size = os.path.getsize(video)
log('video', round(size / 1e6, 1), 'MB', round(dur(video), 1), 's of', round(total, 1))
if abs(dur(video) - total) > 3:
    raise SystemExit('video length mismatch')

# ---------------- 5) upload to the YouTube resumable session
info = {'duration': round(total, 1), 'size': size, 'videoId': None, 'chapters': [[round(c[0], 1), c[1]] for c in chapters], 'light': round(DIM0, 1)}
up = os.environ.get('UPLOAD_URL', '')
if up:
    import http.client
    from urllib.parse import urlparse
    u = urlparse(up)
    offset, vid, CH = 0, None, 64 << 20
    with open(video, 'rb') as f:
        for attempt in range(40):
            try:
                if offset >= size:
                    break
                f.seek(offset)
                chunk = f.read(CH)
                end = offset + len(chunk) - 1
                conn = http.client.HTTPSConnection(u.netloc, timeout=600)
                conn.request('PUT', u.path + ('?' + u.query if u.query else ''), body=chunk,
                             headers={'Content-Type': 'video/mp4', 'Content-Length': str(len(chunk)), 'Content-Range': 'bytes %d-%d/%d' % (offset, end, size)})
                r = conn.getresponse()
                body = r.read()
                if r.status in (200, 201):
                    vid = json.loads(body).get('id')
                    offset = size
                    break
                if r.status == 308:
                    rg = r.getheader('Range')
                    offset = int(rg.split('-')[1]) + 1 if rg else 0
                    log('uploaded', round(offset / size * 100), '%')
                    continue
                raise RuntimeError('upload HTTP %d %s' % (r.status, body[:200]))
            except Exception as e:  # noqa: BLE001
                log('upload retry', attempt, e)
                time.sleep(min(60, 5 * (attempt + 1)))
                try:  # ask the session how much it already has
                    conn = http.client.HTTPSConnection(u.netloc, timeout=120)
                    conn.request('PUT', u.path + ('?' + u.query if u.query else ''), headers={'Content-Length': '0', 'Content-Range': 'bytes */%d' % size})
                    r = conn.getresponse()
                    r.read()
                    if r.status == 308:
                        rg = r.getheader('Range')
                        offset = int(rg.split('-')[1]) + 1 if rg else 0
                except Exception:  # noqa: BLE001
                    pass
    if not vid:
        raise SystemExit('YouTube upload failed')
    info['videoId'] = vid
    log('youtube id', vid)
json.dump(info, open(os.path.join(out, 'info.json'), 'w'))
print('sleep ok', json.dumps(info))
