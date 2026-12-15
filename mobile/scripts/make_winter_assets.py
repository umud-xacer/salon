"""Yangi yil splash assetlari (TZ 2026-12-15): python scripts/make_winter_assets.py (mobile/ ichida).

assets/brand/ring.png bilan bir xil 800x800 kadrda — splash'da belgi ustiga aynan tushadi:
  winter-mark.png  — C ustidagi qor qalpoqchasi (pastga osilgan tomchilar bilan), archa (padub) shoxchasi
                     va C tanasidagi muzli qor parchalari naqshi;
  snowflake.png    — tushuvchi qor parchasi (oq, 96x96).
Namuna: Gemini rasmi (to'q ko'k fon, qorli ko'k "C", soat). Rasmning o'zi past o'lchamli — assetlar shu
yerda C shaklidan (ring.png alpha) hisoblab chiziladi, shuning uchun har qanday ekranda tiniq.
"""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

random.seed(7)
S = 800
CX, CY = 425, 434                  # soat markazi ring.png da (make_brand_assets.py: CLOCK - MARK_BOX, x800/470)
SS = 2                             # ichki chizish ikki barobar katta — chetlar silliq

ring = Image.open("assets/brand/ring.png").convert("RGBA")
ring_a = ring.getchannel("A").point(lambda v: 255 if v > 110 else 0)
px = ring_a.load()


def top_of_ring(x):
    for y in range(S):
        if px[x, y]:
            return y
    return None


# ── Qor qalpoqchasi: C ning yuqori yoyi bo'ylab ─────────────────────────────────────────────
# Yuqori yoy: C ichki teshigidan yuqoridagi ustunlar (ring yuqori chetigacha bo'lgan masofa yoyning ustki qismi)
cols = []
for x in range(60, 760):
    y = top_of_ring(x)
    if y is not None and y < CY - 120:
        cols.append((x, y))
x0, x1 = cols[0][0], cols[-1][0]
# Chap pastki qismdagi tik devorga qor qo'nmaydi — cap yoyning chap 22% dan o'ng uchigacha
start = x0 + int((x1 - x0) * 0.16)
cap = Image.new("L", (S * SS, S * SS), 0)
d = ImageDraw.Draw(cap)
pts_top, pts_bot = [], []
waves = [(random.uniform(0.6, 1.4), random.uniform(0, 6.28)) for _ in range(3)]
for x, y in cols:
    if x < start:
        continue
    t = (x - start) / (x1 - start)                       # 0..1 yoy bo'ylab
    bulge = math.sin(math.pi * min(1, t * 1.05)) ** 0.55  # uchlarda yupqa, o'rtada qalin
    up = 30 * bulge + (5 * math.sin(t * 9 + 0.4) + 3 * math.sin(t * 23 + 1.3)) * bulge          # sirtdan yuqoriga
    down = 44 * bulge + 6 * sum(math.sin(t * 13 * f + p) for f, p in waves) / 3
    pts_top.append((x * SS, (y - up) * SS))
    pts_bot.append((x * SS, (y + max(8, down)) * SS))
poly = pts_top + pts_bot[::-1]
d.polygon(poly, fill=255)
# Osilib turgan tomchilar (sosulka emas — yumshoq qor oqimlari)
for t, ln, w in [(0.30, 26, 15), (0.47, 18, 12), (0.63, 30, 16), (0.80, 16, 11), (0.92, 14, 9)]:
    i = int(len(pts_bot) * t)
    bx, by = pts_bot[i]
    d.rounded_rectangle((bx - w * SS, by - 14 * SS, bx + w * SS, by + ln * SS), radius=w * SS, fill=255)
cap = cap.filter(ImageFilter.GaussianBlur(5 * SS)).point(lambda v: 255 if v > 120 else 0)
cap = cap.resize((S, S), Image.LANCZOS)
# Qor faqat C ustida yoki undan yuqorida: teshik ichiga va C dan pastga oqmaydi
hole = Image.new("L", (S, S), 0)
ImageDraw.Draw(hole).ellipse((CX - 178, CY - 178, CX + 178, CY + 178), fill=255)
cap = ImageChops.subtract(cap, hole.filter(ImageFilter.GaussianBlur(2)))

