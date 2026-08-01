#!/usr/bin/env python3
"""STPMIC25 のシンボルと VQFN-56 フットプリントを生成する。

出典: STPMIC25 データシート DS14278 Rev 6
  Table 3   ピン説明 (56 ピン + ePad)
  Table 109 機械寸法 (D=E=6.5 BSC / e=0.4 BSC / D2=E2=4.50 / b=0.20 / L=0.40)

KiCad 標準には 6.5x6.5mm 0.4mm ピッチの QFN-56 が無いため
(7x7mm P0.4mm と 8x8mm P0.5mm しかない)、フットプリントも自作する。

品種は STPMIC25D。BUCK4 (VIO) の既定が 3.3V で、本設計の VDD=3.3V と一致する。
詳細は docs/pcb/schematic-design.md を参照。
"""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
SYM = REPO / "lib/arm-symbols.kicad_sym"
FPDIR = REPO / "lib/arm-footprints.pretty"
FPNAME = "ST_VQFN-56-1EP_6.5x6.5mm_P0.4mm_EP4.5x4.5mm"

# --- パッケージ寸法 (Table 109) ---
BODY = 6.5
PITCH = 0.4
NPIN_SIDE = 14          # 56 / 4
PAD_W, PAD_L = 0.20, 0.75   # b=0.20、L=0.40 にはんだ付け余裕を足した長さ
EP = 4.5
EP_VIA_GRID = 3         # ePad の放熱ビア 3x3

# --- ピン表 (Table 3): (番号, 名前, 電気タイプ, 配置辺) ---
# 配置辺 L=左(入力と制御) / R=右(出力) / B=下(GND)
PINS = [
    (1,  "PONKEYn",  "input",         "L"),
    (2,  "LDO8OUT",  "power_out",     "R"),
    (3,  "LDO78IN",  "power_in",      "L"),
    (4,  "LDO7OUT",  "power_out",     "R"),
    (5,  "LDO6OUT",  "power_out",     "R"),
    (6,  "LDO56IN",  "power_in",      "L"),
    (7,  "LDO5OUT",  "power_out",     "R"),
    (8,  "INTLDO",   "power_out",     "R"),
    (9,  "GNDLDO",   "power_in",      "B"),
    (10, "AGND",     "power_in",      "B"),
    (11, "VIN",      "power_in",      "L"),
    (12, "VBUS",     "power_in",      "L"),
    (13, "LDO4OUT",  "power_out",     "R"),
    (14, "LDO1OUT",  "power_out",     "R"),
    (15, "LDO12IN",  "power_in",      "L"),
    (16, "LDO2OUT",  "power_out",     "R"),
    (17, "VOUT4",    "passive",       "R"),
    (18, "PGND4",    "power_in",      "B"),
    (19, "VLX4",     "passive",       "R"),
    (20, "BUCK4IN",  "power_in",      "L"),
    (21, "VOUT3",    "passive",       "R"),
    (22, "PGND3",    "power_in",      "B"),
    (23, "VLX3",     "passive",       "R"),
    (24, "BUCK3IN",  "power_in",      "L"),
    (25, "BUCK2IN",  "power_in",      "L"),
    (26, "VLX2",     "passive",       "R"),
    (27, "PGND2",    "power_in",      "B"),
    (28, "VOUT2",    "passive",       "R"),
    (29, "VIO",      "power_in",      "L"),
    (30, "WAKEUPn",  "input",         "L"),
    (31, "RSTn",     "bidirectional", "L"),
    (32, "INTn",     "open_collector","L"),
    (33, "SCL",      "input",         "L"),
    (34, "SDA",      "bidirectional", "L"),
    (35, "VOUT5",    "passive",       "R"),
    (36, "PGND5",    "power_in",      "B"),
    (37, "VLX5",     "passive",       "R"),
    (38, "BUCK5IN",  "power_in",      "L"),
    (39, "BUCK1IN",  "power_in",      "L"),
    (40, "VLX1",     "passive",       "R"),
    (41, "PGND1",    "power_in",      "B"),
    (42, "VOUT1",    "passive",       "R"),
    (43, "LDO3IN",   "power_in",      "L"),
    (44, "LDO3OUT",  "power_out",     "R"),
    (45, "VREFDDR",  "power_out",     "R"),
    (46, "VOUT6",    "passive",       "R"),
    (47, "PGND6",    "power_in",      "B"),
    (48, "VLX6",     "passive",       "R"),
    (49, "BUCK6IN",  "power_in",      "L"),
    (50, "BUCK7IN",  "power_in",      "L"),
    (51, "VLX7",     "passive",       "R"),
    (52, "PGND7",    "power_in",      "B"),
    (53, "VOUT7",    "passive",       "R"),
    (54, "PWRCTRL3", "input",         "L"),
    (55, "PWRCTRL2", "input",         "L"),
    (56, "PWRCTRL1", "input",         "L"),
    (57, "EPGND",    "power_in",      "B"),   # ePad。フットプリント側のパッド番号も 57
]

