#!/bin/sh
# 基板が KiCad で開かれているかを判定する。
#
# !! `pgrep -x pcbnew` で見てはいけない !!
# KiCad 10 は PCB エディタを **`kicad` プロセス内**で動かすので、
# pcbnew という名前のプロセスは存在しないことがある。
# 2026-09-08 にこれで誤判定し、**開いたまま基板に書き込んで**
# 利用者の保存に上書きされ、ゾーン復元が 2 度消えた。
#
# **ロックファイルを見るのが確実**（KiCad 自身の仕組み）。
LCK="$(dirname "$0")/../~arm.kicad_pcb.lck"
if [ -f "$LCK" ]; then
    echo "開いている: $LCK が存在する"
    ps -eo pid,comm,lstart --no-headers | grep -iE 'kicad|pcbnew' | grep -v grep
    exit 1
fi
echo "閉じている: 書き込んでよい"
exit 0
