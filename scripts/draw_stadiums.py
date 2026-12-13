"""トップ「はじめての方へ」のスタジアムと YS-BASE の線画（HAMA のロゴと同じ、太い墨の輪郭・白い面・右の面は墨）を描く。

    python3 scripts/draw_stadiums.py   → assets/images/stadium-hodogaya.svg / stadium-mitsuzawa.svg / stadium-ysbase.svg

立体（ピッチ・スタンド・屋根・照明塔・ネット）を3Dの座標で組み、斜め上から見た図に投影して
遠いものから順に塗る（画家のアルゴリズム）。手で SVG を直さず、ここを直して描き直す。
形は利用者が渡した実際の写真（2026-12-14）に合わせた。docs/design.md「はじめての方へ」。
"""
import math
from pathlib import Path

INK, WHITE, MIST = "#0B0B0B", "#FFFFFF", "#F2F2F2"   # site.css の --ink / --white / --mist
LINE = 1.7          # 線の太さの倍率。ページでは幅 300px ほどで見せるので、細いと灰色に潰れる
W_, H_ = 800, 560   # 2枚とも同じ大きさの画面に収める（並べたときに見出しの高さがそろう）
OUT = Path(__file__).resolve().parent.parent / "assets" / "images"


class Scene:
    def __init__(self, azimuth=28, elevation=36, dist=520):
        a, e = math.radians(azimuth), math.radians(elevation)
        self.cA, self.sA, self.ce, self.se, self.dist = math.cos(a), math.sin(a), math.cos(e), math.sin(e), dist
        self.fwd = (self.sA * self.ce, self.cA * self.ce, -self.se)   # カメラの向き（奥へ）
        self.ground, self.objects = [], []

    def p(self, pt):
        x, y, z = pt
        xr, yr = x * self.cA - y * self.sA, x * self.sA + y * self.cA
        d = yr * self.ce - z * self.se
        k = self.dist / (self.dist + d)
        return (xr * k, -(yr * self.se + z * self.ce) * k, d)

    def depth(self, pts):
        return sum(self.p(q)[2] for q in pts) / len(pts)

    def facing(self, normal):
        return sum(a * b for a, b in zip(normal, self.fwd)) < 0

    def shade(self, normal):
        nx, ny, nz = normal
        if nz > 0.5:
            return WHITE
        return INK if nx * self.cA - ny * self.sA > 0.25 else WHITE   # 右を向く面は墨（ロゴの厚みと同じ）

    # ---- 描く要素 ----
    def obj(self, anchor):
        o = {"depth": self.depth([anchor]), "items": []}
        self.objects.append(o)
        return o["items"]

    def svg(self, width=W_, height=H_, pad=16, title=""):
        pts = []
        for items in [self.ground] + [o["items"] for o in self.objects]:
            for it in items:
                pts += it[1]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        x0, y0 = min(xs), min(ys)
        sc = min((width - 2 * pad) / (max(xs) - x0), (height - 2 * pad) / (max(ys) - y0))
        ox = (width - (max(xs) - x0) * sc) / 2
        oy = (height - (max(ys) - y0) * sc) / 2
        f = lambda q: f"{(q[0]-x0)*sc+ox:.1f},{(q[1]-y0)*sc+oy:.1f}"
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
               f"<title>{title}</title>",
               '<defs><pattern id="h" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
               f'<rect width="5" height="5" fill="{WHITE}"/><path d="M0 0V5" stroke="{INK}" stroke-width="1.6"/></pattern>'
               '<pattern id="n" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
               f'<path d="M0 0V7M0 0H7" stroke="{INK}" stroke-width=".6" fill="none"/></pattern></defs>',   # ネット（透ける）
               f'<g stroke="{INK}" stroke-linejoin="round" stroke-linecap="round">']
        order = [self.ground] + [o["items"] for o in sorted(self.objects, key=lambda o: -o["depth"])]
        for items in order:
            for kind, q, fill, sw in items:
                pp = " ".join(f(v) for v in q)
                if kind == "poly":
                    out.append(f'<polygon points="{pp}" fill="{fill}" stroke-width="{sw * LINE:.2f}"/>')
                else:
                    col = f' stroke="{fill}"' if fill else ""
                    out.append(f'<polyline points="{pp}" fill="none"{col} stroke-width="{sw * LINE:.2f}"/>')
        out.append("</g></svg>")
        return "\n".join(out) + "\n"


def poly(scene, items, pts3, fill, sw=2.6):
    items.append(("poly", [scene.p(q) for q in pts3], fill, sw))


def line(scene, items, pts3, sw=1.1, color=None):
    items.append(("line", [scene.p(q) for q in pts3], color, sw))


