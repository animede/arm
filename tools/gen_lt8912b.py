#!/usr/bin/env python3
"""LT8912B のシンボルと QFN64 フットプリントを生成する。

出典: Lontium LT8912 Datasheet R1.7
  3.2.2 QFN64 (LT8912B)  ピン説明 (64 ピン)
  Fig 6.4                推奨フットプリント (ハウスルール 7)

**データシートは Confidential のためリポジトリにコミットしない**
(.gitignore で除外済み)。設計に必要なピン配置と定数はここに転記して使う。

推奨フットプリント (Fig 6.4):
  パッド 1.3 x 0.2mm / ピッチ 0.4 BSC / 16 本 x 4 辺
  外側スパン 9.1mm (パッド先端間) / 内側 6.5mm / 列スパン 6.0 REF
  露出パッド 6.2 x 6.2mm / 本体 7.5 x 7.5mm
"""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
SYM = REPO / "lib/arm-symbols.kicad_sym"
FPDIR = REPO / "lib/arm-footprints.pretty"
FPNAME = "Lontium_QFN-64-1EP_7.5x7.5mm_P0.4mm_EP6.2x6.2mm"
NAME = "LT8912B"
GRID, PINLEN = 2.54, 2.54

# Fig 6.4
BODY, PITCH, NSIDE = 7.5, 0.4, 16
PAD_L, PAD_W = 1.3, 0.2
SPAN_OUT = 9.1          # パッド先端間
EP = 6.2
PAD_C = SPAN_OUT / 2 - PAD_L / 2      # パッド中心の原点からの距離 = 3.9

# (番号, 名前, 電気タイプ, 配置辺)
PINS = [
    (1, "MIPIRX0_DP", "input", "L"), (2, "MIPIRX0_DN", "input", "L"),
    (3, "MIPIRX1_DP", "input", "L"), (4, "MIPIRX1_DN", "input", "L"),
    (7, "MIPIRX_CKP", "input", "L"), (8, "MIPIRX_CKN", "input", "L"),
    (9, "MIPIRX2_DP", "input", "L"), (10, "MIPIRX2_DN", "input", "L"),
    (11, "MIPIRX3_DP", "input", "L"), (12, "MIPIRX3_DN", "input", "L"),
    (13, "R6K", "passive", "L"),
    (53, "XTALI", "input", "L"), (54, "XTALO", "output", "L"),
    (55, "REFCLK", "bidirectional", "L"), (35, "LPF", "passive", "L"),
    (61, "S_SDA", "bidirectional", "L"), (62, "S_SCL", "input", "L"),
    (63, "INT", "open_collector", "L"), (64, "~{RESET_N}", "input", "L"),
    (14, "HPD_CBUS", "bidirectional", "L"),
    # HDMI TMDS 出力
    (22, "HDMITX_CKP", "output", "R"), (21, "HDMITX_CKN", "output", "R"),
    (25, "HDMITX0_DP", "output", "R"), (24, "HDMITX0_DN", "output", "R"),
    (28, "HDMITX1_DP", "output", "R"), (27, "HDMITX1_DN", "output", "R"),
    (31, "HDMITX2_DP", "output", "R"), (30, "HDMITX2_DN", "output", "R"),
    # LVDS 出力 (本設計では未使用)
    (39, "LVDSTX_CKP", "output", "R"), (40, "LVDSTX_CKN", "output", "R"),
    (47, "LVDSTX0_DP", "output", "R"), (48, "LVDSTX0_DN", "output", "R"),
    (45, "LVDSTX1_DP", "output", "R"), (46, "LVDSTX1_DN", "output", "R"),
    (43, "LVDSTX2_DP", "output", "R"), (44, "LVDSTX2_DN", "output", "R"),
    (37, "LVDSTX3_DP", "output", "R"), (38, "LVDSTX3_DN", "output", "R"),
    # USB / オーディオ (本設計では未使用)
    (15, "VBUS", "input", "R"), (16, "USB_ID", "input", "R"),
    (19, "USB_DP", "bidirectional", "R"), (20, "USB_DM", "bidirectional", "R"),
    (58, "SD0_CEC", "bidirectional", "R"), (59, "WS_I", "bidirectional", "R"),
    (60, "SCLK_I", "bidirectional", "R"),
    # 電源 (すべて 1.8V 系)
    (5, "VCCA_MIPIRX", "power_in", "B"), (6, "VSSA_MIPIRX", "power_in", "B"),
    (18, "VDD", "power_in", "B"), (17, "VSS", "power_in", "B"),
    (26, "VCCA_HDMITX", "power_in", "B"), (23, "VSSA_HDMITX", "power_in", "B"),
    (29, "VSSA_HDMITX", "power_in", "B"),
    (33, "VDD", "power_in", "B"), (32, "VSS", "power_in", "B"),
    (34, "VCCA_HDMIPLL", "power_in", "B"), (36, "VSSA_HDMIPLL", "power_in", "B"),
    (41, "VCCA_LVDSTX", "power_in", "B"), (42, "VSSA_LVDSTX", "power_in", "B"),
    (50, "VCCA_SYSCLK", "power_in", "B"), (49, "VSSA_SYSCLK", "power_in", "B"),
    (52, "VCCA_LVDSPLL", "power_in", "B"), (51, "VSSA_LVDSPLL", "power_in", "B"),
    (57, "VDD", "power_in", "B"), (56, "VSS", "power_in", "B"),
    (65, "EPAD", "power_in", "B"),
]


