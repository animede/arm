#!/usr/bin/env python3
"""Micron MT53E1G16D1 (LPDDR4 16Gb x16) のシンボルを生成する。

出典: Micron「200b: x16/x32 LPDDR4/LPDDR4X SDRAM」Rev. F
      Figure 5: 200-Ball Single-Channel, Single-Rank Discrete FBGA (x16 I/O)

フットプリントは KiCad 標準の
  Package_BGA:BGA-200_10x14.5mm_Layout12x22_P0.8x0.65mm
が行 (A..AB、L/M 欠番) と列 (1..5, 8..12) まで完全に一致するため自作しない。
"""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
SYM = REPO / "lib/arm-symbols.kicad_sym"
NAME = "MT53E1G16D1"
FOOTPRINT = "Package_BGA:BGA-200_10x14.5mm_Layout12x22_P0.8x0.65mm"
GRID, PINLEN = 2.54, 2.54

ROWS = "A B C D E F G H J K N P R T U V W Y AA AB".split()
COLS = [1, 2, 3, 4, 5, 8, 9, 10, 11, 12]

# Figure 5 のボール配置。各行の 10 個は COLS の順。
BALLMAP = {
    "A":  "DNU DNU VSS VDD2 ZQ      NC CA6_NC VSS DNU DNU",
    "B":  "DNU DQ0 VDDQ DQ7 VDDQ    VDDQ DQ15 VDDQ DQ8 DNU",
    "C":  "VSS DQ1 DMI0 DQ6 VSS     VSS DQ14 DMI1 DQ9 VSS",
    "D":  "VDDQ VSS DQS0_t VSS VDDQ VDDQ VSS DQS1_t VSS VDDQ",
    "E":  "VSS DQ2 DQS0_c DQ5 VSS   VSS DQ13 DQS1_c DQ10 VSS",
    "F":  "VDD1 DQ3 VDDQ DQ4 VDD2   VDD2 DQ12 VDDQ DQ11 VDD1",
    "G":  "VSS ODT_CA VSS VDD1 VSS  VSS VDD1 VSS NC VSS",
    "H":  "VDD2 CA0 NC CS VDD2      VDD2 CA2 CA3 CA4 VDD2",
    "J":  "VSS CA1 VSS CKE NC       CK_t CK_c VSS CA5 VSS",
    "K":  "VDD2 VSS VDD2 VSS NC     NC VSS VDD2 VSS VDD2",
    "N":  "VDD2 VSS VDD2 VSS NC     NC VSS VDD2 VSS VDD2",
    "P":  "VSS NC VSS NC NC         NC NC VSS NC VSS",
    "R":  "VDD2 NC NC NC VDD2       VDD2 NC NC NC VDD2",
    "T":  "VSS NC VSS VDD1 VSS      VSS VDD1 VSS RESET_n VSS",
    "U":  "VDD1 NC VDDQ NC VDD2     VDD2 NC VDDQ NC VDD1",
    "V":  "VSS NC NC NC VSS         VSS NC NC NC VSS",
    "W":  "VDDQ VSS NC VSS VDDQ     VDDQ VSS NC VSS VDDQ",
    "Y":  "VSS NC NC NC VSS         VSS NC NC NC VSS",
    "AA": "DNU NC VDDQ NC VDDQ      VDDQ NC VDDQ NC DNU",
    "AB": "DNU DNU VSS VDD2 VSS     VSS VDD2 VSS DNU DNU",
}
# A9 は Figure 5 では VDD2。上の表では誤記を避けるため明示的に置き換える
BALLMAP["A"] = "DNU DNU VSS VDD2 ZQ NC VDD2 VSS DNU DNU"

UNITS = [
    ("電源 (VDD1/VDD2/VDDQ/VSS)",
     lambda s: s in ("VDD1", "VDD2", "VDDQ", "VSS")),
    ("データ (DQ/DQS/DMI)",
     lambda s: s.startswith(("DQ", "DMI"))),
    ("コマンド/アドレス と制御",
     lambda s: s in ("CA0", "CA1", "CA2", "CA3", "CA4", "CA5", "CS", "CKE",
                     "CK_t", "CK_c", "ZQ", "ODT_CA", "RESET_n")),
    ("NC / DNU", lambda s: True),
]


