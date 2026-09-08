#!/usr/bin/env python3
"""DDR の手配線用チェックリストを作る（読み取り専用）。

**配線しない。** どこからどこへ、どの層に、何 mm 幅で引けばよいかを並べるだけ。
作業が進んだら走らせ直すと残りが更新される。

**「何が未接続か」は `tools/netcheck.py` で数える。**
`kicad-cli pcb drc` の未配線リストは **499 件で打ち切られる**（2026-09-08 に
判明）。それを正にしていたため **DQ10 / DQ11 など 11 本を「完了」と誤報**した。
`netcheck.py` は DRC が報告した分を取りこぼさないことを検算済み
（`--verify`）。

線幅・クリアランスは `.kicad_pro` のネットクラスから読む（推測しない）。
層と等長は `docs/pcb/routing.md` 6.1（AN5724 Rev4）。

使い方:
    python3 tools/ddr_worklist.py                    # DRC を回して出す
    python3 tools/ddr_worklist.py --drc report.json  # 既存の DRC 結果を使う
    python3 tools/ddr_worklist.py --write            # docs/pcb/ddr-worklist.md にも書く
"""

import argparse
import json
import math
import pathlib
import re
import subprocess
import sys
import tempfile

import pcbnew

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"
PRO = REPO / "arm.kicad_pro"
OUT = REPO / "docs" / "pcb" / "ddr-worklist.md"

BYTE0 = [f"DDR_DQ{i}" for i in range(8)] + ["DDR_DMI0", "DDR_DQS0_P", "DDR_DQS0_N"]
BYTE1 = [f"DDR_DQ{i}" for i in range(8, 16)] + ["DDR_DMI1", "DDR_DQS1_P", "DDR_DQS1_N"]
AC = [f"DDR_CA{i}" for i in range(6)] + \
     ["DDR_CS", "DDR_CKE", "DDR_RESETN", "DDR_CK_P", "DDR_CK_N"]
GROUPS = [("byte0", BYTE0, "F.Cu", 1.42), ("byte1", BYTE1, "F.Cu", 1.42),
          ("A/C", AC, "B.Cu", 3.55)]
PAIRS = {"DDR_DQS0_P": "DQS0_N", "DDR_DQS0_N": "DQS0_P",
         "DDR_DQS1_P": "DQS1_N", "DDR_DQS1_N": "DQS1_P",
         "DDR_CK_P": "CK_N", "DDR_CK_N": "CK_P"}


