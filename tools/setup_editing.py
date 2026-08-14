#!/usr/bin/env python3
"""対話配線を始められる状態に .kicad_pro を整える (冪等)。

KiCad の「配線幅」「ビア寸法」「差動ペア寸法」のドロップダウンと、
ビアを打ったときに飛ぶ層 (レイヤペア) は .kicad_pro に入っている。
初期状態では**全部空**で、そのままだと

  - 幅がネットクラス値かデフォルト 0.2mm しか選べず BGA のピン間を通せない
  - V キーでビアを打っても内層へ行けない (レイヤペアが F.Cu/F.Cu のまま)

という状態になる。ここで設計値 (docs/pcb/routing.md 6.1 / stackup.md) を
選択肢として流し込む。**値の根拠はそれらの文書にある。ここでは増やさない。**

使い方: KiCad を閉じてから `python3 tools/setup_editing.py`
"""

import json
import pathlib
import sys

PRO = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pro"

# --- 配線幅 (mm) --- 0.0 = 「ネットクラスの値を使う」
# 0.10  BGA コートヤード内のエスケープのみ (bga_fanout_track)
# 0.13  DDR データ  L1  SE 55Ω
# 0.19  DDR A/C     L3  SE 55Ω
# 0.12 / 0.15  DQS ペア / CK ペアの片側
TRACK_WIDTHS = [0.0, 0.1, 0.12, 0.13, 0.15, 0.19, 0.2, 0.25, 0.3, 0.5, 0.8, 1.2]

# --- ビア (mm) --- 0.0/0.0 = ネットクラス
VIA_DIMENSIONS = [
    {"diameter": 0.0, "drill": 0.0},
    {"diameter": 0.45, "drill": 0.25},  # BGA ファンアウト (bga_fanout_via の下限)
    {"diameter": 0.5, "drill": 0.3},    # DDR ネットクラス
    {"diameter": 0.6, "drill": 0.3},    # Default ネットクラス
    {"diameter": 0.8, "drill": 0.4},    # 電源・ステッチング
]

# --- 差動ペア (mm) --- 0.0 = ネットクラス
DIFF_PAIR_DIMENSIONS = [
    {"gap": 0.0, "via_gap": 0.0, "width": 0.0},
    {"gap": 0.15, "via_gap": 0.15, "width": 0.12},  # DDR DQS  L1  100Ω
    {"gap": 0.2, "via_gap": 0.2, "width": 0.15},    # DDR CK   L3  100Ω
]

# --- レイヤペア (V キーでビアを打ったときに飛ぶ層) ---
# KiCad の層番号: F.Cu=0 / B.Cu=2 / In1.Cu=4 / In2.Cu=6 / In3.Cu=8 / In4.Cu=10
# **In1(L2) と In4(L5) はソリッド GND なので信号を通さない。ペアに入れない。**
F_CU, B_CU, IN2_CU, IN3_CU = 0, 2, 6, 8
LAYER_PAIRS = [
    {"topLayer": F_CU, "bottomLayer": IN2_CU, "enabled": True},   # L1 <-> L3  DDR A/C を落とす
    {"topLayer": F_CU, "bottomLayer": IN3_CU, "enabled": True},   # L1 <-> L4
    {"topLayer": F_CU, "bottomLayer": B_CU, "enabled": True},     # L1 <-> L6  貫通
    {"topLayer": IN2_CU, "bottomLayer": IN3_CU, "enabled": True}, # L3 <-> L4
]


def main():
    pro = json.loads(PRO.read_text(encoding="utf-8"))
    ds = pro["board"]["design_settings"]

    changed = []
    for key, value in (
        ("track_widths", TRACK_WIDTHS),
        ("via_dimensions", VIA_DIMENSIONS),
        ("diff_pair_dimensions", DIFF_PAIR_DIMENSIONS),
    ):
        if ds.get(key) != value:
            ds[key] = value
            changed.append(key)

    if pro["board"].get("layer_pairs") != LAYER_PAIRS:
        pro["board"]["layer_pairs"] = LAYER_PAIRS
        changed.append("layer_pairs")

    if not changed:
        print("変更なし (すでに設定済み)")
        return 0

    PRO.write_text(json.dumps(pro, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("更新:", ", ".join(changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
