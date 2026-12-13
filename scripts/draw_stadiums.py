"""トップ「はじめての方へ」のスタジアムの線画（HAMA のロゴと同じ、太い墨の輪郭・白い面・右の面は墨）を描く。

    python3 scripts/draw_stadiums.py   → assets/images/stadium-hodogaya.svg / stadium-mitsuzawa.svg

立体（ピッチ・スタンド・屋根・照明塔・木）を3Dの座標で組み、斜め上から見た図に投影して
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
               f'<rect width="5" height="5" fill="{WHITE}"/><path d="M0 0V5" stroke="{INK}" stroke-width="1.6"/></pattern></defs>',
               f'<g stroke="{INK}" stroke-linejoin="round" stroke-linecap="round">']
        order = [self.ground] + [o["items"] for o in sorted(self.objects, key=lambda o: -o["depth"])]
        for items in order:
            for kind, q, fill, sw in items:
                pp = " ".join(f(v) for v in q)
                if kind == "poly":
                    out.append(f'<polygon points="{pp}" fill="{fill}" stroke-width="{sw * LINE:.2f}"/>')
                else:
                    out.append(f'<polyline points="{pp}" fill="none" stroke-width="{sw * LINE:.2f}"/>')
        out.append("</g></svg>")
        return "\n".join(out) + "\n"


def poly(scene, items, pts3, fill, sw=2.6):
    items.append(("poly", [scene.p(q) for q in pts3], fill, sw))


def line(scene, items, pts3, sw=1.1):
    items.append(("line", [scene.p(q) for q in pts3], None, sw))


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
            line(scene, items, d[0], d[1]) if d[0] != "poly" else poly(scene, items, d[1], d[2], d[3])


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


def ground(scene, x0, x1, y0, y1, thick=5):
    """敷地の台。上は白、側面は墨（浮いた模型のように見せる）。"""
    box(scene, scene.ground, x0, x1, y0, y1, -thick, 0, fills={1: INK, 2: INK, 3: INK, 4: INK}, sw=3.2)


def pitch(scene, stripes=True, band=None):
    g = scene.ground
    if band:   # ピッチの周り（三ツ沢の赤い外周）を斜線で
        bx, by = band
        poly(scene, g, [(-bx, -by, 0), (bx, -by, 0), (bx, by, 0), (-bx, by, 0)], "url(#h)", 1.6)
    poly(scene, g, [(-52.5, -34, 0), (52.5, -34, 0), (52.5, 34, 0), (-52.5, 34, 0)], WHITE, 2.4)
    if stripes:   # 芝刈りの縞
        n = 14
        for i in range(0, n, 2):
            xa, xb = -52.5 + 105 * i / n, -52.5 + 105 * (i + 1) / n
            poly(scene, g, [(xa, -34, 0), (xb, -34, 0), (xb, 34, 0), (xa, 34, 0)], MIST, 0)
    L = lambda pts, sw=1.3: line(scene, g, [(x, y, 0) for x, y in pts], sw)
    L([(-52.5, -34), (52.5, -34), (52.5, 34), (-52.5, 34), (-52.5, -34)], 1.8)
    L([(0, -34), (0, 34)])
    L([(9.15 * math.cos(t / 24 * 2 * math.pi), 9.15 * math.sin(t / 24 * 2 * math.pi)) for t in range(25)])
    for s in (-1, 1):
        x = 52.5 * s
        L([(x, -20.16), (x - 16.5 * s, -20.16), (x - 16.5 * s, 20.16), (x, 20.16)])
        L([(x, -9.16), (x - 5.5 * s, -9.16), (x - 5.5 * s, 9.16), (x, 9.16)])
        arc = [(x - s * (11 + 9.15 * math.cos(t)), 9.15 * math.sin(t)) for t in [k / 12 * 1.85 - 0.925 for k in range(13)]]
        L([q for q in arc if abs(q[0]) <= 36 + 0.01 or True][:])
        # ゴール（枠とネットの奥行き）
        it = scene.obj((x + 1 * s, 0, 0))
        gx = x + 2 * s
        line(scene, it, [(x, -3.66, 0), (x, -3.66, 2.44), (x, 3.66, 2.44), (x, 3.66, 0)], 2.0)
        line(scene, it, [(x, -3.66, 2.44), (gx, -3.66, 1.6), (gx, -3.66, 0)], 1.0)
        line(scene, it, [(x, 3.66, 2.44), (gx, 3.66, 1.6), (gx, 3.66, 0)], 1.0)
        line(scene, it, [(gx, -3.66, 1.6), (gx, 3.66, 1.6)], 1.0)


def tree(scene, x, y, r=4.5, h=6):
    it = scene.obj((x, y, 0))
    line(scene, it, [(x, y, 0), (x, y, h - r * 0.6)], 2.0)
    cx, cy, _ = scene.p((x, y, h))
    k = abs(scene.p((x + r, y, h))[0] - cx) or r
    for dx, dy, rr in ((-0.45, 0.15, 0.7), (0.45, 0.15, 0.7), (0, -0.35, 0.8)):
        pts = [(cx + k * (dx + rr * math.cos(t / 14 * 2 * math.pi)), cy + k * (dy + rr * math.sin(t / 14 * 2 * math.pi)), 0) for t in range(14)]
        it.append(("poly", pts, WHITE, 2.2))


def tree_row(scene, pts, step=7, r=4.5, h=6):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / step))
        for i in range(n):
            t = i / n
            j = ((i * 37) % 7 - 3) * 0.35
            tree(scene, x0 + (x1 - x0) * t + j, y0 + (y1 - y0) * t - j, r + (i % 3) * 0.6, h + (i % 2) * 1.5)


def floodlight(scene, x, y, h, head="disc", toward=(0, 0)):
    it = scene.obj((x, y, 0))
    box(scene, it, x - 0.7, x + 0.7, y - 0.7, y + 0.7, 0, h, sw=1.8)
    if head == "disc":   # 保土ケ谷: 円盤の照明
        r = 3.4
        top = [(x + r * math.cos(t / 20 * 2 * math.pi), y + r * math.sin(t / 20 * 2 * math.pi), h + 0.8) for t in range(20)]
        bot = [(q[0], q[1], h) for q in top]
        poly(scene, it, [scene_pt for scene_pt in bot], INK, 2.2)
        poly(scene, it, top, WHITE, 2.2)
        for k in range(0, 20, 4):
            line(scene, it, [(x, y, h + 0.8), top[k]], 0.8)
    else:                # 三ツ沢: 四角い格子の照明
        ax, ay = toward[0] - x, toward[1] - y
        m = math.hypot(ax, ay)
        px, py = -ay / m, ax / m
        w, hh = 4.2, 5.2
        ux, uy = ax / m, ay / m
        c = lambda a, b, d=0: (x + px * a + ux * d, y + py * a + uy * d, h + b)
        front = [c(-w, 0, 1.4), c(w, 0, 1.4), c(w, hh, 1.4), c(-w, hh, 1.4)]
        grid = [([c(-w + 2 * w * i / 4, 0, 1.4), c(-w + 2 * w * i / 4, hh, 1.4)], 0.9) for i in range(1, 4)]
        grid += [([c(-w, hh * i / 5, 1.4), c(w, hh * i / 5, 1.4)], 0.9) for i in range(1, 5)]
        faces = [front, [c(-w, 0), c(w, 0), c(w, hh), c(-w, hh)],
                 [c(-w, hh), c(w, hh), c(w, hh, 1.4), c(-w, hh, 1.4)], [c(-w, 0), c(w, 0), c(w, 0, 1.4), c(-w, 0, 1.4)],
                 [c(-w, 0), c(-w, hh), c(-w, hh, 1.4), c(-w, 0, 1.4)], [c(w, 0), c(w, hh), c(w, hh, 1.4), c(w, 0, 1.4)]]
        back = [([(q[0][0] - ux * 1.4, q[0][1] - uy * 1.4, q[0][2]), (q[1][0] - ux * 1.4, q[1][1] - uy * 1.4, q[1][2])], w_) for (q, w_) in [((a, b), w2) for (a, b), w2 in [(tuple(g[0]), g[1]) for g in grid]]]
        solid(scene, it, faces, {0: grid, 1: back}, {0: WHITE, 1: WHITE}, sw=2.0)


def windows(fr, a, b, v, z0, z1, n, gap=0.35):
    out = []
    step = (b - a) / n
    for i in range(n):
        u0, u1 = a + step * i + step * gap / 2, a + step * (i + 1) - step * gap / 2
        out.append(("poly", [fr(u0, v, z0), fr(u1, v, z0), fr(u1, v, z1), fr(u0, v, z1)], INK, 1.0))
    return out


# ---------------------------------------------------------------- 保土ケ谷
def hodogaya():
    """メインスタンド1つ（波打つ屋根を柱で支える）＋左端の小さなスタンド、ほかは芝生と木。円盤の照明塔。"""
    s = Scene(azimuth=24, elevation=34)
    ground(s, -82, 82, -50, 70)
    pitch(s)
    # メインスタンド（奥）
    it = s.obj((0, 46, 0))
    fr = Frame("N", 40)
    deco = {1: windows(fr, -30, 30, 0, 0.6, 3.0, 12)}
    box(s, it, -32, 32, 40, 47, 0, 4, deco=deco, fills={1: WHITE})
    rake(s, it, Frame("N", 42), 64, 9, 5.2, 10.5, rows=8, aisles=7, base=4)   # 1階の建屋の上に載る
    for x in range(-30, 31, 12):   # 屋根の柱
        box(s, it, x - 0.5, x + 0.5, 50.2, 51.2, 10.5, 14.2 + 4.2 * ((x + 37) / 74) ** 2.2 + 0.9 * math.sin((x + 37) / 74 * math.pi * 3) + 0.3, sw=1.6)
    # 波打つ屋根: 写真のとおり左は低く、右の端へ向かって反り上がる。前の縁は後ろより高い
    zr = lambda x: 14.2 + 4.2 * ((x + 37) / 74) ** 2.2 + 0.9 * math.sin((x + 37) / 74 * math.pi * 3)
    xs = [-37 + 74 * i / 30 for i in range(31)]
    F, Bk = 44.5, 54
    top = [(x, F, zr(x) + 1.4) for x in xs] + [(x, Bk, zr(x)) for x in reversed(xs)]
    poly(s, it, top, WHITE, 2.8)
    poly(s, it, [(x, F, zr(x) + 1.4) for x in xs] + [(x, F, zr(x) + 0.5) for x in reversed(xs)], INK, 2.2)
    for x in xs[3:-1:3]:   # 屋根の骨
        line(s, it, [(x, F, zr(x) + 1.4), (x, Bk, zr(x))], 1.0)
    # ピッチ脇の広告看板（奥と左右）
    it = s.obj((0, 37.5, 0))
    box(s, it, -46, 46, 37.2, 37.8, 0, 1.1, sw=1.6)
    for sx in (-1, 1):
        it = s.obj((57 * sx, 0, 0))
        box(s, it, 56.6 * sx - 0.3, 56.6 * sx + 0.3, -22, 22, 0, 1.1, sw=1.6)
    # 左端の小さなスタンド
    it = s.obj((-62, 44, 0))
    rake(s, it, Frame("N", 39, center=-62), 16, 6, 0.8, 4.5, rows=5, aisles=2)
    # 照明塔（円盤）
    for x, y in ((-70, 56), (70, 56), (-70, -48), (70, -48)):
        floodlight(s, x, y, 30, "disc")
    # 木
    tree_row(s, [(-78, 66), (78, 66)], step=8, r=4.6, h=8)
    tree_row(s, [(-78, -54), (-78, 60)], step=9, r=4.2, h=6)
    tree_row(s, [(78, -54), (78, 60)], step=9, r=4.2, h=6)
    return s.svg(title="保土ケ谷公園サッカー場の線画")


# ---------------------------------------------------------------- 三ツ沢
def mitsuzawa():
    """四方を囲むスタンド。メインスタンドは2層で中央に白い建屋、4本の格子の照明塔、ピッチの外周。"""
    s = Scene(azimuth=24, elevation=38)
    ground(s, -86, 86, -66, 78)
    pitch(s, band=(58, 41))
    # メインスタンド（奥、2層）
    it = s.obj((0, 52, 0))
    rake(s, it, Frame("N", 41), 104, 14, 1.2, 9.5, rows=12, aisles=10)
    rake(s, it, Frame("N", 54), 76, 11, 11, 19, rows=9, aisles=8, base=9.5)
    fr = Frame("N", 63)
    box(s, it, -20, 20, 63, 70, 0, 25, deco={1: windows(fr, -18, 18, 0, 20.5, 23.5, 9) + windows(fr, -18, 18, 0, 16, 19, 9)}, fills={1: WHITE})
    poly(s, it, [(-36, 56, 23), (36, 56, 23), (36, 66, 22), (-36, 66, 22)], WHITE, 2.4)   # 上層の屋根
    poly(s, it, [(-36, 56, 23), (36, 56, 23), (36, 56, 22.2), (-36, 56, 22.2)], INK, 2.0)
    for x in (-34, -12, 12, 34):
        line(s, it, [(x, 65, 19), (x, 65, 22)], 1.6)
    # バックスタンド（手前）
    it = s.obj((0, -50, 0))
    rake(s, it, Frame("S", 41), 104, 12, 1.2, 8.5, rows=10, aisles=10)
    # ゴール裏（左右）
    for side, cx in (("E", 58), ("W", 58)):
        it = s.obj(((cx + 7) * (1 if side == "E" else -1), 0, 0))
        rake(s, it, Frame(side, cx), 72, 13, 1.2, 9, rows=11, aisles=7)
    # 照明塔（格子）
    for x, y in ((-76, 60), (76, 60), (-76, -56), (76, -56)):
        floodlight(s, x, y, 38, "grid", toward=(0, 0))
    # 木
    tree_row(s, [(-82, 74), (82, 74)], step=8, r=4.4, h=7)
    tree_row(s, [(-82, -62), (-82, 70)], step=10, r=4, h=6)
    tree_row(s, [(82, -62), (82, 70)], step=10, r=4, h=6)
    return s.svg(title="ニッパツ三ツ沢球技場の線画")


if __name__ == "__main__":
    (OUT / "stadium-hodogaya.svg").write_text(hodogaya(), encoding="utf-8")
    (OUT / "stadium-mitsuzawa.svg").write_text(mitsuzawa(), encoding="utf-8")
    print("wrote", OUT / "stadium-hodogaya.svg", OUT / "stadium-mitsuzawa.svg")
