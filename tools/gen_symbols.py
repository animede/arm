#!/usr/bin/env python3
"""KiCad 標準ライブラリに無い部品のシンボルを lib/arm-symbols.kicad_sym に追加する。

標準ライブラリの確認結果 (KiCad 10.0.5):
  再利用できる: W25Q128JVS (Memory_Flash) / USBLC6-2SC6 (Power_Protection)
  無い:         TPS2052B  (TPS2051C 単ch と TPS2054D 4ch しかない)
                TPD12S016 (TPD12S520 しかない)
                RTL8211F  (RTL8211EG しかない)
                LT8912B / MT53E1G16D1 / MTFC16GAPALBH-IT

大きい部品 (STM32MP255 / STPMIC25) は専用の生成器を持つ。
ここは中小規模の部品をまとめて扱う。

ピン定義: (番号, 名前, 電気タイプ, 配置辺 L/R/B/T)
"""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
SYM = REPO / "lib/arm-symbols.kicad_sym"
GRID, PINLEN = 2.54, 2.54

PARTS = {
    # RTL8211F(I)-CG  出典: Realtek データシート Rev 1.1 の
    # Figure 4 "Pin Assignments (40-Pin QFN)" と 6 章 Pin Descriptions。
    # 電源ピン 3/8/38 (AVDD10) と 11/40 (AVDD3V3) は本文表で取れなかったため
    # AN5489 Fig.40 の接続例から補った。
    # カッコ内はストラップ機能 (LED と兼用、4.7k で確定させる)。
    "RTL8211F-CG": {
        "ref": "U",
        "footprint": "Package_DFN_QFN:QFN-40-1EP_6x6mm_P0.5mm_EP4.6x4.6mm_ThermalVias",
        "datasheet": "https://www.realtek.com/products/"
                     "communications-network-ics/item/rtl8211f-i-cg",
        "descr": "10/100/1000M Ethernet transceiver, RGMII, QFN-40",
        "halfw": 25.4,
        "pins": [
            # MDI (RJ45 側)
            (1, "MDIP0", "bidirectional", "L"), (2, "MDIN0", "bidirectional", "L"),
            (4, "MDIP1", "bidirectional", "L"), (5, "MDIN1", "bidirectional", "L"),
            (6, "MDIP2", "bidirectional", "L"), (7, "MDIN2", "bidirectional", "L"),
            (9, "MDIP3", "bidirectional", "L"), (10, "MDIN3", "bidirectional", "L"),
            (39, "RSET", "passive", "L"),
            (36, "XTAL_IN", "input", "L"), (37, "XTAL_OUT", "output", "L"),
            (12, "~{PHYRSTB}", "input", "L"), (31, "INTB/~{PMEB}", "open_collector", "L"),
            # RGMII (MPU 側)
            (20, "TXC", "input", "R"), (19, "TXCTL", "input", "R"),
            (18, "TXD0", "input", "R"), (17, "TXD1", "input", "R"),
            (16, "TXD2", "input", "R"), (15, "TXD3", "input", "R"),
            (27, "RXC (PHY_AD1)", "output", "R"),
            (26, "RXCTL (PHY_AD2)", "output", "R"),
            (25, "RXD0 (RXDLY)", "output", "R"),
            (24, "RXD1 (TXDLY)", "output", "R"),
            (23, "RXD2 (PLLOFF)", "output", "R"),
            (22, "RXD3 (PHY_AD0)", "output", "R"),
            (13, "MDC", "input", "R"), (14, "MDIO", "bidirectional", "R"),
            (35, "CLKOUT", "output", "R"),
            (32, "LED0 (CFG_EXT)", "output", "R"),
            (33, "LED1 (CFG_LDO0)", "output", "R"),
            (34, "LED2 (CFG_LDO1)", "output", "R"),
            (30, "REG_OUT", "power_out", "R"),
            # 電源
            (29, "DVDD33", "power_in", "B"), (28, "DVDD_RG", "power_in", "B"),
            (11, "AVDD3V3", "power_in", "B"), (40, "AVDD3V3", "power_in", "B"),
            (21, "DVDD10", "power_in", "B"),
            (3, "AVDD10", "power_in", "B"), (8, "AVDD10", "power_in", "B"),
            (38, "AVDD10", "power_in", "B"),
            (41, "EPAD", "power_in", "B"),
        ],
    },
    # TPD12S016  出典: TI SLLSE96F の 5 章 Pin Configuration and Functions。
    # **PW (TSSOP-24) を採用**。RKT (UQFN 4.0x2.0mm) は KiCad に footprint が無く、
    # PW なら標準品が使えるうえ TMDS のピン容量も低い (PW 1.0pF / RKT 1.2pF)。
    "TPD12S016": {
        "ref": "U",
        "footprint": "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tpd12s016.pdf",
        "descr": "HDMI companion: ESD + DDC/HPD level shift + 5V load switch 55mA",
        "halfw": 22.86,
        "pins": [
            # A 側 = HDMI コントローラ側 (VCCA 基準)
            (2, "SCL_A", "bidirectional", "L"), (3, "SDA_A", "bidirectional", "L"),
            (4, "HPD_A", "output", "L"), (1, "CEC_A", "bidirectional", "L"),
            (5, "LS_OE", "input", "L"), (12, "CT_HPD", "input", "L"),
            (16, "CLK+", "bidirectional", "L"), (15, "CLK-", "bidirectional", "L"),
            (18, "D0+", "bidirectional", "L"), (17, "D0-", "bidirectional", "L"),
            (21, "D1+", "bidirectional", "L"), (20, "D1-", "bidirectional", "L"),
            (23, "D2+", "bidirectional", "L"), (22, "D2-", "bidirectional", "L"),
            # B 側 = HDMI コネクタ側 (5V_OUT 基準)
            (8, "SCL_B", "bidirectional", "R"), (9, "SDA_B", "bidirectional", "R"),
            (10, "HPD_B", "input", "R"), (7, "CEC_B", "bidirectional", "R"),
            (13, "5V_OUT", "power_out", "R"),
            # 電源
            (24, "VCCA", "power_in", "B"), (11, "VCC5V", "power_in", "B"),
            (6, "GND", "power_in", "B"), (14, "GND", "power_in", "B"),
            (19, "GND", "power_in", "B"),
        ],
    },
    "TPS2052B": {
        "ref": "U",
        "footprint": "Package_SO:HVSSOP-8-1EP_3x3mm_P0.65mm_EP1.57x1.89mm_ThermalVias",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps2052b.pdf",
        "descr": "2ch USB power switch, 500mA/ch, IOS 1.3A max, EN active-high",
        "halfw": 15.24,
        "pins": [
            (2, "IN",   "power_in",       "L"),
            (3, "EN1",  "input",          "L"),
            (4, "EN2",  "input",          "L"),
            (7, "OUT1", "power_out",      "R"),
            (6, "OUT2", "power_out",      "R"),
            (8, "~{OC1}", "open_collector", "R"),
            (5, "~{OC2}", "open_collector", "R"),
            (1, "GND",  "power_in",       "B"),
            (9, "PAD",  "power_in",       "B"),
        ],
    },
}