# Soya: qalpoqcha C ga tushirgan yumshoq ko'k soya (faqat C ustida)
shadow = cap.filter(ImageFilter.GaussianBlur(10))
shadow = ImageChops.offset(shadow, 0, 9)
shadow = ImageChops.multiply(shadow, ring_a.filter(ImageFilter.GaussianBlur(1)))
shadow = shadow.point(lambda v: int(v * 0.55))

out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
out.paste((6, 26, 110, 255), (0, 0), shadow)

# Qor rangi: tepasi oq, pastga qarab sovuq ko'kish soyali; ustki chetda yorqin chiziq
dist = cap.filter(ImageFilter.GaussianBlur(14))            # chetdan ichkariga "chuqurlik"
snow = Image.new("RGBA", (S, S))
sp = snow.load()
dp = dist.load()
cp = cap.load()
ys = {}
for x, y in cols:
    ys[x] = y
for yy in range(S):
    for xx in range(S):
        if not cp[xx, yy]:
            continue
        surf = ys.get(xx, CY - 200)
        rel = (yy - (surf - 30)) / 80                      # 0 — tepa, 1 — pastki chet
        rel = max(0.0, min(1.0, rel))
        depth = dp[xx, yy] / 255
        lit = (1 - rel) * 0.75 + depth * 0.25            # tepasi va ichi yorug', pastki cheti sovuq soyada
        r = int(196 + 59 * lit)
        g = int(216 + 39 * lit)
        b = int(244 + 11 * lit)
        sp[xx, yy] = (r, g, b, cp[xx, yy])
out.alpha_composite(snow)
# Tepa yorug'i
rim = ImageChops.subtract(cap, ImageChops.offset(cap, 0, 5)).filter(ImageFilter.GaussianBlur(1.5))
out.paste((255, 255, 255, 255), (0, 0), rim.point(lambda v: int(v * 0.8)))
# Qor yaltirashi
spark = ImageDraw.Draw(out)
cpix = cap.load()
for _ in range(140):
    x, y = random.randrange(S), random.randrange(S)
    if cpix[x, y] > 200:
        r = random.choice([1, 1, 1.5, 2])
        spark.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, random.randint(150, 255)))


# ── Muzli qor parchalari naqshi C tanasida ───────────────────────────────────────────────────
def flake(draw, cx, cy, r, width, color, branches=True):
    for k in range(6):
        a = math.radians(60 * k - 90)
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        draw.line((cx, cy, ex, ey), fill=color, width=width)
        if branches:
            for f in (0.45, 0.7):
                bx, by = cx + r * f * math.cos(a), cy + r * f * math.sin(a)
                bl = r * (0.34 if f < 0.6 else 0.24)
                for s in (-1, 1):
                    b = a + s * math.radians(45)
                    draw.line((bx, by, bx + bl * math.cos(b), by + bl * math.sin(b)), fill=color, width=width)
    draw.ellipse((cx - width, cy - width, cx + width, cy + width), fill=color)


frost = Image.new("RGBA", (S * SS, S * SS), (0, 0, 0, 0))
fd = ImageDraw.Draw(frost)
for fx, fy, fr, al in [(170, 560, 34, 120), (250, 690, 22, 95), (612, 650, 28, 120), (125, 410, 18, 80),
                       (650, 255, 26, 0), (330, 132, 16, 0), (520, 720, 16, 90), (200, 300, 14, 70)]:
    if al:
        flake(fd, fx * SS, fy * SS, fr * SS, 3 * SS, (255, 255, 255, al))
frost = frost.resize((S, S), Image.LANCZOS)
frost.putalpha(ImageChops.multiply(frost.getchannel("A"), ImageChops.subtract(ring_a, cap)))
# Naqsh C tagida, qor ostida
base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
base.alpha_composite(frost)
base.alpha_composite(out)
out = base

