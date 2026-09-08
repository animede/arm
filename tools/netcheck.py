#!/usr/bin/env python3
"""ネットが本当に繋がっているかを数え、隙間の場所を出す（読み取り専用）。

**なぜ自前で数えるか。**

`kicad-cli pcb drc` の未配線リストは **499 件で打ち切られる**（2026-09-08 に
判明）。ゾーンを復元して 33 件減ったのに合計が 499 のまま、空いた枠に別の
ネットが入った。**溢れたネットは「完了」に見える。** 実際 `DDR_DQ10` /
`DDR_DQ11` がそれで、チェックリストから漏れていた。

pcbnew 側の API も使えない:
  GetRatsnestForNet   -> **型の落ちた SwigPyObject** が返る
  GetConnectedPads    -> 推移的な接続を返さない
  GetUnconnectedCount -> 合計だけ（ネット別が出ない）

そこで Union-Find で自前に数える。**幾何判定は自作せず `pad.HitTest()` を
使う**（配線がパッド中心でなく縁で終わっていても拾える）。

**検算**: DRC が報告したネットは必ずここでも未接続になるはず（`--verify`）。
ずれたら**このスクリプトを疑う**。

**隙間の分類**（`--gaps`）。目で探すのが辛い理由もここにある:

  すきま       同じ層で 0.05mm 未満   -> **ラッツネストが短すぎて見えない**
  層ちがい     真上/真下にあるが層が違う -> **ビアが無い**（ボール下配線）
  未配線       それ以外                -> 普通に引く

ゾーンは見ていないので、**ベタに落とすネット（GND・電源）の判定はできない**。

使い方:
    python3 tools/netcheck.py --prefix DDR_
    python3 tools/netcheck.py --prefix DDR_ --gaps
    python3 tools/netcheck.py --verify drc.json
"""

import argparse
import json
import math
import pathlib
import re
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"
NEAR = 0.05          # これ未満はラッツネストが見えない [mm]


