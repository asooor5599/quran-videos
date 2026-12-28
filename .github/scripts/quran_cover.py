"""Render the surah cover (1280x720) for any reciter with headless Chrome.

usage: python3 quran_cover.py '<json>' out.png
json: {"n":8,"name":"الأنفال","en":"Al-Anfal","meaning":"The Spoils of War","ayahs":75,"type":"D","juz":9,"reciter":"سعود الشريم"}
Fonts (Aref Ruqaa, Amiri, Cinzel) are downloaded next to the HTML by the workflow step.
"""
import html, json, math, os, subprocess, sys

c = json.loads(sys.argv[1])
out = sys.argv[2]


def chrome_shot(page_html, dest):
    d = os.path.dirname(os.path.abspath(dest))
    p = os.path.join(d, 'cover.html')
    open(p, 'w', encoding='utf-8').write(page_html)
    exe = next((x for x in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser') if subprocess.run(['which', x], capture_output=True).returncode == 0), None)
    if not exe:
        raise RuntimeError('chrome not found')
    subprocess.run([exe, '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
                    '--window-size=1280,720', '--virtual-time-budget=5000', '--screenshot=' + os.path.abspath(dest), 'file://' + p],
                   check=True, capture_output=True, timeout=120)


def nature_frame(urls, dest):
    """Best frame (bright, colourful, not washed out) of today's own backgrounds. Returns its mean brightness 0..1."""
    best = None
    for i, u in enumerate(urls[:5]):
        for t in (1, 5):
            f = '%s.%d_%d.jpg' % (dest, i, t)
            try:
                subprocess.run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-ss', str(t), '-i', u, '-frames:v', '1', '-vf',
                                'scale=1280:720:force_original_aspect_ratio=increase:flags=lanczos,crop=1280:720', '-q:v', '2', f], check=True, capture_output=True, timeout=90)
                raw = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', f, '-vf', 'scale=32:18:flags=area,format=rgb24', '-f', 'rawvideo', '-'],
                                     check=True, capture_output=True, timeout=60).stdout
            except Exception as x:  # noqa: BLE001
                print('frame skip', i, t, type(x).__name__)
                continue
            px = [raw[k:k + 3] for k in range(0, len(raw) - 2, 3)]
            if not px:
                continue
            lum = sum(.299 * r + .587 * g + .114 * b for r, g, b in px) / len(px) / 255
            col = sum(max(p) - min(p) for p in px) / len(px) / 255
            burnt = sum(min(p) > 235 for p in px) / len(px)
            score = col * 1.6 - abs(lum - .47) * 1.5 - burnt
            if best is None or score > best[0]:
                best = (score, lum, f)
    if best is None or best[1] < .06:
        raise RuntimeError('no usable background frame')
    gam = min(1.7, max(1.0, math.log(best[1]) / math.log(.42)))
    subprocess.run(['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-i', best[2], '-vf', 'eq=gamma=%.3f:saturation=%.2f' % (gam, 1.18 + (gam - 1) * .25), '-q:v', '2', dest],
                   check=True, capture_output=True, timeout=60)
    print('cover frame lum %.2f gamma %.2f %s' % (best[1], gam, os.path.basename(best[2])))
    return best[1] ** (1 / gam)


