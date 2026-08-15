#!/usr/bin/env python3
"""消えた電源プレーンを別の基板ファイルから復元する (冪等)。

2026-08-15 に KiCad 上の操作で `+3V3` プレーン (In3.Cu) と `BGA_ESCAPE`
ルールエリア 2 個が消えた (status.md 5.8)。ゾーンは配線と違って**消えても
DRC が静かなまま error 数だけ増える**ので、気づきにくい。

同じネット・同じ層のゾーンが既にあれば何もしない。

使い方: KiCad を閉じてから
  python3 tools/restore_plane.py <正常な基板ファイル> <ネット名> <層名>
"""

import pathlib
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"


def main():
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    src_path, net, layer_name = sys.argv[1], sys.argv[2], sys.argv[3]

    # --- 読みを先に全部済ませる ---
    src = pcbnew.LoadBoard(src_path)
    spec = None
    for z in src.Zones():
        if z.GetNetname() != net:
            continue
        if src.GetLayerName(z.GetLayer()) != layer_name:
            continue
        o = z.Outline()
        spec = dict(
            layer=z.GetLayer(),
            priority=z.GetAssignedPriority(),
            clearance=z.GetLocalClearance(),
            min_thickness=z.GetMinThickness(),
            pad_connection=z.GetPadConnection(),
            spoke=z.GetThermalReliefSpokeWidth(),
            gap=z.GetThermalReliefGap(),
            pts=[(o.CVertex(i, 0, -1).x, o.CVertex(i, 0, -1).y)
                 for i in range(o.VertexCount(0))],
        )
        break
    if spec is None:
        print(f"{src_path} に {net} / {layer_name} のゾーンが無い", file=sys.stderr)
        return 1
    del src

    b = pcbnew.LoadBoard(str(BOARD))
    for z in b.Zones():
        if z.GetNetname() == net and b.GetLayerName(z.GetLayer()) == layer_name:
            print(f"{net} / {layer_name} は既にある。何もしない")
            return 0

    # --- ここから書き ---
    z = pcbnew.ZONE(b)
    ls = pcbnew.LSET()
    ls.addLayer(spec["layer"])
    z.SetLayerSet(ls)
    z.SetNet(b.GetNetInfo().GetNetItem(net))
    z.SetAssignedPriority(spec["priority"])
    z.SetLocalClearance(spec["clearance"])
    z.SetMinThickness(spec["min_thickness"])
    z.SetPadConnection(spec["pad_connection"])
    z.SetThermalReliefSpokeWidth(spec["spoke"])
    z.SetThermalReliefGap(spec["gap"])
    o = z.Outline()
    o.NewOutline()
    for x, y in spec["pts"]:
        o.Append(x, y)
    b.Add(z)

    print(f"復元: {net} / {layer_name}  頂点 {len(spec['pts'])} 個  優先度 {spec['priority']}")
    print("refill ok =", pcbnew.ZONE_FILLER(b).Fill(b.Zones()))
    b.Save(str(BOARD))
    print("saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
