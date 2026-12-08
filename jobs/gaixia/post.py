"""Composite place and army labels, captions, title and end cards over the rendered frames, then encode the MP4.
Usage: post.py FRAMES_DIR OUT.mp4   |   post.py FRAMES_DIR --test 120,1008"""
import json, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from data import P, FPS, NF, INTRO, OUTRO, DUR, ss

IN = sys.argv[1]
first = sorted(f for f in os.listdir(IN) if f.endswith('.png'))[0]
W, H = Image.open(os.path.join(IN, first)).size
S = W / 1920.0
px = lambda v: int(round(v * S))

def find(names):
    for fp in names:
        if not os.path.exists(fp): continue
        for i in range(10):
            try:
                f = ImageFont.truetype(fp, 20, index=i)
                if 'TC' in ' '.join(f.getname()): return fp, i
            except OSError: break
    raise SystemExit('no CJK font: ' + str(names))
D = '/usr/share/fonts/opentype/noto/'
SERIF = find([D + 'NotoSerifCJK-Bold.ttc', D + 'NotoSerifCJK-Black.ttc'])
SANS = find([D + 'NotoSansCJK-Regular.ttc', D + 'NotoSansCJK-Medium.ttc'])
SANSB = find([D + 'NotoSansCJK-Bold.ttc', D + 'NotoSansCJK-Black.ttc', D + 'NotoSansCJK-Regular.ttc'])
_fc = {}
def F(which, size):
    k = (which, size)
    if k not in _fc: _fc[k] = ImageFont.truetype(which[0], px(size), index=which[1])
    return _fc[k]
HAN, CHU, GOLD, INK, DIM = (200, 44, 32), (40, 70, 160), (236, 200, 110), (246, 240, 226), (196, 200, 206)

# static scrims
yy = np.linspace(0, 1, H)[:, None]
sc = np.zeros((H, W, 4), np.uint8)
sc[..., 3] = (np.clip((yy - .66) / .34, 0, 1) ** 1.4 * 205 + np.clip((.13 - yy) / .13, 0, 1) * 120).repeat(W, 1).astype(np.uint8)
SCRIM = Image.fromarray(sc)

def outlined(d, xy, txt, font, fill, anchor='la', stroke=3, sfill=(10, 12, 16, 230)):
    d.text(xy, txt, font=font, fill=fill, anchor=anchor, stroke_width=px(stroke), stroke_fill=sfill)

