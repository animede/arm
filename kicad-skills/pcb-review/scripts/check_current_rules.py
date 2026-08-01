#!/usr/bin/env python3
"""
ハウスルール 8, 9: 電流に応じた配線幅とビア数を検査する。

電流値は基板データから推定できないため、docs/pcb/net-currents.csv に宣言する。

    net,current_a,note
    +12V,3.0,モータ電源
    +5V,1.5,
    +3V3,0.8,

配線幅は IPC-2221 の式で算出する。

    I = k * dT^0.44 * A^0.725      (A: 断面積 mil², I: A, dT: 温度上昇 K)
    k = 0.048 (外層) / 0.024 (内層)

使い方:
    python3 check_current_rules.py board.kicad_pcb docs/pcb/net-currents.csv
    python3 check_current_rules.py board.kicad_pcb nets.csv --delta-t 20 --oz 2

読み取り専用。KiCad で開いたまま実行してよい。
"""

import argparse
import csv
import math
import sys

try:
    import pcbnew
except ImportError:
    sys.exit("pcbnew が見つかりません。KiCad 同梱の Python から実行してください。")

MM = 1_000_000
MIL_TO_MM = 0.0254
OZ_TO_MIL = 1.378  # 銅箔 1oz の厚み


def to_mm(iu):
    return iu / MM


def required_width_mm(current_a, delta_t, oz, external=True):
    """IPC-2221 による必要配線幅 (mm)。"""
    k = 0.048 if external else 0.024
    area_mil2 = (current_a / (k * delta_t ** 0.44)) ** (1 / 0.725)
    width_mil = area_mil2 / (oz * OZ_TO_MIL)
    return width_mil * MIL_TO_MM


def load_currents(path):
    """コメント行 (#) を除いて CSV を読む。

    先頭のコメント行を DictReader に渡すとヘッダとして解釈されてしまうため、
    先に取り除いてから渡す。
    """
    with open(path, newline="", encoding="utf-8") as f:
        lines = [ln for ln in f if not ln.lstrip().startswith("#") and ln.strip()]
    if not lines:
        return {}

    out = {}
    for row in csv.DictReader(lines):
        net = (row.get("net") or "").strip()
        if not net:
            continue
        try:
            out[net] = float(row["current_a"])
        except (KeyError, TypeError, ValueError):
            print(f"警告: {net} の current_a を読めません。スキップします",
                  file=sys.stderr)
    return out


def check_trace_width(board, currents, delta_t, oz):
    findings = []
    outer = {pcbnew.F_Cu, pcbnew.B_Cu}
    per_net = {}

    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            continue
        net = t.GetNetname()
        if net not in currents:
            continue
        layer = t.GetLayer()
        w = to_mm(t.GetWidth())
        key = (net, layer)
        cur = per_net.get(key)
        if cur is None or w < cur[0]:
            p = t.GetStart()
            per_net[key] = (w, (to_mm(p.x), to_mm(p.y)))

    for (net, layer), (w, at) in sorted(per_net.items()):
        need = required_width_mm(currents[net], delta_t, oz, layer in outer)
        lname = board.GetLayerName(layer)
        entry = {
            "net": net, "layer": lname,
            "current_a": currents[net],
            "min_width_mm": round(w, 3), "required_mm": round(need, 3),
            "at": [round(at[0], 1), round(at[1], 1)],
        }
        if w < need:
            entry["severity"] = "error"
            entry["msg"] = (f"{currents[net]}A に対し最小幅 {w:.3f}mm "
                            f"(必要 {need:.3f}mm, dT={delta_t}K, {oz}oz)")
        else:
            entry["severity"] = "info"
            entry["msg"] = f"{currents[net]}A / 最小幅 {w:.3f}mm (必要 {need:.3f}mm)"
        findings.append(entry)

    missing = set(currents) - {n for n, _ in per_net}
    for net in sorted(missing):
        findings.append({"severity": "warning", "net": net,
                         "msg": "CSV に宣言があるが基板上に配線が見つかりません"})
    return findings