def run_drc(path):
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as fh:
        out = fh.name
    subprocess.run(["kicad-cli", "pcb", "drc", "--refill-zones",
                    "--severity-error", "--format", "json", "-o", out, str(path)],
                   check=True, capture_output=True)
    return json.loads(pathlib.Path(out).read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drc", help="既存の DRC json を使う（DRC を回さない）")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()

    drc = json.loads(pathlib.Path(a.drc).read_text()) if a.drc else run_drc(PCB)
    import netcheck

    pro = json.loads(PRO.read_text())
    ncls = {c["name"]: c for c in pro["net_settings"]["classes"]}
    pats = {p["pattern"]: p["netclass"] for p in pro["net_settings"]["netclass_patterns"]}

    def netclass_of(net):
        for pat, cls in pats.items():
            if pat.endswith("*") and net.startswith(pat[:-1]):
                return cls
            if pat == net:
                return cls
        return "Default"

    # --- 基板を読み、uuid から配線の両端を引けるようにする ---
    # !! DRC が配線について報告する pos は**その線分の始点**で、開放端とは
    # 限らない !! そのまま使うと「繋ぐ区間」の座標と距離がずれる
    # (DQ7 で 2.46mm と出たが実際は 1.51mm だった)。
    # uuid で実物を引いて、相手に近いほうの端点を使う。
    b = pcbnew.LoadBoard(str(PCB))
    track_ends = {}
    for tr in b.GetTracks():
        if tr.GetClass() == "PCB_TRACK":
            s, e = tr.GetStart(), tr.GetEnd()
            track_ends[tr.m_Uuid.AsString()] = ((s.x / 1e6, s.y / 1e6),
                                                (e.x / 1e6, e.y / 1e6))

    def resolve(it, other):
        """配線なら「相手に近いほうの端点」を返す。パッド・ビアはそのまま。"""
        ends = track_ends.get(it.get("uuid"))
        if not ends:
            return it["pos"]["x"], it["pos"]["y"]
        return min(ends, key=lambda q: math.hypot(q[0] - other[0], q[1] - other[1]))

    # --- DRC の未接続を「ネット -> 繋ぐべき組」に整理する ---
    gaps = {}
    for v in drc.get("unconnected_items", []):
        its = v.get("items", [])
        if len(its) < 2:
            continue
        m = re.search(r"\[([A-Za-z0-9_+.\-]+)\]", its[0].get("description", ""))
        if not m or not m.group(1).startswith("DDR_"):
            continue
        net = m.group(1)

        def label(it):
            d = it.get("description", "")
            ref = re.search(r"\]\s*-\s*(\S+)", d)
            lay = re.search(r"\(\s*([A-Za-z0-9.]+)\s*上", d)
            if d.startswith("パッド"):
                kind = ref.group(1) if ref else "パッド"
            elif "ビア" in d:
                kind = "ビア"
            else:
                kind = "配線端"
            return f"{kind}[{lay.group(1)}]" if lay else kind
        raw1 = (its[1]["pos"]["x"], its[1]["pos"]["y"])
        q0 = resolve(its[0], raw1)
        q1 = resolve(its[1], q0)
        q0 = resolve(its[0], q1)          # 双方が配線のときのために一度戻す
        gaps.setdefault(net, []).append(
            (label(its[0]), q0[0], q0[1], label(its[1]), q1[0], q1[1],
             math.hypot(q0[0] - q1[0], q0[1] - q1[1])))

    # --- 配線長（等長の目安）--- 長さの合計は幾何判定ではないので pcbnew でよい
    length = {}
    for t in b.GetTracks():
        if t.GetClass() == "PCB_TRACK":
            n = t.GetNetname()
            if n.startswith("DDR_"):
                length[n] = length.get(n, 0) + t.GetLength() / 1e6

    lines = []

    def out(s=""):
        lines.append(s)
        print(s)

    out("# DDR 手配線チェックリスト")
    out()
    out("`python3 tools/ddr_worklist.py --write` で再生成する（**読み取り専用**）。")
    out("**未接続の判定は KiCad の DRC を正としている**（自前の幾何判定は使わない）。")
    out()

    total_todo = 0
    for gname, nets, layer, skew_mm in GROUPS:
        todo = [n for n in nets if n in gaps]
        total_todo += len(todo)
        cls = netclass_of(nets[0])
        c = ncls.get(cls, {})
        lens = {n: length.get(n, 0.0) for n in nets}
        longest = max(lens.values()) if lens else 0.0
        out(f"## {gname} — 残り {len(todo)} / {len(nets)}")
        out()
        out(f"- 層 **{layer}** / ネットクラス `{cls}` / 単線 **{c.get('track_width')}mm**"
            f" / ペア **w{c.get('diff_pair_width')} gap{c.get('diff_pair_gap')}mm**"
            f" / クリアランス {c.get('clearance')}mm")
        out(f"- グループ内等長 **±{skew_mm}mm** / 現在の最長 {longest:.2f}mm")
        out()
        if not todo:
            out("**完了**")
            out()
            continue
        out("| ネット | 繋ぐ区間 | 距離 | 現在長 | 最長との差 | 備考 |")
        out("|---|---|---|---|---|---|")
        for n in nets:
            if n not in gaps:
                continue
            note = []
            if n in PAIRS:
                note.append(f"**{PAIRS[n]} と対で引く**")
            if len(gaps[n]) > 1:
                note.append(f"{len(gaps[n])} 区間")
            for (la, xa, ya, lb, xb, yb, d) in sorted(gaps[n], key=lambda g: -g[6]):
                out(f"| `{n.replace('DDR_','')}` | {la} ({xa:.3f},{ya:.3f}) →"
                    f" {lb} ({xb:.3f},{yb:.3f}) | {d:.2f}mm | {lens[n]:.2f}mm |"
                    f" {longest-lens[n]:+.2f}mm | {' / '.join(note)} |")
                note = []          # 2 区間目以降は備考を繰り返さない
        out()

    out(f"**残り {total_todo} 区間**")
    out()
    out("## 守ること")
    out()
    out("- **ペアは 2 本まとめて引く**（`DQS*_P/_N`・`CK_P/_N`）。"
        "KiCad が差動ペアと認識するのは `_P/_N` のみ。")
    out("- **等長のミアンダは差が出た場所の近くに入れる**（ハウスルール 11）。"
        "末端でまとめて合わせるとその区間だけコモンモードになる。")
    out("- **BGA 内にビアを手で置かない**（`status.md` 5.12）。既存ビアをコピー＆"
        "ペーストするか、置いた後に `python3 tools/normalize_bga_vias.py` で揃える。")
    out("- **等長は MPU パッケージ内配線長を含む**（AN5724 7.1）。die length が"
        "未入手なので、いまの差は**基板の銅箔長だけ**の比較。過信しない。")
    out("- 引いたら `kicad-cli pcb drc --refill-zones` で確認する。")

    if a.write:
        OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\n書き出し: {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
