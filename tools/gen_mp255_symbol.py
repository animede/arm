#!/usr/bin/env python3
"""STM32MP255DAJ3 (TFBGA361) の回路図シンボルを生成する。

出典: tools/data/mp255-tfbga361-balls.csv (DS14285 Rev 5 Table 11 由来、検証済み)

361 ピンを機能ごとに 7 ユニットに分ける。1 ユニット最大 64 ピンなので
1 枚あたりの高さが現実的な範囲に収まる。

ピンの電気タイプはピン名から機械的に決める。判定できないものは
bidirectional にフォールバックし、実行時に一覧を表示する
(黙って誤ったタイプを付けないため)。
"""
import csv
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
CSV = REPO / "tools/data/mp255-tfbga361-balls.csv"
OUT = REPO / "lib/arm-symbols.kicad_sym"

NAME = "STM32MP255DAJ3"
FOOTPRINT = "arm-footprints:ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm"
DATASHEET = "https://www.st.com/resource/en/datasheet/stm32mp255a.pdf"

GRID = 2.54
PINLEN = 2.54
HALFW = 25.4          # 本体の半幅。長いピン名 (VDDA18COMBOPHY 等) が収まる幅

UNITS = [
    ("電源 (VDD 系)", lambda p: p.startswith(("VDD", "VREF", "VBAT", "V08CAP"))),
    ("GND (VSS 系)", lambda p: p.startswith("VSS")),
    ("DDR", lambda p: p.startswith("DDR_")),
    ("Port A/B/C", lambda p: re.match(r"^P[ABC]\d", p) is not None),
    ("Port D/E/F/G", lambda p: re.match(r"^P[DEFG]\d", p) is not None),
    ("Port H/I/Z", lambda p: re.match(r"^P[HIZ]\d", p) is not None),
    ("専用 (DSI/LVDS/CSI/USB/COMBOPHY/JTAG/OSC)", lambda p: True),
]

# ピン名 -> 電気タイプ。上から順に最初にマッチしたものを使う。
TYPE_RULES = [
    # V08CAP は内部レギュレータの安定化コンデンサ端子であって電源入力ではない。
    # power_in にすると ERC が「駆動されていない」と誤検出する。
    (r"^V08CAP$", "passive"),
    (r"^(VDD|VSS|VBAT|VREF)", "power_in"),
    (r"_REXT$|^DDR_ZQ$|^DDR_VREF$|^ANA[01]$|TXRTUNE$", "passive"),
    (r"^(JTDO-TRACESWO|NRSTC1MS|OSC_OUT|OSC32_OUT)$", "output"),
    (r"^(JTDI|JTCK-SWCLK|NJTRST|PDR_ON|OSC_IN|OSC32_IN|BOOT\d)$", "input"),
    (r"^PCIE_CLKIN[PN]$", "input"),
    (r"^PWR_(ON|CPU_ON|LP)$", "output"),
    (r"^PWR_WKUP\d$", "input"),
    (r"^(JTMS-SWDIO|NRST)$", "bidirectional"),
    (r"^P[A-Z]\d", "bidirectional"),
    (r"^(DDR_|DSI_|LVDS\d_|CSI_|USB|COMBOPHY_|UCPD)", "bidirectional"),
]


def pin_type(p):
    for pat, t in TYPE_RULES:
        if re.search(pat, p):
            return t, True
    return "bidirectional", False


def natkey(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def emit_pin(ptype, x, y, angle, name, number):
    return (f'\t\t\t(pin {ptype} line\n'
            f'\t\t\t\t(at {x} {y} {angle})\n'
            f'\t\t\t\t(length {PINLEN})\n'
            f'\t\t\t\t(name "{esc(name)}"\n\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n'
            f'\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t)\n'
            f'\t\t\t\t(number "{esc(number)}"\n\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n'
            f'\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t)\n'
            f'\t\t\t)\n')


def main():
    rows = list(csv.DictReader(
        l for l in CSV.open(encoding="utf-8") if not l.startswith("#")))
    if len(rows) != 361:
        print(f"NG: CSV が 361 行でない ({len(rows)})", file=sys.stderr)
        return 1

    # ユニットへ振り分け (上から順に最初にマッチしたユニット)
    buckets = [[] for _ in UNITS]
    for r in rows:
        for i, (_, pred) in enumerate(UNITS):
            if pred(r["pin"]):
                buckets[i].append((r["pin"], r["ball"]))
                break

    unmatched = []
    out = ['(kicad_symbol_lib\n', '\t(version 20251024)\n',
           '\t(generator "arm/tools/gen_mp255_symbol.py")\n',
           f'\t(symbol "{NAME}"\n',
           '\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n',
           '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n']
    # Reference / Value は全ユニット共通の位置なので、最大ユニットの外側に置く。
    # 本体内に置くとピン名と重なって読めなくなる。
    nmax = max((len(b) + 1) // 2 for b in buckets)
    ytop = round((nmax - 1) * GRID / 2 + 2 * GRID + GRID, 2)
    for k, v, y in (("Reference", "U", ytop), ("Value", NAME, -ytop),
                    ("Footprint", FOOTPRINT, -ytop - GRID),
                    ("Datasheet", DATASHEET, -ytop - 2 * GRID),
                    ("Description",
                     "STM32MP255 Dual Cortex-A35 + Cortex-M33 MPU, TFBGA361",
                     -ytop - 3 * GRID)):
        hide = "" if k in ("Reference", "Value") else "\n\t\t\t(hide yes)"
        out.append(f'\t\t(property "{k}" "{esc(v)}"\n\t\t\t(at 0 {y} 0){hide}\n'
                   '\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n'
                   '\t\t\t\t)\n\t\t\t)\n\t\t)\n')

    for ui, ((label, _), pins) in enumerate(zip(UNITS, buckets), start=1):
        pins.sort(key=lambda t: natkey(t[0]))
        half = (len(pins) + 1) // 2
        left, right = pins[:half], pins[half:]
        n = max(len(left), len(right))
        top = (n - 1) * GRID / 2
        h = top + 2 * GRID

        out.append(f'\t\t(symbol "{NAME}_{ui}_1"\n')
        out.append(f'\t\t\t(unit_name "{esc(label)}")\n')
        out.append(f'\t\t\t(rectangle\n\t\t\t\t(start {-HALFW} {round(h,2)})\n'
                   f'\t\t\t\t(end {HALFW} {round(-h,2)})\n'
                   '\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n'
                   '\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n')
        for i, (nm, ball) in enumerate(left):
            t, ok = pin_type(nm)
            if not ok:
                unmatched.append(nm)
            out.append(emit_pin(t, round(-HALFW - PINLEN, 2),
                                round(top - i * GRID, 2), 0, nm, ball))
        for i, (nm, ball) in enumerate(right):
            t, ok = pin_type(nm)
            if not ok:
                unmatched.append(nm)
            out.append(emit_pin(t, round(HALFW + PINLEN, 2),
                                round(top - i * GRID, 2), 180, nm, ball))
        out.append('\t\t)\n')

    out.append('\t)\n)\n')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(out), encoding="utf-8")

    print(f"生成: {OUT.relative_to(REPO)}")
    for (label, _), pins in zip(UNITS, buckets):
        print(f"  ユニット {label:<42} {len(pins):>3} ピン")
    print(f"  {'合計':<44} {sum(len(b) for b in buckets):>3} ピン")
    if unmatched:
        print(f"\n  電気タイプが規則に一致せず bidirectional にした "
              f"{len(set(unmatched))} 種: {sorted(set(unmatched))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
