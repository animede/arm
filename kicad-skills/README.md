# KiCad 基板設計スキル一式

Claude Code 用のスキル 4 本。役割ごとに分けてあるのは、スキル本文が一度読み込まれると
セッション中ずっとコンテキストに残るため、および必要な起動条件が正反対だから。

| スキル | 起動 | 役割 |
|---|---|---|
| `pcb-rules` | Claude のみ | 設計規約・部品選定ルールの読み込み。他の 3 本の土台 |
| `pcb-review` | 両方 | ERC/DRC + チェックリストによる設計レビュー |
| `pcb-release` | **人間のみ** | 製造データ出力。副作用があるので自動起動を禁止 |
| `pcb-artwork` | 両方 | DRC ルール、ネットクラス、配置スクリプトの作成 |

`pcb-rules` は `user-invocable: false`。`/pcb-rules` と打つ意味がない背景知識なので
`/` メニューには出さず、Claude だけが参照する。

`pcb-release` は `disable-model-invocation: true`。Claude が「良さそうだから」で
発注データを出力しては困るので、人間が `/pcb-release rev-C` と明示的に叩く。
description がコンテキストに載らなくなる副次効果もあり、常時のトークン消費が減る。

全スキルに `paths` を設定してあるので、KiCad ファイルを触っていないセッションでは
自動読み込みされない。

## インストール

個人用（全プロジェクトで有効）:

```bash
cp -r pcb-rules pcb-review pcb-release pcb-artwork ~/.claude/skills/
chmod +x ~/.claude/skills/pcb-review/scripts/checks.sh
```

チーム共有（リポジトリにコミット）:

```bash
mkdir -p .claude/skills
cp -r pcb-rules pcb-review pcb-release pcb-artwork .claude/skills/
chmod +x .claude/skills/pcb-review/scripts/checks.sh
git add .claude/skills && git commit -m "add KiCad design skills"
```

`~/.claude/skills/` と プロジェクトの `.claude/skills/` はセッション中に変更が
自動検知されるので、編集しながら試せる。ただしトップレベルの skills ディレクトリを
新規作成した直後だけは Claude Code の再起動が必要。

プロジェクトにコミットした場合、`allowed-tools` はワークスペース信頼ダイアログを
承認して初めて効く。

## 前提

- KiCad 9 以降。`kicad-cli` に PATH が通っていること
- `kicad-cli version` で確認できる

## 規約ファイルの用意

`pcb-rules` は規約の実体を持たない。リポジトリ側に置く。

```
docs/pcb/
├── schematic-rules.md   # 回路図の社内ルール
├── layout-rules.md      # レイアウトの社内ルール
├── stackup.md           # 層構成とインピーダンス
├── parts.md             # 部品選定方針
├── apl.csv              # 承認部品リスト
└── fab.md               # 製造業者と発注仕様
```

規約を基板データと同じリポジトリに置くことで、PR でレビューでき、
リビジョンと対応が取れる。スキル本体に埋め込むと、規約を変えるたびに
スキルを配り直すことになる。

まだ規約がないなら、`pcb-review` を数回まわして出てきた指摘のうち
「毎回同じことを言われる項目」を規約に昇格させていくのが実際的。

## 最初にやること

1. 適当な既存プロジェクトで `/pcb-review` を実行する
2. 出てきた指摘の精度を見る。的外れな指摘が多ければ
   `pcb-review/references/*.md` から該当項目を削るか、条件を厳しくする
3. `docs/pcb/` に自分たちの規約を書き足す
4. 規約のうち機械判定できるものを `pcb-artwork` で `.kicad_dru` に落とす

3 と 4 が本命。チェックリストで人間（と Claude）が毎回見るより、
DRC ルールにしたほうが確実で速い。

## ハウスルールの適用

`docs-template/pcb/` にハウスルールを文書化したものが入っている。リポジトリにコピーする。

```bash
mkdir -p docs/pcb
cp -r docs-template/pcb/* docs/pcb/
```

**先に `docs/pcb/layout-rules.md` 冒頭の「ルール間の衝突と優先順位」を読むこと。**
via-in-pad 禁止と放熱パッドのビア、サーマル処理とデカップリングなど、
素直に全部適用すると矛盾する箇所がある。例外の定義が入っているので確認が要る。

### 担保手段の対応

| ハウスルール | 担保 |
|---|---|
| 4層 / L2 分割禁止 | DRU の GND 層専有ルール + `--stackup 4 --check plane-split` |
| 6層の許容と層構成 | `--check density`（判断材料）+ `--stackup 6 --check via-return` |
| 表層ベタ GND | 組み込み DRC (孤立銅) + `--check stitching` |
| バイパスコンデンサ近傍ビア | `--check decap-via` |
| GND パッドのサーマル処理 | `--check thermal-relief`（設定の一覧化まで） |
| SMD パッドにビア禁止 | DRU `no_via_in_smd_pad` |
| 両面実装 | 組み込み DRC (コートヤード) + DFM チェックリスト |
| データシート準拠 | `pcb-rules` スキルの指示 |
| 電流に応じた線幅 | `check_current_rules.py --check trace-width` (IPC-2221) |
| 電流に応じたビア数 | `check_current_rules.py --check via-current` |
| 電解コンデンサ禁止 | `check_bom_rules.py --check no-electrolytic` |
| 差動等長 | **DRU `skew` / `diff_pair_gap` / `diff_pair_uncoupled`** |
| メモリ等長 | **DRU `length` / `skew`** |
| eSPI ダンピング | 回路図・配置レビュー（機械判定不可） |
| サーマルパッドの放熱ビア | `--check thermal-pad-via` |
| 基板端 1cm ビア | `--check edge-stitching` |
| ロケーションが隠れない | `--check silk-visible` |
| 1005 標準サイズ | `check_bom_rules.py --check standard-size` |

DRC は「あってはいけない」は書けるが「なければいけない」は書けない。
ビアやコンデンサの**存在**を要求するルールは全てスクリプト側になる。

### 層構成の切り替え

`--stackup 4` / `--stackup 6` で判定が変わる。既定は 4。

- `plane-split` は 6 層では自動的にスキップされる
  （全信号層がソリッド GND を基準面に持つため問題が発生しない）
- `via-return` は 4 層ではステッチングコンデンサを、
  6 層では GND ビアを探す（基準面の変化先が電源か GND かで対処が変わるため）

`.kicad_dru` の GND 層専有ルールも層構成ごとに切り替える。
ファイル内にコメントアウトした 6 層版がある。

### 実行

```bash
python3 pcb-review/scripts/check_house_rules.py board.kicad_pcb
python3 pcb-review/scripts/check_bom_rules.py board.kicad_pcb
python3 pcb-review/scripts/check_current_rules.py board.kicad_pcb docs/pcb/net-currents.csv
```

KiCad 同梱の Python から実行する。全て読み取り専用なので KiCad で開いたままでよい。

`.kicad_dru` はプロジェクトルートの `<project>.kicad_dru` にマージする。
導入したら意図的に違反を作り、ルールが実際に発火することを必ず確認すること。
特に `THERMAL_VIA_OK` ルールエリアは、存在しないと condition が常に偽になり
via-in-pad ルールが全面適用される。