def tube(scene, items, pts3, sw=2.2):
    """白いパイプ（ゴールの枠・柵・ネットの柱）。墨の太線の上に白の細線を重ねて、輪郭つきの白に見せる。"""
    line(scene, items, pts3, sw)
    line(scene, items, pts3, sw * 0.45, WHITE)


def normal(pts, centroid):
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = pts[0], pts[1], pts[2]
    u, v = (bx - ax, by - ay, bz - az), (cx - ax, cy - ay, cz - az)
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    m = math.sqrt(sum(c * c for c in n)) or 1
    n = tuple(c / m for c in n)
    fc = [sum(q[i] for q in pts) / len(pts) for i in range(3)]
    if sum((fc[i] - centroid[i]) * n[i] for i in range(3)) < 0:
        n = tuple(-c for c in n)
    return n


def solid(scene, items, faces, deco=None, fills=None, sw=2.6):
    """閉じた立体。見える面だけを遠い順に塗り、各面の飾り線（座席の列・窓）を直後に描く。"""
    allp = [q for f in faces for q in f]
    c = [sum(q[i] for q in allp) / len(allp) for i in range(3)]
    vis = []
    for i, f in enumerate(faces):
        n = normal(f, c)
        if scene.facing(n):
            vis.append((scene.depth(f), i, f, n))
    for _, i, f, n in sorted(vis, key=lambda t: -t[0]):
        poly(scene, items, f, (fills or {}).get(i, scene.shade(n)), sw)
        for d in (deco or {}).get(i, []):
            if d[0] == "poly":
                poly(scene, items, d[1], d[2], d[3])
            else:
                line(scene, items, d[0], d[1], d[2] if len(d) > 2 else None)


def box(scene, items, x0, x1, y0, y1, z0, z1, deco=None, fills=None, sw=2.6):
    v = lambda x, y, z: (x, y, z)
    faces = [
        [v(x0, y0, z1), v(x1, y0, z1), v(x1, y1, z1), v(x0, y1, z1)],   # 0 上
        [v(x0, y0, z0), v(x1, y0, z0), v(x1, y0, z1), v(x0, y0, z1)],   # 1 -y
        [v(x0, y1, z0), v(x1, y1, z0), v(x1, y1, z1), v(x0, y1, z1)],   # 2 +y
        [v(x0, y0, z0), v(x0, y1, z0), v(x0, y1, z1), v(x0, y0, z1)],   # 3 -x
        [v(x1, y0, z0), v(x1, y1, z0), v(x1, y1, z1), v(x1, y0, z1)],   # 4 +x
        [v(x0, y0, z0), v(x1, y0, z0), v(x1, y1, z0), v(x0, y1, z0)],   # 5 下
    ]
    solid(scene, items, faces, deco, fills, sw)


class Frame:
    """スタンドの局所座標（u: 長さ方向、v: ピッチから離れる向き、z: 高さ）を世界座標へ。"""
    def __init__(self, side, front, center=0.0):
        self.side, self.front, self.center = side, front, center

    def __call__(self, u, v, z):
        s, f, c = self.side, self.front, self.center
        if s == "N":  return (c + u, f + v, z)      # 奥（+y）
        if s == "S":  return (c - u, -(f + v), z)   # 手前（-y）
        if s == "E":  return (f + v, c - u, z)      # 右（+x）
        return (-(f + v), c + u, z)                 # 左（-x）


def rake(scene, items, fr, L, D, zf, zb, rows=10, aisles=6, base=0.0, u0=None):
    """段のついた観客席（前の縁が低く、後ろが高い）。斜面に座席の列と通路の線を描く。"""
    a = -L / 2 if u0 is None else u0
    b = a + L
    P = lambda u, v, z: fr(u, v, z)
    zf0 = base
    faces = [
        [P(a, 0, zf), P(b, 0, zf), P(b, D, zb), P(a, D, zb)],               # 0 斜面
        [P(a, 0, zf0), P(b, 0, zf0), P(b, 0, zf), P(a, 0, zf)],             # 1 前の壁
        [P(a, D, zf0), P(b, D, zf0), P(b, D, zb), P(a, D, zb)],             # 2 背面
        [P(a, 0, zf0), P(a, D, zf0), P(a, D, zb), P(a, 0, zf)],             # 3 端
        [P(b, 0, zf0), P(b, D, zf0), P(b, D, zb), P(b, 0, zf)],             # 4 端
        [P(a, 0, zf0), P(b, 0, zf0), P(b, D, zf0), P(a, D, zf0)],           # 5 底
    ]
    deco = []
    for i in range(1, rows):
        t = i / rows
        deco.append(([P(a, D * t, zf + (zb - zf) * t), P(b, D * t, zf + (zb - zf) * t)], 0.9))
    for j in range(1, aisles):
        u = a + L * j / aisles
        deco.append(([P(u, 0, zf), P(u, D, zb)], 1.6))
    solid(scene, items, faces, {0: deco})