def nature_cover():
    """New look: the surah name as large as fits, over a frame of the video's own nature background."""
    spec = json.loads(os.environ.get('SPEC') or '{}')
    urls = [u for u in (spec.get('bgUrls') or []) if u.startswith('https://cdn.pixabay.com/')]
    if os.environ.get('COVER_TEST_BG'):
        urls = os.environ['COVER_TEST_BG'].split(',')
    if not urls or not c.get('name'):
        return False
    d = os.path.dirname(os.path.abspath(out))
    lum = nature_frame(urls, os.path.join(d, 'cover_bg.jpg'))
    here_ = os.path.dirname(os.path.abspath(__file__))
    fonts = next((p for p in (os.environ.get('AIB_FONTS') or '', os.path.join(os.getcwd(), 'fonts'), os.path.join(d, 'fonts'), os.path.join(here_, 'fonts'))
                  if p and os.path.exists(os.path.join(p, 'ArefRuqaa-Bold.ttf')) and os.path.exists(os.path.join(p, 'Amiri-Bold.ttf'))), None)
    if not fonts:
        raise RuntimeError('fonts missing')
    fonts = os.path.abspath(fonts)
    logo = os.path.join(here_, 'channel_logo.png')
    logo = '<img class="l" src="file://%s">' % logo if os.path.exists(logo) else ''
    k = round(.28 + .30 * lum, 2)
    esc = lambda s: html.escape(str(s))
    en = str(c.get('en') or '')
    chrome_shot("""<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>
@font-face{font-family:Ruqaa;src:url('file://%(f)s/ArefRuqaa-Bold.ttf')}@font-face{font-family:Amiri;src:url('file://%(f)s/Amiri-Bold.ttf')}
@font-face{font-family:Lora;src:url('file://%(f)s/Lora-VF.ttf');font-weight:400 700}
*{margin:0;padding:0;box-sizing:border-box}html,body{width:1280px;height:720px;overflow:hidden}body{position:relative;background:url(cover_bg.jpg) center/cover}
.s{position:absolute;inset:0;background:radial-gradient(ellipse 760px 380px at 50%% 45%%,rgba(0,0,0,%(k)s),rgba(0,0,0,%(k2)s) 62%%,transparent 100%%),linear-gradient(0deg,rgba(0,0,0,.42),transparent 30%%)}
.k{position:absolute;top:22px;width:100%%;text-align:center;font:700 74px/1.25 Amiri;color:#fff;text-shadow:0 3px 12px rgba(0,0,0,.9)}
canvas{position:absolute;inset:0;filter:drop-shadow(0 0 3px rgba(0,0,0,.9)) drop-shadow(0 10px 16px rgba(0,0,0,.75))}
.r{position:absolute;bottom:86px;left:50%%;transform:translateX(-50%%);background:#ffd45e;color:#17130a;font:700 66px/1.2 Amiri;padding:6px 52px 14px;border-radius:60px;white-space:nowrap;box-shadow:0 8px 24px rgba(0,0,0,.45)}
.e{position:absolute;bottom:26px;width:100%%;text-align:center;font:700 38px/1.2 Lora,serif;color:#fff;text-shadow:0 2px 10px #000}
.l{position:absolute;top:26px;right:30px;width:120px;opacity:.92}
</style></head><body><div class="s"></div>%(logo)s<div class="k">سورة</div><canvas id="n" width="1280" height="720"></canvas>
<div class="r">%(rec)s</div><div class="e" dir="ltr">%(en)s</div>
<script>
const T=%(name)s,x=document.getElementById('n').getContext('2d');
Promise.all([document.fonts.load('100px Ruqaa',T),document.fonts.load('700 66px Amiri','سورة'),document.fonts.load('200px Amiri',T),document.fonts.ready]).then(()=>{
  // المساحة المتاحة بين كلمة «سورة» وشريط القارئ، والاسم يتوسطها بحجم حروفه الفعلي
  const W=1000,top=126,H=386;x.direction='rtl';x.textAlign='center';x.font='200px Ruqaa';
  const w=m=>m.actualBoundingBoxLeft+m.actualBoundingBoxRight,h=m=>m.actualBoundingBoxAscent+m.actualBoundingBoxDescent;
  // خط الرقعة ينزّل بعض الأسماء بشكل مايل (النجم، الحج) ويفصل لام «الممتحنة»، فنكتبها بالخط الأميري
  let m=x.measureText(T),F='px Ruqaa';if(w(m)/h(m)<1.3||T.includes('المم')){F='px Amiri';x.font='200'+F;m=x.measureText(T)}
  const f=Math.floor(Math.min(200*W/w(m),200*H/h(m),430));x.font=f+F;m=x.measureText(T);
  x.fillStyle='#ffe08a';x.fillText(T,640+(m.actualBoundingBoxLeft-m.actualBoundingBoxRight)/2,top+(H-h(m))/2+m.actualBoundingBoxAscent);
  const r=document.querySelector('.r');let q=66;while(r.offsetWidth>1120&&q>34)r.style.fontSize=(q-=2)+'px';
});
</script></body></html>""" % {'f': fonts, 'k': k, 'k2': round(k * .5, 2), 'logo': logo, 'rec': esc(str(c.get('reciter') or '').replace(' (', ' – ').replace(')', '')), 'en': esc('Surah ' + en if en else ''),
                              'name': json.dumps(str(c['name']), ensure_ascii=False).replace('<', '')}, out)
    if os.path.getsize(out) < 60000:
        raise RuntimeError('cover looks empty')
    return True


try:
    if nature_cover():
        print('cover ok (nature)', os.path.getsize(out))
        sys.exit(0)
except Exception as err:  # noqa: BLE001
    print('nature cover failed, using the classic one:', err)
n = int(c['n'])
PAL = [('#0b3d2e', '#14573f', '#e2c27a'), ('#0d1f3c', '#1b3767', '#e6c77f'), ('#4a0f1c', '#74182c', '#f0cf8a'),
       ('#083c40', '#0f5e63', '#e8d39a'), ('#2a1446', '#46246f', '#e9c98a'), ('#141414', '#2b2b2b', '#d9b25f'),
       ('#102d52', '#1d4f86', '#f2dca6'), ('#3a2a12', '#5f4520', '#f3d590')]
d, l, g = PAL[(n - 1) % len(PAL)]
e = lambda s: html.escape(str(s))
name = str(c['name'])
big = 210 if len(name) <= 4 else 180 if len(name) <= 7 else 150
rec = str(c.get('reciter') or '')
recsize = 44 if len(rec) <= 16 else 38 if len(rec) <= 24 else 32
star = ("<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'><g fill='none' stroke='%s' stroke-opacity='0.10' "
        "stroke-width='1.2'><rect x='35' y='35' width='50' height='50'/><rect x='35' y='35' width='50' height='50' transform='rotate(45 60 60)'/>"
        "<circle cx='60' cy='60' r='9'/><path d='M0 60H25M95 60H120M60 0V25M60 95V120'/></g></svg>") % g
