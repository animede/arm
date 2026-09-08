#!/usr/bin/env python3
"""基板の一部を SVG に描いて目視で確かめる（読み取り専用）。

**「同じ絵を見て話す」ための道具。** 座標だけでやり取りすると、KiCad 側の
表示原点（配置原点・ドリル原点・グリッド原点）の設定次第で数字が食い違う。
これは**基板ファイルの絶対座標**で描くので、突き合わせの基準になる。

ネット名を色分けして描き、指定ネットだけ強調できる。

使い方:
    python3 tools/plot_area.py --center 65.8 34.0 --size 5 --net DDR_DQ7
    python3 tools/plot_area.py --center 65.8 34.0 --size 5 -o /tmp/area.svg
"""

import argparse
import pathlib
import sys

import pcbnew

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

LAYER_COLOR = {
    "F.Cu": "#c83c3c", "In1.Cu": "#7f7f2f", "In2.Cu": "#3c8ec8",
    "In3.Cu": "#2fa02f", "In4.Cu": "#a05fa0", "B.Cu": "#3c3cc8",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--center", nargs=2, type=float, required=True,
                    metavar=("X", "Y"), help="中心の絶対座標 [mm]")
    ap.add_argument("--size", type=float, default=5.0, help="一辺 [mm]")
    ap.add_argument("--net", action="append", default=[], help="強調するネット")
    ap.add_argument("-o", "--out", default="/tmp/area.svg")
    a = ap.parse_args()

    cx, cy = a.center
    h = a.size / 2
    x0, y0, x1, y1 = cx - h, cy - h, cx + h, cy + h
    S = 800 / a.size          # mm -> px

    def X(v):
        return (v - x0) * S

    def Y(v):
        return (v - y0) * S

    b = pcbnew.LoadBoard(str(PCB))
    hot = set(a.net)
    png = a.out.endswith(".png")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="840" '
           f'viewBox="0 0 800 840"><rect width="800" height="840" fill="#101418"/>']

    def inside(x, y, m=1.0):
        return x0 - m <= x <= x1 + m and y0 - m <= y <= y1 + m

    # --- 読みを先に済ませる ---
    tracks, vias, pads = [], [], []
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            vias.append((p.x / 1e6, p.y / 1e6,
                         t.GetWidth(pcbnew.F_Cu) / 2e6, t.GetNetname()))
        else:
            s, e = t.GetStart(), t.GetEnd()
            tracks.append((s.x / 1e6, s.y / 1e6, e.x / 1e6, e.y / 1e6,
                           t.GetWidth() / 1e6, t.GetLayerName(), t.GetNetname()))
    for f in b.GetFootprints():
        for p in f.Pads():
            c = p.GetPosition()
            pads.append((c.x / 1e6, c.y / 1e6,
                         max(p.GetSizeX(), p.GetSizeY()) / 2e6,
                         p.GetNetname(), f.GetReference(), p.GetPadName()))

    for px, py, r, net, ref, name in pads:
        if not inside(px, py):
            continue
        on = net in hot
        out.append(f'<circle cx="{X(px):.1f}" cy="{Y(py):.1f}" r="{r*S:.1f}" '
                   f'fill="#e0b050" stroke="{"#fff" if on else "none"}" '
                   f'stroke-width="{2 if on else 0}"/>')
        out.append(f'<text x="{X(px):.1f}" y="{Y(py)-r*S-3:.1f}" fill="#e0e0e0" '
                   f'font-size="11" text-anchor="middle">{ref}.{name}</text>')

    for sx, sy, ex, ey, w, layer, net in tracks:
        if not (inside(sx, sy) or inside(ex, ey)):
            continue
        on = net in hot
        out.append(f'<line x1="{X(sx):.1f}" y1="{Y(sy):.1f}" '
                   f'x2="{X(ex):.1f}" y2="{Y(ey):.1f}" '
                   f'stroke="{LAYER_COLOR.get(layer, "#888")}" '
                   f'stroke-width="{max(w*S,1.5):.1f}" '
                   f'opacity="{1.0 if on else 0.45}" stroke-linecap="round"/>')
        if on:
            mx, my = (sx + ex) / 2, (sy + ey) / 2
            out.append(f'<text x="{X(mx):.1f}" y="{Y(my)-4:.1f}" fill="#fff" '
                       f'font-size="10" text-anchor="middle">{layer}</text>')

    for vx, vy, r, net in vias:
        if not inside(vx, vy):
            continue
        on = net in hot
        out.append(f'<circle cx="{X(vx):.1f}" cy="{Y(vy):.1f}" r="{r*S:.1f}" '
                   f'fill="none" stroke="{"#fff" if on else "#909090"}" '
                   f'stroke-width="{3 if on else 1.5}"/>')
        out.append(f'<text x="{X(vx):.1f}" y="{Y(vy)+r*S+11:.1f}" '
                   f'fill="{"#fff" if on else "#909090"}" font-size="10" '
                   f'text-anchor="middle">{net}</text>')

    out.append(f'<text x="8" y="820" fill="#c0c0c0" font-size="14">'
               f'絶対座標 x {x0:.2f}..{x1:.2f} / y {y0:.2f}..{y1:.2f} mm'
               f'  — 強調: {" ".join(hot) or "なし"}</text>')
    out.append("</svg>")
    if not png:
        pathlib.Path(a.out).write_text("\n".join(out), encoding="utf-8")
        print(f"出力: {a.out}")
        return 0

    # --- PNG は PIL で描き直す（SVG 変換器が無い環境向け） ---
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (800, 840), "#101418")
    d = ImageDraw.Draw(img)
    for sx, sy, ex, ey, w, layer, net in tracks:
        if not (inside(sx, sy) or inside(ex, ey)):
            continue
        col = LAYER_COLOR.get(layer, "#888888")
        if net not in hot:
            col = "#" + "".join(f"{int(int(col[i:i+2],16)*0.45):02x}"
                                for i in (1, 3, 5))
        d.line([X(sx), Y(sy), X(ex), Y(ey)], fill=col,
               width=max(int(w * S), 2))
    for px, py, r, net, ref, name in pads:
        if not inside(px, py):
            continue
        d.ellipse([X(px)-r*S, Y(py)-r*S, X(px)+r*S, Y(py)+r*S],
                  fill="#e0b050",
                  outline="#ffffff" if net in hot else None, width=2)
        d.text((X(px)-14, Y(py)-r*S-13), f"{ref}.{name}", fill="#e0e0e0")
    for vx, vy, r, net in vias:
        if not inside(vx, vy):
            continue
        on = net in hot
        d.ellipse([X(vx)-r*S, Y(vy)-r*S, X(vx)+r*S, Y(vy)+r*S],
                  outline="#ffffff" if on else "#909090", width=3 if on else 2)
        d.text((X(vx)-30, Y(vy)+r*S+2), net,
               fill="#ffffff" if on else "#909090")
    # PIL の既定フォントは日本語を描けない（豆腐になる）ので ASCII で書く
    d.text((8, 812), f"board abs coords  x {x0:.2f}..{x1:.2f} / "
                     f"y {y0:.2f}..{y1:.2f} mm   highlight: "
                     f"{' '.join(hot) or '-'}", fill="#c0c0c0")
    img.save(a.out)
    print(f"出力: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
