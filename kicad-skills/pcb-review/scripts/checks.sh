#!/usr/bin/env bash
# ERC / DRC をまとめて実行し、JSON レポートのパスと件数サマリを出す。
# 使い方: checks.sh <project-dir> [out-dir]
set -uo pipefail

PROJ_DIR="${1:-.}"
OUT_DIR="${2:-$(mktemp -d)}"
mkdir -p "$OUT_DIR"

if ! command -v kicad-cli >/dev/null 2>&1; then
  echo "ERROR: kicad-cli が見つかりません。KiCad 9 以降をインストールし、PATH を通してください。" >&2
  exit 127
fi

echo "kicad-cli: $(kicad-cli version)"
echo "出力先: $OUT_DIR"
echo

SCH=$(find "$PROJ_DIR" -maxdepth 2 -name '*.kicad_sch' | head -1)
PCB=$(find "$PROJ_DIR" -maxdepth 2 -name '*.kicad_pcb' | head -1)

if [ -n "$SCH" ]; then
  echo "=== ERC: $SCH ==="
  kicad-cli sch erc \
    --output "$OUT_DIR/erc.json" \
    --format json \
    --severity-error --severity-warning \
    --units mm \
    "$SCH"
  echo "レポート: $OUT_DIR/erc.json"
else
  echo "!! .kicad_sch が見つかりません ($PROJ_DIR)"
fi
echo

if [ -n "$PCB" ]; then
  echo "=== DRC: $PCB ==="
  # --schematic-parity で回路図とレイアウトの不一致も検出する
  # --refill-zones で古いベタのまま判定されるのを防ぐ
  kicad-cli pcb drc \
    --output "$OUT_DIR/drc.json" \
    --format json \
    --schematic-parity \
    --refill-zones \
    --all-track-errors \
    --severity-error --severity-warning \
    --units mm \
    "$PCB"
  echo "レポート: $OUT_DIR/drc.json"
else
  echo "!! .kicad_pcb が見つかりません ($PROJ_DIR)"
fi

echo
echo "=== サマリ ==="
for f in "$OUT_DIR/erc.json" "$OUT_DIR/drc.json"; do
  [ -f "$f" ] || continue
  python3 - "$f" <<'PY'
import json, sys
p = sys.argv[1]
try:
    d = json.load(open(p))
except Exception as e:
    print(f"{p}: パース失敗 ({e})"); sys.exit(0)
counts = {}
def walk(items):
    for it in items or []:
        counts[it.get("severity", "unknown")] = counts.get(it.get("severity", "unknown"), 0) + 1
for key in ("violations", "unconnected_items", "schematic_parity"):
    walk(d.get(key))
print(f"{p}: " + (", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "指摘なし"))
PY
done

echo
echo "注意: これは機械的に検出できる範囲のみです。JSON の各違反の description と "
echo "      items[].description を読み、該当ネット・部品を特定してから報告してください。"
