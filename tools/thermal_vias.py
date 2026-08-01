#!/usr/bin/env python3
"""放熱パッドに THERMAL_VIA_OK ルールエリアと放熱ビアを作る。

ハウスルール 14 + 衝突 1 の運用:
  - 放熱ビアは**フットプリントに焼き込まない**。基板側に実ビアとして打つ
  - via-in-pad の免除は `THERMAL_VIA_OK` という名前のルールエリアで囲んだ
    範囲だけ。こうすると「どこを意図的に例外にしたか」が基板上に残る
  - 免除箇所は docs/pcb/fab.md に記録し、業者に半田吸われ対策を確認する

ビア数はデータシートの推奨に従うのが原則だが、本設計の 3 部品はいずれも
推奨本数の記載が無いので、**パッド面積から格子状に配置する**（ハウスルール 14）。

**基板ファイルを書き換えるので KiCad で閉じてから実行すること**（CLAUDE.md）。

使い方:
    python3 tools/thermal_vias.py --dry-run
    python3 tools/thermal_vias.py
"""
import argparse
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

MIN_EP_MM = 2.0        # これ以上の角の SMD パッドを放熱パッドとみなす
VIA_DIA, VIA_DRILL = 0.6, 0.3     # ハウスルール 9 の 0.5A/個 が前提とする径
PITCH = 1.2            # 放熱ビアの格子ピッチ
EDGE = 0.35            # パッド端からビア外周までの余裕
AREA_NAME = "THERMAL_VIA_OK"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcb", default=str(PCB))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    import pcbnew
    b = pcbnew.LoadBoard(a.pcb)
    mm, MM = pcbnew.ToMM, pcbnew.FromMM

    # 作り直せるように、前回作った分を消す。
    # **ルールエリアの中にあるビア**を対象にする (GetIsFree() では拾えない)。
    areas = [z for z in b.Zones()
             if z.GetIsRuleArea() and z.GetZoneName() == AREA_NAME]
    old = 0
    for t in list(b.GetTracks()):
        if not isinstance(t, pcbnew.PCB_VIA):
            continue
        p = t.GetPosition()
        if any(z.Outline().Contains(pcbnew.VECTOR2I(p.x, p.y)) for z in areas):
            b.Remove(t)
            old += 1
    for z in areas:
        b.Remove(z)

    made = []
    for fp in b.GetFootprints():
        for pad in fp.Pads():
            try:
                if pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                    continue
            except Exception:
                continue
            w, h = mm(pad.GetSizeX()), mm(pad.GetSizeY())
            if w < MIN_EP_MM or h < MIN_EP_MM:
                continue
            c = pad.GetCenter()
            cx, cy = mm(c.x), mm(c.y)

            # --- ルールエリア (パッドと同じ範囲) ---
            z = pcbnew.ZONE(b)
            z.SetIsRuleArea(True)
            z.SetZoneName(AREA_NAME)
            z.SetDoNotAllowVias(False)
            z.SetDoNotAllowTracks(False)
            z.SetDoNotAllowPads(False)
            z.SetDoNotAllowZoneFills(False)
            z.SetLayerSet(pcbnew.LSET.AllCuMask())
            pts = pcbnew.VECTOR_VECTOR2I()
            for dx, dy in ((-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2)):
                pts.append(pcbnew.VECTOR2I_MM(round(cx+dx, 3), round(cy+dy, 3)))
            z.AddPolygon(pts)
            b.Add(z)

            # --- 放熱ビアの格子 ---
            usable_w = w - 2 * (EDGE + VIA_DIA / 2)
            usable_h = h - 2 * (EDGE + VIA_DIA / 2)
            nx = max(1, int(usable_w // PITCH) + 1)
            ny = max(1, int(usable_h // PITCH) + 1)
            sx = usable_w / (nx - 1) if nx > 1 else 0
            sy = usable_h / (ny - 1) if ny > 1 else 0
            n = 0
            for iy in range(ny):
                for ix in range(nx):
                    x = cx - usable_w / 2 + ix * sx
                    y = cy - usable_h / 2 + iy * sy
                    v = pcbnew.PCB_VIA(b)
                    v.SetPosition(pcbnew.VECTOR2I_MM(round(x, 3), round(y, 3)))
                    v.SetWidth(MM(VIA_DIA))
                    v.SetDrill(MM(VIA_DRILL))
                    v.SetViaType(pcbnew.VIATYPE_THROUGH)
                    v.SetNet(pad.GetNet())
                    b.Add(v)
                    n += 1
            made.append((fp.GetReference(), pad.GetNumber(), w, h,
                         pad.GetNetname(), nx, ny, n))

    if old:
        print(f"前回の放熱ビア {old} 本を消してから作り直した")
    print(f"{'部品':<5}{'パッド':<6}{'寸法':<14}{'ネット':<8}{'格子':<8}本数")
    for ref, num, w, h, net, nx, ny, n in made:
        print(f"{ref:<5}{num:<6}{w:.1f}x{h:.1f}mm{'':<3}{net:<8}{nx}x{ny}{'':<4}{n}")
    print(f"\nルールエリア {len(made)} 個 / 放熱ビア 計 {sum(m[7] for m in made)} 本")

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 0
    b.BuildListOfNets()
    pcbnew.SaveBoard(a.pcb, b)
    print(f"保存: {a.pcb}")
    print("**docs/pcb/fab.md の表を更新し、業者に半田吸われ対策を確認すること**")
    return 0


if __name__ == "__main__":
    sys.exit(main())
