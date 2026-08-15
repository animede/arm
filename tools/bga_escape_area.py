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

# --- U3-U4 間の回廊 (2026-08-15 追加) ------------------------------------
# BGA の中は bga_fanout_* が緩めているが、**回廊には緩和が無かった**ため
# ネットクラスの 0.2mm と基板既定の穴クリアランス 0.25mm が効き、
# 0.45mm ビアでも占有幅 0.85mm になって並べられなかった。
# AN5724 6.1 は「メモリや MPU のごく近傍では S-3S の例外を認める」としており、
# 幅 2.65mm の BGA 間はそこに当たる。値は U3 と同じ (0.125 / 0.15mm) にして
# 製造クラスを変えない (docs/pcb/fab.md)。
CHANNEL_NAME = "DDR_CHANNEL"
CHANNEL_BOX = (60.5, 20.0, 64.5, 43.0)   # x0, y0, x1, y1 [mm]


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

    stale = [z for z in b.Zones() if z.GetIsRuleArea()
             and z.GetZoneName() in (AREA_NAME, CHANNEL_NAME)]

    # --- ここから書き ---
    for z in stale:
        b.Remove(z)

    cu = pcbnew.LSET()
    for i in range(b.GetCopperLayerCount()):
        cu.addLayer(b.GetEnabledLayers().CuStack()[i])

    def add_area(name, left, top, right, bottom, label):
        z = pcbnew.ZONE(b)
        z.SetIsRuleArea(True)
        z.SetZoneName(name)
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
            o.Append(int(x), int(y))
        b.Add(z)
        print(f"  {name:12} {label:4} "
              f"({left/1e6:.2f},{top/1e6:.2f})-({right/1e6:.2f},{bottom/1e6:.2f})")

    for ref in BGAS:
        add_area(AREA_NAME, *boxes[ref], ref)
    add_area(CHANNEL_NAME, *(v * 1e6 for v in CHANNEL_BOX), "U3-U4")

    b.Save(str(BOARD))
    print(f"古いエリア {len(stale)} 個を置き換えて {len(BGAS) + 1} 個を作成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
