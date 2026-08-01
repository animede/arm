#!/usr/bin/env python3
"""BGA のファンアウト（ドッグボーン）ビアを作る。配線の第一歩。

外周 2 リングのボールは表層で逃がせるが、それより内側は内層へ落とすしかない。
そのためのビアと、ボールからビアまでの短いスタブを置く。

**格子の「穴」を決め打ちしない。** eMMC (0.5mm ピッチ) のように中央が
間引かれているパッケージでは、決め打ちだと置けない。実際に空いている場所を
探索する。

  U3  TFBGA361 0.8mm  対角の隙間 0.156mm (ビア 0.5mm) → 素直に置ける
  U4  BGA200   0.65mm 対角の隙間 0.100mm (ビア 0.45mm) → 際どい
  U50 LFBGA153 0.5mm  対角の隙間 **負**  → 間引かれた領域を使うしかない

**基板ファイルを書き換えるので KiCad で閉じてから実行すること**（CLAUDE.md）。

使い方:
    python3 tools/fanout.py --dry-run
    python3 tools/fanout.py
"""
import argparse
import math
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

# BGA ごとの設定: (参照, ビア径, ドリル, スタブ幅, 表層で逃がすリング数, クリアランス)
# **クリアランスはピッチごとに変える。** 0.65mm ピッチで 0.125mm を要求すると
# 信号ボール 7 本が置けなくなる。0.1mm は 0.65mm ピッチ BGA の業界標準。
BGAS = [
    ("U3",  0.50, 0.30, 0.15, 2, 0.125),
    ("U4",  0.45, 0.25, 0.13, 2, 0.100),
    ("U50", 0.45, 0.25, 0.13, 2, 0.100),
]
SEARCH = 1.6           # ボールからビアを探す半径 [mm]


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
    """線分 (x1,y1)-(x2,y2) と点 (px,py) の距離。"""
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

    # **読み取りを全部先に済ませる。**
    # pcbnew は GetFootprints() を回したあとに GetTracks() を呼ぶと
    # 型が落ちて失敗することがある。読みと書きを混ぜない。
    tracks = list(b.GetTracks())

    # **フットプリントは削除より先に掴んでおく。**
    # b.Remove() を回したあとだと GetFootprints()/FindFootprintByReference() が
    # 型の落ちた SwigPyObject を返し、メソッドを呼べなくなる (pcbnew の癖)。
    want = {r for r, *_ in BGAS}
    fps = {}
    allpads = []
    for f in b.GetFootprints():
        r = f.GetReference()
        for pd in f.Pads():
            c = pd.GetCenter()
            allpads.append((mm(c.x), mm(c.y), pad_radius(pcbnew, pd, mm)))
        if r in want:
            fps[r] = (f, [(pd, mm(pd.GetCenter().x), mm(pd.GetCenter().y),
                           mm(pd.GetSizeX()) / 2) for pd in f.Pads()],
                      f.GetLayer())

    # 作り直せるように、前回のファンアウトを消す。
    # **ネットが付いていて配線に繋がっていないビア**と、BGA 内の短いスタブが対象。
    areas = [z for z in b.Zones()
             if z.GetIsRuleArea() and z.GetZoneName() == "THERMAL_VIA_OK"]

    def in_thermal(p):
        return any(z.Outline().Contains(pcbnew.VECTOR2I(p.x, p.y)) for z in areas)

    removed = 0
    for t in tracks:
        if isinstance(t, pcbnew.PCB_VIA):
            if not in_thermal(t.GetPosition()):
                b.Remove(t); removed += 1
        elif mm(t.GetLength()) < 1.5:      # ファンアウトのスタブ
            b.Remove(t); removed += 1

    # 残したビア (放熱ビア) も障害物として扱う
    kept_vias = [(mm(v.GetPosition().x), mm(v.GetPosition().y),
                  mm(v.GetWidth()) / 2)
                 for v in tracks
                 if isinstance(v, pcbnew.PCB_VIA) and in_thermal(v.GetPosition())]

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

    total_via = total_stub = 0
    report = []
    for ref, vdia, vdrill, sw, skin, CLEAR in BGAS:
        if ref not in fps:
            continue
        fp, pads, fplayer = fps[ref]
        xs = sorted({round(x, 2) for _, x, _, _ in pads})
        ys = sorted({round(y, 2) for _, _, y, _ in pads})
        pitch = min([q - p for p, q in zip(xs, xs[1:])] or [0.8])

        # 占有物: **基板上の全フットプリントのパッド**と、すでに置いたビア。
        # 貫通ビアは全層に効くので、裏面の部品も避けなければならない
        # (最初は BGA 自身のパッドしか見ておらず、裏面の受動部品と短絡した)。
        obst = list(allpads) + kept_vias

        need = []
        for p, x, y, r in pads:
            n = p.GetNetname()
            if not n:
                continue
            ci = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
            ri = min(range(len(ys)), key=lambda i: abs(ys[i] - y))
            depth = min(ci, len(xs) - 1 - ci, ri, len(ys) - 1 - ri)
            if depth >= skin:                     # 内側 = ビアが要る
                need.append((depth, p, x, y))
        # **信号を最優先。** 電源/GND は 1 ボール 1 ビアである必要がなく、
        # 同じネットの隣接ボールを表層で繋いでビアを共有できる。
        # 先に電源に枠を取られると信号が置けなくなる (U4 で信号 7 本が溢れた)。
        def is_sig(pad):
            n = pad.GetNetname().lstrip("/")
            return not (n == "GND" or n.startswith(("VDD", "VSS", "+")))
        need.sort(key=lambda t: (not is_sig(t[1]), -t[0]))

        made = skipped = 0
        sig_need = sum(1 for _, pd, _, _ in need if is_sig(pd))
        sig_made = 0
        for depth, pad, px, py in need:
            best = None
            # **細かい格子で探索する。** U4 は X 0.8mm / Y 0.65mm の混合ピッチで、
            # 固定半径・固定角で探すと実際の空きを外す (信号 8 本が溢れた)。
            step = 0.05
            k = int(SEARCH / step)
            for iy in range(-k, k + 1):
                for ix in range(-k, k + 1):
                    dx, dy = ix * step, iy * step
                    d = math.hypot(dx, dy)
                    if d < 0.25 or d > SEARCH:
                        continue
                    if best is not None and d >= best[0]:
                        continue
                    vx, vy = px + dx, py + dy
                    if blocked(vx, vy):
                        continue
                    if not all(math.hypot(vx - ox, vy - oy)
                               >= orr + vdia / 2 + CLEAR
                               for ox, oy, orr in obst):
                        continue
                    # **スタブの経路も判定する。** ビアの位置だけ見ていると、
                    # ボールからビアへの直線が他のパッドを横切って短絡する。
                    if not all(seg_dist(px, py, vx, vy, ox, oy)
                               >= orr + sw / 2 + CLEAR
                               for ox, oy, orr in obst
                               if math.hypot(ox - px, oy - py) > 0.01):
                        continue
                    best = (d, vx, vy)
            if best is None:
                skipped += 1
                continue
            if is_sig(pad):
                sig_made += 1
            _, vx, vy = best
            v = pcbnew.PCB_VIA(b)
            v.SetPosition(pcbnew.VECTOR2I_MM(round(vx, 3), round(vy, 3)))
            v.SetWidth(MM(vdia)); v.SetDrill(MM(vdrill))
            v.SetViaType(pcbnew.VIATYPE_THROUGH)
            v.SetNet(pad.GetNet())
            b.Add(v)
            obst.append((vx, vy, vdia / 2))
            total_via += 1; made += 1

            t = pcbnew.PCB_TRACK(b)
            t.SetStart(pcbnew.VECTOR2I_MM(round(px, 3), round(py, 3)))
            t.SetEnd(pcbnew.VECTOR2I_MM(round(vx, 3), round(vy, 3)))
            t.SetWidth(MM(sw))
            t.SetLayer(fplayer)
            t.SetNet(pad.GetNet())
            b.Add(t)
            total_stub += 1
        report.append((ref, len(need), made, skipped, pitch, vdia,
                       sig_need, sig_made))

    if removed:
        print(f"前回のファンアウト {removed} 個を消してから作り直した")
    print(f"{'部品':<5}{'ピッチ':>7}{'ビア径':>7}{'要ビア':>7}{'作成':>6}{'置けず':>7}"
          f"{'信号':>10}")
    for ref, n, made, sk, pitch, vdia, sn, sm in report:
        mark = "" if sm == sn else "  ** 信号が溢れた **"
        print(f"{ref:<5}{pitch:>7.2f}{vdia:>7.2f}{n:>7}{made:>6}{sk:>7}"
              f"{sm:>6}/{sn:<3}{mark}")
    print(f"\nビア {total_via} 本 / スタブ {total_stub} 本")

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 0
    b.BuildListOfNets()
    pcbnew.SaveBoard(a.pcb, b)
    print(f"保存: {a.pcb}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
