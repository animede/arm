#!/usr/bin/env bash
# 製造データを fab/out/ に出力する。
#
# **releases/ には書かない。** 発注済みデータの上書きを防ぐため
# (CLAUDE.md)、リリースする際は人が fab/out/ から releases/<日付>/ へ
# コピーする。
#
# 使い方:  ./fab/make-fab.sh
#
# 前提:
#   - 基板が 6 層であること (docs/pcb/stackup.md)
#   - DRC がエラーゼロであること。**このスクリプトは DRC を実行して落ちる**
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PCB="$REPO/arm.kicad_pcb"
SCH="$REPO/arm.kicad_sch"
OUT="$REPO/fab/out"

# 6 層。層を増減したら docs/pcb/stackup.md と CLAUDE.md も直すこと。
COPPER="F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu"
OTHER="F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"

echo "== DRC =="
kicad-cli pcb drc --exit-code-violations -o "$OUT/drc.rpt" "$PCB" || {
    echo "DRC に違反がある。製造データは出さない。$OUT/drc.rpt を見ること" >&2
    exit 1
}

echo "== ERC =="
kicad-cli sch erc --exit-code-violations -o "$OUT/erc.rpt" "$SCH" || {
    echo "ERC に違反がある。製造データは出さない。$OUT/erc.rpt を見ること" >&2
    exit 1
}

rm -rf "$OUT/gerber" "$OUT/drill"
mkdir -p "$OUT/gerber" "$OUT/drill"

echo "== ガーバー =="
# --subtract-soldermask: シルクがレジスト開口に被るのを避ける
# --no-protel-ext: 拡張子を .gbr に統一する (業者判別を機械任せにしない)
kicad-cli pcb export gerbers \
    --output "$OUT/gerber" \
    --layers "$COPPER,$OTHER" \
    --subtract-soldermask \
    --no-protel-ext \
    --precision 6 \
    "$PCB"

echo "== ドリル =="
kicad-cli pcb export drill \
    --output "$OUT/drill" \
    --format excellon \
    --drill-origin absolute \
    --excellon-units mm \
    --excellon-zeros-format decimal \
    --generate-map --map-format gerberx2 \
    "$PCB"

echo "== 実装データ (CPL) =="
kicad-cli pcb export pos \
    --output "$OUT/arm-top.pos" --side front --format csv --units mm "$PCB"
kicad-cli pcb export pos \
    --output "$OUT/arm-bottom.pos" --side back --format csv --units mm "$PCB"

echo "== BOM =="
kicad-cli sch export bom \
    --output "$OUT/arm-bom.csv" \
    --fields 'Reference,Value,Footprint,${QUANTITY},Datasheet' \
    --group-by 'Value,Footprint' \
    "$SCH"

echo "== 回路図 PDF =="
kicad-cli sch export pdf --output "$OUT/arm-schematic.pdf" "$SCH"

echo
echo "出力先: $OUT"
echo "**インピーダンス制御は発注しない** (docs/pcb/stackup.md)。"
echo "業者に渡す際は fab/README.md の指示事項を添えること。"
