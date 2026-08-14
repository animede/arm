#!/usr/bin/env python3
"""BGA のエスケープ用ルールエリア `BGA_ESCAPE` を作る (冪等)。

**なぜ要るか。**

`arm.kicad_dru` の `bga_fanout_track` は BGA 内のスタブだけ 0.10mm 幅を許す
つもりで `A.insideCourtyard('U3')` と書いていたが、**KiCad の
`insideCourtyard` / `insideArea` は「一部でも重なれば真」**（実験で確認）。
そのため BGA から出た 6mm の 0.1mm 配線まで免除されてしまい、
2026-08-04 の DDR CK 配線では 9 区間のうち DRC が捕まえたのは 1 区間だけだった。

`A.enclosedByArea('名前')` は**完全に内包されている場合だけ真**になる
（同じ実験で確認）。これに切り替えると「BGA から出た配線」は免除されなくなる。
ただし courtyard に対する完全包含の述語は無いので、**ルールエリアを実体として
基板に置く必要がある**。それがこのスクリプト。

エリアの形は各 BGA のコートヤードの外接矩形。全銅箔層に置く。

使い方: KiCad を閉じてから `python3 tools/bga_escape_area.py`
"""

import pathlib
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"
AREA_NAME = "BGA_ESCAPE"
BGAS = ("U3", "U4", "U50")


def main():
    b = pcbnew.LoadBoard(str(BOARD))

    # --- 読みを先に全部済ませる (status.md の pcbnew 注意) ---
    boxes = {}
    for f in b.GetFootprints():
        ref = f.GetReference()
        if ref in BGAS:
            bb = f.GetCourtyard(pcbnew.F_Cu).BBox()
            boxes[ref] = (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())
    missing = [r for r in BGAS if r not in boxes]
    if missing:
        print("見つからない BGA:", missing, file=sys.stderr)
        return 1

    stale = [z for z in b.Zones() if z.GetIsRuleArea() and z.GetZoneName() == AREA_NAME]

    # --- ここから書き ---
    for z in stale:
        b.Remove(z)

    cu = pcbnew.LSET()
    for i in range(b.GetCopperLayerCount()):
        cu.addLayer(b.GetEnabledLayers().CuStack()[i])

    for ref in BGAS:
        left, top, right, bottom = boxes[ref]
        z = pcbnew.ZONE(b)
        z.SetIsRuleArea(True)
        z.SetZoneName(AREA_NAME)
        z.SetLayerSet(cu)
        # 何も禁止しない。DRC の式から参照するためだけのエリア。
        for setter in ("SetDoNotAllowTracks", "SetDoNotAllowVias", "SetDoNotAllowPads",
                       "SetDoNotAllowZoneFills", "SetDoNotAllowFootprints"):
            fn = getattr(z, setter, None)
            if fn is not None:
                fn(False)
        o = z.Outline()
        o.NewOutline()
        for x, y in ((left, top), (right, top), (right, bottom), (left, bottom)):
            o.Append(x, y)
        b.Add(z)
        print(f"  {AREA_NAME}  {ref}  "
              f"({left/1e6:.2f},{top/1e6:.2f})-({right/1e6:.2f},{bottom/1e6:.2f})")

    b.Save(str(BOARD))
    print(f"古いエリア {len(stale)} 個を置き換えて {len(BGAS)} 個を作成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
