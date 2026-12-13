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
               '<pattern id="n" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
               f'<path d="M0 0V4M0 0H4" stroke="{INK}" stroke-width=".55" fill="none"/></pattern></defs>',   # ネット（透ける）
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
    box(scene, scene.ground, x0, x1, y0, y1, -thick, 0, fills={1: INK, 2: INK, 3: INK, 4: INK}, sw=2.6)


def pitch(scene, cx=0.0, cy=0.0, L=105.0, Wd=68.0, stripes=True, band=None):
    """ピッチ（芝刈りの縞・ライン・ゴール・コーナーフラッグ）。band はピッチの外周（三ツ沢の赤い帯）を斜線で。"""
    g = scene.ground
    hx, hy = L / 2, Wd / 2
    Q = lambda x0, x1, y0, y1: [(cx + x0, cy + y0, 0), (cx + x1, cy + y0, 0), (cx + x1, cy + y1, 0), (cx + x0, cy + y1, 0)]
    if band:
        bx, by = band
        poly(scene, g, Q(-bx, bx, -by, by), "url(#h)", 1.6)
        poly(scene, g, Q(-hx - 3, hx + 3, -hy - 3, hy + 3), WHITE, 1.2)
    if stripes:   # 芝刈りの縞
        n = 14
        for i in range(0, n, 2):
            xa, xb = -hx + L * i / n, -hx + L * (i + 1) / n
            poly(scene, g, Q(xa, xb, -hy, hy), MIST, 0)
    M = lambda pts, sw=1.3: line(scene, g, [(cx + x, cy + y, 0) for x, y in pts], sw)
    M([(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy), (-hx, -hy)], 1.8)
    M([(0, -hy), (0, hy)])
    M([(9.15 * math.cos(t / 28 * 2 * math.pi), 9.15 * math.sin(t / 28 * 2 * math.pi)) for t in range(29)])
    M([(0.3 * math.cos(t / 6 * 2 * math.pi), 0.3 * math.sin(t / 6 * 2 * math.pi)) for t in range(7)], 1.6)
    for s in (-1, 1):
        x = hx * s
        M([(x, -20.16), (x - 16.5 * s, -20.16), (x - 16.5 * s, 20.16), (x, 20.16)])
        M([(x, -9.16), (x - 5.5 * s, -9.16), (x - 5.5 * s, 9.16), (x, 9.16)])
        M([(x - s * (11 + 9.15 * math.cos(t)), 9.15 * math.sin(t)) for t in [k / 12 * 1.85 - 0.925 for k in range(13)]])
        M([(x - 11 * s, 0), (x - 11 * s + 0.01, 0)], 2.4)                  # ペナルティマーク
        for y in (-hy, hy):                                               # コーナーアーク
            M([(x - s * math.cos(t), y - (1 if y > 0 else -1) * math.sin(t)) for t in [k / 6 * math.pi / 2 for k in range(7)]])
            corner_flag(scene, cx + x, cy + y)
        goal(scene, cx + x, cy, s)


def goal(scene, x, cy, s, w=3.66, h=2.44, d=2.2):
    """ゴール: 白い枠（輪郭つき）と、透けるネット（上・奥・左右）。s は外向き（+1 なら +x 側のゴール）。"""
    it = scene.obj((x + s * 1.2, cy, 0))
    gx, hb = x + d * s, h * 0.72
    for q in ([(x, cy - w, h), (x, cy + w, h), (gx, cy + w, hb), (gx, cy - w, hb)],
              [(gx, cy - w, 0), (gx, cy + w, 0), (gx, cy + w, hb), (gx, cy - w, hb)],
              [(x, cy - w, 0), (gx, cy - w, 0), (gx, cy - w, hb), (x, cy - w, h)],
              [(x, cy + w, 0), (gx, cy + w, 0), (gx, cy + w, hb), (x, cy + w, h)]):
        poly(scene, it, q, "url(#n)", 0.5)
    line(scene, it, [(gx, cy - w, 0), (gx, cy - w, hb), (gx, cy + w, hb), (gx, cy + w, 0)], 0.8)
    tube(scene, it, [(x, cy - w, 0), (x, cy - w, h), (x, cy + w, h), (x, cy + w, 0)], 2.6)


def corner_flag(scene, x, y):
    it = scene.obj((x, y, 0))
    line(scene, it, [(x, y, 0), (x, y, 1.6)], 1.0)
    poly(scene, it, [(x, y, 1.6), (x, y, 1.15), (x + (0.9 if x > 0 else -0.9), y, 1.4)], INK, 0.6)


