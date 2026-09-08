#!/usr/bin/env python3
"""ネットが本当に繋がっているかを数える（読み取り専用）。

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
使う**（配線がパッド中心でなく縁で終わっていても拾える。以前これを
座標一致で書いて誤判定した）。

**検算**: DRC が報告したネットは必ずここでも未接続になるはず。
`--verify` でその一致を確かめる。ずれたら**このスクリプトを疑う**。

ゾーンは見ていないので、**ベタに落とすネット（GND・電源）の判定はできない**。
信号ネット専用。

使い方:
    python3 tools/netcheck.py                    # 未接続のネット一覧
    python3 tools/netcheck.py --prefix DDR_      # 絞る
    python3 tools/netcheck.py --verify drc.json  # DRC と突き合わせる
"""

import argparse
import json
import pathlib
import re
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"


def build(b):
    """ネット -> (パッドの成分リスト) を返す。"""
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

    # --- 読みを先に済ませる ---
    tracks, vias, pads = [], [], []
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            vias.append((t.GetNetCode(), p.x, p.y))
        else:
            s, e = t.GetStart(), t.GetEnd()
            tracks.append((t.GetNetCode(), s.x, s.y, e.x, e.y, t.GetLayer()))
    for f in b.GetFootprints():
        for p in f.Pads():
            pads.append((p.GetNetCode(), p, f.GetReference(), p.GetPadName(),
                         list(p.GetLayerSet().CuStack())))

    # 配線: 両端を同じ層で結ぶ
    for _, x1, y1, x2, y2, l in tracks:
        union(tk(x1, y1, l), tk(x2, y2, l))
    # ビア: その座標を全層で結ぶ（配線端とも結ぶ）
    for _, x, y in vias:
        base = tk(x, y, cu[0])
        for l in cu[1:]:
            union(base, tk(x, y, l))
    # パッド: HitTest で「その上に載っている配線端」と結ぶ
    for nc, pd, ref, name, players in pads:
        pk = ("p", ref, name)
        for l in players:
            union(pk, tk(pd.GetPosition().x, pd.GetPosition().y, l))
        for tnc, x1, y1, x2, y2, l in tracks:
            if tnc != nc or l not in players:
                continue
            for x, y in ((x1, y1), (x2, y2)):
                if pd.HitTest(pcbnew.VECTOR2I(int(x), int(y))):
                    union(pk, tk(x, y, l))
        for vnc, x, y in vias:
            if vnc == nc and pd.HitTest(pcbnew.VECTOR2I(int(x), int(y))):
                union(pk, tk(x, y, cu[0]))

    bynet = {}
    for nc, pd, ref, name, _ in pads:
        bynet.setdefault(nc, []).append((("p", ref, name), f"{ref}.{name}"))
    out = {}
    for nc, plist in bynet.items():
        if len(plist) < 2:
            continue
        comp = {}
        for k, label in plist:
            comp.setdefault(find(k), []).append(label)
        out[nc] = list(comp.values())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="")
    ap.add_argument("--verify", help="DRC json と突き合わせる")
    a = ap.parse_args()

    b = pcbnew.LoadBoard(str(BOARD))
    comps = build(b)
    ni = b.GetNetInfo()

    broken = {}
    for nc, groups in comps.items():
        if len(groups) < 2:
            continue
        it = ni.GetNetItem(nc)
        name = it.GetNetname() if it else f"net{nc}"
        if name.startswith(a.prefix):
            broken[name] = groups

    print(f"=== 未接続のネット {len(broken)} 本"
          f"{f'（接頭辞 {a.prefix}）' if a.prefix else ''} ===")
    for name in sorted(broken):
        g = broken[name]
        print(f"  {name:18} {len(g)} 群: " +
              " | ".join(",".join(x) for x in g))

    if a.verify:
        d = json.loads(pathlib.Path(a.verify).read_text())
        drc = set()
        for v in d.get("unconnected_items", []):
            m = re.search(r"\[([A-Za-z0-9_+.\-]+)\]",
                          v.get("items", [{}])[0].get("description", ""))
            if m:
                drc.add(m.group(1))
        mine = set(broken)
        drc_f = {n for n in drc if n.startswith(a.prefix)}
        print(f"\n=== 検算（DRC {len(drc_f)} 本 vs 自前 {len(mine)} 本）===")
        miss = drc_f - mine
        extra = mine - drc_f
        print(f"  DRC が言うのに自前が拾えていない: {len(miss)} {sorted(miss)}")
        print("     ↑ **0 でなければ自前の判定がおかしい**")
        print(f"  自前だけが見つけた（DRC の打ち切りで漏れた）: {len(extra)}"
              f" {sorted(extra)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