def font(i):
    t = "\t" * i
    return f'{t}(effects\n{t}\t(font\n{t}\t\t(size 1.27 1.27)\n{t}\t)\n{t})\n'


def emit_pin(t, x, y, ang, name, num):
    return (f'\t\t\t(pin {t} line\n\t\t\t\t(at {x} {y} {ang})\n'
            f'\t\t\t\t(length {PINLEN})\n'
            f'\t\t\t\t(name "{name}"\n' + font(5) + '\t\t\t\t)\n'
            f'\t\t\t\t(number "{num}"\n' + font(5) + '\t\t\t\t)\n\t\t\t)\n')


def build_symbol():
    sides = {s: [p for p in PINS if p[3] == s] for s in "LRB"}
    n = max(len(sides["L"]), len(sides["R"]))
    bw = (len(sides["B"]) - 1) * GRID
    halfw = max(30.48, bw / 2 + GRID)
    top = (n - 1) * GRID / 2
    h = top + 2 * GRID
    o = [f'\t(symbol "{NAME}"\n',
         '\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n',
         '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n']
    yt = round(h + GRID, 2)
    for k, v, y in (("Reference", "U", yt), ("Value", NAME, -yt - 3 * GRID),
                    ("Footprint", f"arm-footprints:{FPNAME}", -yt - 4 * GRID),
                    ("Datasheet", "LT8912 Datasheet R1.7 (NDA)", -yt - 5 * GRID),
                    ("Description",
                     "MIPI DSI to HDMI 1.4 bridge, 1.8V single supply, QFN64",
                     -yt - 6 * GRID)):
        hide = "" if k in ("Reference", "Value") else "\n\t\t\t(hide yes)"
        o.append(f'\t\t(property "{k}" "{v}"\n\t\t\t(at 0 {y} 0){hide}\n'
                 + font(3) + '\t\t)\n')
    o.append(f'\t\t(symbol "{NAME}_1_1"\n')
    o.append(f'\t\t\t(rectangle\n\t\t\t\t(start {-halfw} {round(h,2)})\n'
             f'\t\t\t\t(end {halfw} {round(-h,2)})\n'
             '\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n'
             '\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n')
    for i, (num, nm, t, _) in enumerate(sides["L"]):
        o.append(emit_pin(t, round(-halfw - PINLEN, 2), round(top - i * GRID, 2),
                          0, nm, num))
    for i, (num, nm, t, _) in enumerate(sides["R"]):
        o.append(emit_pin(t, round(halfw + PINLEN, 2), round(top - i * GRID, 2),
                          180, nm, num))
    for i, (num, nm, t, _) in enumerate(sides["B"]):
        o.append(emit_pin(t, round(-bw / 2 + i * GRID, 2), round(-h - PINLEN, 2),
                          90, nm, num))
    o.append('\t\t)\n\t)\n')
    return "".join(o)


