#!/usr/bin/env python3
"""Micron MTFC16GAPALBH-IT (eMMC 5.1 16GB) のシンボルを生成する。

出典: Micron「16GB, 32GB, 64GB, 128GB: e.MMC (Industrial)」Rev. C
      Figure 2: 153 Ball (Top View, Ball Down)

フットプリントは KiCad 標準の
  Package_BGA:LFBGA-153_11.5x13mm_Layout14x14_P0.5mm
が 153 パッドの間引き配置まで一致するため自作しない。

データシート注記 2: **VCC / VCCQ / VSS / VSSQ のボールはすべて基板側で接続すること。**
"""
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
SYM = REPO / "lib/arm-symbols.kicad_sym"
FP = "Package_BGA:LFBGA-153_11.5x13mm_Layout14x14_P0.5mm"
FPFILE = pathlib.Path("/usr/share/kicad/footprints/Package_BGA.pretty/"
                      "LFBGA-153_11.5x13mm_Layout14x14_P0.5mm.kicad_mod")
NAME = "MTFC16GAPALBH"
GRID, PINLEN = 2.54, 2.54

# Figure 2 のうち NC 以外のボール。ここに無いものはすべて NC。
FUNC = {
    "A3": "DAT0", "A4": "DAT1", "A5": "DAT2", "A6": "VSS", "A7": "RFU",
    "B2": "DAT3", "B3": "DAT4", "B4": "DAT5", "B5": "DAT6", "B6": "DAT7",
    "C2": "VDDIM", "C4": "VSSQ", "C6": "VCCQ",
    "E5": "RFU", "E6": "VCC", "E7": "VSS",
    "E8": "VSF1", "E9": "VSF2", "E10": "VSF3",
    "F5": "VCC", "F10": "VSF4",
    "G5": "VSS", "G10": "VSF5",
    "H5": "DS", "H10": "VSS",
    "J5": "VSS", "J10": "VCC",
    "K5": "~{RST_n}", "K6": "RFU", "K7": "RFU",
    "K8": "VSS", "K9": "VCC", "K10": "VSF6",
    "M4": "VCCQ", "M5": "CMD", "M6": "CLK",
    "N2": "VSSQ", "N4": "VCCQ", "N5": "VSSQ",
    "P3": "VCCQ", "P4": "VSSQ", "P5": "VCCQ", "P6": "VSSQ", "P10": "VSF7",
}

UNITS = [
    ("信号 (DAT/CMD/CLK/DS/RST)",
     lambda s: s.startswith(("DAT", "CMD", "CLK", "DS", "~{RST")) ),
    ("電源 (VCC/VCCQ/VSS/VSSQ/VDDIM)",
     lambda s: s.startswith(("VCC", "VSS", "VDDIM"))),
    ("NC / RFU / VSF", lambda s: True),
]


def ptype(s):
    # VDDIM は内部レギュレータの安定化コンデンサ端子であって電源入力ではない。
    # power_in にすると ERC が「駆動されていない」と誤検出する。
    if s == "VDDIM":
        return "passive"
    if s.startswith(("VCC", "VSS")):
        return "power_in"
    if s in ("NC", "RFU") or s.startswith("VSF"):
        return "no_connect"
    if s in ("CMD", "DS") or s.startswith("DAT"):
        return "bidirectional"
    return "input"          # CLK / RST_n


def font(i):
    t = "\t" * i
    return f'{t}(effects\n{t}\t(font\n{t}\t\t(size 1.27 1.27)\n{t}\t)\n{t})\n'


def emit_pin(t, x, y, ang, name, num):
    return (f'\t\t\t(pin {t} line\n\t\t\t\t(at {x} {y} {ang})\n'
            f'\t\t\t\t(length {PINLEN})\n'
            f'\t\t\t\t(name "{name}"\n' + font(5) + '\t\t\t\t)\n'
            f'\t\t\t\t(number "{num}"\n' + font(5) + '\t\t\t\t)\n\t\t\t)\n')


def main():
    balls = sorted(set(re.findall(r'\(pad "([A-Z]+\d+)"',
                                  FPFILE.read_text(encoding="utf-8"))),
                   key=lambda b: (re.match(r"([A-Z]+)", b).group(1),
                                  int(re.search(r"(\d+)", b).group(1))))
    if len(balls) != 153:
        print(f"NG: フットプリントのパッドが 153 でない ({len(balls)})", file=sys.stderr)
        return 1
    unknown = set(FUNC) - set(balls)
    if unknown:
        print(f"NG: フットプリントに無いボールを指定している: {sorted(unknown)}",
              file=sys.stderr)
        return 1

    pins = [(FUNC.get(b, "NC"), b) for b in balls]
    buckets = [[] for _ in UNITS]
    for sig, b in pins:
        for i, (_, pred) in enumerate(UNITS):
            if pred(sig):
                buckets[i].append((sig, b))
                break

    text = SYM.read_text(encoding="utf-8")
    if f'(symbol "{NAME}"' in text:
        print(f"すでに {NAME} が存在する", file=sys.stderr)
        return 1

    halfw = 25.4
    nmax = max((len(b) + 1) // 2 for b in buckets)
    ytop = round((nmax - 1) * GRID / 2 + 3 * GRID, 2)
    o = [f'\t(symbol "{NAME}"\n',
         '\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n',
         '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n']
    for k, v, y in (("Reference", "U", ytop), ("Value", NAME, -ytop),
                    ("Footprint", FP, -ytop - GRID),
                    ("Datasheet", "Micron e.MMC (Industrial) Rev. C",
                     -ytop - 2 * GRID),
                    ("Description",
                     "eMMC 5.1 16GB HS400, VCC 3.3V / VCCQ 1.8V, 153-ball",
                     -ytop - 3 * GRID)):
        hide = "" if k in ("Reference", "Value") else "\n\t\t\t(hide yes)"
        o.append(f'\t\t(property "{k}" "{v}"\n\t\t\t(at 0 {y} 0){hide}\n'
                 + font(3) + '\t\t)\n')

    for ui, ((label, _), bp) in enumerate(zip(UNITS, buckets), start=1):
        half = (len(bp) + 1) // 2
        left, right = bp[:half], bp[half:]
        n = max(len(left), len(right))
        top = (n - 1) * GRID / 2
        h = top + 2 * GRID
        o.append(f'\t\t(symbol "{NAME}_{ui}_1"\n\t\t\t(unit_name "{label}")\n')
        o.append(f'\t\t\t(rectangle\n\t\t\t\t(start {-halfw} {round(h,2)})\n'
                 f'\t\t\t\t(end {halfw} {round(-h,2)})\n'
                 '\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n'
                 '\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n')
        for i, (sig, b) in enumerate(left):
            o.append(emit_pin(ptype(sig), round(-halfw - PINLEN, 2),
                              round(top - i * GRID, 2), 0, sig, b))
        for i, (sig, b) in enumerate(right):
            o.append(emit_pin(ptype(sig), round(halfw + PINLEN, 2),
                              round(top - i * GRID, 2), 180, sig, b))
        o.append('\t\t)\n')
    o.append('\t)\n')

    SYM.write_text(text.rstrip()[:-1].rstrip() + "\n" + "".join(o) + ")\n",
                   encoding="utf-8")
    print(f"生成: {NAME} ({len(pins)} ボール)")
    for (label, _), b in zip(UNITS, buckets):
        print(f"  ユニット {label:<32} {len(b):>3} ピン")
    return 0


if __name__ == "__main__":
    sys.exit(main())
