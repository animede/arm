#!/usr/bin/env python3
"""回路図のネットリストを基板に取り込み、部品を配置する。

kicad-cli には「回路図から基板を更新」が無いので pcbnew で自前でやる。

やること:
  1. ネットリストから部品 (ref, value, lib:footprint) とネットを読む
  2. 既存のフットプリントを消す (**取付穴 H* は残す**)
  3. ライブラリからフットプリントを読み、参照・値・ネットを設定して載せる
  4. docs/pcb/placement.md の方針で主要部品を固定座標に置く
  5. 残りの受動部品は「関係する IC の近く」に空き領域を探して置く

**基板ファイルを書き換えるので、KiCad で arm.kicad_pcb を閉じてから実行すること**
(CLAUDE.md)。--out で別ファイルに書き出せば元は触らない。

使い方:
    python3 tools/place.py --out /tmp/試作.kicad_pcb     # 試す
    python3 tools/place.py                                # arm.kicad_pcb を更新
"""
import argparse
import os
import pathlib
import re
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
SCH, PCB = REPO / "arm.kicad_sch", REPO / "arm.kicad_pcb"

# placement.md 3 章の配置。(x, y, 回転) [mm]。基板は 95 x 70、原点は左上。
# y は下向き。**外形は (0,0)-(95,70)**。取付穴は四隅の (3.5, 3.5) 等。
OX, OY = 0.0, 0.0            # 外形の左上
W, H = 95.0, 70.0

def P(x, y, rot=0):
    """外形左上からの相対座標 [mm] を絶対座標にする。"""
    return (round(OX + x, 3), round(OY + y, 3), rot)

# 実寸 (コートヤード) を測ったうえで、重ならないように置いた。
#   U3 18.1角 / U4 12.1x16.6 / U50 13.6x15.1 / J50 18.6x11.5 / J40 19.7x16.8
#   J31 17.3x16.4 / J1 16.1x11.6 / J60 13.9x13.1 / J20 6.2x51.9 / SW1 11.7x13.1
FIXED = {
    # --- 中央やや左: MPU。右に DDR を並べる余地を残す ---
    "U3":  P(38, 36),            # 18.1 角 -> x 29.0-47.1 / y 27.0-45.1
    # --- 右: DDR。右辺はコネクタ無しで配線領域 ---
    "U4":  P(60, 34),            # 12.1x16.6 -> x 54.0-66.0 / y 25.7-42.3
    # --- 上辺 ---
    "J50": P(11,  7),            # HDMI     x  1.7-21.0 / y  1.2-12.8
    "J60": P(33,  8),            # microSD  x 26.1-40.0 / y  1.5-14.5
    "U50": P(56, 10),            # eMMC     x 49.2-62.8 / y  2.5-17.6
    "SW1": P(80, 10),            # BOOT DIP x 74.2-85.8 / y  3.5-16.5
    # --- 左辺: 拡張ヘッダ 2x20 (51.9mm) を縦に ---
    "J20": P(4, 36, 90),         #          x  0.9- 7.1 / y 10.1-62.0
    # --- 上中央: LT8912B 系は HDMI の下 ---
    "U40": P(13, 20),            # LT8912B  x  9.0-17.0 / y 16.0-24.0
    "U41": P(21, 20),            # TPD12S016
    "Y4":  P(13, 27),
    # --- QSPI NOR は MPU の上 ---
    "U20": P(38, 22),
    # --- 水晶は MPU の左 ---
    "Y1":  P(28, 24), "Y2": P(28, 29),
    # --- 下辺 ---
    "J40": P(16, 60),            # RJ45     x  6.2-25.8 / y 51.6-68.4
    "J31": P(38, 60),            # USB #1   x 29.4-46.6 / y 51.8-68.2
    "J32": P(56, 60),            # USB #2   x 47.4-64.6
    "J1":  P(83, 62),            # DC ジャック x 75.0-91.1 / y 56.2-67.8
    # --- 中段: 電源とデバッグ ---
    "U2":  P(38, 49),            # STPMIC25D 7.1 角
    "U30": P(15, 45),            # RTL8211F  RJ45 の真上
    "Y3":  P(22, 45),
    "U1":  P(72, 55),            # TPS2052B  USB の右
    "J9":  P(75, 40, 90),        # デバッグ 2x5 (右辺の空き)
    "J10": P(88, 45),            # Console/Reset 1x3
    "SW2": P(88, 25), "SW3": P(88, 33),
}

