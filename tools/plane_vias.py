#!/usr/bin/env python3
"""SMD パッドから内層プレーンへ落とすビアを打つ。配線の第 3 段階。

内層のベタは**ビアと THT パッドにしか繋がらない**。SMD パッドは表層／裏層に
しかないので、GND や電源のパッドはビアを打たないとプレーンに届かない。

ハウスルール 3:
  「デカップリングの効果は容量ではなく、電源ピン → コンデンサ → GND ビア →
    プレーン → GND ピン のループ面積で決まる。GND パッドからビアまで 1.0mm 以内」

なので、**GND と電源のパッドの脇 1.0mm 以内**にビアを置き、短いスタブで繋ぐ。

**基板ファイルを書き換えるので KiCad で閉じてから実行すること**（CLAUDE.md）。

使い方:
    python3 tools/plane_vias.py --dry-run
    python3 tools/plane_vias.py
"""
import argparse
import math
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

VIA_DIA, VIA_DRILL = 0.5, 0.3
STUB = 0.25            # スタブ幅 [mm]
CLEAR = 0.25           # 障害物との間隔 [mm]。穴同士の 0.25mm も満たす
MAX_D = 1.2            # ハウスルール 3 は 1.0mm。少し余裕を見て探索する
STEP = 0.05


def pad_radius(pcbnew, pd, mm):
    """パッドを円で近似したときの半径 [mm]。

    **矩形は対角の半分**（角を見落とすと 0.185mm しか空かない箇所が出る）。
    **円形は直径の半分**（対角を使うと 41% 過大になり、BGA のファンアウトが
    244 本から 45 本に激減した）。
    """
    w, h = mm(pd.GetSizeX()), mm(pd.GetSizeY())
    try:
        if pd.GetShape() in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL):
            return max(w, h) / 2
    except Exception:
        pass
    return math.hypot(w, h) / 2


