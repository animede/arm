#!/usr/bin/env python3
"""単純なルータ。直線か L 字で通せるものだけ通す。配線の第 4 段階。

**万能ではない。** 迂回もビアの打ち直しもしない。
「素直に引ける配線を機械的に片付けて、難しいところだけ人が見る」ための道具。

やること:
  1. ネットごとにパッド／ビアを集め、最小全域木で繋ぐ相手を決める
  2. 各辺について 直線 → L 字(2 通り) → Z 字 の順に試す
  3. 全障害物とのクリアランスを満たす経路だけ採用する

電源と GND は `tools/planes.py` / `tools/plane_vias.py` でプレーンに落として
あるので対象外。ここで引くのは信号だけ。

**基板ファイルを書き換えるので KiCad で閉じてから実行すること**（CLAUDE.md）。

使い方:
    python3 tools/route.py --dry-run
    python3 tools/route.py --net DDR_DQ0     # 1 ネットだけ試す
    python3 tools/route.py
"""
import argparse
import math
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

WIDTH = 0.20           # 信号の線幅 [mm]
CLEAR = 0.20           # クリアランス [mm]
BGA_CLEAR = 0.125      # BGA コートヤード内
MAXLEN = 60.0          # これより長い辺は引かない（人が考えるべき）


def seg_pt(x1, y1, x2, y2, px, py):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def seg_seg(a, b):
    """2 線分の距離。交差していれば 0。"""
    (x1, y1, x2, y2), (x3, y3, x4, y4) = a, b

    def o(px, py, qx, qy, rx, ry):
        return (qy - py) * (rx - qx) - (qx - px) * (ry - qy)
    d1 = o(x1, y1, x2, y2, x3, y3); d2 = o(x1, y1, x2, y2, x4, y4)
    d3 = o(x3, y3, x4, y4, x1, y1); d4 = o(x3, y3, x4, y4, x2, y2)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return 0.0
    return min(seg_pt(x1, y1, x2, y2, x3, y3), seg_pt(x1, y1, x2, y2, x4, y4),
               seg_pt(x3, y3, x4, y4, x1, y1), seg_pt(x3, y3, x4, y4, x2, y2))