# 受動部品を寄せる先。ネット名ではなく「この IC の近く」で決める。
CLUSTER_ORDER = ["U3", "U2", "U4", "U40", "U30", "U50", "U20", "U1", "U41",
                 "U110", "U120", "J20", "J40", "J60"]


def load_netlist():
    """(comps, nets) を返す。comps は [(ref, value, lib:fp)]。"""
    with tempfile.NamedTemporaryFile(suffix=".net", delete=False) as f:
        out = f.name
    r = subprocess.run(["kicad-cli", "sch", "export", "netlist",
                        "--format", "kicadsexpr", "-o", out, str(SCH)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr.strip(), file=sys.stderr)
        return None, None
    t = pathlib.Path(out).read_text(encoding="utf-8")
    pathlib.Path(out).unlink(missing_ok=True)

    comps = []
    for m in re.finditer(
            r'\(comp\s*\n\s*\(ref "([^"]*)"\)[\s\S]*?\(value "([^"]*)"\)'
            r'([\s\S]*?)(?=\n\t\t\(comp|\n\t\)\n)', t):
        fp = re.search(r'\(footprint "([^"]*)"\)', m.group(3))
        if fp and ":" in fp.group(1):
            comps.append((m.group(1), m.group(2), fp.group(1)))

    nets = {}
    for blk in re.split(r'\n\t\t\(net\n', t.split("(nets", 1)[1])[1:]:
        name = re.search(r'\(name "([^"]*)"\)', blk).group(1)
        pins = re.findall(r'\(ref "([^"]*)"\)\s*\n\s*\(pin "([^"]*)"\)', blk)
        if len(pins) > 1:                 # 1 接点のネットは基板上で意味がない
            nets[name] = pins
    return comps, nets


def fp_libs():
    """fp-lib-table を読んで {ライブラリ名: パス} を返す。"""
    t = (REPO / "fp-lib-table").read_text(encoding="utf-8")
    std = os.environ.get("KICAD10_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
    out = {}
    for m in re.finditer(r'\(name "([^"]*)"\)\(type "KiCad"\)\(uri "([^"]*)"\)', t):
        uri = (m.group(2).replace("${KIPRJMOD}", str(REPO))
                          .replace("${KICAD10_FOOTPRINT_DIR}", std))
        out[m.group(1)] = uri
    return out


class Placer:
    """コートヤードの外接矩形で重なりを避けながら置く。"""

    def __init__(self, pcbnew, board):
        self.pcbnew, self.b = pcbnew, board
        self.boxes = {"F": [], "B": []}   # 面ごとの使用済み領域 [mm]

    def box_of(self, fp, margin=0.35):
        """**コートヤード**の外接矩形。DRC の courtyards_overlap と同じ土俵で見る。

        コートヤードが無いフットプリントだけパッドの外接矩形で代用する。
        """
        mm = self.pcbnew.ToMM
        bb = None
        for lay in (self.pcbnew.F_CrtYd, self.pcbnew.B_CrtYd):
            try:
                cy = fp.GetCourtyard(lay)
                if cy.OutlineCount():
                    bb = cy.BBox()
                    break
            except Exception:
                pass
        if bb is None:                 # コートヤードが無いフットプリント
            try:
                bb = fp.GetBoundingBox(False, False)
            except AttributeError:     # 型が落ちている場合はパッドから作る
                xs, ys = [], []
                for pad in fp.Pads():
                    c = pad.GetCenter()
                    xs += [mm(c.x) - mm(pad.GetSizeX()) / 2,
                           mm(c.x) + mm(pad.GetSizeX()) / 2]
                    ys += [mm(c.y) - mm(pad.GetSizeY()) / 2,
                           mm(c.y) + mm(pad.GetSizeY()) / 2]
                return (min(xs) - margin, min(ys) - margin,
                        max(xs) + margin, max(ys) + margin)
        return (mm(bb.GetLeft()) - margin, mm(bb.GetTop()) - margin,
                mm(bb.GetRight()) + margin, mm(bb.GetBottom()) + margin)

    def hits(self, box, side="F"):
        x0, y0, x1, y1 = box
        return any(not (x1 <= b[0] or b[2] <= x0 or y1 <= b[1] or b[3] <= y0)
                   for b in self.boxes[side])

    def inside(self, box):
        return (box[0] >= OX + 0.8 and box[1] >= OY + 0.8
                and box[2] <= OX + W - 0.8 and box[3] <= OY + H - 0.8)

    def put(self, fp, x, y, rot):
        """固定座標に置く。**先客とぶつかる場合は近傍にずらして True を返す。**"""
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(self.pcbnew.VECTOR2I_MM(x, y))
        bx = self.box_of(fp)
        if self.inside(bx) and not self.hits(bx):
            self.boxes["F"].append(bx)
            return False
        return self.try_near(fp, x, y, rot)

    def fix_ref(self, fp):
        """ハウスルール 16: ロケーションをコートヤードの外 (真上) に出す。"""
        bx = self.box_of(fp, margin=0.0)
        ref = fp.Reference()
        ref.SetTextAngleDegrees(0)
        ref.SetPosition(self.pcbnew.VECTOR2I_MM(
            round((bx[0] + bx[2]) / 2, 3), round(bx[1] - 0.7, 3)))
        ref.SetTextSize(self.pcbnew.VECTOR2I_MM(0.8, 0.8))
        ref.SetTextThickness(self.pcbnew.FromMM(0.15))

    def try_near(self, fp, cx, cy, rot=0, step=1.0, rmax=60.0, side="F"):
        """(cx, cy) から渦巻き状に空きを探して置く。置けたら True。"""
        import math
        fp.SetOrientationDegrees(rot)
        r = 0.0
        while r <= rmax:
            n = max(1, int(2 * math.pi * r / step))
            for i in range(n):
                a = 2 * math.pi * i / n
                x, y = cx + r * math.cos(a), cy + r * math.sin(a)
                fp.SetPosition(self.pcbnew.VECTOR2I_MM(x, y))
                bx = self.box_of(fp)
                if self.inside(bx) and not self.hits(bx, side):
                    self.boxes[side].append(bx)
                    return True
            r += step
        return False

    def to_back(self, fp):
        """半田面へ移す。ハウスルール 6: 半田面は低背の受動部品を基本とする。"""
        if fp.GetLayer() != self.pcbnew.B_Cu:
            fp.Flip(fp.GetPosition(), False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(PCB))
    ap.add_argument("--dry-run", action="store_true",
                    help="配置結果を表示するだけで保存しない")
    a = ap.parse_args()

    import pcbnew

    comps, nets = load_netlist()
    if comps is None:
        return 2
    libs = fp_libs()
    net_of = {}                      # (ref, pad) -> ネット名
    for name, pins in nets.items():
        for ref, pad in pins:
            net_of[(ref, pad)] = name

    # **基板は毎回まっさらから作る。**
    # 既存の基板を読んで b.Remove() で部品を消す方式にしていたが、
    # 177 個消したところで pcbnew が落ちた (SwigPyObject 化 -> abort)。
    # gen_project.py と同じ「外形 + 取付穴だけ」の基板を起点にすれば
    # 削除が要らず、何度流しても同じ結果になる。
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "gp", str(REPO / "tools/gen_project.py"))
    gp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gp)
    with tempfile.NamedTemporaryFile(suffix=".kicad_pcb", delete=False,
                                     mode="w", encoding="utf-8") as f:
        f.write(gp.sexp_pcb())
        base = f.name
    b = pcbnew.LoadBoard(base)
    pathlib.Path(base).unlink(missing_ok=True)

    mm0 = pcbnew.ToMM
    hole_boxes = []
    for fp in b.GetFootprints():          # 取付穴 (この時点では取付穴だけ)
        bb = fp.GetBoundingBox(False, False)
        hole_boxes.append((mm0(bb.GetLeft()) - 0.35, mm0(bb.GetTop()) - 0.35,
                           mm0(bb.GetRight()) + 0.35, mm0(bb.GetBottom()) + 0.35))

    # ネットを基板に登録する
    for name in sorted(nets):
        if b.FindNet(name) is None:
            b.Add(pcbnew.NETINFO_ITEM(b, name))

    placer = Placer(pcbnew, b)
    for bx in hole_boxes:                # 取付穴は表裏とも占有する
        placer.boxes["F"].append(bx)
        placer.boxes["B"].append(bx)

    loaded, missing = {}, []
    for ref, val, libfp in comps:
        lib, name = libfp.split(":", 1)
        if lib not in libs:
            missing.append((ref, libfp, "ライブラリ未登録"))
            continue
        try:
            fp = pcbnew.FootprintLoad(libs[lib], name)
        except Exception:
            fp = None
        if fp is None:
            missing.append((ref, libfp, "フットプリントが無い"))
            continue
        fp.SetReference(ref)
        fp.SetValue(val)
        for pad in fp.Pads():
            n = net_of.get((ref, pad.GetNumber()))
            if n:
                ni = b.FindNet(n)
                if ni:
                    pad.SetNet(ni)
        b.Add(fp)
        loaded[ref] = fp

    # 1) 固定座標の部品
    placed, nudged = set(), []
    for ref, (x, y, rot) in FIXED.items():
        if ref in loaded:
            if placer.put(loaded[ref], x, y, rot):
                nudged.append(ref)
            placed.add(ref)

    # 放熱パッドには後で貫通ビアを打つ (tools/thermal_vias.py)。
    # **裏面も占有済みにする。** そうしないと裏面の受動部品が放熱ビアと重なる。
    nth = 0
    for fp in loaded.values():
        for pad in fp.Pads():
            try:
                if pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                    continue
            except Exception:
                continue
            w, h = pcbnew.ToMM(pad.GetSizeX()), pcbnew.ToMM(pad.GetSizeY())
            if w < 2.0 or h < 2.0:
                continue
            c = pad.GetCenter()
            cx, cy = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
            m = 0.6
            placer.boxes["B"].append((cx - w/2 - m, cy - h/2 - m,
                                      cx + w/2 + m, cy + h/2 + m))
            nth += 1
    print(f"  放熱パッド {nth} 個の裏面を占有済みにした")

    # 2) 残りを「同じネットを共有する固定部品」の近くへ
    anchor = {}
    for ref in CLUSTER_ORDER:
        if ref not in loaded:
            continue
        pos = loaded[ref].GetPosition()
        anchor[ref] = (pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y))
    ref_nets = {}
    for name, pins in nets.items():
        for r, _ in pins:
            ref_nets.setdefault(r, set()).add(name)

    unplaced, back = [], []
    rest = [r for r in loaded if r not in placed]
    # ピンの多い順に置く (大きい部品を先に確保する)
    rest.sort(key=lambda r: -len(list(loaded[r].Pads())))
    for ref in rest:
        my = ref_nets.get(ref, set())
        best, score = None, -1
        for ic, xy in anchor.items():
            s = len(my & ref_nets.get(ic, set()))
            if s > score:
                best, score = xy, s
        cx, cy = best if best else (OX + W / 2, OY + H / 2)
        if placer.try_near(loaded[ref], cx, cy):
            continue
        # 表に入らない受動部品は半田面へ回す (ハウスルール 6)
        if ref[0] in "RCLD":
            placer.to_back(loaded[ref])
            if placer.try_near(loaded[ref], cx, cy, side="B"):
                back.append(ref)
                continue
        unplaced.append(ref)

    for fp in loaded.values():          # ハウスルール 16
        placer.fix_ref(fp)

    if nudged:
        print(f"  ** 固定座標が衝突したのでずらした: {', '.join(nudged)} **")
    print(f"部品 {len(comps)} 個中 {len(loaded)} 個を載せた"
          f" / ネット {len(nets)} 本")
    for ref, libfp, why in missing:
        print(f"  読み込めない: {ref}  {libfp}  ({why})")
    print(f"  固定座標 {len(placed)} 個 / 表面に自動配置 "
          f"{len(rest)-len(unplaced)-len(back)} 個 / **半田面 {len(back)} 個** "
          f"/ 置けなかった {len(unplaced)} 個")
    if unplaced:
        print(f"  置けなかった: {', '.join(unplaced[:25])}")

    if a.dry_run:
        print("(--dry-run なので保存しない)")
        return 1 if (missing or unplaced) else 0

    b.BuildListOfNets()
    pcbnew.SaveBoard(a.out, b)
    print(f"保存: {a.out}")
    return 1 if (missing or unplaced) else 0


if __name__ == "__main__":
    sys.exit(main())
