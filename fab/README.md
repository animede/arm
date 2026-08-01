# 製造データ

`./fab/make-fab.sh` で `fab/out/` に出力する。
**`releases/` には書かない。** 発注時は人が `fab/out/` から `releases/<日付>/` へコピーする
（`releases/` は上書き禁止 — CLAUDE.md）。

スクリプトは先頭で **ERC と DRC を実行し、違反があれば製造データを出さずに終了する。**

## 基板仕様（業者に伝える内容）

| 項目 | 値 |
|---|---|
| 層数 | **6 層** |
| 外形 | 95 × 70 mm |
| 板厚 | 1.6 mm |
| 銅箔厚 | 1 oz（35µm）。内層も 1 oz |
| 最小線幅 / 間隔 | `arm.kicad_pro` のネットクラス既定を参照 |
| 最小ドリル | 0.3 mm（ビア）。ランド 0.6 mm |
| 表面処理 | **未定** |
| レジスト / シルク色 | **未定** |
| **インピーダンス制御** | **発注しない**（下記） |

### インピーダンス制御は発注しない

`docs/pcb/stackup.md`「インピーダンス制御は基板屋に発注しない」の決定に従う。
**一般的なスタックアップで作ってよい。** インピーダンスの実測・保証は求めない。

代わりに設計側で線幅・間隔・基準面の連続性を作り込んでいる。
**業者から実際の層間厚と Er の提示を受けたら、`docs/pcb/stackup.md` に記録し、
差動ペアの線幅を計算し直すこと。**

### スタックアップ

`docs/pcb/stackup.md`「6 層のスタックアップ例」に従い**対称構成**にする。
非対称だと反る。L3-L4 間の絶縁層は L2-L3 間・L4-L5 間より厚くする
（L3 と L4 が隣接しているため）。

## 出力されるもの

```
fab/out/
  gerber/        F.Cu In1.Cu In2.Cu In3.Cu In4.Cu B.Cu
                 F.Paste B.Paste F.SilkS B.SilkS F.Mask B.Mask Edge.Cuts
  drill/         Excellon (mm, decimal, absolute) + ドリルマップ
  arm-top.pos    実装データ (CPL) 表面
  arm-bottom.pos 実装データ (CPL) 裏面
  arm-bom.csv    BOM
  arm-schematic.pdf
  erc.rpt / drc.rpt
```

**CPL の座標系と回転角の基準は実装業者ごとに違う。** 毎回確認すること
（レイアウト規約 6）。

## 実装業者に確認すること

- **`THERMAL_VIA_OK` ルールエリア内の via-in-pad。** 半田吸われ対策
  （ビア埋め、テンティング、ビア径の縮小）のどれを取るか。
  該当箇所は `docs/pcb/fab.md` に記録する（レイアウト規約 衝突 1）
- ベタのサーマルスポーク幅とギャップの推奨値（レイアウト規約 4）
- 0.4mm ピッチ QFN（STPMIC25 / LT8912B）と 0.8mm ピッチ BGA361（STM32MP255）、
  0.5mm ピッチ BGA153（eMMC）の実装可否