def build_footprint():
    half = BODY / 2
    span = (NSIDE - 1) * PITCH
    start = -span / 2
    o = [f'(footprint "{FPNAME}"\n', '\t(version 20260206)\n',
         '\t(generator "arm/tools/gen_lt8912b.py")\n', '\t(layer "F.Cu")\n',
         f'\t(descr "Lontium LT8912B QFN-64 1EP, {BODY}x{BODY}mm, {PITCH}mm pitch, '
         f'EP {EP}x{EP}mm. LT8912 Datasheet R1.7 Fig 6.4 recommended footprint")\n',
         '\t(tags "QFN 64 0.4 LT8912B")\n']
    for prop, val, y, layer in (("Reference", "U**", -half - 1.5, "F.SilkS"),
                                ("Value", FPNAME, half + 1.5, "F.Fab")):
        o.append(f'\t(property "{prop}" "{val}"\n\t\t(at 0 {round(y,2)} 0)\n'
                 f'\t\t(layer "{layer}")\n' + font(2) + '\t)\n')
    o.append('\t(attr smd)\n')

    def pad(num, x, y, w, h_):
        return (f'\t(pad "{num}" smd roundrect\n\t\t(at {round(x,3)} {round(y,3)})\n'
                f'\t\t(size {w} {h_})\n\t\t(roundrect_rratio 0.25)\n'
                f'\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t)\n')

    # 1..16 左辺(上->下)、17..32 下辺(左->右)、33..48 右辺(下->上)、49..64 上辺(右->左)
    n = 1
    for i in range(NSIDE):
        o.append(pad(n, -PAD_C, start + i * PITCH, PAD_L, PAD_W)); n += 1
    for i in range(NSIDE):
        o.append(pad(n, start + i * PITCH, PAD_C, PAD_W, PAD_L)); n += 1
    for i in range(NSIDE):
        o.append(pad(n, PAD_C, start + span - i * PITCH, PAD_L, PAD_W)); n += 1
    for i in range(NSIDE):
        o.append(pad(n, start + span - i * PITCH, -PAD_C, PAD_W, PAD_L)); n += 1

    # 露出パッド (65)。ハウスルール 14: 複数ビアで反対面へ放熱
    o.append(f'\t(pad "65" smd rect\n\t\t(at 0 0)\n\t\t(size {EP} {EP})\n'
             '\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n'
             '\t\t(thermal_bridge_width 0.5)\n\t)\n')
    step = EP / 5
    for iy in range(4):
        for ix in range(4):
            x = round(-EP / 2 + step * (ix + 1), 3)
            y = round(-EP / 2 + step * (iy + 1), 3)
            o.append(f'\t(pad "65" thru_hole circle\n\t\t(at {x} {y})\n'
                     '\t\t(size 0.6 0.6)\n\t\t(drill 0.3)\n'
                     '\t\t(layers "*.Cu" "*.Mask")\n\t\t(remove_unused_layers no)\n\t)\n')

    s, c = half + 0.11, half + 0.25
    o.append(f'\t(fp_poly\n\t\t(pts\n\t\t\t(xy {-s} {-s})\n\t\t\t(xy {-s-0.5} {-s})\n'
             f'\t\t\t(xy {-s} {-s-0.5})\n\t\t)\n'
             '\t\t(stroke\n\t\t\t(width 0.12)\n\t\t\t(type solid)\n\t\t)\n'
             '\t\t(fill yes)\n\t\t(layer "F.SilkS")\n\t)\n')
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
    nums = [p[0] for p in PINS]
    if sorted(nums) != list(range(1, 66)):
        print(f"NG: ピン番号が 1..65 でない (重複/欠番): "
              f"{sorted(set(range(1,66)) - set(nums))}", file=sys.stderr)
        return 1
    text = SYM.read_text(encoding="utf-8")
    if f'(symbol "{NAME}"' in text:
        print(f"すでに {NAME} が存在する", file=sys.stderr)
        return 1
    SYM.write_text(text.rstrip()[:-1].rstrip() + "\n" + build_symbol() + ")\n",
                   encoding="utf-8")
    (FPDIR / f"{FPNAME}.kicad_mod").write_text(build_footprint(), encoding="utf-8")
    print(f"生成: {NAME} シンボル ({len(PINS)} ピン = 64 + EPAD)")
    print(f"      {FPNAME}.kicad_mod (64 パッド + EP + 放熱ビア 16)")
    print(f"      パッド中心オフセット {PAD_C}mm / 列スパン {round((NSIDE-1)*PITCH,1)}mm")
    return 0


if __name__ == "__main__":
    sys.exit(main())