def seg_dist(x1, y1, x2, y2, px, py):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcb", default=str(PCB))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    import pcbnew
    b = pcbnew.LoadBoard(a.pcb)
    mm, MM = pcbnew.ToMM, pcbnew.FromMM

    # **読み書きを混ぜない。** 読みを全部先に済ませる（pcbnew の型落ち対策）。
    tracks = list(b.GetTracks())
    obst = []
    targets = []
    bga_boxes = []
    for f in b.GetFootprints():
        ref = f.GetReference()
        pads = list(f.Pads())
        if len(pads) >= 100:          # BGA はファンアウト済みなので触らない
            xs = [mm(p.GetCenter().x) for p in pads]
            ys = [mm(p.GetCenter().y) for p in pads]
            bga_boxes.append((min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1))
        for pd in pads:
            c = pd.GetCenter()
            x, y = mm(c.x), mm(c.y)
            w, h = mm(pd.GetSizeX()), mm(pd.GetSizeY())
            obst.append((x, y, pad_radius(pcbnew, pd, mm)))
            n = pd.GetNetname()
            try:
                smd = pd.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
            except Exception:
                smd = False
            # 放熱パッドは tools/thermal_vias.py が担当済み
            if smd and n and len(pads) < 100 and not (w >= 2.0 and h >= 2.0):
                targets.append((ref, pd, n, x, y, w, h, f.GetLayer()))
    via_nets = []      # (x, y, net) — 「もう繋がっているか」の判定に使う
    for t in tracks:
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            obst.append((mm(p.x), mm(p.y), mm(t.GetWidth()) / 2))
            via_nets.append((mm(p.x), mm(p.y), t.GetNetname()))

    # **ビア禁止のルールエリアを避ける。**
    # microSD (J60) のようにフットプリントがキープアウトを持つ部品がある。
    # **b.Zones() にはフットプリント内のゾーンが出ない**ので、
    # フットプリント側も走査する。
    keepouts = []
    for z in b.Zones():
        try:
            if z.GetIsRuleArea() and z.GetDoNotAllowVias():
                keepouts.append(z)
        except Exception:
            pass
    # フットプリント内のキープアウトは座標系が違って Contains() が効かないので、
    # **そのフットプリントの外接矩形ごと避ける**（保守的だが確実）。
    ko_boxes = []
    for fk in b.GetFootprints():
        try:
            if any(z.GetIsRuleArea() and z.GetDoNotAllowVias() for z in fk.Zones()):
                bb = fk.GetBoundingBox(False, False)
                ko_boxes.append((mm(bb.GetLeft()), mm(bb.GetTop()),
                                 mm(bb.GetRight()), mm(bb.GetBottom())))
        except Exception:
            pass
    if ko_boxes:
        print(f"ビア禁止のフットプリント {len(ko_boxes)} 個の領域を避ける")

    def blocked(x, y):
        if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in ko_boxes):
            return True
        if not keepouts:
            return False
        v = pcbnew.VECTOR2I_MM(round(x, 3), round(y, 3))
        return any(z.Outline().Contains(v) for z in keepouts)

    # プレーンのあるネットだけが対象（ビアを打っても届かないネットは無意味）
    planes = {z.GetNetname() for z in b.Zones() if not z.GetIsRuleArea()}
    if not planes:
        print("プレーンが無い。先に tools/planes.py を実行すること", file=sys.stderr)
        return 2
    print(f"プレーンのあるネット: {sorted(planes)}")

    made = skipped = already = 0
    per = {}
    for ref, pd, net, px, py, pw, ph, layer in targets:
        if net not in planes:
            continue
        if any(x0 <= px <= x1 and y0 <= py <= y1
               for x0, y0, x1, y1 in bga_boxes):
            continue
        # **すでに同じネットのビアが 1.0mm 以内にあるなら不要**
        # !! ネットを見ること !! obst はネットを持たないので使えない。
        # 他ネットのビアが近いだけで飛ばすと、そのパッドは永久に
        # プレーンへ繋がらない。
        # (元の実装はここが `pass` で、判定そのものが効いていなかった。
        #  そのまま再実行すると同じパッドにビアを二重に打つ)
        if any(vn == net and math.hypot(px - vx, py - vy) <= MAX_D
               for vx, vy, vn in via_nets):
            already += 1
            continue
        best = None
        k = int(MAX_D / STEP)
        for iy in range(-k, k + 1):
            for ix in range(-k, k + 1):
                dx, dy = ix * STEP, iy * STEP
                d = math.hypot(dx, dy)
                if d < 0.2 or d > MAX_D:
                    continue
                if best is not None and d >= best[0]:
                    continue
                vx, vy = px + dx, py + dy
                if blocked(vx, vy):
                    continue
                # **対象パッド自身も障害物に含める。**
                # 除外すると、ビアがパッドの上に乗って
                # ハウスルール 5 (SMD パッドにビアを打たない) に違反する。
                # 放熱パッド (4.5mm 角など) では中に打ってしまう。
                if not all(math.hypot(vx - ox, vy - oy) >= orr + VIA_DIA / 2 + CLEAR
                           for ox, oy, orr in obst):
                    continue
                # スタブはパッドから出るので、対象パッドだけは経路判定から外す
                if not all(seg_dist(px, py, vx, vy, ox, oy)
                           >= orr + STUB / 2 + CLEAR
                           for ox, oy, orr in obst
                           if not (abs(ox - px) < 1e-6 and abs(oy - py) < 1e-6)):
                    continue
                best = (d, vx, vy)
        if best is None:
            skipped += 1
            continue
        _, vx, vy = best
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(pcbnew.VECTOR2I_MM(round(vx, 3), round(vy, 3)))
        v.SetWidth(MM(VIA_DIA)); v.SetDrill(MM(VIA_DRILL))
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetNet(pd.GetNet())
        b.Add(v)
        obst.append((vx, vy, VIA_DIA / 2))
        via_nets.append((vx, vy, net))

        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I_MM(round(px, 3), round(py, 3)))
        t.SetEnd(pcbnew.VECTOR2I_MM(round(vx, 3), round(vy, 3)))
        t.SetWidth(MM(STUB))
        t.SetLayer(layer)
        t.SetNet(pd.GetNet())
        b.Add(t)
        made += 1
        per[net] = per.get(net, 0) + 1

    print(f"\nビア {made} 本 / 置けなかった {skipped} 個 / "
          f"既にビアがあって不要 {already} 個")
    for n, c in sorted(per.items(), key=lambda x: -x[1]):
        print(f"  {n:<14} {c:>4} 本")

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 0
    filler = pcbnew.ZONE_FILLER(b)
    filler.Fill(b.Zones())
    b.BuildListOfNets()
    pcbnew.SaveBoard(a.pcb, b)
    print(f"保存: {a.pcb}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