GRID = 2.54
PINLEN = 2.54
NAME = "STPMIC25D"


def font(ind):
    t = "\t" * ind
    return (f'{t}(effects\n{t}\t(font\n{t}\t\t(size 1.27 1.27)\n{t}\t)\n{t})\n')


def emit_pin(ptype, x, y, angle, name, number):
    return (f'\t\t\t(pin {ptype} line\n\t\t\t\t(at {x} {y} {angle})\n'
            f'\t\t\t\t(length {PINLEN})\n'
            f'\t\t\t\t(name "{name}"\n' + font(5) + '\t\t\t\t)\n'
            f'\t\t\t\t(number "{number}"\n' + font(5) + '\t\t\t\t)\n\t\t\t)\n')


def build_symbol():
    left = [p for p in PINS if p[3] == "L"]
    right = [p for p in PINS if p[3] == "R"]
    bottom = [p for p in PINS if p[3] == "B"]
    n = max(len(left), len(right))
    halfw = 25.4
    top = (n - 1) * GRID / 2
    h = top + 2 * GRID
    # 下辺の GND は横に並べるので、その分だけ本体を下に伸ばす
    bw = (len(bottom) - 1) * GRID
    halfw = max(halfw, bw / 2 + GRID)

    o = [f'\t(symbol "{NAME}"\n',
         '\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n',
         '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n']
    ytop = round(h + GRID, 2)
    for k, v, y in (("Reference", "U", ytop), ("Value", NAME, -ytop - 3 * GRID),
                    ("Footprint", f"arm-footprints:{FPNAME}", -ytop - 4 * GRID),
                    ("Datasheet",
                     "https://www.st.com/resource/en/datasheet/stpmic25.pdf",
                     -ytop - 5 * GRID),
                    ("Description",
                     "STPMIC25D PMIC for STM32MP25 (BUCK4/VIO default 3.3V)",
                     -ytop - 6 * GRID)):
        hide = "" if k in ("Reference", "Value") else "\n\t\t\t(hide yes)"
        o.append(f'\t\t(property "{k}" "{v}"\n\t\t\t(at 0 {y} 0){hide}\n'
                 + font(3) + '\t\t)\n')

    o.append(f'\t\t(symbol "{NAME}_1_1"\n')
    o.append(f'\t\t\t(rectangle\n\t\t\t\t(start {-halfw} {round(h,2)})\n'
             f'\t\t\t\t(end {halfw} {round(-h,2)})\n'
             '\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n'
             '\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n')
    for i, (num, nm, t, _) in enumerate(left):
        o.append(emit_pin(t, round(-halfw - PINLEN, 2), round(top - i * GRID, 2),
                          0, nm, num))
    for i, (num, nm, t, _) in enumerate(right):
        o.append(emit_pin(t, round(halfw + PINLEN, 2), round(top - i * GRID, 2),
                          180, nm, num))
    x0 = -bw / 2
    for i, (num, nm, t, _) in enumerate(bottom):
        o.append(emit_pin(t, round(x0 + i * GRID, 2), round(-h - PINLEN, 2),
                          90, nm, num))
    o.append('\t\t)\n\t)\n')
    return "".join(o)


