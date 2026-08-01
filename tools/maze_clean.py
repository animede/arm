#!/usr/bin/env python3
"""迷路ルータを DRC が通るまで回す。

`tools/maze.py` は格子上で判定するので、量子化誤差でどうしても
DRC 違反を作る。**DRC を正として、違反を出したネットを除外して引き直す**。
これを繰り返すと、残った配線は DRC が通る。

使い方:
    python3 tools/maze_clean.py
"""
import pathlib, re, shutil, subprocess, sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"
BASE = REPO / ".maze_base.kicad_pcb"
RPT = REPO / ".maze_drc.rpt"
BAD = ("clearance", "shorting_items", "hole_clearance", "hole_to_hole",
       "solder_mask_bridge", "holes_co_located", "track_dangling",
       "items_not_allowed", "copper_edge_clearance")


def drc_bad_nets():
    subprocess.run(["kicad-cli", "pcb", "drc", "-o", str(RPT), str(PCB)],
                   capture_output=True)
    txt = RPT.read_text(encoding="utf-8", errors="ignore")
    nets, cur = set(), None
    for line in txt.splitlines():
        m = re.match(r"\[([a-z_]+)\]", line.strip())
        if m:
            cur = m.group(1)
            continue
        if cur in BAD:
            for n in re.findall(r"\[([^\]]+)\]", line):
                if n and not n.startswith("<"):
                    nets.add(n.lstrip("/"))
    n_bad = sum(txt.count(f"[{k}]") for k in BAD)
    return nets, n_bad


def main():
    shutil.copy(PCB, BASE)
    excl = set()
    for it in range(1, 7):
        shutil.copy(BASE, PCB)
        cmd = [sys.executable, str(REPO / "tools/maze.py")]
        if excl:
            cmd += ["--exclude", ",".join(sorted(excl))]
        r = subprocess.run(cmd, capture_output=True, text=True)
        line = [l for l in r.stdout.splitlines() if "引けた" in l]
        bad, n = drc_bad_nets()
        print(f"  {it} 回目: {line[0].strip() if line else '?'} / 違反 {n} 件 "
              f"/ 除外 {len(excl)} ネット")
        if n == 0:
            print("**DRC の該当違反ゼロで収束した**")
            break
        new = bad - excl
        if not new:
            print("除外候補が増えないので打ち切る")
            break
        excl |= new
    BASE.unlink(missing_ok=True)
    RPT.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
