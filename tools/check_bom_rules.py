#!/usr/bin/env python3
"""回路図のネットリストを docs/pcb/layout-rules.md の BOM 系ルールで検査する。

**読み取り専用。** KiCad で開いたままでも実行してよい。

- ルール 10: 電解コンデンサを使わずセラミックか POSCAP を使う
- ルール 17: 0.1uF までの C と R は基本的に 1005 とする

使い方:
    python3 tools/check_bom_rules.py
    python3 tools/check_bom_rules.py --check standard-size

終了コード: 違反があれば 1。
"""
import argparse
import pathlib
import re
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
SCH = REPO / "arm.kicad_sch"

# ルール 17 の標準サイズ。1005 (メートル法) = 0402 (インチ)
STD_SIZE = "0402_1005Metric"

# ルール 10 で弾く。液体電解とアルミ電解のフットプリント名に出る語。
ELECTROLYTIC = ("CP_Elec", "CP_Radial", "C_Elec", "Elec_", "_Elec")

# 値が「要確定」「TBD」等のものは未確定として別枠で報告する。
UNDECIDED = ("要確定", "TBD", "tbd")


def load_netlist(sch):
    """kicad-cli でネットリストを吐かせて (ref, value, footprint) を返す。"""
    with tempfile.NamedTemporaryFile(suffix=".net", delete=False) as f:
        out = f.name
    r = subprocess.run(["kicad-cli", "sch", "export", "netlist",
                        "--format", "kicadsexpr", "-o", out, str(sch)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr.strip() or "kicad-cli が失敗した", file=sys.stderr)
        return None
    t = pathlib.Path(out).read_text(encoding="utf-8")
    pathlib.Path(out).unlink(missing_ok=True)
    comps = []
    for m in re.finditer(
            r'\(comp\s*\n\s*\(ref "([^"]*)"\)[\s\S]*?\(value "([^"]*)"\)'
            r'([\s\S]*?)(?=\n\t\t\(comp|\n\t\)\n)', t):
        ref, val, rest = m.group(1), m.group(2), m.group(3)
        fpm = re.search(r'\(footprint "([^"]*)"\)', rest)
        comps.append((ref, val, fpm.group(1) if fpm else ""))
    return comps


def parse_farads(v):
    """'0.1uF/16V' -> 1e-7。読めなければ None。"""
    m = re.match(r'\s*([\d.]+)\s*(p|n|u|µ|m)?F', v, re.I)
    if not m:
        return None
    mult = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3}
    return float(m.group(1)) * mult.get((m.group(2) or "").lower(), 1.0)


def chk_no_electrolytic(comps, rep):
    hit = [(r, v, f) for r, v, f in comps
           if any(k in f for k in ELECTROLYTIC)]
    if hit:
        for r, v, f in hit:
            rep.append(("NG", "no-electrolytic", f"{r} ({v}) が電解コンデンサ: {f}"))
    else:
        caps = [c for c in comps if c[0].startswith("C")]
        rep.append(("情報", "no-electrolytic",
                    f"コンデンサ {len(caps)} 個。電解コンデンサは無い"))


def chk_standard_size(comps, rep):
    small, big, undecided, nofp = [], [], [], []
    for ref, val, fp in comps:
        is_r = ref.startswith("R")
        is_c = ref.startswith("C")
        if not (is_r or is_c):
            continue
        if not fp:
            nofp.append(ref)
            continue
        if any(k in val for k in UNDECIDED):
            undecided.append((ref, val, fp))
            continue
        if is_c:
            f = parse_farads(val)
            if f is None:
                undecided.append((ref, val, fp))
                continue
            if f > 0.1e-6:          # 0.1uF 超はサイズ指定なし
                big.append(ref)
                continue
        small.append((ref, val, fp))

    bad = [(r, v, f) for r, v, f in small if STD_SIZE not in f]
    for r, v, f in bad:
        rep.append(("NG", "standard-size",
                    f"{r} ({v}) が 1005 でない: {f}"))
    rep.append(("情報", "standard-size",
                f"対象 {len(small)} 個中 {len(small)-len(bad)} 個が 1005。"
                f"0.1uF 超のため対象外 {len(big)} 個"))
    for r, v, f in undecided:
        rep.append(("警告", "standard-size",
                    f"{r} の値が未確定なので判定できない: 値「{v}」/ {f}"))
    for r in nofp:
        rep.append(("警告", "standard-size", f"{r} にフットプリントが無い"))


def chk_duplicate_ref(comps, rep):
    """同じ参照指定子に別の部品が割り当たっていないか。

    **ERC はこれを検出しない。** 見逃すと BOM が壊れる。

    ネットリストではマルチユニット部品も 1 回しか現れないので、
    「出現回数が 2 以上」＝そのまま衝突。値とフットプリントが同一の
    衝突も拾えるので、この判定にしている。
    """
    import collections
    d = collections.defaultdict(list)
    for ref, val, fp in comps:
        d[ref].append((val, fp))
    dup = {r: v for r, v in d.items() if len(v) > 1}
    for ref, lst in sorted(dup.items()):
        detail = " / ".join(f"{v} ({fp.split(':')[-1]})" for v, fp in lst)
        rep.append(("NG", "duplicate-ref",
                    f"{ref} に {len(lst)} 個の部品が割り当たっている: {detail}"))
    rep.append(("情報", "duplicate-ref",
                f"参照 {len(d)} 種 / 出現 {len(comps)} 回。重複 {len(dup)} 件"))


CHECKS = {"no-electrolytic": chk_no_electrolytic,
          "standard-size": chk_standard_size,
          "duplicate-ref": chk_duplicate_ref}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sch", default=str(SCH))
    ap.add_argument("--check", action="append", choices=sorted(CHECKS),
                    help="省略すると全部")
    ap.add_argument("--warn-only", action="store_true")
    a = ap.parse_args()

    comps = load_netlist(pathlib.Path(a.sch))
    if comps is None:
        return 2
    print(f"回路図: {pathlib.Path(a.sch).name}  部品 {len(comps)} 個")

    rep = []
    for name in (a.check or sorted(CHECKS)):
        CHECKS[name](comps, rep)

    cur = None
    for lvl, chk, msg in sorted(rep, key=lambda x: (x[1], x[0])):
        if chk != cur:
            print(f"\n[{chk}]")
            cur = chk
        print(f"  {lvl:<4} {msg}")

    ng = sum(1 for l, _, _ in rep if l == "NG")
    print(f"\n違反 {ng} 件")
    return 1 if (ng and not a.warn_only) else 0


if __name__ == "__main__":
    sys.exit(main())