def frame_layer(meta):
    L = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    sec = meta['fr'] / FPS; pi, s = meta['phase'], meta['ps']
    # ---- labels (units first, then places, skip collisions)
    boxes = []
    def free(b):
        for o in boxes:
            if b[0] < o[2] and b[2] > o[0] and b[1] < o[3] and b[3] > o[1]: return False
        return True
    order = sorted(meta['labels'], key=lambda l: {'unit': 0, 'place': 1, 'river': 2}[l['k']])
    for l in order:
        x, y = l['x'] * W, l['y'] * H
        if l['k'] == 'unit':
            f = F(SANSB, 22); tw = d.textlength(l['t'], font=f); bx = (x - tw / 2 - px(10), y - px(46), x + tw / 2 + px(10), y - px(12))
            if not free(bx): continue
            col = HAN if l['s'] == 'han' else CHU
            d.rounded_rectangle(bx, radius=px(6), fill=col + (225,)); d.text((x, (bx[1] + bx[3]) / 2), l['t'], font=f, fill=INK + (255,), anchor='mm')
            d.line((x, bx[3], x, y), fill=col + (220,), width=px(2)); boxes.append(bx)
        elif l['k'] == 'place':
            key = l['t'] == '垓下'; f = F(SERIF, 34 if key else 25); tw = d.textlength(l['t'], font=f)
            bx = (x - tw / 2, y - px(48 if key else 38), x + tw / 2, y - px(6))
            if not free(bx): continue
            d.ellipse((x - px(4), y - px(4), x + px(4), y + px(4)), fill=(GOLD if key else INK) + (255,), outline=(10, 12, 16, 255), width=px(1))
            outlined(d, (x, y - px(10)), l['t'], f, (GOLD if key else INK) + (255,), 'mb'); boxes.append(bx)
        else:
            f = F(SANS, 22); tw = d.textlength(l['t'], font=f); bx = (x - tw / 2, y - px(14), x + tw / 2, y + px(14))
            if not free(bx): continue
            outlined(d, (x, y), l['t'], f, (150, 200, 235, 235), 'mm', 2); boxes.append(bx)
    L = Image.alpha_composite(SCRIM, L); d = ImageDraw.Draw(L)
    # ---- header + legend
    d.text((px(48), px(34)), '垓下之戰', font=F(SERIF, 36), fill=INK + (255,))
    d.text((px(48), px(84)), '第 %d / %d 幕' % (pi + 1, len(P)), font=F(SANS, 20), fill=DIM + (255,))
    x = W - px(48)
    for col, txt in ((CHU, '楚軍'), (HAN, '漢軍及諸侯')):
        f = F(SANS, 22); tw = d.textlength(txt, font=f); x -= tw
        d.text((x, px(44)), txt, font=f, fill=INK + (255,)); x -= px(30)
        d.rectangle((x, px(48), x + px(20), px(68)), fill=col + (255,)); x -= px(26)
    # ---- caption (cross-fades between phases)
    a = ss(-.1, .7, s) * (1 - ss(P[pi][2] - .45, P[pi][2], s)) if pi < len(P) - 1 else ss(-.1, .7, s)
    if sec < INTRO: a = 0
    if a > 0:
        cl = Image.new('RGBA', (W, H), (0, 0, 0, 0)); c = ImageDraw.Draw(cl); p = P[pi]
        y0 = H - px(260)
        c.text((px(48), y0), '%s　・　%s' % (p[3], p[4]), font=F(SANSB, 26), fill=GOLD + (255,))
        c.text((px(46), y0 + px(40)), p[5], font=F(SERIF, 58), fill=INK + (255,))
        c.text((px(48), y0 + px(128)), '「%s」' % p[6], font=F(SERIF, 30), fill=(232, 226, 210, 255))
        c.text((px(52), y0 + px(180)), '—— 《%s》' % p[7], font=F(SANS, 20), fill=DIM + (255,))
        cl.putalpha(cl.getchannel('A').point(lambda v: int(v * a))); L = Image.alpha_composite(L, cl)
    # ---- intro and end cards
    if sec < INTRO + 2.2:
        a2 = 1 - ss(INTRO - .3, INTRO + 1.6, sec)
        cl = Image.new('RGBA', (W, H), (8, 10, 14, int(150 * a2))); c = ImageDraw.Draw(cl)
        c.text((W / 2, H / 2 - px(30)), '垓下之戰', font=F(SERIF, 110), fill=INK + (int(255 * a2),), anchor='mm')
        c.text((W / 2, H / 2 + px(70)), '西元前 203–202 年　楚漢相爭最後一役　依《史記》', font=F(SANS, 30), fill=GOLD + (int(255 * a2),), anchor='mm')
        L = Image.alpha_composite(L, cl)
    end0 = DUR - OUTRO
    if sec > end0 - .2:
        a3 = ss(end0 - .2, end0 + 1.0, sec)
        cl = Image.new('RGBA', (W, H), (8, 10, 14, int(175 * a3))); c = ImageDraw.Draw(cl)
        c.text((W / 2, H / 2 - px(50)), '項王已死，楚地皆降漢。', font=F(SERIF, 64), fill=INK + (int(255 * a3),), anchor='mm')
        c.text((W / 2, H / 2 + px(30)), '西元前 202 年二月，劉邦即皇帝位，漢朝建立。', font=F(SANS, 30), fill=GOLD + (int(255 * a3),), anchor='mm')
        c.text((W / 2, H - px(70)), '史料：《史記》項羽本紀、高祖本紀　地形：AWS Terrain Tiles（SRTM 等）　城邑間路線與古河道為推定', font=F(SANS, 18), fill=DIM + (int(220 * a3),), anchor='mm')
        L = Image.alpha_composite(L, cl)
    return L

def comp(fr):
    im = Image.open(os.path.join(IN, 'f%04d.png' % fr)).convert('RGBA')
    meta = json.load(open(os.path.join(IN, 'f%04d.json' % fr)))
    return Image.alpha_composite(im, frame_layer(meta)).convert('RGB')

if sys.argv[2] == '--test':
    for fr in sys.argv[3].split(','): comp(int(fr)).save(os.path.join(IN, 'comp_%04d.jpg' % int(fr)), quality=92)
    sys.exit()
import imageio_ffmpeg
ff = imageio_ffmpeg.get_ffmpeg_exe()
p = subprocess.Popen([ff, '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
                      '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', sys.argv[2]], stdin=subprocess.PIPE)
for fr in range(NF):
    p.stdin.write(comp(fr).tobytes())
    if fr % 200 == 0: print('encoded', fr, flush=True)
p.stdin.close(); sys.exit(p.wait())
