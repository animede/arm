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