import base64
pat = 'data:image/svg+xml;base64,' + base64.b64encode(star.encode()).decode()
ay = int(c.get('ayahs') or 0)
page = f"""<!doctype html><html dir="rtl"><head><meta charset="utf-8"><style>
@font-face{{font-family:Ruqaa;src:url(fonts/ArefRuqaa-Bold.ttf)}}
@font-face{{font-family:Amiri;src:url(fonts/Amiri-Bold.ttf)}}
@font-face{{font-family:Cinzel;src:url(fonts/Cinzel-VF.ttf)}}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:1280px;height:720px;overflow:hidden}}
body{{background:radial-gradient(ellipse at 50% 45%,{l} 0%,{d} 70%);position:relative;font-family:Amiri}}
.pat{{position:absolute;inset:0;background-image:url("{pat}");background-size:120px}}
.fr{{position:absolute;inset:28px;border:3px solid {g}}}
.fr2{{position:absolute;inset:40px;border:1.5px solid {g};opacity:.75}}
.c{{position:absolute;width:46px;height:46px;border:2px solid {g};transform:rotate(45deg);background:{d}}}
.c::after{{content:'';position:absolute;inset:12px;border:2px solid {g};border-radius:50%}}
.ring{{position:absolute;left:50%;top:50%;width:600px;height:600px;margin:-300px 0 0 -300px;border-radius:50%;border:1.5px solid {g};opacity:.25}}
.gold{{background:linear-gradient(180deg,#fff3cf 0%,{g} 45%,#a87b2f 100%);-webkit-background-clip:text;color:transparent;filter:drop-shadow(0 4px 6px rgba(0,0,0,.45))}}
.sura{{position:absolute;top:92px;width:100%;text-align:center;font-size:58px;color:#f6ecd2;opacity:.9}}
.name{{position:absolute;top:172px;width:100%;text-align:center;font-family:Ruqaa;font-size:{big}px;line-height:1.35}}
.en{{position:absolute;top:470px;width:100%;text-align:center;font-family:Cinzel;font-weight:700;font-size:34px;letter-spacing:2px;color:{g}}}
.mean{{font-family:Cinzel;font-weight:400;font-size:24px;opacity:.85;letter-spacing:1px}}
.rec{{position:absolute;bottom:92px;width:100%;text-align:center;font-size:{recsize}px;color:#fbf6ea}}
.info{{position:absolute;bottom:58px;width:100%;text-align:center;font-size:28px;color:{g};opacity:.95}}
.badge{{position:absolute;top:66px;right:78px;width:110px;height:110px;display:flex;align-items:center;justify-content:center}}
.badge::before,.badge::after{{content:'';position:absolute;inset:14px;border:2.5px solid {g};background:{d}}}
.badge::after{{transform:rotate(45deg)}}
.badge span{{position:relative;z-index:2;font-family:Cinzel;font-weight:700;font-size:36px;color:{g}}}
.line{{position:absolute;top:455px;left:50%;width:380px;margin-left:-190px;height:1.5px;background:linear-gradient(90deg,transparent,{g},transparent)}}
</style></head><body><div class="pat"></div><div class="ring"></div><div class="fr"></div><div class="fr2"></div>
<div class="c" style="left:28px;top:28px;margin:-23px"></div><div class="c" style="right:28px;top:28px;margin:-23px"></div>
<div class="c" style="left:28px;bottom:28px;margin:-23px"></div><div class="c" style="right:28px;bottom:28px;margin:-23px"></div>
<div class="badge"><span>{n}</span></div>
<div class="sura">سورة</div><div class="name gold">{e(name)}</div><div class="line"></div>
<div class="en" dir="ltr">SURAH {e(str(c.get('en','')).upper())} <span class="mean">· {e(c.get('meaning',''))}</span></div>
<div class="rec">بصوت الشيخ {e(rec)}</div>
<div class="info">الآيات {ay} · {'مكية' if c.get('type') == 'M' else 'مدنية'} · الجزء {e(c.get('juz',''))}</div>
</body></html>"""
here = os.path.dirname(os.path.abspath(out))
hp = os.path.join(here, 'cover.html')
open(hp, 'w', encoding='utf-8').write(page)
chrome = next((p for p in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser') if subprocess.run(['which', p], capture_output=True).returncode == 0), None)
if not chrome:
    sys.exit('chrome not found')
subprocess.run([chrome, '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
                '--window-size=1280,720', '--virtual-time-budget=4000', '--screenshot=' + os.path.abspath(out), 'file://' + hp],
               check=True, capture_output=True, timeout=120)
print('cover ok', os.path.getsize(out))
