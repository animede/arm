#!/usr/bin/env python3
"""バイト内 DQ ビット入れ替えの探索。

AN5724 Rev4 5.1 (docs/pcb/datasheets/an5724.pdf):
  LPDDR4 はバイト入れ替え「不可」。バイト内のビット入れ替えは可
  (ソフト側の swizzle 設定が必要)。DMI/DQS はバイトに固定。

MPU 側のボール位置は固定なので、「どの MPU DQ ネットを DRAM 側の
どの DQ ボールへ繋ぐか」をバイト内 8! 通りから選び、DDR 信号 33 本の
直線ラッツネストの交差数 (tools/measure.py と同じ相対指標) を最小化する。

読み取り専用。結果は提案であり、採用したら tools/gen_schematic.py の
DRAM 側割当を書き換えて回路図から作り直すこと (docs/pcb/routing.md)。
"""
import itertools
import sys

import pcbnew

DATA = {
    0: [f"DDR_DQ{i}" for i in range(8)],
    1: [f"DDR_DQ{i}" for i in range(8, 16)],
}
FIXED = (
    [f"DDR_CA{i}" for i in range(6)]
    + ["DDR_CS", "DDR_CKE", "DDR_RESETN", "DDR_CK_P", "DDR_CK_N",
       "DDR_DMI0", "DDR_DMI1",
       "DDR_DQS0_P", "DDR_DQS0_N", "DDR_DQS1_P", "DDR_DQS1_N"]
)


def pad_pos(fp, wanted):
    pos = {}
    for pad in fp.Pads():
        n = pad.GetNetname()
        if n in wanted and n not in pos:
            p = pad.GetPosition()
            pos[n] = (p.x / 1e6, p.y / 1e6)
    return pos


def crossings(lines):
    def seg(a, b, c, d):
        def o(p, q, r):
            v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
            return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)
        return o(a, b, c) != o(a, b, d) and o(c, d, a) != o(c, d, b)
    n = 0
    ls = list(lines.values())
    for i in range(len(ls)):
        for j in range(i + 1, len(ls)):
            if seg(ls[i][0], ls[i][1], ls[j][0], ls[j][1]):
                n += 1
    return n


def main():
    b = pcbnew.LoadBoard("arm.kicad_pcb")
    u3 = b.FindFootprintByReference("U3")
    u4 = b.FindFootprintByReference("U4")
    nets = FIXED + DATA[0] + DATA[1]
    mpu = pad_pos(u3, set(nets))
    dram = pad_pos(u4, set(nets))
    missing = [n for n in nets if n not in mpu or n not in dram]
    if missing:
        sys.exit(f"ネットが見つからない: {missing}")

    # 現状
    assign = {n: n for n in DATA[0] + DATA[1]}  # MPU ネット -> DRAM 側の元ネット位置

    def build(assign):
        lines = {n: (mpu[n], dram[n]) for n in FIXED}
        for n, slot in assign.items():
            lines[n] = (mpu[n], dram[slot])
        return lines

    base = crossings(build(assign))
    print(f"現状の交差: {base} 組")

    # バイトごとに全探索、交互に 2 巡
    for _ in range(2):
        for byte, members in DATA.items():
            best, best_perm = None, None
            others = {n: s for n, s in assign.items() if n not in members}
            for perm in itertools.permutations(members):
                a = dict(others)
                a.update({n: s for n, s in zip(members, perm)})
                c = crossings(build(a))
                if best is None or c < best:
                    best, best_perm = c, perm
            assign.update({n: s for n, s in zip(members, best_perm)})
            print(f"byte{byte} 最適化後: {best} 組")

    print("\n提案 (MPU ネット -> DRAM 側で入れ替える相手):")
    for n in DATA[0] + DATA[1]:
        mark = "" if assign[n] == n else "  *"
        print(f"  {n:10s} -> {assign[n]:10s}{mark}")
    print("\n* が付いた行が入れ替え。採用したら gen_schematic.py の DRAM 側")
    print("  割当を書き換え、DDRCTRL のソフト swizzle 設定を対応させること。")


if __name__ == "__main__":
    main()