def pad_radius(pcbnew, pd, mm):
    w, h = mm(pd.GetSizeX()), mm(pd.GetSizeY())
    try:
        if pd.GetShape() in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL):
            return max(w, h) / 2
    except Exception:
        pass
    return math.hypot(w, h) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcb", default=str(PCB))
    ap.add_argument("--net", action="append")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    import pcbnew
    b = pcbnew.LoadBoard(a.pcb)
    mm, MM = pcbnew.ToMM, pcbnew.FromMM

    # --- 読みを全部先に（pcbnew の型落ち対策） ---
    tracks = list(b.GetTracks())
    planes = {z.GetNetname() for z in b.Zones() if not z.GetIsRuleArea()}

    circles = []       # (x, y, r, net, layer or None=全層)
    bga_box = []
    ends = {}          # net -> [(x, y, layer)]
    for f in b.GetFootprints():
        pads = list(f.Pads())
        if len(pads) >= 100:
            xs = [mm(p.GetCenter().x) for p in pads]
            ys = [mm(p.GetCenter().y) for p in pads]
            bga_box.append((min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1))
        for pd in pads:
            c = pd.GetCenter()
            x, y, r = mm(c.x), mm(c.y), pad_radius(pcbnew, pd, mm)
            n = pd.GetNetname()
            try:
                thru = pd.GetAttribute() != pcbnew.PAD_ATTRIB_SMD
            except Exception:
                thru = True
            circles.append((x, y, r, n, None if thru else f.GetLayer()))
            if n:
                ends.setdefault(n, []).append((x, y, f.GetLayer()))

    segs = []          # (x1, y1, x2, y2, net, layer)
    for t in tracks:
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            circles.append((mm(p.x), mm(p.y), mm(t.GetWidth()) / 2,
                            t.GetNetname(), None))
            n = t.GetNetname()
            if n:
                ends.setdefault(n, []).append((mm(p.x), mm(p.y), None))
        else:
            s, e = t.GetStart(), t.GetEnd()
            segs.append((mm(s.x), mm(s.y), mm(e.x), mm(e.y),
                         t.GetNetname(), t.GetLayer()))

    def in_bga(x, y):
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in bga_box)

    def path_ok(pts, net, layer):
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]; x2, y2 = pts[i + 1]
            cl = BGA_CLEAR if (in_bga(x1, y1) or in_bga(x2, y2)) else CLEAR
            need = WIDTH / 2 + cl
            for cx, cy, cr, cn, cl2 in circles:
                if cn == net:
                    continue
                if cl2 is not None and cl2 != layer:
                    continue
                if seg_pt(x1, y1, x2, y2, cx, cy) < cr + need:
                    return False
            for sx1, sy1, sx2, sy2, sn, sl in segs:
                if sn == net or sl != layer:
                    continue
                if seg_seg((x1, y1, x2, y2), (sx1, sy1, sx2, sy2)) < WIDTH + cl:
                    return False
        return True

    # --- 既存の導通を把握する ------------------------------------------
    # !! ここが無いと既に繋がっている辺をもう一度引く !!
    # 2026-08-14 に見つかった「同じ経路に幅違いの配線が 2 本重なる」119 箇所は
    # これが原因だった (docs/pcb/status.md 5.5)。元の実装には判定らしき if が
    # あったが本体が `pass` で、何もしていなかった。
    #
    # 判定は Union-Find。ノードは (x, y, 層)。
    #   - 既存配線     : 両端を同じ層で union
    #   - ビア / スルー: その座標を全層で union (層を跨いで導通する)
    all_layers = {l for *_, l in segs if l is not None}
    all_layers |= {l for pts in ends.values() for *_, l in pts if l is not None}
    all_layers |= {pcbnew.F_Cu, pcbnew.B_Cu}

    def key(x, y, layer):
        return (round(x, 2), round(y, 2), layer)

    parent = {}

    def find(k):
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(k1, k2):
        r1, r2 = find(k1), find(k2)
        if r1 != r2:
            parent[r1] = r2

    def link_all_layers(net_x, net_y):
        """ビアやスルーホールのように層を跨いで導通する点をまとめる。"""
        ls = sorted(all_layers)
        for l in ls[1:]:
            union(key(net_x, net_y, ls[0]), key(net_x, net_y, l))

    for sx1, sy1, sx2, sy2, sn, sl in segs:
        if sn:
            union(key(sx1, sy1, sl), key(sx2, sy2, sl))
    for cx, cy, _, cn, cl in circles:
        if cn and cl is None:      # cl is None = ビア / スルーホール
            link_all_layers(cx, cy)

    def connected(u, v, layer):
        return find(key(u[0], u[1], layer)) == find(key(v[0], v[1], layer))

    # --- 対象ネット ---
    targets = []
    for n, pts in ends.items():
        if not n or n in planes:
            continue
        if a.net and n.lstrip("/") not in [x.lstrip("/") for x in a.net]:
            continue
        targets.append(n)

    done = fail = skipped = 0
    per_net = {}
    for net in sorted(targets):
        pts = ends[net]
        # 層ごとに分けて、同じ層にある点だけを繋ぐ（層替えはしない）
        for layer in {p[2] for p in pts if p[2] is not None}:
            grp = [(x, y) for x, y, l in pts if l == layer or l is None]
            if len(grp) < 2:
                continue
            # 最小全域木（素朴な Prim 法）
            used = [grp[0]]; rest = grp[1:]
            while rest:
                best = min(((math.hypot(u[0] - v[0], u[1] - v[1]), u, v)
                            for u in used for v in rest), key=lambda t: t[0])
                d, u, v = best
                rest.remove(v); used.append(v)
                if d > MAXLEN or d < 0.01:
                    continue
                # **すでに導通しているならスキップ**（二重配線の防止）
                if connected(u, v, layer):
                    skipped += 1
                    continue
                cands = [
                    [u, v],
                    [u, (v[0], u[1]), v],
                    [u, (u[0], v[1]), v],
                    [u, ((u[0] + v[0]) / 2, u[1]), ((u[0] + v[0]) / 2, v[1]), v],
                    [u, (u[0], (u[1] + v[1]) / 2), (v[0], (u[1] + v[1]) / 2), v],
                ]
                ok = None
                for c in cands:
                    if path_ok(c, net, layer):
                        ok = c
                        break
                if ok is None:
                    fail += 1
                    continue
                for i in range(len(ok) - 1):
                    t = pcbnew.PCB_TRACK(b)
                    t.SetStart(pcbnew.VECTOR2I_MM(round(ok[i][0], 3),
                                                  round(ok[i][1], 3)))
                    t.SetEnd(pcbnew.VECTOR2I_MM(round(ok[i + 1][0], 3),
                                                round(ok[i + 1][1], 3)))
                    t.SetWidth(MM(WIDTH))
                    t.SetLayer(layer)
                    t.SetNet(b.FindNet(net))
                    b.Add(t)
                    segs.append((ok[i][0], ok[i][1], ok[i + 1][0], ok[i + 1][1],
                                 net, layer))
                    union(key(ok[i][0], ok[i][1], layer),
                          key(ok[i + 1][0], ok[i + 1][1], layer))
                done += 1
                per_net[net] = per_net.get(net, 0) + 1

    print(f"対象ネット {len(targets)} 本")
    print(f"  引けた辺 **{done}** / 引けなかった辺 {fail} / "
          f"既に導通していて飛ばした辺 {skipped}")
    top = sorted(per_net.items(), key=lambda x: -x[1])[:8]
    if top:
        print("  引けた本数の多いネット: "
              + ", ".join(f"{n.lstrip('/')}({c})" for n, c in top))

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 0
    b.BuildListOfNets()
    pcbnew.SaveBoard(a.pcb, b)
    print(f"保存: {a.pcb}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