def rake_plus(scene, items, fr, L, D, zf, zb, rows=10, aisles=6, base=0.0, u0=None, voms=0, rail=True):
    """rake に、通路の途中の出入口（墨の四角）と、最前列の手すりを足したもの。"""
    rake(scene, items, fr, L, D, zf, zb, rows, aisles, base, u0)
    a = -L / 2 if u0 is None else u0
    P = lambda u, v, z: fr(u, v, z)
    zt = lambda v: zf + (zb - zf) * v / D
    if voms:
        step = L / aisles
        for k in range(voms):
            u = a + step * (round((k + 0.5) * aisles / voms - 0.5) + 0.5)   # 通路と通路の間の真ん中
            v0, v1 = D * 0.42, D * 0.62
            w = min(1.6, step * 0.22)
            items.append(("poly", [scene.p(P(u - w, v0, zt(v0) + 0.05)), scene.p(P(u + w, v0, zt(v0) + 0.05)),
                                   scene.p(P(u + w, v1, zt(v1) + 0.05)), scene.p(P(u - w, v1, zt(v1) + 0.05))], INK, 1.0))
    if rail:
        line(scene, items, [P(a, 0, zf + 1.1), P(a + L, 0, zf + 1.1)], 1.0)
        n = max(2, int(L / 4))
        for i in range(n + 1):
            u = a + L * i / n
            line(scene, items, [P(u, 0, zf), P(u, 0, zf + 1.1)], 0.6)


def berm(scene, items, fr, L, D1, D2, D3, h, rows=4):
    """芝生の土手（観客が座る斜面）。内側の斜面・上の平ら・外側の斜面。"""
    a, b = -L / 2, L / 2
    P = fr
    faces = [
        [P(a, 0, 0), P(b, 0, 0), P(b, D1, h), P(a, D1, h)],
        [P(a, D1, h), P(b, D1, h), P(b, D2, h), P(a, D2, h)],
        [P(a, D2, h), P(b, D2, h), P(b, D3, 0), P(a, D3, 0)],
        [P(a, 0, 0), P(a, D1, h), P(a, D2, h), P(a, D3, 0)],
        [P(b, 0, 0), P(b, D1, h), P(b, D2, h), P(b, D3, 0)],
        [P(a, 0, 0), P(b, 0, 0), P(b, D3, 0), P(a, D3, 0)],
    ]
    deco = [([P(a, D1 * t, h * t), P(b, D1 * t, h * t)], 0.6) for t in [i / rows for i in range(1, rows)]]
    solid(scene, items, faces, {0: deco}, {0: WHITE, 1: WHITE, 2: WHITE})


def bench(scene, x0, x1, y0, y1, open_side="S"):
    """ベンチ（ダッグアウト）。ピッチ側が開いていて、中は墨。"""
    it = scene.obj(((x0 + x1) / 2, (y0 + y1) / 2, 0))
    box(scene, it, x0, x1, y0, y1, 0, 2.2, fills={1: INK} if open_side == "S" else {2: INK}, sw=1.8)


