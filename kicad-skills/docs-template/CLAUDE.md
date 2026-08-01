# <プロジェクト名>

KiCad の基板設計リポジトリ。

## 環境

<!-- ここは「事実」を書く。手順はスキル側にある。
     この内容は常にコンテキストに載るので、短く保つこと。 -->

- KiCad: 9.x
- `kicad-cli`: PATH 上にある
- **チェックスクリプトを実行する Python:**

  ```
  # 実際のパスに書き換えること。確認方法は下記。
  KICAD_PYTHON=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
  ```

  システムの `python3` では `pcbnew` を import できない。
  `pcb-review` のスクリプトは必ず上記のインタプリタで実行すること。

## ディレクトリ

- `hardware/<board>/` — KiCad プロジェクト
- `docs/pcb/` — 設計規約。`layout-rules.md` の「ルール間の衝突」を必ず先に読む
- `docs/pcb/net-currents.csv` — 配線幅・ビア数判定に使う電流の宣言
- `docs/pcb/datasheets/` — 指定部品のデータシート
- `fab/` — ジョブセットと製造データ出力設定
- `releases/` — 発注済みの製造データ（上書き禁止）

## 層構成

現在: **4 層**（`--stackup 4`）

<!-- 6 層に移行したら 6 に書き換える。
     plane-split と via-return の判定内容が変わる。 -->

## このリポジトリでの約束

- 基板ファイルを編集するスクリプトを走らせる前に、KiCad で対象を閉じてもらう
- チェックスクリプトは読み取り専用なので、開いたままでよい
- ERC/DRC がエラーゼロでないまま「完了」と報告しない
- 電流値・規格要求・データシートの値を推測で埋めない。分からなければ聞く