def pitch(scene, band=None):
    """ピッチ: 芝の縞、外周・センターライン・センターサークル・ペナルティエリア、ゴールの枠。"""
    g = scene.ground
    hx, hy = 52.5, 34
    Q = lambda x0, x1, y0, y1: [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]
    if band:   # ピッチの周り（三ツ沢の外周）を斜線で
        bx, by = band
        poly(scene, g, Q(-bx, bx, -by, by), "url(#h)", 1.6)
        poly(scene, g, Q(-hx - 3, hx + 3, -hy - 3, hy + 3), WHITE, 1.2)
    n = 8
    for i in range(0, n, 2):   # 芝刈りの縞
        poly(scene, g, Q(-hx + 105 * i / n, -hx + 105 * (i + 1) / n, -hy, hy), MIST, 0)
    M = lambda pts, sw=1.4: line(scene, g, [(x, y, 0) for x, y in pts], sw)
    M([(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy), (-hx, -hy)], 2.0)
    M([(0, -hy), (0, hy)])
    M([(9.15 * math.cos(t / 28 * 2 * math.pi), 9.15 * math.sin(t / 28 * 2 * math.pi)) for t in range(29)])
    for s in (-1, 1):
        x = hx * s
        M([(x, -20.16), (x - 16.5 * s, -20.16), (x - 16.5 * s, 20.16), (x, 20.16)])
        it = scene.obj((x + s, 0, 0))
        tube(scene, it, [(x, -3.66, 0), (x, -3.66, 2.44), (x, 3.66, 2.44), (x, 3.66, 0)], 2.6)


def floodlight(scene, x, y, h, toward=(0, 0)):
    """三ツ沢の照明塔: 細い塔の上に、ピッチへ向いた四角い照明（格子は縦横2本ずつ）。"""
    it = scene.obj((x, y, 0))
    box(scene, it, x - 0.7, x + 0.7, y - 0.7, y + 0.7, 0, h, sw=1.8)
    ax, ay = toward[0] - x, toward[1] - y
    m = math.hypot(ax, ay)
    px, py, ux, uy = -ay / m, ax / m, ax / m, ay / m
    w, hh, dd = 4.2, 5.2, 1.4
    c = lambda a, b, d=0: (x + px * a + ux * d, y + py * a + uy * d, h + b)
    grid = lambda d: [([c(-w + 2 * w * i / 3, 0, d), c(-w + 2 * w * i / 3, hh, d)], 0.9) for i in (1, 2)] + \
                     [([c(-w, hh * i / 3, d), c(w, hh * i / 3, d)], 0.9) for i in (1, 2)]
    faces = [[c(-w, 0, dd), c(w, 0, dd), c(w, hh, dd), c(-w, hh, dd)], [c(-w, 0), c(w, 0), c(w, hh), c(-w, hh)],
             [c(-w, hh), c(w, hh), c(w, hh, dd), c(-w, hh, dd)], [c(-w, 0), c(w, 0), c(w, 0, dd), c(-w, 0, dd)],
             [c(-w, 0), c(-w, hh), c(-w, hh, dd), c(-w, 0, dd)], [c(w, 0), c(w, hh), c(w, hh, dd), c(w, 0, dd)]]
    solid(scene, it, faces, {0: grid(dd), 1: grid(0)}, {0: WHITE, 1: WHITE}, sw=2.0)


def windows(fr, a, b, v, z0, z1, n, gap=0.35):
    out = []
    step = (b - a) / n
    for i in range(n):
        u0, u1 = a + step * i + step * gap / 2, a + step * (i + 1) - step * gap / 2
        out.append(("poly", [fr(u0, v, z0), fr(u1, v, z0), fr(u1, v, z1), fr(u0, v, z1)], INK, 1.0))
    return out


