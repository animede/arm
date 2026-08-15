#!/usr/bin/env python3
"""ZQ 校正抵抗 R31 を裏面へ逃がす (冪等)。

**なぜ**: R31 が F.Cu の U3-U4 回廊 (幅 2.65mm) の y 33.28〜34.31 を塞いでいて、
そこは byte0 が U4 に入る高さ (DQ4/5/6 が y33.65、DMI0/DQS0 が y34.45) と
重なっていた。DRC にもクリアランス違反が出ていた (status.md 5.13)。

**行き先**: 裏面 (64.775, 35.400)。U4 の真下。裏面の空き領域を全探索して、
**ZQ ボール A5 (65.175, 33.200) に最も近い収まる位置**を選んだ (2.24mm)。
AN5724 7.4「ZQ はボールから抵抗まで**できるだけ短く**」を満たすため。

古い接続配線 (DDR_ZQ_MEM / VDD2_DDR) は R31 のパッドから外れるので消す。
**引き直しは人がやる** (配線は自動化しない方針)。

使い方: KiCad を閉じてから `python3 tools/move_r31_back.py [--dry-run]`
"""

import pathlib
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"
REF = "R31"
NEW_XY = (64.775, 35.400)
NETS = ("DDR_ZQ_MEM",)          # R31 につながっていた配線のうち消す対象
KEEP_NET = "VDD2_DDR"           # 電源側は他とも共有しているので個別に見る


def main():
    dry = "--dry-run" in sys.argv
    b = pcbnew.LoadBoard(str(BOARD))

    # --- 読みを全部先に済ませる ---
    fp = None
    for f in b.GetFootprints():
        if f.GetReference() == REF:
            fp = f
            break
    if fp is None:
        print(f"{REF} が無い", file=sys.stderr)
        return 1

    on_back = b.GetLayerName(fp.GetLayer()) == "B.Cu"
    pos = (fp.GetPosition().x / 1e6, fp.GetPosition().y / 1e6)
    if on_back and abs(pos[0] - NEW_XY[0]) < 0.001 and abs(pos[1] - NEW_XY[1]) < 0.001:
        print("R31 は既に裏面の指定位置にある。何もしない")
        return 0

    old_pads = {p.GetPadName(): (p.GetPosition().x, p.GetPosition().y, p.GetNetname())
                for p in fp.Pads()}

    # 旧パッド位置に端点を持つ配線 = R31 につながっていたもの
    doomed = []
    for t in b.GetTracks():
        if t.GetClass() != "PCB_TRACK":
            continue
        s, e = t.GetStart(), t.GetEnd()
        for _, (px, py, net) in old_pads.items():
            if t.GetNetname() != net:
                continue
            if (abs(s.x - px) < 60000 and abs(s.y - py) < 60000) or \
               (abs(e.x - px) < 60000 and abs(e.y - py) < 60000):
                doomed.append(t)
                break

    print(f"R31 : ({pos[0]:.3f},{pos[1]:.3f}) {b.GetLayerName(fp.GetLayer())}"
          f" -> ({NEW_XY[0]},{NEW_XY[1]}) B.Cu")
    print(f"外れる配線 {len(doomed)} 本:")
    for t in doomed:
        s, e = t.GetStart(), t.GetEnd()
        print(f"   {t.GetNetname():12} {t.GetLayerName():6} "
              f"({s.x/1e6:7.3f},{s.y/1e6:7.3f})->({e.x/1e6:7.3f},{e.y/1e6:7.3f})")
    if dry:
        print("(--dry-run のため書き込まない)")
        return 0

    # --- ここから書き ---
    for t in doomed:
        b.Remove(t)
    if not on_back:
        fp.Flip(fp.GetPosition(), False)
    fp.SetPosition(pcbnew.VECTOR2I(int(NEW_XY[0] * 1e6), int(NEW_XY[1] * 1e6)))

    print("refill ok =", pcbnew.ZONE_FILLER(b).Fill(b.Zones()))
    b.Save(str(BOARD))
    print("saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
