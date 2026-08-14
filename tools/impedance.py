#!/usr/bin/env python3
"""DDR 配線の線幅・間隔を決めるためのインピーダンス概算。

目標 (AN5724 Rev4 6.3):
  シングルエンド 55 ohm +/-10% / 差動 100 ohm +/-10%

スタックアップは docs/pcb/stackup.md の 6 層例 (基板屋未確定のため暫定):
  L1 -[prepreg 0.1]- L2(GND) -[prepreg 0.2]- L3 -[core 0.6]- L4 -[prepreg 0.2]- L5(GND) -[0.1]- L6
  銅箔 35um / Er は一般 FR-4 の 4.5 を仮定 (感度も表示する)

使う式 (いずれも教科書的な近似。基板屋にインピーダンス保証を求めない方針
(stackup.md) なので、±10% 窓に対する目安として使う):
  - マイクロストリップ: Hammerstad-Jensen (厚み補正付き)。レジストで 2-3 ohm 下がる
  - 非対称ストリップライン: 対称式 (Cohn) の並列合成 2*Z1*Z2/(Z1+Z2)
  - 差動: Zdiff = 2*Z0*(1-0.48*exp(-0.96*s/h))   [microstrip]
          Zdiff = 2*Z0*(1-0.347*exp(-2.9*s/b))   [stripline]

これらの近似式は w/h が極端な領域では 5% 程度ずれる。確定は基板屋の
スタックアップ提示後に測り直すこと。
"""
import math

T = 0.035  # 銅厚 mm


def microstrip_z0(w, h, er, t=T):
    """Hammerstad-Jensen (IPC-2141 系の厚み補正)。単位 mm。"""
    # 厚み補正: 実効幅を広げる
    if t > 0:
        dw = t / math.pi * (1 + math.log(2 * h / t))
        weff = w + dw
    else:
        weff = w
    u = weff / h
    a = 1 + (1 / 49) * math.log((u**4 + (u / 52) ** 2) / (u**4 + 0.432)) + (
        1 / 18.7
    ) * math.log(1 + (u / 18.1) ** 3)
    b = 0.564 * ((er - 0.9) / (er + 3)) ** 0.053
    ereff = (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** (-a * b)
    fu = 6 + (2 * math.pi - 6) * math.exp(-((30.666 / u) ** 0.7528))
    z01 = 60 * math.log(fu / u + math.sqrt(1 + (2 / u) ** 2))
    return z01 / math.sqrt(ereff)


def stripline_z0_sym(w, b, er, t=T):
    """対称ストリップライン (Cohn の近似, w/(b-t) < 0.35 で有効)。"""
    weff = w
    if w / (b - t) < 0.35:
        return 60 / math.sqrt(er) * math.log(1.9 * b / (0.8 * weff + t))
    # 幅広側 (使わない想定だが一応)
    cf = 0.0885 * er / math.pi * (
        2 * math.log(1 / (1 - t / b) + 1)
        - (t / b) / (1 - t / b) * math.log(1 / (1 - t / b) ** 2 - 1)
    )
    return 94.15 / (math.sqrt(er) * (w / b / (1 - t / b) + cf / (0.0885 * er)))


def stripline_z0_asym(w, h1, h2, er, t=T):
    """非対称ストリップライン: 対称式の並列合成。"""
    z1 = stripline_z0_sym(w, 2 * h1 + t, er, t)
    z2 = stripline_z0_sym(w, 2 * h2 + t, er, t)
    return 2 * z1 * z2 / (z1 + z2)


def diff_microstrip(w, s, h, er, t=T):
    z0 = microstrip_z0(w, h, er, t)
    return 2 * z0 * (1 - 0.48 * math.exp(-0.96 * s / h))


def diff_stripline_asym(w, s, h1, h2, er, t=T):
    z0 = stripline_z0_asym(w, h1, h2, er, t)
    b = h1 + h2 + t
    return 2 * z0 * (1 - 0.347 * math.exp(-2.9 * s / b))


def solve(f, target, lo, hi, tol=1e-4):
    """f は幅に対して単調減少。二分法。"""
    for _ in range(100):
        mid = (lo + hi) / 2
        if f(mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return (lo + hi) / 2


def main():
    er_nom = 4.5
    print("=== L1 マイクロストリップ (h=0.1mm, レジストなしの素の値) ===")
    for er in (4.2, 4.5, 4.8):
        w55 = solve(lambda w: microstrip_z0(w, 0.1, er), 55, 0.05, 0.5)
        print(f"  Er={er}: 55 ohm -> w={w55:.3f}mm")
    w = 0.13
    print(f"  w=0.13mm: Z0={microstrip_z0(w,0.1,er_nom):.1f} ohm (Er 4.5)"
          f"  ※レジストで 2-3 ohm 下がる")

    print("=== L1 差動 100 ohm (DQS/CK を表層に引く場合) ===")
    for s in (0.15, 0.2, 0.3):
        for wq in (0.11, 0.12, 0.13):
            zd = diff_microstrip(wq, s, 0.1, er_nom)
            print(f"  w={wq:.2f} s={s:.2f}: Zdiff={zd:.0f} ohm")

    print("=== L3 非対称ストリップライン (h1=0.2 / h2=0.6, VDD プレーンが下) ===")
    for er in (4.2, 4.5, 4.8):
        w55 = solve(lambda w: stripline_z0_asym(w, 0.2, 0.6, er), 55, 0.05, 0.6)
        print(f"  Er={er}: 55 ohm -> w={w55:.3f}mm")
    w = 0.15
    print(f"  w=0.15mm: Z0={stripline_z0_asym(w,0.2,0.6,er_nom):.1f} ohm (Er 4.5)")

    print("=== L3 差動 100 ohm (CK) ===")
    for s in (0.15, 0.2, 0.25, 0.3):
        for wq in (0.11, 0.12, 0.13, 0.15):
            zd = diff_stripline_asym(wq, s, 0.2, 0.6, er_nom)
            print(f"  w={wq:.2f} s={s:.2f}: Zdiff={zd:.0f} ohm")


if __name__ == "__main__":
    main()
