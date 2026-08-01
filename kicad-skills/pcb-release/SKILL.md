---
name: pcb-release
description: KiCad の製造データ一式（ガーバー、ドリル、実装座標、BOM、3D、図面PDF）をジョブセットで出力し、発注可能な状態に固めて zip にまとめる。
argument-hint: [revision] [project-dir]
disable-model-invocation: true
allowed-tools: Bash(kicad-cli *) Bash(git *) Bash(zip *)
---

# 製造データ出力

リビジョン `$0` として、製造データ一式を出力する。
プロジェクトディレクトリは `$1`（省略時はカレント）。

## 前提

このスキルは**発注に使う成果物を作る**。途中で判断に迷ったら、勝手に決めずに止めて聞く。
特にリビジョン番号と出力先を上書きしそうな場合は必ず確認する。

## 手順

### 1. クリーンな状態か確認する

```bash
git status --porcelain
git rev-parse --short HEAD
```

未コミットの変更があれば、そのまま出力すると「どの状態の基板か」が追えなくなる。
ユーザーに伝えて、コミットするか続行するかを確認する。

### 2. チェックを通す

`/pcb-review` の自動チェックを実行し、ERC/DRC のエラーがゼロであることを確認する。
エラーが残っている状態で出力しない。ワーニングは内容を提示して判断を仰ぐ。

### 3. ジョブセットで出力する

KiCad 9 以降はジョブセット（`.kicad_jobset`）で出力構成をファイル化できる。
個別の `kicad-cli pcb export ...` を並べるより、設定が基板データと一緒に
バージョン管理されるので必ずこちらを使う。

```bash
kicad-cli jobset run --file fab/production.kicad_jobset --stop-on-error <project>.kicad_pro
```

`--stop-on-error` を必ず付ける。途中で失敗したまま後続が走ると、
中途半端な出力一式ができて事故になる。

ジョブセットが存在しない場合は、作るところから始める。下の「初回セットアップ」を参照。

### 4. 出力を検証する

出力しただけで終わらせない。次を確認して報告する。

- 期待するファイルが全て存在するか（層数分のガーバー、ドリル、CPL、BOM、PDF）
- 基板外形ファイルが空でないか
- `kicad-cli gerber info` で外形寸法を確認し、想定サイズと一致するか
- BOM の行数と回路図の部品数が整合するか
- DNP 部品が CPL から除外されているか

### 5. まとめる

`releases/<project>-<revision>-<git-rev>/` に配置し、同名の zip を作る。
出力ディレクトリに `MANIFEST.txt` を置き、プロジェクト名、リビジョン、
git revision、KiCad バージョン、出力日時、ファイル一覧、DRC 結果を記録する。

最後に、生成物のパスと検証結果のサマリを報告する。

## 初回セットアップ（ジョブセットがない場合）

`fab/production.kicad_jobset` を作る必要がある。ジョブセットは KiCad GUI の
File > New Jobset で作るのが確実なので、まずユーザーにそう案内する。
必要な出力の一覧を提示して、何を含めるか合意してから進める。

一般的な発注に必要な最小構成:

| 出力 | kicad-cli の対応 |
|---|---|
| ガーバー | `pcb export gerbers` |
| ドリル | `pcb export drill` |
| 実装座標 (CPL) | `pcb export pos` |
| BOM | `sch export bom` |
| 回路図 PDF | `sch export pdf` |
| 基板図 PDF | `pcb export pdf` |
| 3D (STEP) | `pcb export step` |

製造業者によっては IPC-2581 や ODB++ の単一ファイル入稿を受け付ける
（`pcb export ipc2581` / `pcb export odb`）。ガーバー一式より取り違えが起きにくいので、
業者が対応しているなら提案する。

ジョブセットの個別ジョブを CLI から名指しする場合、description ではなく
ユニーク ID で指定する必要があり、ID は `.kicad_jobset` ファイルの中を見ないと分からない。
特定のジョブだけ実行したい場合はファイルを読んで ID を確認する。

## 禁止事項

- チェックを飛ばして出力しない。
- 既存の `releases/` 配下を確認なく上書きしない。
- 「たぶんこれで大丈夫」で発注可能と報告しない。検証した項目を明示する。