def analyze(b):
    """netcode -> [成分] を返す。成分は [(ラベル, x, y, 層名), ...]。"""
    cu = list(b.GetEnabledLayers().CuStack())
    parent = {}

    def find(k):
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    def tk(x, y, l):
        return ("t", round(x), round(y), l)

    tracks, vias, pads, WID = [], [], [], []
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            vias.append((t.GetNetCode(), p.x, p.y,
                         t.GetWidth(pcbnew.F_Cu) / 2))
        else:
            s, e = t.GetStart(), t.GetEnd()
            tracks.append((t.GetNetCode(), s.x, s.y, e.x, e.y,
                           t.GetLayer(), t.GetLayerName()))
            WID.append(t.GetWidth())
    for f in b.GetFootprints():
        for p in f.Pads():
            pads.append((p.GetNetCode(), p, f.GetReference(), p.GetPadName(),
                         list(p.GetLayerSet().CuStack())))

    for _, x1, y1, x2, y2, l, _ in tracks:
        union(tk(x1, y1, l), tk(x2, y2, l))
    # !! ビアも「銅の中に載っていれば繋がる」で判定する !!
    # 座標一致だけで見ると、14µm ずれて終端した配線を未接続と誤検出する
    # (2026-09-08 に DQ7 で誤報。パッドは HitTest を使っていたのにビアだけ
    #  座標一致のままだった)。
    for _, vx, vy, r in vias:
        for l in cu[1:]:
            union(tk(vx, vy, cu[0]), tk(vx, vy, l))
    def closest_on_seg(px, py, x1, y1, x2, y2):
        """線分上で (px,py) に最も近い点。**端点だけ見ると通過を見落とす。**"""
        vx, vy = x2 - x1, y2 - y1
        L = vx * vx + vy * vy
        s = 0.0 if L == 0 else max(0.0, min(1.0,
            ((px - x1) * vx + (py - y1) * vy) / L))
        return x1 + s * vx, y1 + s * vy

    # 配線とビア: **通過も導通する**（端点一致だけでは足りない）
    for tnc, x1, y1, x2, y2, l, _ in tracks:
        for vnc, vx, vy, r in vias:
            if vnc != tnc:
                continue
            cxp, cyp = closest_on_seg(vx, vy, x1, y1, x2, y2)
            if math.hypot(cxp - vx, cyp - vy) <= r:
                union(tk(x1, y1, l), tk(vx, vy, cu[0]))

    # !! 配線どうしは「銅が重なれば繋がる」!!
    # 端点の一致だけで見ると、22µm ずれて終端した 0.19mm と 0.12mm の配線を
    # 未接続と誤検出する（2026-09-08 に DQ5 で誤報）。銅の半径の和より近ければ
    # 導通している。T 字に突き当てた配線も端点は一致しないので同じ扱いが要る。
    def seg_dist(ax, ay, bx, by, cx_, cy_, dx_, dy_):
        def pt(px, py, qx, qy, rx, ry):
            vx, vy = rx - qx, ry - qy
            L = vx * vx + vy * vy
            s = 0.0 if L == 0 else max(0.0, min(1.0,
                ((px - qx) * vx + (py - qy) * vy) / L))
            return math.hypot(px - (qx + s * vx), py - (qy + s * vy))
        return min(pt(ax, ay, cx_, cy_, dx_, dy_), pt(bx, by, cx_, cy_, dx_, dy_),
                   pt(cx_, cy_, ax, ay, bx, by), pt(dx_, dy_, ax, ay, bx, by))

    bylayer = {}
    for i, (nc, x1, y1, x2, y2, l, _) in enumerate(tracks):
        bylayer.setdefault((nc, l), []).append(i)
    for idxs in bylayer.values():
        for ii in range(len(idxs)):
            for jj in range(ii + 1, len(idxs)):
                a, c = tracks[idxs[ii]], tracks[idxs[jj]]
                # 幅は板の単位（nm）。GetWidth は tracks に入れていないので
                # 端点間の距離で近似せず、実幅を使うため再取得する
                if seg_dist(a[1], a[2], a[3], a[4],
                            c[1], c[2], c[3], c[4]) <= (WID[idxs[ii]] + WID[idxs[jj]]) / 2:
                    union(tk(a[1], a[2], a[5]), tk(c[1], c[2], c[5]))
    for nc, pd, ref, name, players in pads:
        pk = ("p", ref, name)
        for l in players:
            union(pk, tk(pd.GetPosition().x, pd.GetPosition().y, l))
        # 配線とパッド: **通過も導通する**。線分上でパッド中心に最も近い点で
        # 当たり判定する（端点だけ見ると、パッドの上を素通りする配線を
        # 未接続と誤検出する。2026-09-08 に CA0 で誤報）。
        ppos = pd.GetPosition()
        for tnc, x1, y1, x2, y2, l, _ in tracks:
            if tnc != nc or l not in players:
                continue
            cxp, cyp = closest_on_seg(ppos.x, ppos.y, x1, y1, x2, y2)
            if pd.HitTest(pcbnew.VECTOR2I(int(cxp), int(cyp))):
                union(pk, tk(x1, y1, l))
        for vnc, x, y, r in vias:
            if vnc == nc and pd.HitTest(pcbnew.VECTOR2I(int(x), int(y))):
                union(pk, tk(x, y, cu[0]))

    # 成分ごとに「見える要素」を集める
    items = {}
    for nc, pd, ref, name, players in pads:
        p = pd.GetPosition()
        items.setdefault(nc, []).append(
            (find(("p", ref, name)), f"{ref}.{name}", p.x / 1e6, p.y / 1e6,
             b.GetLayerName(players[0]) if players else "?"))
    for nc, x, y, r in vias:
        items.setdefault(nc, []).append(
            (find(tk(x, y, cu[0])), "ビア", x / 1e6, y / 1e6, "全層"))
    for nc, x1, y1, x2, y2, l, lname in tracks:
        for x, y in ((x1, y1), (x2, y2)):
            items.setdefault(nc, []).append(
                (find(tk(x, y, l)), "配線端", x / 1e6, y / 1e6, lname))

    out = {}
    npads = {}
    for nc, pd, ref, name, _ in pads:
        npads[nc] = npads.get(nc, 0) + 1
    for nc, lst in items.items():
        if npads.get(nc, 0) < 2:
            continue
        comp = {}
        for root, label, x, y, l in lst:
            comp.setdefault(root, []).append((label, x, y, l))
        # パッドを含む成分だけを「繋ぐべき島」とみなす
        keep = [v for v in comp.values() if any("." in n for n, *_ in v)]
        if len(keep) > 1:
            out[nc] = keep
    return out


