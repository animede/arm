#!/usr/bin/env python3
"""STM32MP255DAJ3 の TFBGA361 フットプリントを生成する。

標準ライブラリに 16x16mm / 0.8mm ピッチ / 19x19 の TFBGA-361 は無い
(TFBGA-361_13x13mm_Layout19x19_P0.65mm はグリッドは同じだが寸法とピッチが違う)。

図形要素とパッド寸法は ST 純正の
  Package_BGA.pretty/ST_TFBGA-436_18x18mm_Layout22x22_P0.8mm.kicad_mod
に倣う (円形パッド 0.32mm / solder_mask_margin 0.05 / シルクは body+0.11 /
コートヤードは body/2+1.0 / Fab は A1 隅を 1mm 面取り)。

ボール名は tools/data/mp255-tfbga361-balls.csv と照合して検証する。
"""
import csv
import pathlib
import sys

ROWS = "ABCDEFGHJKLMNPRTUVW"     # I O Q S を飛ばす JEDEC 慣例。19 行
NCOL = 19
PITCH = 0.8
BODY = 16.0                       # 16.0 x 16.0 mm
PAD = 0.32                        # ST 純正 0.8mm ピッチ BGA と同じ
NAME = "ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm"

HALF = BODY / 2                   # 8.0
SILK = HALF + 0.11                # 8.11
CRTYD = HALF + 1.0                # 9.0
CHAMF = 1.0                       # A1 隅の面取り
ORIGIN = -PITCH * (NCOL - 1) / 2  # -7.2

REPO = pathlib.Path(__file__).resolve().parent.parent
CSV = REPO / "tools/data/mp255-tfbga361-balls.csv"
OUT = REPO / "lib/arm-footprints.pretty" / f"{NAME}.kicad_mod"


def ball_names():
    return [f"{r}{c}" for r in ROWS for c in range(1, NCOL + 1)]


def line(x1, y1, x2, y2, layer, w):
    return (f'\t(fp_line\n\t\t(start {x1} {y1})\n\t\t(end {x2} {y2})\n'
            f'\t\t(stroke\n\t\t\t(width {w})\n\t\t\t(type solid)\n\t\t)\n'
            f'\t\t(layer "{layer}")\n\t)\n')


def build():
    o = [f'(footprint "{NAME}"\n',
         '\t(version 20260206)\n',
         '\t(generator "arm/tools/gen_tfbga361_footprint.py")\n',
         '\t(layer "F.Cu")\n',
         '\t(descr "STM32MP255DAJ3 TFBGA-361, 16.0x16.0mm, 361 Ball, 19x19 Layout, '
         '0.8mm Pitch, DS14285 Rev 5")\n',
         '\t(tags "BGA 361 0.8 STM32MP255")\n',
         '\t(solder_mask_margin 0.05)\n']
    for prop, val, at, layer in (("Reference", "U**", f"0 -{CRTYD}", "F.SilkS"),
                                 ("Value", NAME, f"0 {CRTYD}", "F.Fab")):
        o.append(f'\t(property "{prop}" "{val}"\n\t\t(at {at} 0)\n\t\t(layer "{layer}")\n'
                 '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n'
                 '\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n')
    o.append('\t(attr smd)\n')

    # シルク: A1 隅を欠いた矩形 + A1 マーカー三角
    o.append(line(-SILK, SILK, -SILK, -HALF - 0.11 + CHAMF, "F.SilkS", 0.12))
    o.append(line(-SILK + CHAMF, -SILK, SILK, -SILK, "F.SilkS", 0.12))
    o.append(line(SILK, -SILK, SILK, SILK, "F.SilkS", 0.12))
    o.append(line(SILK, SILK, -SILK, SILK, "F.SilkS", 0.12))
    o.append(f'\t(fp_poly\n\t\t(pts\n\t\t\t(xy {-SILK} {-SILK})\n'
             f'\t\t\t(xy {-SILK - 0.5} {-SILK})\n\t\t\t(xy {-SILK} {-SILK - 0.5})\n\t\t)\n'
             '\t\t(stroke\n\t\t\t(width 0.12)\n\t\t\t(type solid)\n\t\t)\n'
             '\t\t(fill yes)\n\t\t(layer "F.SilkS")\n\t)\n')

    # コートヤード
    o.append(f'\t(fp_rect\n\t\t(start {-CRTYD} {-CRTYD})\n\t\t(end {CRTYD} {CRTYD})\n'
             '\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type solid)\n\t\t)\n'
             '\t\t(fill no)\n\t\t(layer "F.CrtYd")\n\t)\n')

    # Fab: 実寸の本体外形。A1 隅を面取り
    o.append(line(-HALF, -HALF + CHAMF, -HALF + CHAMF, -HALF, "F.Fab", 0.1))
    o.append(line(-HALF, HALF, -HALF, -HALF + CHAMF, "F.Fab", 0.1))
    o.append(line(-HALF + CHAMF, -HALF, HALF, -HALF, "F.Fab", 0.1))
    o.append(line(HALF, -HALF, HALF, HALF, "F.Fab", 0.1))
    o.append(line(HALF, HALF, -HALF, HALF, "F.Fab", 0.1))
    o.append('\t(fp_text user "${REFERENCE}"\n\t\t(at 0 0 0)\n\t\t(layer "F.Fab")\n'
             '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n'
             '\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n')

    # パッド
    for ri, r in enumerate(ROWS):
        y = round(ORIGIN + ri * PITCH, 3)
        for c in range(1, NCOL + 1):
            x = round(ORIGIN + (c - 1) * PITCH, 3)
            o.append(f'\t(pad "{r}{c}" smd circle\n\t\t(at {x} {y})\n'
                     f'\t\t(size {PAD} {PAD})\n\t\t(property pad_prop_bga)\n'
                     '\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t)\n')
    o.append(')\n')
    return "".join(o)


def main():
    want = ball_names()
    have = [r["ball"] for r in csv.DictReader(
        l for l in CSV.open(encoding="utf-8") if not l.startswith("#"))]
    if sorted(want) != sorted(have):
        print(f"NG: ボール名が CSV と一致しない "
              f"(生成 {len(want)} / CSV {len(have)})", file=sys.stderr)
        print(f"  生成のみ: {sorted(set(want) - set(have))[:10]}", file=sys.stderr)
        print(f"  CSV のみ: {sorted(set(have) - set(want))[:10]}", file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(), encoding="utf-8")
    print(f"生成: {OUT.relative_to(REPO)}")
    print(f"  パッド {len(want)} 個 / 本体 {BODY}x{BODY}mm / ピッチ {PITCH}mm")
    print(f"  A1 = ({ORIGIN}, {ORIGIN})  最終ボール {ROWS[-1]}{NCOL} = "
          f"({round(ORIGIN + PITCH * (NCOL - 1), 3)}, "
          f"{round(ORIGIN + PITCH * (len(ROWS) - 1), 3)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