# ---------------------------------------------------------------- 保土ケ谷
def hodogaya():
    """特徴: メインスタンドが1つだけ（1階の建屋の上に座席）で、左が低く右へ反り上がる波形の屋根。
    ほかの3方は何もない芝生。照明塔は描かない（利用者の指定 2026-12-14）。"""
    s = Scene(azimuth=24, elevation=34)
    pitch(s)
    it = s.obj((0, 46, 0))
    box(s, it, -32, 32, 40, 47, 0, 4, deco={1: windows(Frame("N", 40), -30, 30, 0, 0.8, 2.8, 8, gap=0.45)}, fills={1: WHITE})
    rake(s, it, Frame("N", 42), 64, 9, 5.2, 10.5, rows=4, aisles=4, base=4)   # 1階の建屋の上に載る
    zr = lambda x: 14.2 + 4.2 * ((x + 37) / 74) ** 2.2 + 0.9 * math.sin((x + 37) / 74 * math.pi * 3)
    for x in (-28, 0, 28):   # 屋根の柱
        box(s, it, x - 0.6, x + 0.6, 50.2, 51.4, 10.5, zr(x) + 0.3, sw=1.6)
    xs = [-37 + 74 * i / 30 for i in range(31)]
    F, Bk = 44.5, 54
    poly(s, it, [(x, F, zr(x) + 1.4) for x in xs] + [(x, Bk, zr(x)) for x in reversed(xs)], WHITE, 2.8)
    poly(s, it, [(x, F, zr(x) + 1.4) for x in xs] + [(x, F, zr(x) + 0.5) for x in reversed(xs)], INK, 2.2)
    return s.svg(title="保土ケ谷公園サッカー場の線画")


# ---------------------------------------------------------------- 三ツ沢
def mitsuzawa():
    """特徴: ピッチを四方のスタンドが囲む。メインスタンドの後ろ寄りに、座席から生えた記者席（横長のガラス窓）と
    その上の屋根。四隅に照明塔。ピッチの外周。記者席は地面からの箱にしない（客席の中で浮く。利用者の指摘 2026-12-14）。"""
    s = Scene(azimuth=24, elevation=38)
    pitch(s, band=(58, 41))
    it = s.obj((0, 52, 0))
    rake(s, it, Frame("N", 41), 104, 16, 1.2, 12, rows=5, aisles=5)
    z0 = 1.2 + (12 - 1.2) * (50 - 41) / 16   # 記者席の前の縁が載る座席の高さ
    glass = [("poly", [(-20, 50, z0 + 2.2), (20, 50, z0 + 2.2), (20, 50, z0 + 5.4), (-20, 50, z0 + 5.4)], INK, 1.0)]
    glass += [([(x, 50, z0 + 2.2), (x, 50, z0 + 5.4)], 0.8, WHITE) for x in range(-16, 17, 4)]   # 窓の桟
    box(s, it, -22, 22, 50, 58, z0, z0 + 7, deco={1: glass}, fills={1: WHITE})
    box(s, it, -30, 30, 46, 59, z0 + 7.6, z0 + 8.4, sw=2.2)                      # 屋根（前へ張り出す）
    for x in (-28, 28):                                                          # 屋根を支える柱
        box(s, it, x - 0.5, x + 0.5, 57, 58, 12, z0 + 7.6, sw=1.4)
    it = s.obj((0, -50, 0))
    rake(s, it, Frame("S", 41), 104, 12, 1.2, 8.5, rows=4, aisles=5)
    for side in ("E", "W"):
        it = s.obj((65 if side == "E" else -65, 0, 0))
        rake(s, it, Frame(side, 58), 72, 13, 1.2, 9, rows=4, aisles=4)
    for x, y in ((-76, 60), (76, 60), (-76, -56), (76, -56)):
        floodlight(s, x, y, 38, toward=(0, 0))
    return s.svg(title="ニッパツ三ツ沢球技場の線画")


# ---------------------------------------------------------------- YS-BASE
def ysbase():
    """特徴: スタンドの無い天然芝のピッチ1面を、高い球止めネットがぐるりと囲む（利用者が渡した写真 2026-12-14）。"""
    s = Scene(azimuth=24, elevation=36)
    X, Y, H = 62, 43, 12
    pitch(s)
    corners = [(-X, -Y), (X, -Y), (X, Y), (-X, Y), (-X, -Y)]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / 18))
        for i in range(n):
            a = (x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n)
            b = (x0 + (x1 - x0) * (i + 1) / n, y0 + (y1 - y0) * (i + 1) / n)
            it = s.obj(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))
            poly(s, it, [(a[0], a[1], 0), (b[0], b[1], 0), (b[0], b[1], H), (a[0], a[1], H)], "url(#n)", 0)
            line(s, it, [(a[0], a[1], H), (b[0], b[1], H)], 1.4)
            pt = s.obj((a[0], a[1], 0))
            tube(s, pt, [(a[0], a[1], 0), (a[0], a[1], H + 0.6)], 2.4)
    return s.svg(title="YS-BASE の天然芝グラウンドの線画")


if __name__ == "__main__":
    for name, fn in (("hodogaya", hodogaya), ("mitsuzawa", mitsuzawa), ("ysbase", ysbase)):
        (OUT / f"stadium-{name}.svg").write_text(fn(), encoding="utf-8")
        print("wrote", OUT / f"stadium-{name}.svg")
