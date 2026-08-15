#!/usr/bin/env python3
"""BGA 内のビアを、その BGA のファンアウト仕様に揃える (冪等)。

**なぜ要るか。**

BGA の中に手でビアを置こうとすると、KiCad はネットクラスの既定値を使う。
GND や電源は `Default` なので **0.6 / 0.3mm・クリアランス 0.2mm** になり、
`fanout.py` が打った既存ビア (U4/U50 は 0.45/0.25mm・実効 0.10mm) の隙間に
入らない。対話ルータは配置前の物に `insideCourtyard` の緩和を効かせられない
ので、**DRC は通る形なのに置けない**という状態になる (status.md 5.11 / 5.12)。

運用は「**BGA 内のビアは手で置かない**」と決めた (2026-08-16)。実際には

  - 既存ビアをコピー & ペーストする (寸法が正しく複製される)
  - あるいは置いたあとにこのスクリプトで揃える

のどちらか。**このスクリプトは後者の受け皿**で、検査にも使える。

仕様の出典は docs/pcb/fab.md「BGA ファンアウトの製造要求」。

使い方: KiCad を閉じてから
  python3 tools/normalize_bga_vias.py [--dry-run]
"""

import pathlib
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"

# docs/pcb/fab.md より。BGA ごとにボールピッチが違うので値も違う。
SPEC = {
    "U3": (0.50, 0.30),    # TFBGA361 0.8mm ピッチ
    "U4": (0.45, 0.25),    # BGA200   0.65mm
    "U50": (0.45, 0.25),   # LFBGA153 0.5mm
}


def main():
    dry = "--dry-run" in sys.argv
    b = pcbnew.LoadBoard(str(BOARD))

    # --- 読みを全部先に済ませる (status.md の pcbnew 注意) ---
    boxes = {}
    for f in b.GetFootprints():
        ref = f.GetReference()
        if ref in SPEC:
            bb = f.GetCourtyard(pcbnew.F_Cu).BBox()
            boxes[ref] = (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())

    targets = []
    for t in b.GetTracks():
        if t.GetClass() != "PCB_VIA":
            continue
        p = t.GetPosition()
        r = t.GetWidth(pcbnew.F_Cu) // 2
        for ref, (l, top, rt, bot) in boxes.items():
            # 完全内包のものだけ対象にする。またぐものは人が判断する。
            if l <= p.x - r and p.x + r <= rt and top <= p.y - r and p.y + r <= bot:
                want_d, want_h = (int(v * 1e6) for v in SPEC[ref])
                have_d, have_h = t.GetWidth(pcbnew.F_Cu), t.GetDrill()
                if (have_d, have_h) != (want_d, want_h):
                    targets.append((t, ref, p.x / 1e6, p.y / 1e6, t.GetNetname(),
                                    have_d / 1e6, have_h / 1e6, want_d, want_h))
                break

    if not targets:
        print("BGA 内のビアは全て仕様どおり")
        return 0

    print(f"仕様と違うビア {len(targets)} 本")
    for _, ref, x, y, net, hd, hh, wd, wh in targets:
        print(f"  {ref}  ({x:7.3f},{y:7.3f})  {net:12} "
              f"{hd:.2f}/{hh:.2f} -> {wd/1e6:.2f}/{wh/1e6:.2f}")
    if dry:
        print("(--dry-run のため書き込まない)")
        return 0

    # --- ここから書き ---
    for t, _, _, _, _, _, _, wd, wh in targets:
        t.SetWidth(wd)
        t.SetDrill(wh)
    print("refill ok =", pcbnew.ZONE_FILLER(b).Fill(b.Zones()))
    b.Save(str(BOARD))
    print("saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
