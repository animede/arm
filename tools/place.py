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
NEAR_MM = 12.0               # 受動部品を寄せる半径。超えたら半田面へ
W, H = 95.0, 70.0

def P(x, y, rot=0):
    """外形左上からの相対座標 [mm] を絶対座標にする。"""
    return (round(OX + x, 3), round(OY + y, 3), rot)

# 実寸 (コートヤード) を測ったうえで、重ならないように置いた。
#   U3 18.1角 / U4 12.1x16.6 / U50 13.6x15.1 / J50 18.6x11.5 / J40 19.7x16.8
#   J31 17.3x16.4 / J1 16.1x11.6 / J60 13.9x13.1 / J20 6.2x51.9 / SW1 11.7x13.1
# 実測したコートヤード寸法から、重ならないように座標を決めた。
# **2x20 ヘッダ (J20) と 2x5 (J9) は元から縦長** (6.18 x 51.9 / 6.18 x 13.79)。
# 回転させると横倒しになって左辺に入らないので rot=0 のままにする。
#
#   U3 18.1角 / U4 12.1x16.6 / U50 13.6x15.1 / J50 18.6x11.5 / J60 13.9x13.1
#   J40 19.7x16.8 / J31,J32 17.3x16.4 / J1 16.1x11.6 / SW1 11.7x13.0
#   U40 8.1角 / U41 7.8x8.4 / U2 7.1角 / U30 7.3角 / U20 9.4x5.9 / U1 6.3x3.6
#
# 取付穴は四隅 (3.5,3.5)(91.5,3.5)(3.5,66.5)(91.5,66.5)、占有 ±3.55mm。
FIXED = {
    # --- 左辺: 拡張ヘッダ 2x20 (縦のまま)。y 9.1-61.0 で取付穴を避ける ---
    "J20": P(4.5, 35),
    # --- 上辺 ---
    # **コネクタの開口は基板の外を向けること。**
    # 3D レンダリングで実物を確認して角度を決めた (docs/pcb/placement.md)。
    "J50": P(20,  7, 180),       # HDMI: 開口が素で +Y なので 180 度
    # microSD DM3AT-SF-PEJM5 は 15.8x17.8mm と大きい。
    # 上端に寄せられる限界は y=10.1 (本体 0.9-19.4)。
    "J60": P(38, 10.2, 180),     # microSD: 素で +Y (Fab のカード外形が +Y に伸びる)
    "U50": P(54,  9),            # eMMC    x 47.2-60.8 / y  1.5-16.6
    "SW1": P(70,  8),            # BOOT DIP x 64.2-75.9 / y 1.5-14.5
    # --- 中央: MPU。右に DDR、下に PMIC ---
    "U3":  P(52, 32),            # x 43.0-61.1 / y 23.0-41.1 (右へ寄せた)
    # **LPDDR4 は 90 度回転。** MPU との直線ラッツネストの交差が
    # 248 組 -> 91 組に減る (回転だけで最も効く)。
    "U4":  P(72, 32, 90),        # LPDDR4 (回転後 16.6 x 12.1)
    # **STPMIC25D は J1/F1 の上、左中央の空きエリアへ。**
    # 6 層なので VDDCORE などは内層プレーンで配れる。MPU の真下に置く必然性より
    # +5V 4A の入力経路を短くする方が有利 (J1->U2 38.6mm -> 17mm)。
    "U2":  P(20, 44),            # STPMIC25D x 16.5-23.6 / y 40.5-47.6
    # **U20 (QSPI NOR) は固定しない。** microSD を DM3AT (15.8x17.8mm) に
    # 変えて上辺に居場所が無くなったので、MPU の NOR ボール近傍へ自動配置させる。
    # --- 左上: HDMI 系 ---
    "U40": P(16, 21),            # LT8912B  x 12.0-20.1 / y 17.0-25.1
    "U41": P(25.5, 18),          # TPD12S016 x 21.6-29.4 / y 13.8-22.2
    "Y4":  P(16, 28),            # LT8912B 水晶
    # --- MPU の左: 水晶 ---
    "Y1":  P(39, 26),            # HSE (MPU の左)
    "Y2":  P(39, 31),            # LSE (MPU の左)
    # --- 左下: Ethernet ---
    "U30": P(70, 46),            # RTL8211F。RJ45 の真上、MPU の右下
    "Y3":  P(62, 46),            # PHY 水晶
    # --- 下辺 ---
    "J40": P(70, 60),            # RJ45 を右下へ (PHY を MPU に近づけるため)
    "J31": P(32, 60),            # USB #1
    "J32": P(50, 60),            # USB #2
    # DC ジャック: 開口が素で -X なので 90 度回して +Y に向ける。
    # 回すと 11.6x16.1 と縦長になるので y を 1mm 上げて基板内に収める。
    "J1":  P(15, 60, 90),        # DC ジャックを左下へ
    # ヒューズは**入口に置く**。J1 のパッド (y 52 付近) の真上、U2 との間。
    "F1":  P(20, 49.6),
    "U1":  P(40, 41),            # TPS2052B。USB コネクタの上
    # USB は MPU -> チョーク -> ESD -> コネクタの順に並べる。
    # **ESD はサージの入口であるコネクタに最も近い位置**に置く (schematic-design.md 6)。
    "L90": P(35, 48), "U110": P(29, 48),   # USB #1 (J31 は x 23.4-40.7)
    "L91": P(41, 48), "U120": P(46, 48),   # USB #2 (J32 は x 41.4-58.7)
    # --- 右辺: 操作系とデバッグ ---
    # H2 (91.5, 3.5) 周辺が空いていたので釦を上へ寄せ、
    # 空いた y 22-32 を受動部品の置き場にする。
    "SW2": P(86, 11),            # ウェイクアップ y  7.6-14.4
    "SW3": P(86, 18),            # リセット      y 14.6-21.4
    "J9":  P(88, 42),            # デバッグ 2x5 (縦のまま) y 35.1-48.9
    "J10": P(88, 55),            # Console/Reset y 50.7-59.4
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

    def center_at(self, fp, cx, cy, rot=None):
        """**コートヤードの中心**が (cx, cy) に来るように置く。

        SetPosition が動かすのはフットプリントの**アンカー**であって中心ではない。
        コネクタはピン 1 がアンカーなので、そのまま置くと本体が大きくずれる
        (2x20 ヘッダを y=35 に置いたら y 32.8-85.4 に伸びていた)。
        """
        if rot is not None:
            fp.SetOrientationDegrees(rot)
        fp.SetPosition(self.pcbnew.VECTOR2I_MM(cx, cy))
        bx = self.box_of(fp)
        ox = (bx[0] + bx[2]) / 2 - cx
        oy = (bx[1] + bx[3]) / 2 - cy
        fp.SetPosition(self.pcbnew.VECTOR2I_MM(round(cx - ox, 3),
                                               round(cy - oy, 3)))

    def put(self, fp, x, y, rot):
        """固定座標に置く。**先客とぶつかる場合は近傍にずらして True を返す。**"""
        self.center_at(fp, x, y, rot)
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
                self.center_at(fp, x, y)
                bx = self.box_of(fp)
                if self.inside(bx) and not self.hits(bx, side):
                    self.boxes[side].append(bx)
                    return True
            r += step
        return False

    def to_back(self, fp):
        """半田面へ移す。ハウスルール 6: 半田面は低背の受動部品と小型 IC。"""
        if fp.GetLayer() != self.pcbnew.B_Cu:
            fp.Flip(fp.GetPosition(), False)

    def to_front(self, fp):
        """表面へ戻す。to_back を 2 回呼んでも戻らないので専用に用意する。"""
        if fp.GetLayer() == self.pcbnew.B_Cu:
            fp.Flip(fp.GetPosition(), False)

    def may_go_back(self, ref, fp):
        """半田面へ回してよいか。受動部品と、小型で低背の IC のみ。

        コネクタ・スイッチ・水晶・BGA は表に残す
        (背の高い部品と重い部品は表 — ハウスルール 6)。
        """
        if ref[0] in "RCLD":
            return True
        if ref[0] != "U":
            return False
        bx = self.box_of(fp, margin=0.0)
        return (bx[2] - bx[0]) * (bx[3] - bx[1]) <= 60.0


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
    # **BGA の真裏は空けておく。** ファンアウトのビア畑 (244 本) と
    # 裏面部品が衝突する。デカップリングは BGA の外周すぐ裏に置く。
    for ref in ("U3", "U4", "U50"):
        if ref in loaded:
            placer.boxes["B"].append(placer.box_of(loaded[ref], margin=0.4))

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

    # 2) 残りを「共有するネットのパッドの重心」の近くへ
    #
    # **以前はネット共有数の多い IC に寄せていたが、GND が全部品で共有される
    # ため寄せ先が MPU に偏り、平均 28mm も離れていた。**
    # 固定部品の**パッド座標**を使い、GND を除いて重心を出す方式にする。
    # **GND だけでなく電源レールも除外する。**
    # +3V3 などは基板中に散っているので、重心が引っ張られて的外れになる。
    # (QSPI NOR が +3V3 に引かれて MPU の NOR ボールから 18.7mm 離れた)
    # 判定は「3 個以上の固定部品に現れるネット = 電源レール」。
    owners = {}
    for ref in placed:
        for pad in loaded[ref].Pads():
            n = net_of.get((ref, pad.GetNumber()))
            if n:
                owners.setdefault(n, set()).add(ref)
    RAILS = {n for n, s in owners.items() if len(s) >= 3} | {"GND", "/GND"}

    net_pads = {}                    # ネット -> [(x, y)] (固定部品のパッドのみ)
    for ref in placed:
        fp = loaded[ref]
        for pad in fp.Pads():
            n = net_of.get((ref, pad.GetNumber()))
            if not n or n in RAILS:
                continue
            c = pad.GetCenter()
            net_pads.setdefault(n, []).append(
                (pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)))

    # 電源レールしか持たない部品 (デカップリング C など) は、
    # **そのレールを持つ固定部品のうち最も近いものの重心**を狙う。
    rail_pads = {}
    for ref in placed:
        for pad in loaded[ref].Pads():
            n = net_of.get((ref, pad.GetNumber()))
            if n in RAILS and n not in ("GND", "/GND"):
                c = pad.GetCenter()
                rail_pads.setdefault(n, []).append(
                    (pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)))

    ref_nets = {}
    for name, pins in nets.items():
        for r, _ in pins:
            ref_nets.setdefault(r, set()).add(name)

    unplaced, back, far = [], [], []
    rest = [r for r in loaded if r not in placed]
    # ピンの多い順に置く (大きい部品を先に確保する)
    # ピンの多い順。ただし**信号ネットで固定部品に届かない部品は後回し**にする。
    # 先に上流 (抵抗など) が置かれてから寄せ先を決めたい。
    def has_target(r):
        return any(n in net_pads for n in ref_nets.get(r, set()))
    # **インダクタを最優先。** スイッチング電源のインダクタは di/dt が大きく、
    # IC から離すとループ面積が増えてノイズ源になる。先に場所を確保する。
    rest.sort(key=lambda r: (not has_target(r), r[0] != "L",
                             -len(list(loaded[r].Pads()))))
    for ref in rest:
        # **最も接続数の少ないネットを狙う。**
        # 全ネットの重心にすると、インダクタが VOUT (負荷 IC 側) に引かれて
        # スイッチングノードから離れる (L1 が PMIC から 24mm 離れていた)。
        cand = [(len(nets[n]), n) for n in ref_nets.get(ref, set())
                if n in net_pads]
        pts = net_pads[min(cand)[1]] if cand else []
        if not pts:                       # 信号ネットが無い = デカップリング等
            cand = [(len(nets[n]), n) for n in ref_nets.get(ref, set())
                    if n in rail_pads]
            pts = rail_pads[min(cand)[1]] if cand else []
        if pts:
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
        else:
            cx, cy = OX + W / 2, OY + H / 2
        # **まず狭い半径だけ探す。** 半径 60mm で探すと、近くが埋まった時点で
        # 基板の反対側まで飛んでしまい、平均 25mm も離れていた。
        def register(r):
            """置いた部品のパッドも寄せ先に加える。

            **「LED -> 抵抗 -> PHY」のように固定部品まで 1 段で届かない
            部品**は、間の抵抗が置かれて初めて寄せ先が決まる。
            これをやらないと電源レールの重心 (基板中央) に落ちる。
            """
            for pd in loaded[r].Pads():
                n2 = net_of.get((r, pd.GetNumber()))
                if not n2 or n2 in RAILS:
                    continue
                c2 = pd.GetCenter()
                net_pads.setdefault(n2, []).append(
                    (pcbnew.ToMM(c2.x), pcbnew.ToMM(c2.y)))

        if placer.try_near(loaded[ref], cx, cy, rmax=NEAR_MM):
            register(ref)
            continue
        # 表の近傍が埋まっていたら**半田面の同じ位置**へ回す (ハウスルール 6)。
        # 真裏なら配線は短いままで済む。
        if placer.may_go_back(ref, loaded[ref]):
            placer.to_back(loaded[ref])
            if placer.try_near(loaded[ref], cx, cy, rmax=NEAR_MM, side="B"):
                back.append(ref); register(ref)
                continue
            placer.to_front(loaded[ref])
        # それでも駄目なら範囲を広げる (遠くなるので件数を記録する)
        if placer.try_near(loaded[ref], cx, cy):
            far.append(ref); register(ref)
            continue
        if placer.may_go_back(ref, loaded[ref]):
            placer.to_back(loaded[ref])
            if placer.try_near(loaded[ref], cx, cy, side="B"):
                back.append(ref); far.append(ref)
                continue
            placer.to_front(loaded[ref])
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
    if far:
        print(f"  ** {NEAR_MM:.0f}mm 以内に置けず遠くなった: {len(far)} 個 "
              f"({', '.join(far[:12])}{' ...' if len(far) > 12 else ''}) **")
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
