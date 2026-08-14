#!/usr/bin/env python3
"""同じ経路に重なっている配線を 1 本に減らす (冪等)。

**何が起きていたか。**

始点・終点・層・ネットが完全に同じ配線が 2 本重なっている箇所が 119 あった
(2026-08-14 に発見)。必ず「細い 0.13/0.15mm」と「太い 0.2mm」の組。
`route.py` で引いたあと設計幅で引き直したときに、**古いほうを消していない**。

同一ネットどうしなので DRC は何も言わないが、**銅は重ね合わせなので実際の
基板では太いほうの幅になる**。細く引いたつもりの区間が 0.2mm になっていた。

**残すのはどちらか。ネットで変える。**

  DDR ネットクラス   細いほうを残す。routing.md 6.1 が 55Ω のために
                     0.13 / 0.19mm と決めており、「0.2mm 区間は引き直す」
                     とも書いてある。**実形状が 0.2 -> 0.13/0.15 に変わる**
  それ以外           太いほうを残す。**実形状は変わらない** (重ね合わせで
                     もともと太いほうだったため)。電源は電流容量に効くので
                     細くしない (docs/pcb/net-currents.csv: VDDGPU 2.0A など)

使い方: KiCad を閉じてから `python3 tools/dedup_tracks.py [--dry-run]`
"""

import collections
import pathlib
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"


def main():
    dry = "--dry-run" in sys.argv
    b = pcbnew.LoadBoard(str(BOARD))

    # --- 読みを全部先に済ませる (status.md の pcbnew 注意) ---
    groups = collections.defaultdict(list)
    for t in b.GetTracks():
        if t.GetClass() != "PCB_TRACK":
            continue
        s, e = t.GetStart(), t.GetEnd()
        key = (min((s.x, s.y), (e.x, e.y)), max((s.x, s.y), (e.x, e.y)),
               t.GetLayer(), t.GetNetname())
        groups[key].append((t.GetWidth(), t.GetNetClassName(), t))

    doomed = []
    stats = collections.Counter()
    for (_, _, _, net), members in groups.items():
        if len(members) < 2:
            continue
        is_ddr = members[0][1].startswith("DDR_")
        # DDR は細いほうを残す / それ以外は太いほうを残す
        members.sort(key=lambda m: m[0], reverse=not is_ddr)
        keep, drop = members[0], members[1:]
        stats["DDR 細いほうを残す" if is_ddr else "その他 太いほうを残す"] += 1
        for _, _, t in drop:
            doomed.append((net, t))

    if not doomed:
        print("重複なし")
        return 0

    print(f"重複 {len(groups) - sum(1 for m in groups.values() if len(m) < 2)} 箇所 / "
          f"削除 {len(doomed)} 本")
    for k, v in stats.most_common():
        print(f"   {k}  {v} 箇所")
    if dry:
        print("(--dry-run のため書き込まない)")
        return 0

    # --- ここから書き ---
    for _, t in doomed:
        b.Remove(t)
    print("refill ok =", pcbnew.ZONE_FILLER(b).Fill(b.Zones()))
    b.Save(str(BOARD))
    print("saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