def floodlight(scene, x, y, h, toward=(0, 0)):
    """三ツ沢の照明塔: 細い塔の上に、ピッチへ向いた四角い格子の照明。"""
    it = scene.obj((x, y, 0))
    box(scene, it, x - 0.7, x + 0.7, y - 0.7, y + 0.7, 0, h, sw=1.8)
    for z in range(6, int(h) - 2, 6):   # 塔の踊り場
        line(scene, it, [(x - 1.1, y - 1.1, z), (x + 1.1, y - 1.1, z), (x + 1.1, y + 1.1, z)], 0.8)
    ax, ay = toward[0] - x, toward[1] - y
    m = math.hypot(ax, ay)
    px, py, ux, uy = -ay / m, ax / m, ax / m, ay / m
    w, hh, dd = 4.2, 5.2, 1.4
    c = lambda a, b, d=0: (x + px * a + ux * d, y + py * a + uy * d, h + b)
    grid = [([c(-w + 2 * w * i / 4, 0, dd), c(-w + 2 * w * i / 4, hh, dd)], 0.9) for i in range(1, 4)]
    grid += [([c(-w, hh * i / 5, dd), c(w, hh * i / 5, dd)], 0.9) for i in range(1, 5)]
    back = [([c(-w + 2 * w * i / 4, 0), c(-w + 2 * w * i / 4, hh)], 0.9) for i in range(1, 4)]
    back += [([c(-w, hh * i / 5), c(w, hh * i / 5)], 0.9) for i in range(1, 5)]
    faces = [[c(-w, 0, dd), c(w, 0, dd), c(w, hh, dd), c(-w, hh, dd)], [c(-w, 0), c(w, 0), c(w, hh), c(-w, hh)],
             [c(-w, hh), c(w, hh), c(w, hh, dd), c(-w, hh, dd)], [c(-w, 0), c(w, 0), c(w, 0, dd), c(-w, 0, dd)],
             [c(-w, 0), c(-w, hh), c(-w, hh, dd), c(-w, 0, dd)], [c(w, 0), c(w, hh), c(w, hh, dd), c(w, 0, dd)]]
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
    """メインスタンド1つ（1階の建屋の上に座席、波打つ屋根を柱で支える）＋左端の小さなスタンド。
    ほかの3方は芝生の土手。照明塔は描かない（利用者の指定 2026-12-14）。"""
    s = Scene(azimuth=24, elevation=34)
    ground(s, -80, 80, -58, 60)
    pitch(s)
    # メインスタンド（奥）
    it = s.obj((0, 46, 0))
    fr = Frame("N", 40)
    deco = {1: windows(fr, -30, 30, 0, 0.6, 3.0, 12)}
    box(s, it, -32, 32, 40, 47, 0, 4, deco=deco, fills={1: WHITE})
    for u0 in (-35, 32):   # 両端の階段
        rake(s, it, Frame("N", 42), 3, 9, 0.3, 10.5, rows=14, aisles=1, u0=u0)
    rake_plus(s, it, Frame("N", 42), 64, 9, 5.2, 10.5, rows=8, aisles=7, base=4, voms=3)   # 1階の建屋の上に載る
    zr = lambda x: 14.2 + 4.2 * ((x + 37) / 74) ** 2.2 + 0.9 * math.sin((x + 37) / 74 * math.pi * 3)
    for x in range(-30, 31, 12):   # 屋根の柱
        box(s, it, x - 0.5, x + 0.5, 50.2, 51.2, 10.5, zr(x) + 0.3, sw=1.6)
    # 波打つ屋根: 写真のとおり左は低く、右の端へ向かって反り上がる。前の縁は後ろより高い
    xs = [-37 + 74 * i / 30 for i in range(31)]
    F, Bk = 44.5, 54
    poly(s, it, [(x, F, zr(x) + 1.4) for x in xs] + [(x, Bk, zr(x)) for x in reversed(xs)], WHITE, 2.8)
    poly(s, it, [(x, F, zr(x) + 1.4) for x in xs] + [(x, F, zr(x) + 0.5) for x in reversed(xs)], INK, 2.2)
    for x in xs[3:-1:3]:   # 屋根の骨
        line(s, it, [(x, F, zr(x) + 1.4), (x, Bk, zr(x))], 1.0)
    line(s, it, [(x, (F + Bk) / 2, zr(x) + 0.7) for x in xs], 0.7)
    # ピッチ脇の広告看板（奥と左右）とベンチ
    it = s.obj((0, 37.5, 0))
    box(s, it, -46, 46, 37.2, 37.8, 0, 1.1, fills={1: WHITE, 2: WHITE, 3: WHITE, 4: WHITE}, sw=1.6)
    for sx in (-1, 1):
        it = s.obj((57 * sx, 0, 0))
        box(s, it, 56.6 * sx - 0.3, 56.6 * sx + 0.3, -22, 22, 0, 1.1, fills={1: WHITE, 2: WHITE, 3: WHITE, 4: WHITE}, sw=1.6)
        bench(s, sx * 4, sx * 11, 35.2, 36.8)
    # 左端の小さなスタンド
    it = s.obj((-64, 44, 0))
    rake_plus(s, it, Frame("N", 40, center=-64), 16, 6, 0.8, 4.5, rows=5, aisles=2)
    # 3方の芝生の土手（芝生席）
    it = s.obj((0, -48, 0))
    berm(s, it, Frame("S", 42), 150, 6, 9, 13, 2.8)
    for side in ("E", "W"):
        it = s.obj((68 if side == "E" else -68, 0, 0))
        berm(s, it, Frame(side, 62), 76, 5, 8, 12, 2.8)
    return s.svg(title="保土ケ谷公園サッカー場の線画")


