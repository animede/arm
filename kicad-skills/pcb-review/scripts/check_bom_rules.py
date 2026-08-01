#!/usr/bin/env python3
"""
ハウスルール 10, 17: 部品選定の規約を検査する。

  10. 電解コンデンサを使わずセラミックか POSCAP を使う
  17. 0.1uF までの C と R は基本的に 1005 (メートル法) とする

判定はフットプリント名と値フィールドに依存する。命名が KiCad 標準ライブラリと
異なる場合は --electrolytic-pattern / --size-pattern で調整すること。
検出漏れがあり得るので、これだけで OK とせず BOM も目視すること。

使い方:
    python3 check_bom_rules.py board.kicad_pcb
    python3 check_bom_rules.py board.kicad_pcb --check standard-size
    python3 check_bom_rules.py board.kicad_pcb --allow C12,R7

読み取り専用。
"""

import argparse
import re
import sys

try:
    import pcbnew
except ImportError:
    sys.exit("pcbnew が見つかりません。KiCad 同梱の Python から実行してください。")

# 電解コンデンサを示唆するフットプリント名の断片
ELECTROLYTIC = r"(CP_|C_Elec|Elec_|Radial_D|EIA-\d+_|_Aluminum|Nichicon|Panasonic_[A-Z]{2})"
# 1005 メートル法 (= 0402 インチ)
STD_SIZE = r"(1005Metric|_0402_)"

UNITS = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "f": 1e-15}


def parse_capacitance(value):
    """'100n' '0.1uF' '4.7uF' などをファラドに変換する。不明なら None。"""
    v = value.strip().replace("F", "").replace("f", "").strip()
    m = re.match(r"^([\d.]+)\s*([pnuµm])?$", v)
    if m:
        num, unit = m.group(1), m.group(2)
        try:
            return float(num) * (UNITS.get(unit, 1.0) if unit else 1.0)
        except ValueError:
            return None
    # 100n / 4u7 のような表記
    m = re.match(r"^(\d+)([pnuµm])(\d+)$", v)
    if m:
        whole, unit, frac = m.groups()
        try:
            return float(f"{whole}.{frac}") * UNITS.get(unit, 1.0)
        except ValueError:
            return None
    return None


def check_no_electrolytic(board, pattern, allow):
    findings = []
    rx = re.compile(pattern, re.IGNORECASE)
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref in allow:
            continue
        fpid = fp.GetFPIDAsString()
        if rx.search(fpid):
            findings.append({
                "severity": "error", "ref": ref,
                "footprint": fpid, "value": fp.GetValue(),
                "msg": "電解コンデンサの疑い。セラミックまたは POSCAP に変更してください",
            })
    if not findings:
        findings.append({"severity": "info",
                         "msg": "電解コンデンサらしきフットプリントは見つかりませんでした"})
    return findings


def check_standard_size(board, pattern, threshold_f, allow):
    findings = []
    rx = re.compile(pattern, re.IGNORECASE)
    unknown = []

    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref in allow:
            continue
        if not (ref.startswith("C") or ref.startswith("R")):
            continue

        fpid = fp.GetFPIDAsString()
        value = fp.GetValue()

        if ref.startswith("C"):
            cap = parse_capacitance(value)
            if cap is None:
                unknown.append(f"{ref}({value})")
                continue
            if cap > threshold_f:
                continue  # 0.1uF 超はサイズ指定の対象外

        if not rx.search(fpid):
            findings.append({
                "severity": "warning", "ref": ref,
                "footprint": fpid, "value": value,
                "msg": "1005 (0402インチ) ではありません。"
                       "例外なら理由を BOM か回路図に残してください",
            })

    if unknown:
        findings.append({
            "severity": "info",
            "msg": f"容量を解釈できず判定を保留した部品 {len(unknown)} 件: "
                   + ", ".join(unknown[:15]) + (" ..." if len(unknown) > 15 else ""),
        })
    if not findings:
        findings.append({"severity": "info", "msg": "サイズ規約に指摘なし"})
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("--check", action="append",
                    choices=("no-electrolytic", "standard-size"))
    ap.add_argument("--electrolytic-pattern", default=ELECTROLYTIC)
    ap.add_argument("--size-pattern", default=STD_SIZE)
    ap.add_argument("--threshold-uf", type=float, default=0.1,
                    help="このμF以下の C をサイズ規約の対象にする (既定 0.1)")
    ap.add_argument("--allow", default="",
                    help="例外として除外するリファレンスのカンマ区切り")
    args = ap.parse_args()

    allow = set(r.strip() for r in args.allow.split(",") if r.strip())
    board = pcbnew.LoadBoard(args.board)
    checks = args.check or ["no-electrolytic", "standard-size"]
    errors = 0

    runners = {
        "no-electrolytic": lambda: check_no_electrolytic(
            board, args.electrolytic_pattern, allow),
        "standard-size": lambda: check_standard_size(
            board, args.size_pattern, args.threshold_uf * 1e-6, allow),
    }

    for name in checks:
        print(f"\n=== {name} ===")
        for f in runners[name]():
            errors += f["severity"] == "error"
            loc = f" [{f['ref']}]" if "ref" in f else ""
            extra = f" ({f['footprint']})" if "footprint" in f else ""
            print(f"  [{f['severity']}]{loc} {f['msg']}{extra}")

    print(f"\nerror 件数: {errors}")
    print("フットプリント名に依存した判定です。検出漏れがあり得るため BOM も確認してください。")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
