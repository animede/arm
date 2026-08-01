#!/usr/bin/env python3
"""配置と配線の判断に使った数値を測り直す。**読み取り専用。**

設計中に「交差が多い」「遠い」「通りそう」と判断した根拠を、
**あとから再現できるようにする**ための道具。数値の出典が
`docs/pcb/routing.md` と `docs/pcb/placement.md` の表になっている。

    python3 tools/measure.py                # 全部
    python3 tools/measure.py --check paths  # 一つだけ

  paths     高速経路の距離（DDR / RGMII / DSI / USB / eMMC / +5V）
  crossing  MPU と LPDDR4 の直線ラッツネストの交差数
  escape    BGA のボールが表層で逃げられるか内層が要るか
  passive   受動部品から「実際に繋がる相手」までの最短距離
  routing   配線の進み具合（ラッツネスト / ビア / 配線 / プレーン）
"""
import argparse
import collections
import itertools
import math
import pathlib
import re
import statistics
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"
ROWS = "ABCDEFGHJKLMNPRTUVW"


def load(path):
    import pcbnew
    return pcbnew, pcbnew.LoadBoard(str(path))


def fp_of(pcbnew, b, ref):
    f = b.FindFootprintByReference(ref)
    return pcbnew.Cast_to_FOOTPRINT(f) if f else None


def pos(pcbnew, b, ref):
    f = fp_of(pcbnew, b, ref)
    if not f:
        return None
    p = f.GetPosition()
    return (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))


# ---------------------------------------------------------------- 高速経路

def chk_paths(pcbnew, b):
    """部品中心どうしの距離。**配線長ではなく、配置の良し悪しの目安。**"""
    pairs = [("U3", "U4", "DDR"), ("U3", "U30", "RGMII"), ("U3", "U40", "DSI"),
             ("U3", "J31", "USB"), ("U3", "U50", "eMMC"), ("J1", "U2", "+5V 4A")]
    print("高速経路（部品中心どうしの距離）")
    for a, c, name in pairs:
        pa, pc = pos(pcbnew, b, a), pos(pcbnew, b, c)
        if not pa or not pc:
            continue
        d = math.hypot(pa[0] - pc[0], pa[1] - pc[1])
        print(f"  {name:<8} {a}-{c:<4} {d:6.1f} mm")


# ---------------------------------------------------------------- 交差

def _cross(s, t):
    def o(p, q, r):
        return (q[1] - p[1]) * (r[0] - q[0]) - (q[0] - p[0]) * (r[1] - q[1])
    return (((o(s[0], s[1], t[0]) > 0) != (o(s[0], s[1], t[1]) > 0))
            and ((o(t[0], t[1], s[0]) > 0) != (o(t[0], t[1], s[1]) > 0)))


def chk_crossing(pcbnew, b):
    """MPU と LPDDR4 を直線で結んだときに何本が交差するか。

    **BGA 同士なのでゼロにはならない。** 配置と回転の良し悪しを比べる指標。
    実際の配線は層替えで解消するので、この数字がそのまま難易度ではない。
    """
    mm = pcbnew.ToMM

    def pads(ref, pat):
        d = {}
        f = fp_of(pcbnew, b, ref)
        if not f:
            return d
        for p in f.Pads():
            n = p.GetNetname().lstrip("/")
            if re.match(pat, n) and "VDD" not in n and "VSS" not in n:
                d.setdefault(n, (mm(p.GetCenter().x), mm(p.GetCenter().y)))
        return d
    A, B = pads("U3", r"DDR_"), pads("U4", r"DDR_")
    seg = [(A[n], B[n]) for n in A if n in B]
    if not seg:
        print("交差: DDR ネットが見つからない")
        return
    n = sum(1 for s, t in itertools.combinations(seg, 2) if _cross(s, t))
    f4 = fp_of(pcbnew, b, "U4")
    print(f"MPU と LPDDR4 の直線ラッツネスト")
    print(f"  信号 {len(seg)} 本 / **交差 {n} 組** "
          f"(U4 の回転 {f4.GetOrientationDegrees():.0f} 度)")
    cnt = collections.Counter()
    for (s, t) in itertools.combinations(seg, 2):
        pass
    print("  ※ AN5489 は DQ のバイト内入替とバイト間入替を許可している。"
          "配線しながら並べ替えれば減らせる")


# ---------------------------------------------------------------- エスケープ