# ── Padub (holly) shoxchasi: qalpoqchaning chap yuqorisida ───────────────────────────────────
def leaf(cx, cy, length, width, angle, dark, light):
    """Tishli chetli barg, markaziy tomir bilan; SS kattalikda chiziladi."""
    img = Image.new("RGBA", (S * SS, S * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    pts = []
    n = 7
    for side in (1, -1):
        rng = range(n + 1) if side == 1 else range(n, -1, -1)
        for i in rng:
            t = i / n
            w = width * math.sin(math.pi * t) ** 0.8
            spike = 1.28 if (i % 2 == 1 and 0 < i < n) else 1.0
            pts.append((t * length, side * w * spike))
    ca, sa = math.cos(angle), math.sin(angle)
    poly = [((cx + x * ca - y * sa) * SS, (cy + x * sa + y * ca) * SS) for x, y in pts]
    dr.polygon(poly, fill=dark)
    # yorug' yarim
    half = [p for p in pts if p[1] <= 0]
    hp = [((cx + x * ca - y * sa * 0.9) * SS, (cy + x * sa + y * ca * 0.9) * SS) for x, y in half]
    dr.polygon(hp, fill=light)
    dr.line(((cx) * SS, (cy) * SS, (cx + length * 0.95 * ca) * SS, (cy + length * 0.95 * sa) * SS),
            fill=(170, 214, 150, 200), width=2 * SS)
    return img.resize((S, S), Image.LANCZOS)


# Shoxcha joyi: yoyning chap qismidagi qor tepasida
hx = start + int((x1 - start) * 0.24)
hy = ys[hx] - 8
holly = Image.new("RGBA", (S, S), (0, 0, 0, 0))
for ang, ln, wd in [(-2.6, 64, 19), (-0.55, 70, 20), (-1.62, 58, 17)]:
    lf = leaf(hx, hy, ln, wd, ang, (22, 98, 52, 255), (46, 140, 72, 255))
    sh = lf.getchannel("A").filter(ImageFilter.GaussianBlur(4))
    holly.paste((4, 20, 60, 110), (3, 6), sh)
    holly.alpha_composite(lf)
for bx, by in [(hx - 13, hy + 2), (hx + 12, hy + 4), (hx, hy - 14)]:
    berry = Image.new("RGBA", (S * SS, S * SS), (0, 0, 0, 0))
    bd = ImageDraw.Draw(berry)
    R = 11
    bd.ellipse(((bx - R + 2) * SS, (by - R + 4) * SS, (bx + R + 2) * SS, (by + R + 4) * SS), fill=(60, 0, 10, 120))
    bd.ellipse(((bx - R) * SS, (by - R) * SS, (bx + R) * SS, (by + R) * SS), fill=(200, 24, 40, 255))
    bd.ellipse(((bx - R + 4) * SS, (by - R + 6) * SS, (bx + R - 2) * SS, (by + R) * SS), fill=(226, 40, 52, 255))
    bd.ellipse(((bx - 7) * SS, (by - 8) * SS, (bx - 1) * SS, (by - 2) * SS), fill=(255, 210, 210, 230))
    holly.alpha_composite(berry.resize((S, S), Image.LANCZOS))
out.alpha_composite(holly)
out.save("assets/brand/winter-mark.png", optimize=True)

# ── Tushuvchi qor parchasi ───────────────────────────────────────────────────────────────────
F = 96
fl = Image.new("RGBA", (F * 4, F * 4), (0, 0, 0, 0))
flake(ImageDraw.Draw(fl), F * 2, F * 2, F * 1.75, 14, (255, 255, 255, 255))
fl = fl.filter(ImageFilter.GaussianBlur(1.2)).resize((F, F), Image.LANCZOS)
fl.save("assets/brand/snowflake.png", optimize=True)

# Ko'rib chiqish uchun: ring + qor to'q ko'k fonda
prev = Image.new("RGBA", (S, S), (1, 13, 73, 255))
prev.alpha_composite(ring)
prev.alpha_composite(out)
import os
prev.convert("RGB").save(os.environ.get("WINTER_PREVIEW", "/dev/null.jpg"), quality=90) if os.environ.get("WINTER_PREVIEW") else None
print("ok", (x0, x1, start))


# ── Qishki ilova ikonkasi (TZ 2026-12-15): python scripts/make_winter_assets.py icons ─────────
# Oddiy ikonkalar avval assets/brand/classic/ ga saqlanadi; Yangi yildan keyin qaytarish:
#   python scripts/make_winter_assets.py classic
# Ikonka APK ichida — o'zgarishi uchun yangi EAS build kerak (OTA bilan kelmaydi).
import shutil
import sys

ICONS = ["icon.png", "android-icon-foreground.png", "android-icon-background.png",
         "android-icon-monochrome.png", "favicon.png"]
BGC = (1, 13, 73)


def winter_background(size):
    """To'q ko'k fon, markazda yumshoq ko'k nur va mayda qor zarralari."""
    bg = Image.new("RGBA", (size, size), BGC + (255,))
    glow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(glow).ellipse((size * 0.18, size * 0.16, size * 0.82, size * 0.8), fill=150)
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.12))
    bg.paste((24, 72, 190, 255), (0, 0), glow)
    rnd = random.Random(11)
    dots = ImageDraw.Draw(bg)
    for _ in range(46):
        x, y = rnd.uniform(0, size), rnd.uniform(0, size)
        if math.hypot(x - size / 2, y - size / 2) < size * 0.2:      # soat ichida zarra yo'q — millar toza ko'rinsin
            continue
        r = rnd.choice([1.6, 2.2, 3, 4]) * size / 1024
        dots.ellipse((x - r, y - r, x + r, y + r), fill=(235, 243, 255, rnd.randint(90, 210)))
    return bg


