---
name: pcb-review
description: KiCad プロジェクトの設計レビューを行う。ERC/DRC を自動実行し、電源・デカップリング・グランド・熱・製造性の観点で回路図とレイアウトを点検して指摘を出す。基板のレビュー、回路図の確認、レイアウトチェック、発注前・テープアウト前の最終確認、DRC を通したいときに使う。
when_to_use: 「基板レビューして」「この回路図おかしくない？」「発注前に確認したい」「DRC 通して」「デカップリング足りてる？」「この変更で問題ない？」
paths: >-
  **/*.kicad_sch, **/*.kicad_pcb, **/*.kicad_pro
allowed-tools: >-
  Bash(kicad-cli *)
  Bash(${CLAUDE_SKILL_DIR}/scripts/checks.sh *)
  Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/*.py *)
---

# PCB レビュー

## 手順

1. `/pcb-rules` を読み込み、このリポジトリの規約を把握する。
2. 対象を特定する。`*.kicad_pro` を探し、対応する `.kicad_sch` / `.kicad_pcb` を確認する。
   複数プロジェクトがある場合はユーザーに確認する。
3. 自動チェックを先に走らせる。

   ```bash
   bash ${CLAUDE_SKILL_DIR}/scripts/checks.sh <project-dir>
   ```

   ERC/DRC が機械的に拾える指摘を自分で読み直さない。出力をそのまま一次情報として使う。
   `--schematic-parity` も走るので、回路図とレイアウトの不一致もここで出る。

   続けてハウスルールの検査を走らせる。DRC では表現できない
   「バイパスコンデンサ近傍のビア」「ベタの孤立島」「電源プレーン分割をまたぐ配線」は
   こちらで検出する。

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/check_house_rules.py <board>.kicad_pcb
   python3 ${CLAUDE_SKILL_DIR}/scripts/check_bom_rules.py <board>.kicad_pcb
   python3 ${CLAUDE_SKILL_DIR}/scripts/check_current_rules.py <board>.kicad_pcb docs/pcb/net-currents.csv
   ```

   `check_current_rules.py` は `docs/pcb/net-currents.csv` に電流の宣言が必要。
   ファイルがない場合は、配線幅とビア数の検査ができないことを明示し、
   CSV を用意するよう促す。電流値を自分で推測して埋めない。

   KiCad 同梱の Python から実行する必要がある。`pcbnew` が import できない場合は
   その旨を報告し、該当項目を「未検査」として扱う。検査できていないものを
   「問題なし」と報告しない。
4. 自動チェックで拾えない項目を確認する。依頼範囲に対応するものだけ読む。
   - 回路図 → `references/schematic.md`
   - レイアウト・アートワーク → `references/layout.md`
   - 発注直前 → `references/dfm.md`
5. レイアウトを視覚的に確認する必要があるときは、画像に落として自分で見る。

   ```bash
   kicad-cli pcb export svg --output /tmp/pcb-top.svg --layers F.Cu,F.Silkscreen,Edge.Cuts board.kicad_pcb
   kicad-cli pcb render --output /tmp/pcb-3d.png --side top board.kicad_pcb
   ```

   ファイルを読むより、レンダリングを見るほうが確実な項目（部品の粗密、シルクの重なり、
   ベタの分断）がある。判断に迷ったら描画してから答える。
6. 下記フォーマットで報告する。

## 確度の扱い

これが一番大事。レビューは網羅性より確度を優先する。
曖昧な指摘を 10 個出すより、根拠のある指摘を 3 個出すほうが役に立つ。

指摘は必ず次のいずれかに分類する。

- **Blocker / Warning** — DRC・ERC が数値で示した、またはネットリストや部品定数から
  論理的に導ける。根拠としてネット名、リファレンス指定子（U3, C12）、ファイル名を必ず添える。
- **要確認** — ファイルやレンダリングからは確証が持てない。実配線長、電磁的な振る舞い、
  実機の熱、機構との干渉など。この場合「何をどう確認すればいいか」を一行で書く。

根拠を示せない指摘は書かない。推測で Blocker を立てない。
データシートの内容を確証なく引用しない。型番が分かるなら実際に調べる。

## 報告フォーマット

必ずこの構成を使う。

```
# レビュー結果: <プロジェクト名> (<git rev>)

## 自動チェック
ERC: <エラー数> / DRC: <エラー数, ワーニング数> / パリティ: <不一致数>
（内容の要約。ゼロなら「指摘なし」）

## Blocker — このまま発注すると動かない / 壊れる
- **<症状>**
  根拠: <U3 の VDDA ピン / net +3V3A / power.kicad_sch>
  推奨: <具体的な対応>

## Warning — 動くが問題が出る可能性
（同じ形式）

## 要確認 — ファイルからは判断できない
- **<懸念>** / 確認方法: <どこをどう見るか>

## Nit — 好みの範囲、任意
```

Blocker がゼロなら、その旨を明示する。無理に埋めない。

## 差分レビュー

「この変更で問題ない？」のように差分を聞かれた場合は、全体レビューではなく
`git diff` の範囲に絞る。KiCad ファイルは S 式なので diff は読めるが、
座標だけの変更はノイズになりやすい。ネットの接続、部品の追加削除、定数変更、
デザインルールの変更に注目し、座標の微調整は無視する。
