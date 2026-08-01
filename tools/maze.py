#!/usr/bin/env python3
"""迷路ルータ（A*）。表裏 2 層 + ビアで、迂回しながら引く。

**実験段階。現時点では基板に適用していない。**

格子上で判定するため、量子化誤差でどうしても DRC 違反が残る。
`tools/maze_clean.py` で違反ネットを除外して引き直す方式も試したが、
6 巡しても違反 6 件で収束せず、引けた辺も 47 本にとどまった
（`tools/route.py` の 161 本より少ない）。

  格子 0.35mm  -> 引けた 193 / 違反 400 件超
  格子 0.45mm  -> 引けた 167 / 違反 200 件超
  + 量子化余裕 -> 引けた  96 / 違反 100 件超
  + 違反ネット除外を 6 巡 -> 引けた 47 / 違反 6 件

**残っている問題**: ビアとパッドの穴クリアランス（0.25mm）を格子で
表現できていない。パッド形状も円で近似している。
まともにするなら、格子ではなく実形状での経路検証が要る。

`tools/route.py` は直線と L 字しか試さないので 307 辺が引けなかった。
こちらは格子上の A* で迂回し、必要ならビアで層を替える。

**それでも「通ればよい」だけの配線。** 等長・スキュー・差動ペアの管理はしない。
DDR / RGMII / DSI / USB のような制約付きの配線は対話配線で引くこと。

  配線層     F.Cu と B.Cu（内層 L2/L5 はソリッド GND、L3/L4 は電源プレーン）
  格子       0.35mm
  ビアのコスト 格子 12 個分（無駄な層替えを抑える）

**基板ファイルを書き換えるので KiCad で閉じてから実行すること**（CLAUDE.md）。

使い方:
    python3 tools/maze.py --dry-run
    python3 tools/maze.py --limit 50
    python3 tools/maze.py
"""
import argparse
import heapq
import math
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"