def ptype(sig):
    if sig in ("VDD1", "VDD2", "VDDQ", "VSS"):
        return "power_in"
    if sig in ("NC", "DNU"):
        return "no_connect"
    if sig in ("ZQ", "ODT_CA"):
        return "passive"
    if sig in ("CS", "CKE", "CK_t", "CK_c", "RESET_n") or sig.startswith("CA"):
        return "input"
    return "bidirectional"


def font(i):
    t = "\t" * i
    return f'{t}(effects\n{t}\t(font\n{t}\t\t(size 1.27 1.27)\n{t}\t)\n{t})\n'


def emit_pin(t, x, y, ang, name, num):
    return (f'\t\t\t(pin {t} line\n\t\t\t\t(at {x} {y} {ang})\n'
            f'\t\t\t\t(length {PINLEN})\n'
            f'\t\t\t\t(name "{name}"\n' + font(5) + '\t\t\t\t)\n'
            f'\t\t\t\t(number "{num}"\n' + font(5) + '\t\t\t\t)\n\t\t\t)\n')


def main():
    balls = []
    for r in ROWS:
        vals = BALLMAP[r].split()
        if len(vals) != 10:
            print(f"NG: 行 {r} が 10 個でない ({len(vals)})", file=sys.stderr)
            return 1
        for c, s in zip(COLS, vals):
            balls.append((f"{r}{c}", s))
    if len(balls) != 200:
        print(f"NG: ボール数が 200 でない ({len(balls)})", file=sys.stderr)
        return 1

    buckets = [[] for _ in UNITS]
    for ball, sig in balls:
        for i, (_, pred) in enumerate(UNITS):
            if pred(sig):
                buckets[i].append((sig, ball))
                break

    text = SYM.read_text(encoding="utf-8")
    if f'(symbol "{NAME}"' in text:
        print(f"すでに {NAME} が存在する", file=sys.stderr)
        return 1

    halfw = 22.86
    nmax = max((len(b) + 1) // 2 for b in buckets)
    ytop = round((nmax - 1) * GRID / 2 + 3 * GRID, 2)
    o = [f'\t(symbol "{NAME}"\n',
         '\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n',
         '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n']
    for k, v, y in (("Reference", "U", ytop), ("Value", NAME, -ytop),
                    ("Footprint", FOOTPRINT, -ytop - GRID),
                    ("Datasheet", "https://www.micron.com/products/dram/lpddr4",
                     -ytop - 2 * GRID),
                    ("Description",
                     "LPDDR4 16Gb (2GB) x16 single-channel single-rank, 200-ball FBGA",
                     -ytop - 3 * GRID)):
        hide = "" if k in ("Reference", "Value") else "\n\t\t\t(hide yes)"
        o.append(f'\t\t(property "{k}" "{v}"\n\t\t\t(at 0 {y} 0){hide}\n'
                 + font(3) + '\t\t)\n')

    for ui, ((label, _), pins) in enumerate(zip(UNITS, buckets), start=1):
        pins.sort()
        half = (len(pins) + 1) // 2
        left, right = pins[:half], pins[half:]
        n = max(len(left), len(right))
        top = (n - 1) * GRID / 2
        h = top + 2 * GRID
        o.append(f'\t\t(symbol "{NAME}_{ui}_1"\n\t\t\t(unit_name "{label}")\n')
        o.append(f'\t\t\t(rectangle\n\t\t\t\t(start {-halfw} {round(h,2)})\n'
                 f'\t\t\t\t(end {halfw} {round(-h,2)})\n'
                 '\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n'
                 '\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n')
        for i, (sig, ball) in enumerate(left):
            o.append(emit_pin(ptype(sig), round(-halfw - PINLEN, 2),
                              round(top - i * GRID, 2), 0, sig, ball))
        for i, (sig, ball) in enumerate(right):
            o.append(emit_pin(ptype(sig), round(halfw + PINLEN, 2),
                              round(top - i * GRID, 2), 180, sig, ball))
        o.append('\t\t)\n')
    o.append('\t)\n')

    SYM.write_text(text.rstrip()[:-1].rstrip() + "\n" + "".join(o) + ")\n",
                   encoding="utf-8")
    print(f"生成: {NAME} ({len(balls)} ボール)")
    for (label, _), b in zip(UNITS, buckets):
        print(f"  ユニット {label:<28} {len(b):>3} ピン")
    return 0


if __name__ == "__main__":
    sys.exit(main())