# ---------------------------------------------------------------- 三ツ沢
def mitsuzawa():
    """四方を囲むスタンド。メインスタンドは2層で中央に白い建屋と屋根、4本の格子の照明塔、ピッチの外周。"""
    s = Scene(azimuth=24, elevation=38)
    ground(s, -82, 82, -62, 74)
    pitch(s, band=(58, 41))
    # メインスタンド（奥、2層）
    it = s.obj((0, 52, 0))
    rake_plus(s, it, Frame("N", 41), 104, 14, 1.2, 9.5, rows=12, aisles=10, voms=5)
    rake_plus(s, it, Frame("N", 54), 76, 11, 11, 19, rows=9, aisles=8, base=9.5, voms=0)
    fr = Frame("N", 63)
    box(s, it, -20, 20, 63, 70, 0, 25, deco={1: windows(fr, -18, 18, 0, 20.5, 23.5, 9) + windows(fr, -18, 18, 0, 16, 19, 9)}, fills={1: WHITE})
    poly(s, it, [(-36, 56, 23), (36, 56, 23), (36, 66, 22), (-36, 66, 22)], WHITE, 2.4)   # 上層の屋根
    poly(s, it, [(-36, 56, 23), (36, 56, 23), (36, 56, 22.2), (-36, 56, 22.2)], INK, 2.0)
    for x in range(-33, 34, 6):
        line(s, it, [(x, 56, 23), (x, 66, 22)], 0.7)
    for x in (-34, -12, 12, 34):
        line(s, it, [(x, 65, 19), (x, 65, 22)], 1.6)
    for sx in (-1, 1):
        bench(s, sx * 4, sx * 11, 38.4, 40.4)
    # バックスタンド（手前）
    it = s.obj((0, -50, 0))
    rake_plus(s, it, Frame("S", 41), 104, 12, 1.2, 8.5, rows=10, aisles=10, voms=5)
    # ゴール裏（左右）
    for side, cx in (("E", 58), ("W", 58)):
        it = s.obj(((cx + 7) * (1 if side == "E" else -1), 0, 0))
        rake_plus(s, it, Frame(side, cx), 72, 13, 1.2, 9, rows=11, aisles=7, voms=3)
    # 照明塔（格子）
    for x, y in ((-76, 60), (76, 60), (-76, -56), (76, -56)):
        floodlight(s, x, y, 38, toward=(0, 0))
    return s.svg(title="ニッパツ三ツ沢球技場の線画")


# ---------------------------------------------------------------- YS-BASE
def pole(scene, x, y, h):
    it = scene.obj((x, y, 0))
    tube(scene, it, [(x, y, 0), (x, y, h)], 2.2)


def ysbase():
    """天然芝のピッチ1面を、高い球止めネット（柱・上下のワイヤー・外へ張る控えのワイヤー）が囲む。
    内側に低い白い柵、横に予備のゴール、角にプレハブの事務所。利用者が渡した写真（2026-12-14）に合わせた。"""
    s = Scene(azimuth=24, elevation=36)
    X, Y, H = 64, 45, 13          # ネットの位置と高さ
    ground(s, -72, 72, -52, 58)
    pitch(s)
    # 低い白い柵（ピッチの周り）
    fx, fy = 59, 40
    for (x0, y0), (x1, y1) in (((-fx, -fy), (fx, -fy)), ((fx, -fy), (fx, fy)), ((fx, fy), (-fx, fy)), ((-fx, fy), (-fx, -fy))):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / 6))
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            a = (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0)
            b = (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)
            it = s.obj(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))
            tube(s, it, [(a[0], a[1], 0), (a[0], a[1], 1.1), (b[0], b[1], 1.1)], 1.6)
            line(s, it, [(a[0], a[1], 0.55), (b[0], b[1], 0.55)], 0.7)
    # 予備のゴール（左のネット際に並べて置いてある）
    for yy in (-24, 24):
        goal(s, -61.5, yy, 1)
    # 球止めネット: 柱を約11mおきに立て、柱の間にネットを張る
    corners = [(-X, -Y), (X, -Y), (X, Y), (-X, Y), (-X, -Y)]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / 11))
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            a = (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0)
            b = (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)
            it = s.obj(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))
            poly(s, it, [(a[0], a[1], 0), (b[0], b[1], 0), (b[0], b[1], H), (a[0], a[1], H)], "url(#n)", 0)
            for z, w in ((H, 1.2), (H * 0.55, 0.8), (0.2, 0.8)):
                line(s, it, [(a[0], a[1], z), (b[0], b[1], z)], w)
            pole(s, a[0], a[1], H + 0.6)
            if i % 2 == 0:   # 外へ張る控えのワイヤー
                ox = 0 if x0 != x1 else (5 if x0 > 0 else -5)
                oy = 0 if y0 != y1 else (5 if y0 > 0 else -5)
                it2 = s.obj((a[0] + ox, a[1] + oy, 0))
                line(s, it2, [(a[0], a[1], H), (a[0] + ox, a[1] + oy, 0)], 0.7)
    # プレハブの事務所（左奥、ネットの外）
    it = s.obj((-46, 51, 0))
    box(s, it, -56, -36, 48, 54, 0, 3.2, deco={1: windows(Frame("N", 48), -55, -37, 0, 1.3, 2.3, 5, gap=0.55)}, fills={1: WHITE})
    poly(s, it, [(-56.4, 47.6, 3.2), (-35.6, 47.6, 3.2), (-35.6, 47.6, 3.6), (-56.4, 47.6, 3.6)], INK, 1.4)
    return s.svg(title="YS-BASE の天然芝グラウンドの線画")


if __name__ == "__main__":
    for name, fn in (("hodogaya", hodogaya), ("mitsuzawa", mitsuzawa), ("ysbase", ysbase)):
        (OUT / f"stadium-{name}.svg").write_text(fn(), encoding="utf-8")
        print("wrote", OUT / f"stadium-{name}.svg")