# **格子は必要間隔以上にする。** 0.35mm だと隣接セルが 0.35mm しか離れず、
# 線幅 0.2 + クリアランス 0.2 = 0.4mm を満たせずに違反が 400 件以上出た。
GRID = 0.45
WIDTH = 0.20
CLEAR = 0.20
VIA_DIA, VIA_DRILL = 0.5, 0.3
VIA_COST = 12          # 格子いくつ分の重みにするか
MAXLEN = 80.0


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
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="この本数だけ試す")
    ap.add_argument("--exclude", default="",
                    help="除外するネット名をカンマ区切りで")
    a = ap.parse_args()

    import pcbnew
    b = pcbnew.LoadBoard(a.pcb)
    mm, MM = pcbnew.ToMM, pcbnew.FromMM

    # --- 読みを全部先に（pcbnew の型落ち対策） ---
    tracks = list(b.GetTracks())
    planes = {z.GetNetname() for z in b.Zones() if not z.GetIsRuleArea()}
    keepout_boxes = []
    obst = []          # (x, y, r, netcode, layer or None)
    ends = {}          # netname -> [(x, y, layer or None)]
    netcode = {}
    for f in b.GetFootprints():
        pads = list(f.Pads())
        try:
            if any(z.GetIsRuleArea() and z.GetDoNotAllowTracks()
                   for z in f.Zones()):
                bb = f.GetBoundingBox(False, False)
                keepout_boxes.append((mm(bb.GetLeft()), mm(bb.GetTop()),
                                      mm(bb.GetRight()), mm(bb.GetBottom())))
        except Exception:
            pass
        for pd in pads:
            c = pd.GetCenter()
            n = pd.GetNetname()
            nc = pd.GetNetCode()
            if n:
                netcode[n] = nc
            try:
                thru = pd.GetAttribute() != pcbnew.PAD_ATTRIB_SMD
            except Exception:
                thru = True
            lay = None if thru else f.GetLayer()
            obst.append((mm(c.x), mm(c.y), pad_radius(pcbnew, pd, mm), nc, lay))
            if n:
                ends.setdefault(n, []).append((mm(c.x), mm(c.y), lay))
    for t in tracks:
        n = t.GetNetname()
        nc = t.GetNetCode()
        if n:
            netcode[n] = nc
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            obst.append((mm(p.x), mm(p.y), mm(t.GetWidth()) / 2, nc, None))
            if n:
                ends.setdefault(n, []).append((mm(p.x), mm(p.y), None))
        else:
            s, e = t.GetStart(), t.GetEnd()
            w = mm(t.GetWidth()) / 2
            L = math.hypot(mm(e.x) - mm(s.x), mm(e.y) - mm(s.y))
            steps = max(1, int(L / (GRID / 2)))
            for i in range(steps + 1):
                u = i / steps
                obst.append((mm(s.x) + u * (mm(e.x) - mm(s.x)),
                             mm(s.y) + u * (mm(e.y) - mm(s.y)),
                             w, nc, t.GetLayer()))

    pts = []
    for d in b.GetDrawings():
        if d.GetLayerName() == "Edge.Cuts":
            bb = d.GetBoundingBox()
            pts += [(mm(bb.GetLeft()), mm(bb.GetTop())),
                    (mm(bb.GetRight()), mm(bb.GetBottom()))]
    X0 = min(p[0] for p in pts) + 0.6
    Y0 = min(p[1] for p in pts) + 0.6
    X1 = max(p[0] for p in pts) - 0.6
    Y1 = max(p[1] for p in pts) - 0.6
    W = int((X1 - X0) / GRID) + 1
    H = int((Y1 - Y0) / GRID) + 1
    LAYERS = [pcbnew.F_Cu, pcbnew.B_Cu]

    def gx(x):
        return min(W - 1, max(0, int(round((x - X0) / GRID))))

    def gy(y):
        return min(H - 1, max(0, int(round((y - Y0) / GRID))))

    # 占有マップ。0 = 空き、それ以外 = そのネットコード、-1 = 通行不可
    grid = [[0] * (W * H) for _ in LAYERS]

    def stamp(li, cx, cy, r, nc):
        i0, i1 = gx(cx - r), gx(cx + r)
        j0, j1 = gy(cy - r), gy(cy + r)
        g = grid[li]
        for j in range(j0, j1 + 1):
            yy = Y0 + j * GRID
            for i in range(i0, i1 + 1):
                xx = X0 + i * GRID
                if (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r:
                    k = j * W + i
                    if g[k] == 0:
                        g[k] = nc
                    elif g[k] != nc:
                        g[k] = -1

    # **格子の量子化誤差を吸収する。** 経路は格子点を通るので、実際の障害物
    # との距離は最大 GRID/2 だけ短くなりうる。その分を上乗せする。
    # 格子の量子化誤差を吸収する分だけ上乗せする（控えめ）。
    halo = WIDTH / 2 + CLEAR + GRID / 4
    for x, y, r, nc, lay in obst:
        for li, L in enumerate(LAYERS):
            if lay is not None and lay != L:
                continue
            stamp(li, x, y, r + halo, nc if nc else -1)
    for x0, y0, x1, y1 in keepout_boxes:
        for li in range(len(LAYERS)):
            for j in range(gy(y0), gy(y1) + 1):
                for i in range(gx(x0), gx(x1) + 1):
                    grid[li][j * W + i] = -1

    # --- 引く辺を決める ---
    edges = []
    excl = {s.strip().lstrip("/") for s in a.exclude.split(",") if s.strip()}
    for n, ps in ends.items():
        if not n or n in planes or n.lstrip("/") in excl:
            continue
        uniq = sorted({(round(x, 2), round(y, 2), l) for x, y, l in ps})
        if len(uniq) < 2:
            continue
        used = [uniq[0]]
        rest = list(uniq[1:])
        while rest:
            d, u, v = min(((math.hypot(u[0] - v[0], u[1] - v[1]), u, v)
                           for u in used for v in rest), key=lambda t: t[0])
            rest.remove(v); used.append(v)
            if 0.05 < d <= MAXLEN:
                edges.append((d, n, u, v))
    edges.sort()
    if a.limit:
        edges = edges[:a.limit]

    NB = ((1, 0), (-1, 0), (0, 1), (0, -1))
    # 既存のビア位置。**穴同士 0.25mm** を守るため中心間 0.55mm 以上空ける。
    VIA_MIN = VIA_DRILL + 0.25 + 0.05
    # **空間ハッシュにする。** 全ビアを線形走査すると A* の展開ごとに
    # 561 回の距離計算が走り、2 分でも終わらなかった。
    CELL = VIA_MIN
    vbuck = {}

    def via_add(x, y):
        vbuck.setdefault((int(x / CELL), int(y / CELL)), []).append((x, y))

    for x, y, r, nc2, lay in obst:
        if lay is None and r >= VIA_DIA / 2 - 0.01:
            via_add(x, y)

    def via_ok(x, y):
        bx, by = int(x / CELL), int(y / CELL)
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                for vx, vy in vbuck.get((bx + di, by + dj), ()):
                    if math.hypot(x - vx, y - vy) < VIA_MIN:
                        return False
        return True
    done = fail = vias_made = 0
    per = {}

    for d, net, u, v in edges:
        nc = netcode.get(net, 0)
        su = [li for li, L in enumerate(LAYERS) if u[2] is None or u[2] == L]
        sv = [li for li, L in enumerate(LAYERS) if v[2] is None or v[2] == L]
        if not su or not sv:
            fail += 1
            continue
        sx, sy = gx(u[0]), gy(u[1])
        tx, ty = gx(v[0]), gy(v[1])
        goal = {(tx, ty, li) for li in sv}

        def passable(i, j, li):
            g = grid[li][j * W + i]
            return g == 0 or g == nc

        open_ = []
        for li in su:
            heapq.heappush(open_, (0, 0, sx, sy, li, None))
        came = {}
        best = {}
        found = None
        while open_:
            f, g0, i, j, li, prev = heapq.heappop(open_)
            key = (i, j, li)
            if key in came:
                continue
            came[key] = prev
            if key in goal:
                found = key
                break
            for di, dj in NB:
                ni, nj = i + di, j + dj
                if not (0 <= ni < W and 0 <= nj < H):
                    continue
                if (ni, nj, li) in came or not passable(ni, nj, li):
                    continue
                ng = g0 + 1
                if best.get((ni, nj, li), 1 << 30) <= ng:
                    continue
                best[(ni, nj, li)] = ng
                h = abs(ni - tx) + abs(nj - ty)
                heapq.heappush(open_, (ng + h, ng, ni, nj, li, key))
            for lj in range(len(LAYERS)):
                if lj == li or (i, j, lj) in came or not passable(i, j, lj):
                    continue
                if not via_ok(X0 + i * GRID, Y0 + j * GRID):
                    continue
                ng = g0 + VIA_COST
                if best.get((i, j, lj), 1 << 30) <= ng:
                    continue
                best[(i, j, lj)] = ng
                h = abs(i - tx) + abs(j - ty)
                heapq.heappush(open_, (ng + h, ng, i, j, lj, key))

        if found is None:
            fail += 1
            continue

        path = []
        k = found
        while k is not None:
            path.append(k)
            k = came[k]
        path.reverse()

        # 経路を配線とビアに変換（同じ層の連続区間を 1 本にまとめる）
        run = [path[0]]
        for k in path[1:]:
            if k[2] == run[-1][2]:
                run.append(k)
            else:
                emit(b, pcbnew, MM, run, LAYERS, X0, Y0, GRID, net, b.FindNet(net))
                p = run[-1]
                vv = pcbnew.PCB_VIA(b)
                vv.SetPosition(pcbnew.VECTOR2I_MM(
                    round(X0 + p[0] * GRID, 3), round(Y0 + p[1] * GRID, 3)))
                vv.SetWidth(MM(VIA_DIA)); vv.SetDrill(MM(VIA_DRILL))
                vv.SetViaType(pcbnew.VIATYPE_THROUGH)
                vv.SetNet(b.FindNet(net))
                b.Add(vv)
                via_add(X0 + p[0] * GRID, Y0 + p[1] * GRID)
                vias_made += 1
                run = [k]
        emit(b, pcbnew, MM, run, LAYERS, X0, Y0, GRID, net, b.FindNet(net))

        # 通った跡を占有マップに書き戻す
        for i, j, li in path:
            for dj in (-1, 0, 1):
                for di in (-1, 0, 1):
                    ni, nj = i + di, j + dj
                    if 0 <= ni < W and 0 <= nj < H:
                        g = grid[li][nj * W + ni]
                        if g == 0:
                            grid[li][nj * W + ni] = nc
                        elif g != nc:
                            grid[li][nj * W + ni] = -1
        done += 1
        per[net] = per.get(net, 0) + 1

    print(f"辺 {len(edges)} 本を試した")
    print(f"  引けた **{done}** / 引けなかった {fail} / 打ったビア {vias_made}")
    top = sorted(per.items(), key=lambda x: -x[1])[:8]
    if top:
        print("  " + ", ".join(f"{n.lstrip('/')}({c})" for n, c in top))

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 0
    filler = pcbnew.ZONE_FILLER(b)
    filler.Fill(b.Zones())
    b.BuildListOfNets()
    pcbnew.SaveBoard(a.pcb, b)
    print(f"保存: {a.pcb}")
    return 0


def emit(b, pcbnew, MM, run, LAYERS, X0, Y0, GRID, net, netobj):
    """同じ層の連続区間を、方向が変わるところで区切って配線にする。"""
    if len(run) < 2:
        return
    pts = [run[0]]
    for k in range(1, len(run) - 1):
        d1 = (run[k][0] - run[k - 1][0], run[k][1] - run[k - 1][1])
        d2 = (run[k + 1][0] - run[k][0], run[k + 1][1] - run[k][1])
        if d1 != d2:
            pts.append(run[k])
    pts.append(run[-1])
    for i in range(len(pts) - 1):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I_MM(round(X0 + pts[i][0] * GRID, 3),
                                      round(Y0 + pts[i][1] * GRID, 3)))
        t.SetEnd(pcbnew.VECTOR2I_MM(round(X0 + pts[i + 1][0] * GRID, 3),
                                    round(Y0 + pts[i + 1][1] * GRID, 3)))
        t.SetWidth(MM(WIDTH))
        t.SetLayer(LAYERS[run[0][2]])
        t.SetNet(netobj)
        b.Add(t)


if __name__ == "__main__":
    sys.exit(main())