def font(ind):
    t = "\t" * ind
    return f'{t}(effects\n{t}\t(font\n{t}\t\t(size 1.27 1.27)\n{t}\t)\n{t})\n'


def emit_pin(ptype, x, y, angle, name, number):
    return (f'\t\t\t(pin {ptype} line\n\t\t\t\t(at {x} {y} {angle})\n'
            f'\t\t\t\t(length {PINLEN})\n'
            f'\t\t\t\t(name "{name}"\n' + font(5) + '\t\t\t\t)\n'
            f'\t\t\t\t(number "{number}"\n' + font(5) + '\t\t\t\t)\n\t\t\t)\n')


def build(name, spec):
    sides = {s: [p for p in spec["pins"] if p[3] == s] for s in "LRBT"}
    n = max(len(sides["L"]), len(sides["R"]), 1)
    halfw = spec["halfw"]
    bw = max((len(sides["B"]) - 1) * GRID, 0)
    halfw = max(halfw, bw / 2 + GRID)
    top = (n - 1) * GRID / 2
    h = top + 2 * GRID

    o = [f'\t(symbol "{name}"\n',
         '\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n',
         '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n']
    yt = round(h + GRID, 2)
    for k, v, y in (("Reference", spec["ref"], yt), ("Value", name, -yt - 3 * GRID),
                    ("Footprint", spec["footprint"], -yt - 4 * GRID),
                    ("Datasheet", spec["datasheet"], -yt - 5 * GRID),
                    ("Description", spec["descr"], -yt - 6 * GRID)):
        hide = "" if k in ("Reference", "Value") else "\n\t\t\t(hide yes)"
        o.append(f'\t\t(property "{k}" "{v}"\n\t\t\t(at 0 {y} 0){hide}\n'
                 + font(3) + '\t\t)\n')
    o.append(f'\t\t(symbol "{name}_1_1"\n')
    o.append(f'\t\t\t(rectangle\n\t\t\t\t(start {-halfw} {round(h,2)})\n'
             f'\t\t\t\t(end {halfw} {round(-h,2)})\n'
             '\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n'
             '\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n')
    for i, (num, nm, t, _) in enumerate(sides["L"]):
        o.append(emit_pin(t, round(-halfw - PINLEN, 2), round(top - i * GRID, 2), 0, nm, num))
    for i, (num, nm, t, _) in enumerate(sides["R"]):
        o.append(emit_pin(t, round(halfw + PINLEN, 2), round(top - i * GRID, 2), 180, nm, num))
    for i, (num, nm, t, _) in enumerate(sides["B"]):
        o.append(emit_pin(t, round(-bw / 2 + i * GRID, 2), round(-h - PINLEN, 2), 90, nm, num))
    for i, (num, nm, t, _) in enumerate(sides["T"]):
        o.append(emit_pin(t, round(-bw / 2 + i * GRID, 2), round(h + PINLEN, 2), 270, nm, num))
    o.append('\t\t)\n\t)\n')
    return "".join(o)


def main():
    text = SYM.read_text(encoding="utf-8")
    added = []
    for name, spec in PARTS.items():
        if f'(symbol "{name}"' in text:
            print(f"  スキップ (既存): {name}")
            continue
        text = text.rstrip()[:-1].rstrip() + "\n" + build(name, spec) + ")\n"
        added.append((name, len(spec["pins"])))
    SYM.write_text(text, encoding="utf-8")
    for name, n in added:
        print(f"追加: {name} ({n} ピン)")
    return 0 if added or not PARTS else 0


if __name__ == "__main__":
    sys.exit(main())