def chk_escape(pcbnew, b):
    """BGA のボールが外周 2 リングにあるか（表層で逃げられるか）。"""
    grp = {"DDR": r"DDR_", "RGMII": r"ETH1_", "DSI": r"DSI_D|DSI_CK",
           "USB": r"USB", "eMMC": r"EMMC_", "SD": r"SD_", "NOR": r"NOR_"}
    f = fp_of(pcbnew, b, "U3")
    if not f:
        return
    print("MPU (TFBGA361) のエスケープ")
    print(f"  {'グループ':<8}{'本数':>5}{'表層':>7}{'内層':>7}")
    for g, pat in grp.items():
        n = deep = 0
        for p in f.Pads():
            nm = p.GetNetname().lstrip("/")
            if not re.match(pat, nm) or "VDD" in nm or "VSS" in nm:
                continue
            m = re.match(r"([A-Z]+)(\d+)$", p.GetNumber())
            if not m:
                continue
            r = ROWS.index(m.group(1)) + 1
            c = int(m.group(2))
            n += 1
            if min(r - 1, 19 - r, c - 1, 19 - c) >= 2:
                deep += 1
        if n:
            print(f"  {g:<8}{n:>5}{n-deep:>7}{deep:>7}")
    print("  ※ 外周 2 リングは表層で逃がせる。それより内側はドッグボーンで内層へ")


# ---------------------------------------------------------------- 受動部品

def chk_passive(pcbnew, b):
    """受動部品から「実際に繋がる相手」までの最短距離。

    **電源レール（5 部品以上に繋がるネット）は除く。** GND や +3V3 まで
    数えると、どの部品も何かの近くにいることになって意味がなくなる。
    """
    sys.path.insert(0, str(REPO / "tools"))
    import place
    mm = pcbnew.ToMM
    comps, nets = place.load_netlist()
    p = {}
    for r, _, _ in comps:
        q = pos(pcbnew, b, r)
        if q:
            p[r] = q
    big = {n for n, pins in nets.items() if len({r for r, _ in pins}) >= 5}
    peers = {}
    for n, pins in nets.items():
        if n in big:
            continue
        rs = {r for r, _ in pins}
        for r in rs:
            peers.setdefault(r, set()).update(rs - {r})
    res = []
    for r, ps in peers.items():
        if r not in p or r in place.FIXED:
            continue
        d = [math.hypot(p[r][0] - p[q][0], p[r][1] - p[q][1])
             for q in ps if q in p]
        if d:
            res.append((min(d), r))
    if not res:
        return
    res.sort(reverse=True)
    v = [x[0] for x in res]
    print("受動部品から実際に繋がる相手までの最短距離")
    print(f"  対象 {len(res)} 個 / 平均 {statistics.mean(v):.2f}mm "
          f"/ 中央値 {statistics.median(v):.2f}mm / 最大 {max(v):.1f}mm "
          f"/ 10mm 超 {sum(1 for x in v if x > 10)} 個")
    print("  遠い順: " + ", ".join(f"{r} {d:.0f}mm" for d, r in res[:6]))


# ---------------------------------------------------------------- 配線

def chk_routing(pcbnew, b):
    c = b.GetConnectivity()
    c.RecalculateRatsnest()
    vs = [t for t in b.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    ts = [t for t in b.GetTracks() if not isinstance(t, pcbnew.PCB_VIA)]
    zs = [z for z in b.Zones() if not z.GetIsRuleArea()]
    lay = collections.Counter(b.GetLayerName(t.GetLayer()) for t in ts)
    print("配線の進み具合")
    print(f"  ラッツネスト {c.GetUnconnectedCount(True)}")
    print(f"  ビア {len(vs)} 本 / 配線 {len(ts)} 本 / プレーン {len(zs)} 枚")
    print(f"  配線の層: {dict(lay)}")


CHECKS = {"paths": chk_paths, "crossing": chk_crossing, "escape": chk_escape,
          "passive": chk_passive, "routing": chk_routing}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pcb", default=str(PCB))
    ap.add_argument("--check", action="append", choices=sorted(CHECKS))
    a = ap.parse_args()
    pcbnew, b = load(a.pcb)
    for i, name in enumerate(a.check or ["paths", "crossing", "escape",
                                         "passive", "routing"]):
        if i:
            print()
        CHECKS[name](pcbnew, b)
    return 0


if __name__ == "__main__":
    sys.exit(main())
