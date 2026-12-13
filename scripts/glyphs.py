"""ロゴの O に入れるボール（assets/images/ball.svg）を書き出す。

    python3 scripts/glyphs.py assets/images

寸法は黄金比 φ で決める（docs/design.md「ロゴ」）。CSS の mask に使うので、塗る所だけを不透明にする。
外周の輪・中央の五角形・5本の縫い目・外周で切れる5つの五角形、の4要素だけにする
（線を増やすと小さい表示で潰れて、花や星に見える）。
"""
import math
import sys
from pathlib import Path

PHI = (1 + 5 ** 0.5) / 2
R = 46.0                 # 外周の輪の中心線（viewBox 100 の中で、太さの半分を残す）
RING = R / PHI ** 5      # 輪の太さ ≒ 4.15
INNER = R                # 模様を切る円（輪の中心線。輪と重ねて隙間を出さない）
PENT = R / PHI ** 2      # 中央の五角形の外接半径 ≒ 17.6
EDGE = R / PHI           # 縫い目の終わり（外側の五角形の内側の頂点）≒ 28.4
SEAM = RING * 0.8        # 縫い目の太さ


def point(r, deg, cx=50.0, cy=50.0):
    a = math.radians(deg)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def pts(poly):
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in poly)


def main(out: Path) -> None:
    centre = [point(PENT, -90 + 72 * k) for k in range(5)]
    seams, outer = [], []
    for k in range(5):
        th = -90 + 72 * k
        tip = point(EDGE, th)                       # 外側の五角形の、中心を向いた頂点
        size = PENT                                 # 中央と同じ大きさ
        cx, cy = point(EDGE + size, th)             # その五角形の中心（外周の外側に出る＝輪で切れる）
        outer.append([point(size, th + 180 + 72 * j, cx, cy) for j in range(5)])
        a = centre[k]
        seams.append(f"M{a[0]:.2f} {a[1]:.2f}L{tip[0]:.2f} {tip[1]:.2f}")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<!-- BLUE COURT のロゴの O。scripts/glyphs.py が書き出す（手で直さない）。 -->'
        f'<clipPath id="c"><circle cx="50" cy="50" r="{INNER:.2f}"/></clipPath>'
        f'<circle cx="50" cy="50" r="{R}" fill="none" stroke="#000" stroke-width="{RING:.2f}"/>'
        f'<polygon points="{pts(centre)}"/>'
        f'<g clip-path="url(#c)">{"".join(f"<polygon points=\"{pts(p)}\"/>" for p in outer)}</g>'
        f'<path d="{"".join(seams)}" stroke="#000" stroke-width="{SEAM:.2f}" stroke-linecap="round"/>'
        '</svg>\n')
    (out / "ball.svg").write_text(svg)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "assets/images"))