def winter_mark(px):
    """C + soat (splash-icon.png) va qor qatlami (winter-mark.png) — bitta kadrda."""
    m = Image.open("assets/splash-icon.png").convert("RGBA")
    m.alpha_composite(Image.open("assets/brand/winter-mark.png").convert("RGBA"))
    return m.resize((px, px), Image.LANCZOS)


if len(sys.argv) > 1 and sys.argv[1] == "classic":
    for f in ICONS:
        shutil.copy(f"assets/brand/classic/{f}", f"assets/{f}")
    print("oddiy ikonkalar qaytarildi")
elif len(sys.argv) > 1 and sys.argv[1] == "icons":
    import os
    os.makedirs("assets/brand/classic", exist_ok=True)
    for f in ICONS:
        if not os.path.exists(f"assets/brand/classic/{f}"):
            shutil.copy(f"assets/{f}", f"assets/brand/classic/{f}")
    # iOS / umumiy: 1024, belgi 700 (oddiy ikonkadagi bilan bir xil o'lcham va joy)
    icon = winter_background(1024)
    icon.alpha_composite(winter_mark(720), (152, 156))
    icon.convert("RGB").save("assets/icon.png")
    icon.convert("RGB").resize((48, 48), Image.LANCZOS).save("assets/favicon.png")
    # Android adaptive: belgi markaziy 66% xavfsiz zonada (600 — oddiy ikonkadagidek)
    # Qor qalpoqchasi belgini yuqoriga cho'zadi — dumaloq niqobda chetga tegmasligi uchun 560 va biroz pastda
    FG, FX, FY = 560, 232, 246
    fg = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    fg.alpha_composite(winter_mark(FG), (FX, FY))
    fg.save("assets/android-icon-foreground.png")
    winter_background(1024).convert("RGB").save("assets/android-icon-background.png")
    # Monoxrom (Android 13+ mavzuli ikonkalar): C + qor qalpoqchasi siluyeti
    # oddiy monoxrom siluet (soat teshigi bilan) + qor qalpoqchasi va shoxcha siluyeti
    classic = Image.open("assets/brand/classic/android-icon-monochrome.png").convert("RGBA").crop((212, 212, 812, 812))
    cap_a = Image.open("assets/brand/winter-mark.png").convert("RGBA").getchannel("A").resize((FG, FG), Image.LANCZOS)
    cap_a = ImageChops.subtract(cap_a, ring_a.resize((FG, FG), Image.LANCZOS))   # faqat C dan tashqaridagi qor
    cap_a = cap_a.point(lambda v: 255 if v > 140 else 0).filter(ImageFilter.GaussianBlur(2)).point(lambda v: 255 if v > 128 else 0).filter(ImageFilter.GaussianBlur(0.8))
    sil = ImageChops.lighter(classic.resize((FG, FG), Image.LANCZOS).getchannel("A"), cap_a)
    mono = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    white = Image.new("RGBA", (FG, FG), (255, 255, 255, 255))
    white.putalpha(sil)
    mono.alpha_composite(white, (FX, FY))
    mono.save("assets/android-icon-monochrome.png")
    print("qishki ikonkalar yozildi")
