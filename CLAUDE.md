# arm

KiCad の基板設計リポジトリ。

## 環境

- KiCad: 10.0.5 (Ubuntu 24.04 / PPA)
- `kicad-cli`: PATH 上にある
- チェックスクリプトを実行する Python: `python3`
  （`pcbnew` は /usr/lib/python3/dist-packages にあり、システムの python3 で import できる）

`import pcbnew` 時に `PROPERTY_ENUM(): No enum choices defined` という assert 警告が
stderr に出るが無害。出力を파이プで受け渡すときは `2>/dev/null` で捨ててよい。

## ディレクトリ

- **`docs/pcb/status.md` — 現況と引き継ぎ。再開するときは最初にここを読む**
- `docs/pcb/` — 設計規約。`layout-rules.md` の「ルール間の衝突」を必ず先に読む
- `docs/pcb/routing.md` — 配線の手順・**判断に使った数値とその計測方法**・
  自作ルータの限界。数値は `python3 tools/measure.py` で測り直せる
- `docs/pcb/net-currents.csv` — 配線幅・ビア数判定に使う電流の宣言
- `docs/pcb/datasheets/` — 指定部品のデータシート
- `fab/` — ジョブセットと製造データ出力設定
- `releases/` — 発注済みの製造データ（上書き禁止）

## 層構成

現在: **6 層**（スクリプトは `--stackup 6`）

4 層から移行した。理由は `docs/pcb/stackup.md`「6 層を選んだ理由」。
**`plane-split` チェックは 6 層では実行しない**（全信号層がソリッド GND に隣接するため）。
`via-return` は 6 層版の判定（貫通ビア近傍の GND ビア）になる。

**インピーダンスは基板屋に指定しない。** アートワーク側で線幅・間隔を作り込む。
製造データにインピーダンス制御の指示を含めないこと。

## このリポジトリでの約束

- 基板ファイルを編集するスクリプトを走らせる前に、KiCad で対象を閉じてもらう
- チェックスクリプトは読み取り専用なので、開いたままでよい
- ERC/DRC がエラーゼロでないまま「完了」と報告しない
- 電流値・規格要求・データシートの値を推測で埋めない。分からなければ聞く
