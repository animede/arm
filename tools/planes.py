#!/usr/bin/env python3
"""内層のプレーンを作る。配線の第 2 段階。

`docs/pcb/stackup.md` の 6 層構成:

    L1 (F.Cu)   信号 + 配線後にベタ GND     基準面 L2
    L2 (In1.Cu) **ベタ GND（分割しない）**
    L3 (In2.Cu) 電源 + 信号                 基準面 L2
    L4 (In3.Cu) 電源 + 信号                 基準面 L5
    L5 (In4.Cu) **ベタ GND（分割しない）**
    L6 (B.Cu)   信号 + 配線後にベタ GND     基準面 L5

ここで作るのは **L2 と L5 のベタ GND** と、**L3/L4 の電源プレーン**。

L2/L5 を分割してはいけない。L1/L3 と L4/L6 の唯一の連続した基準面であり、
ここを切ると全信号のリターンパスが壊れる（stackup.md）。

表層のベタ GND は**配線が終わってから**貼る（ハウスルール 2 の順序）。

**基板ファイルを書き換えるので KiCad で閉じてから実行すること**（CLAUDE.md）。

使い方:
    python3 tools/planes.py --dry-run
    python3 tools/planes.py
"""
import argparse
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

EDGE = 0.5             # 基板端からの後退量 [mm]。min_copper_edge_clearance と同じ
GND = "GND"

# L3 / L4 に置く電源プレーン。(層, ネット, 優先度)
# 優先度が大きいほど上（他のゾーンを削る側）。狭い領域のレールを大きくする。
POWER = [
    ("In2.Cu", "VDDCORE",     30),
    ("In2.Cu", "VDD2_DDR",    30),
    ("In2.Cu", "VDDCPU",      30),
    ("In3.Cu", "+3V3",        20),
    ("In3.Cu", "+5V_IN",      20),
    ("In3.Cu", "VDD",         20),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcb", default=str(PCB))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--gnd-only", action="store_true",
                    help="L2/L5 のベタ GND だけ作る")
    a = ap.parse_args()

    import pcbnew
    b = pcbnew.LoadBoard(a.pcb)
    mm, MM = pcbnew.ToMM, pcbnew.FromMM

    # 外形の外接矩形
    pts = []
    for d in b.GetDrawings():
        if d.GetLayerName() == "Edge.Cuts":
            bb = d.GetBoundingBox()
            pts += [(mm(bb.GetLeft()), mm(bb.GetTop())),
                    (mm(bb.GetRight()), mm(bb.GetBottom()))]
    if not pts:
        print("Edge.Cuts が無い", file=sys.stderr)
        return 2
    x0 = min(p[0] for p in pts) + EDGE
    y0 = min(p[1] for p in pts) + EDGE
    x1 = max(p[0] for p in pts) - EDGE
    y1 = max(p[1] for p in pts) - EDGE

    # 作り直せるように、前回のプレーンを消す（ルールエリアは残す）
    removed = 0
    for z in list(b.Zones()):
        if not z.GetIsRuleArea():
            b.Remove(z)
            removed += 1

    def add(layer, net, prio, rect=None):
        z = pcbnew.ZONE(b)
        z.SetLayer(b.GetLayerID(layer))
        ni = b.FindNet(net)
        if ni is None:
            return None
        z.SetNet(ni)
        z.SetAssignedPriority(prio)
        z.SetLocalClearance(MM(0.25))
        z.SetMinThickness(MM(0.20))
        # ハウスルール 4: ベタ GND のパッドはサーマル処理。
        # 例外（バイパス C と放熱パッド）は個別にソリッド指定する（衝突 2・3）。
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(MM(0.3))
        z.SetThermalReliefSpokeWidth(MM(0.4))
        p = pcbnew.VECTOR_VECTOR2I()
        ax, ay, bx, by = rect or (x0, y0, x1, y1)
        for cx, cy in ((ax, ay), (bx, ay), (bx, by), (ax, by)):
            p.append(pcbnew.VECTOR2I_MM(round(cx, 3), round(cy, 3)))
        z.AddPolygon(p)
        b.Add(z)
        return z

    made = []
    for lay in ("In1.Cu", "In4.Cu"):
        if add(lay, GND, 10):
            made.append((lay, GND, "全面"))

    if not a.gnd_only:
        # 電源プレーンは「そのネットのパッド／ビアを囲む矩形」に限定する。
        # 全面にすると同じ層のレール同士がぶつかる。
        loc = {}
        for fp in b.GetFootprints():
            for pad in fp.Pads():
                n = pad.GetNetname()
                if n:
                    c = pad.GetCenter()
                    loc.setdefault(n, []).append((mm(c.x), mm(c.y)))
        for t in b.GetTracks():
            if isinstance(t, pcbnew.PCB_VIA):
                n = t.GetNetname()
                if n:
                    p = t.GetPosition()
                    loc.setdefault(n, []).append((mm(p.x), mm(p.y)))
        for lay, net, prio in POWER:
            q = loc.get(net) or loc.get("/" + net)
            if not q or len(q) < 2:
                continue
            m = 2.0        # 余裕
            r = (max(x0, min(p[0] for p in q) - m),
                 max(y0, min(p[1] for p in q) - m),
                 min(x1, max(p[0] for p in q) + m),
                 min(y1, max(p[1] for p in q) + m))
            if add(lay, net, prio, r):
                made.append((lay, net,
                             f"{r[2]-r[0]:.0f} x {r[3]-r[1]:.0f} mm / パッド {len(q)}"))

    if removed:
        print(f"前回のプレーン {removed} 枚を消してから作り直した")
    print(f"{'層':<8}{'ネット':<12}範囲")
    for lay, net, note in made:
        print(f"{lay:<8}{net:<12}{note}")

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 0

    filler = pcbnew.ZONE_FILLER(b)
    filler.Fill(b.Zones())
    b.BuildListOfNets()
    pcbnew.SaveBoard(a.pcb, b)
    print(f"\nプレーン {len(made)} 枚を作成してフィルした")
    print(f"保存: {a.pcb}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