def check_via_current(board, currents, per_via_a, cluster_mm):
    """ビア 1 個 0.5A を前提に、ネットごとのビア本数を検査する。

    限界: 本数は「そのネットのビア総数」で数えている。
    基板の別々の場所に散っていても合計されるため、
    層移動する箇所ごとの本数は保証しない。最大クラスタも併記するので、
    総数を満たしていてもクラスタが小さい場合は目視で確認すること。
    """
    findings = []
    vias = {}
    for t in board.GetTracks():
        if t.Type() != pcbnew.PCB_VIA_T:
            continue
        net = t.GetNetname()
        if net in currents:
            p = t.GetPosition()
            vias.setdefault(net, []).append((to_mm(p.x), to_mm(p.y)))

    for net, amps in sorted(currents.items()):
        pts = vias.get(net, [])
        need = math.ceil(amps / per_via_a)

        # 単純な距離ベースのクラスタリングで最大の塊を求める
        largest, unvisited = 0, list(pts)
        while unvisited:
            seed = unvisited.pop()
            group, queue = [seed], [seed]
            while queue:
                a = queue.pop()
                rest = []
                for b in unvisited:
                    if math.dist(a, b) <= cluster_mm:
                        group.append(b)
                        queue.append(b)
                    else:
                        rest.append(b)
                unvisited = rest
            largest = max(largest, len(group))

        entry = {"net": net, "current_a": amps,
                 "vias": len(pts), "required": need, "largest_cluster": largest}
        if len(pts) < need:
            entry["severity"] = "error"
            entry["msg"] = (f"{amps}A に対しビア {len(pts)} 本 "
                            f"(必要 {need} 本 @ {per_via_a}A/個)")
        elif largest < need:
            entry["severity"] = "warning"
            entry["msg"] = (f"総数 {len(pts)} 本は足りるが、"
                            f"{cluster_mm}mm 以内にまとまっているのは最大 {largest} 本 "
                            f"(必要 {need} 本)。層移動箇所を目視で確認してください")
        else:
            entry["severity"] = "info"
            entry["msg"] = f"{amps}A / ビア {len(pts)} 本 (必要 {need} 本)"
        findings.append(entry)
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("currents_csv")
    ap.add_argument("--check", action="append",
                    choices=("trace-width", "via-current"))
    ap.add_argument("--delta-t", type=float, default=10.0,
                    help="許容温度上昇 K (既定 10)")
    ap.add_argument("--oz", type=float, default=1.0,
                    help="銅箔厚 oz。35um = 1oz (既定 1.0)")
    ap.add_argument("--per-via", type=float, default=0.5,
                    help="ビア 1 個あたりの許容電流 A (既定 0.5)")
    ap.add_argument("--cluster", type=float, default=5.0,
                    help="ビアを同一箇所とみなす距離 mm (既定 5.0)")
    args = ap.parse_args()

    currents = load_currents(args.currents_csv)
    if not currents:
        sys.exit(f"{args.currents_csv} から電流値を読めませんでした")

    board = pcbnew.LoadBoard(args.board)
    checks = args.check or ["trace-width", "via-current"]
    errors = 0

    if "trace-width" in checks:
        print("=== trace-width (IPC-2221) ===")
        for f in check_trace_width(board, currents, args.delta_t, args.oz):
            errors += f["severity"] == "error"
            loc = f" [{f['net']}/{f.get('layer', '')}]"
            print(f"  [{f['severity']}]{loc} {f['msg']}")

    if "via-current" in checks:
        print("\n=== via-current ===")
        for f in check_via_current(board, currents, args.per_via, args.cluster):
            errors += f["severity"] == "error"
            print(f"  [{f['severity']}] [{f['net']}] {f['msg']}")

    print(f"\nerror 件数: {errors}")
    print("IPC-2221 の値は出発点です。長距離配線では電圧降下のほうが支配的になります。")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
