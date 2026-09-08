#!/usr/bin/env python3
"""ゾーンとルールエリアを施錠する（冪等）。

**3 回消えたので施錠する。**

| 日付 | 消えたもの |
|---|---|
| 2026-08-15 | `+3V3` プレーン + `BGA_ESCAPE` 2 個 |
| 2026-09-08 | `+3V3` / `VDD2_DDR` プレーン + `BGA_ESCAPE` 1 個 |

**ルールエリアは画面上ただの矩形**で、初見では何か分からない。範囲選択に
巻き込まれて消えても気づかない。しかも**ゾーンが消えても DRC は「消えた」
とは言わず**、他のルールの違反数が増えるだけ（今回は `BGA_ESCAPE` が 1 個
消えて `track_width` が 91 件出た。元からある配線は 1 本も変わっていない）。

施錠すると KiCad 上で選択・移動・削除ができなくなる。編集したいときは
KiCad で解錠するか、このスクリプトに `--unlock` を渡す。

使い方: KiCad を閉じてから
    python3 tools/lock_zones.py            # 施錠
    python3 tools/lock_zones.py --unlock   # 解錠
    python3 tools/lock_zones.py --status   # 状態を見るだけ
"""

import argparse
import pathlib
import sys

import pcbnew

BOARD = pathlib.Path(__file__).resolve().parent.parent / "arm.kicad_pcb"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unlock", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    b = pcbnew.LoadBoard(str(BOARD))
    want = not a.unlock

    rows, changed = [], 0
    for z in b.Zones():
        name = z.GetZoneName() or z.GetNetname() or "(無名)"
        kind = "ルールエリア" if z.GetIsRuleArea() else "ベタ"
        layer = b.GetLayerName(z.GetLayer())
        rows.append((kind, name, layer, z.IsLocked()))
        if not a.status and z.IsLocked() != want:
            z.SetLocked(want)
            changed += 1

    for kind, name, layer, was in rows:
        state = was if a.status else want
        print(f"  {kind:12} {name:14} {layer:8} {'施錠' if state else '解錠'}")

    if a.status:
        return 0
    if not changed:
        print(f"\n変更なし（すでに全て{'施錠' if want else '解錠'}済み）")
        return 0
    b.Save(str(BOARD))
    print(f"\n{changed} 個を{'施錠' if want else '解錠'}して保存した")
    return 0


if __name__ == "__main__":
    sys.exit(main())