def nearest(g1, g2):
    best = None
    for a in g1:
        for c in g2:
            d = math.hypot(a[1] - c[1], a[2] - c[2])
            if best is None or d < best[0]:
                best = (d, a, c)
    return best


def classify(d, la, lb):
    if la != lb and la != "全層" and lb != "全層" and d < 0.3:
        return "層ちがい（ビアが無い）"
    if d < NEAR:
        return f"すきま {d*1000:.0f}µm（**見えない**）"
    return "未配線"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="")
    ap.add_argument("--gaps", action="store_true")
    ap.add_argument("--verify")
    a = ap.parse_args()

    b = pcbnew.LoadBoard(str(BOARD))
    comps = analyze(b)
    ni = b.GetNetInfo()

    broken = {}
    for nc, groups in comps.items():
        it = ni.GetNetItem(nc)
        name = it.GetNetname() if it else f"net{nc}"
        if name.startswith(a.prefix):
            broken[name] = groups

    if a.gaps:
        rows = []
        for name, groups in broken.items():
            for i in range(len(groups)):
                for j in range(i + 1, len(groups)):
                    d, x, y = nearest(groups[i], groups[j])
                    rows.append((classify(d, x[3], y[3]), d, name, x, y))
        rows.sort(key=lambda r: (r[0], r[1]))
        print(f"=== 隙間 {len(rows)} 箇所"
              f"{f'（接頭辞 {a.prefix}）' if a.prefix else ''} ===\n")
        print(f"{'種類':26} {'ネット':14} {'距離':>8}  繋ぐ区間")
        for kind, d, name, x, y in rows:
            print(f"{kind:26} {name.replace('DDR_',''):14} {d*1000:7.0f}µm  "
                  f"{x[0]}[{x[3]}] ({x[1]:.3f},{x[2]:.3f}) → "
                  f"{y[0]}[{y[3]}] ({y[1]:.3f},{y[2]:.3f})")
    else:
        print(f"=== 未接続のネット {len(broken)} 本 ===")
        for name in sorted(broken):
            g = broken[name]
            print(f"  {name:18} {len(g)} 群: " +
                  " | ".join(",".join(n for n, *_ in x if "." in n) for x in g))

    if a.verify:
        d = json.loads(pathlib.Path(a.verify).read_text())
        drc = set()
        for v in d.get("unconnected_items", []):
            m = re.search(r"\[([A-Za-z0-9_+.\-]+)\]",
                          v.get("items", [{}])[0].get("description", ""))
            if m:
                drc.add(m.group(1))
        drc_f = {n for n in drc if n.startswith(a.prefix)}
        miss = drc_f - set(broken)
        print(f"\n=== 検算（DRC {len(drc_f)} 本 vs 自前 {len(broken)} 本）===")
        print(f"  DRC が言うのに自前が拾えていない: {len(miss)} {sorted(miss)}")
        print("     ↑ **0 でなければ自前の判定がおかしい**")
        print(f"  自前だけが見つけた（DRC の打ち切りで漏れた）: "
              f"{len(set(broken) - drc_f)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
