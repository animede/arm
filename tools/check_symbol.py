#!/usr/bin/env python3
"""生成した STM32MP255 シンボルとフットプリントの整合を検証する。

読み取り専用。KiCad を開いたまま実行してよい。

検証項目:
  1. シンボルのピン番号が 361 個・重複なし
  2. シンボルのピン番号が tools/data/mp255-tfbga361-balls.csv のボール名と 1:1
  3. シンボルのピン名が同 CSV のピン名と一致
  4. フットプリントのパッド名がシンボルのピン番号と 1:1
  5. 電源/GND ピンの電気タイプが power_in になっている
"""
import csv
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
CSV = REPO / "tools/data/mp255-tfbga361-balls.csv"
SYM = REPO / "lib/arm-symbols.kicad_sym"
FPDIR = REPO / "lib/arm-footprints.pretty"
FPNAME = "ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm"

PIN_RE = re.compile(
    r'\(pin\s+(\S+)\s+\w+\s*\n\s*\(at [^)]*\)\s*\n\s*\(length [^)]*\)\s*\n'
    r'\s*\(name "([^"]*)"', re.M)
NUM_RE = re.compile(r'\(number "([^"]*)"')


def parse_symbol(text):
    """(電気タイプ, ピン名, ピン番号) を返す。"""
    out = []
    for m in PIN_RE.finditer(text):
        nm = NUM_RE.search(text, m.end())
        out.append((m.group(1), m.group(2), nm.group(1)))
    return out


def main():
    fail = []
    ref = list(csv.DictReader(
        l for l in CSV.open(encoding="utf-8") if not l.startswith("#")))
    ref_ball2pin = {r["ball"]: r["pin"] for r in ref}

    pins = parse_symbol(SYM.read_text(encoding="utf-8"))
    nums = [p[2] for p in pins]

    print(f"1. シンボルのピン数: {len(pins)}")
    if len(pins) != 361:
        fail.append(f"ピン数が 361 でない ({len(pins)})")
    dup = {n for n in nums if nums.count(n) > 1}
    if dup:
        fail.append(f"ピン番号が重複: {sorted(dup)[:10]}")
    else:
        print("   重複なし")

    print("2. ボール名の 1:1 対応")
    only_sym = set(nums) - set(ref_ball2pin)
    only_csv = set(ref_ball2pin) - set(nums)
    if only_sym or only_csv:
        fail.append(f"ボール名不一致 シンボルのみ={sorted(only_sym)[:5]} "
                    f"CSVのみ={sorted(only_csv)[:5]}")
    else:
        print("   OK")

    print("3. ピン名の一致")
    bad = [(n, nm, ref_ball2pin[n]) for _, nm, n in pins
           if n in ref_ball2pin and nm != ref_ball2pin[n]]
    if bad:
        fail.append(f"ピン名不一致 {len(bad)} 件: {bad[:5]}")
    else:
        print("   OK")

    print("4. フットプリントのパッドとの対応")
    try:
        import pcbnew
        fp = pcbnew.FootprintLoad(str(FPDIR), FPNAME)
        pads = sorted(p.GetNumber() for p in fp.Pads())
        if pads != sorted(nums):
            fail.append(f"パッド名不一致 (パッド {len(pads)} / ピン {len(nums)})")
        else:
            print(f"   OK ({len(pads)} パッド)")
    except ImportError:
        print("   スキップ (pcbnew が import できない)")

    print("5. 電源/GND ピンの電気タイプ")
    wrong = [(n, nm, t) for t, nm, n in pins
             if nm.startswith(("VDD", "VSS", "VBAT", "VREF", "V08CAP"))
             and t != "power_in"]
    if wrong:
        fail.append(f"power_in でない電源ピン {len(wrong)} 件: {wrong[:5]}")
    else:
        npwr = sum(1 for t, nm, _ in pins if t == "power_in")
        print(f"   OK ({npwr} ピンが power_in)")

    print()
    if fail:
        for f in fail:
            print(f"NG: {f}", file=sys.stderr)
        return 1
    print("すべて OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