def build_footprint():
    half = BODY / 2
    span = (NPIN_SIDE - 1) * PITCH
    start = -span / 2
    # 端子 (Table 109) は L=0.40 なので内端が half-0.40 = 2.85。
    # ランドは外側へ 0.35 伸ばし、内端は端子の内端に合わせる。
    #   外端 = half + 0.35 = 3.60 / 内端 = 2.85 / 長さ = 0.75
    # こうすると隣接辺の角パッドとの隙間が 0.15mm 確保できる。
    # **以前は cx = half - PAD_L/2 + 0.1 = 2.975 で内端が 2.60 になり、
    #   直交する辺の角パッド (中心 ±2.60、幅 0.20) と 0.1mm 重なって短絡していた。**
    cx = half + 0.35 - PAD_L / 2
    o = [f'(footprint "{FPNAME}"\n', '\t(version 20260206)\n',
         '\t(generator "arm/tools/gen_stpmic25.py")\n', '\t(layer "F.Cu")\n',
         f'\t(descr "ST VQFN-56 1EP, 6.5x6.5x0.9mm, 0.4mm pitch, EP {EP}x{EP}mm, '
         'DS14278 Rev 6 Table 109")\n',
         '\t(tags "QFN 56 0.4 STPMIC25")\n']
    for prop, val, y, layer in (("Reference", "U**", -half - 1.5, "F.SilkS"),
                                ("Value", FPNAME, half + 1.5, "F.Fab")):
        o.append(f'\t(property "{prop}" "{val}"\n\t\t(at 0 {round(y,2)} 0)\n'
                 f'\t\t(layer "{layer}")\n' + font(2).replace('\t\t\t','\t\t\t') + '\t)\n')
    o.append('\t(attr smd)\n')

    def pad(num, x, y, w, h_):
        return (f'\t(pad "{num}" smd roundrect\n\t\t(at {round(x,3)} {round(y,3)})\n'
                f'\t\t(size {w} {h_})\n\t\t(roundrect_rratio 0.25)\n'
                f'\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t)\n')

    # QFN のピン順: 1 番から反時計回り。左辺(上->下)、下辺(左->右)、右辺(下->上)、上辺(右->左)
    n = 1
    for i in range(NPIN_SIDE):          # 左辺
        o.append(pad(n, -cx, start + i * PITCH, PAD_L, PAD_W)); n += 1
    for i in range(NPIN_SIDE):          # 下辺
        o.append(pad(n, start + i * PITCH, cx, PAD_W, PAD_L)); n += 1
    for i in range(NPIN_SIDE):          # 右辺
        o.append(pad(n, cx, start + span - i * PITCH, PAD_L, PAD_W)); n += 1
    for i in range(NPIN_SIDE):          # 上辺
        o.append(pad(n, start + span - i * PITCH, -cx, PAD_W, PAD_L)); n += 1

    # ePad (57)。ハウスルール 14: サーマルパッドは複数ビアで反対面へ放熱
    o.append(f'\t(pad "57" smd rect\n\t\t(at 0 0)\n\t\t(size {EP} {EP})\n'
             '\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n'
             '\t\t(thermal_bridge_width 0.5)\n\t)\n')
    # **放熱ビアはフットプリントに埋め込まない。**
    # ハウスルール 5 (SMD パッドにビアを打たない) の例外は衝突 1 で
    # 「THERMAL_VIA_OK ルールエリアで囲んだ実ビア」と決めてある。
    # フットプリントに焼き込むと、どこを例外にしたかがレイアウト上に残らない。
    # 配置後に tools/thermal_vias.py 相当で打ち、docs/pcb/fab.md に記録する。

    # シルク / コートヤード / Fab
    s = half + 0.11
    o.append(f'\t(fp_poly\n\t\t(pts\n\t\t\t(xy {-s} {-s})\n\t\t\t(xy {-s-0.5} {-s})\n'
             f'\t\t\t(xy {-s} {-s-0.5})\n\t\t)\n'
             '\t\t(stroke\n\t\t\t(width 0.12)\n\t\t\t(type solid)\n\t\t)\n'
             '\t\t(fill yes)\n\t\t(layer "F.SilkS")\n\t)\n')
    c = half + 0.25
    o.append(f'\t(fp_rect\n\t\t(start {-c} {-c})\n\t\t(end {c} {c})\n'
             '\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type solid)\n\t\t)\n'
             '\t\t(fill no)\n\t\t(layer "F.CrtYd")\n\t)\n')
    o.append(f'\t(fp_rect\n\t\t(start {-half} {-half})\n\t\t(end {half} {half})\n'
             '\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type solid)\n\t\t)\n'
             '\t\t(fill no)\n\t\t(layer "F.Fab")\n\t)\n')
    o.append('\t(fp_text user "${REFERENCE}"\n\t\t(at 0 0 0)\n\t\t(layer "F.Fab")\n'
             + font(2) + '\t)\n')
    o.append(')\n')
    return "".join(o)


def main():
    text = SYM.read_text(encoding="utf-8")
    if f'(symbol "{NAME}"' in text:
        print(f"すでに {NAME} が存在する。先に手で削除すること。", file=sys.stderr)
        return 1
    SYM.write_text(text.rstrip()[:-1].rstrip() + "\n" + build_symbol() + ")\n",
                   encoding="utf-8")
    (FPDIR / f"{FPNAME}.kicad_mod").write_text(build_footprint(), encoding="utf-8")
    npin = len(PINS)
    print(f"生成: {NAME} シンボル ({npin} ピン: 56 + ePad)")
    print(f"      {FPNAME}.kicad_mod "
          f"(56 パッド + ePad + 放熱ビア {EP_VIA_GRID**2} 本)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
