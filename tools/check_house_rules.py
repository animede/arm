#!/usr/bin/env python3
"""基板データを docs/pcb/layout-rules.md と stackup.md に照らして検査する。

**読み取り専用。** KiCad で基板を開いたままでも実行してよい。

DRC で書けるルールは arm.kicad_dru 側にある。ここで見るのは
「A の近くに B が存在すること」のような、DRC の制約モデルに乗らない要求。

使い方:
    python3 tools/check_house_rules.py                     # 全部
    python3 tools/check_house_rules.py --check via-current
    python3 tools/check_house_rules.py --stackup 4 --check plane-split

終了コード: 違反があれば 1、なければ 0（--warn-only なら常に 0）。
"""
import argparse
import csv
import math
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PCB = REPO / "arm.kicad_pcb"
NETCSV = REPO / "docs/pcb/net-currents.csv"

DELTA_T, COPPER_OZ = 10.0, 1.0
VIA_CURRENT = 0.5         # ハウスルール 9: ビア 1 個あたり [A]
DECAP_VIA_MM = 1.0        # ハウスルール 3: GND パッドからビアまで
EDGE_PITCH_MM = 10.0      # ハウスルール 15: 基板端ステッチングのピッチ
VIA_RETURN_MM = 2.0       # stackup.md 6 層: 貫通ビア近傍の GND ビア


def ipc2221_width_mm(current_a, external=True):
    """IPC-2221 の外層/内層の必要線幅 [mm]。gen_project.py と同じ式。"""
    k = 0.048 if external else 0.024
    area_mils2 = (current_a / (k * DELTA_T ** 0.44)) ** (1 / 0.725)
    return round(area_mils2 / (COPPER_OZ * 1.378) * 0.0254, 3)


class Report:
    """違反と情報を集める。空の基板でも「対象なし」と言えるようにする。"""

    def __init__(self):
        self.items = []          # (check, レベル, メッセージ)

    def ng(self, chk, msg):
        self.items.append((chk, "NG", msg))

    def warn(self, chk, msg):
        self.items.append((chk, "警告", msg))

    def info(self, chk, msg):
        self.items.append((chk, "情報", msg))

    def failed(self):
        return any(l == "NG" for _, l, _ in self.items)

    def dump(self):
        if not self.items:
            print("報告事項なし")
            return
        w = max(len(c) for c, _, _ in self.items)
        cur = None
        for chk, lvl, msg in self.items:
            if chk != cur:
                print(f"\n[{chk}]")
                cur = chk
            print(f"  {lvl:<4} {msg}")


# ---------------------------------------------------------------- 基板の読み込み

class Board:
    """pcbnew の薄いラッパ。単位は全て mm に直しておく。"""

    def __init__(self, path):
        import pcbnew
        self.pcbnew = pcbnew
        self.b = pcbnew.LoadBoard(str(path))
        self.mm = pcbnew.ToMM
        self.layers = self.b.GetCopperLayerCount()
        self.fps = list(self.b.GetFootprints())
        self.tracks = list(self.b.GetTracks())
        self.vias = [t for t in self.tracks if isinstance(t, pcbnew.PCB_VIA)]
        self.segs = [t for t in self.tracks if isinstance(t, pcbnew.PCB_TRACK)
                     and not isinstance(t, pcbnew.PCB_VIA)]
        self.zones = list(self.b.Zones())

    def xy(self, p):
        return (self.mm(p.x), self.mm(p.y))

    def pads(self):
        for fp in self.fps:
            for pad in fp.Pads():
                yield fp, pad

    def edge_bbox(self):
        """Edge.Cuts の外接矩形 (x0, y0, x1, y1) [mm]。無ければ None。"""
        pts = []
        for d in self.b.GetDrawings():
            if d.GetLayerName() != "Edge.Cuts":
                continue
            bb = d.GetBoundingBox()
            pts += [(self.mm(bb.GetLeft()), self.mm(bb.GetTop())),
                    (self.mm(bb.GetRight()), self.mm(bb.GetBottom()))]
        if not pts:
            return None
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def box_of_fp(self, fp):
        """フットプリントのコートヤード外接矩形 [mm]。"""
        bb = None
        for lay in (self.pcbnew.F_CrtYd, self.pcbnew.B_CrtYd):
            try:
                cy = fp.GetCourtyard(lay)
                if cy.OutlineCount():
                    bb = cy.BBox(); break
            except Exception:
                pass
        if bb is None:
            bb = fp.GetBoundingBox(False, False)
        return (self.mm(bb.GetLeft()), self.mm(bb.GetTop()),
                self.mm(bb.GetRight()), self.mm(bb.GetBottom()))

    def rule_areas(self, name):
        out = []
        for z in self.zones:
            try:
                if z.GetIsRuleArea() and z.GetZoneName() == name:
                    out.append(z)
            except AttributeError:
                pass
        return out


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def load_currents():
    if not NETCSV.exists():
        return {}
    with NETCSV.open(encoding="utf-8") as f:
        rows = csv.DictReader(l for l in f if not l.startswith("#"))
        return {r["net"]: float(r["current_a"]) for r in rows}


# ---------------------------------------------------------------- 各チェック

def chk_plane_split(bd, rep, stackup):
    """ハウスルール 1 / stackup.md。4 層のみ。"""
    if stackup >= 6:
        rep.info("plane-split",
                 f"{stackup} 層なので実行しない。"
                 "全信号層がソリッド GND に隣接し、分割をまたぐ配線が構造的に発生しない")
        return
    inner = [z for z in bd.zones
             if not z.GetIsRuleArea() and z.GetLayerName() == "In2.Cu"]
    if not inner:
        rep.info("plane-split", "In2.Cu にゾーンが無い（電源プレーン未作成）")
        return
    nets = {z.GetNetname() for z in inner}
    rep.info("plane-split", f"In2.Cu の電源プレーン: {len(inner)} 個 / ネット {sorted(nets)}")
    b_segs = [s for s in bd.segs if s.GetLayerName() == "B.Cu"]
    if not b_segs:
        rep.info("plane-split", "B.Cu に配線が無いので分割またぎは発生しない")
        return
    rep.warn("plane-split",
             f"B.Cu の配線 {len(b_segs)} 本が In2.Cu の分割をまたいでいないか目視すること"
             "（またぐ地点の近傍にステッチングコンデンサが要る）")


def chk_via_return(bd, rep, stackup):
    """stackup.md: L1<->L6 貫通ビアの近傍に GND ビアがあること。"""
    if stackup < 6:
        rep.info("via-return", "4 層では判定内容が異なる（ステッチングコンデンサが必要）")
        return
    gnd = [v for v in bd.vias if v.GetNetname() in ("GND", "/GND")]
    sig = [v for v in bd.vias if v.GetNetname() not in ("GND", "/GND")]
    if not sig:
        rep.info("via-return", "信号ビアが無い（未配線）")
        return
    bad = []
    for v in sig:
        p = bd.xy(v.GetStart())
        if not any(dist(p, bd.xy(g.GetStart())) <= VIA_RETURN_MM for g in gnd):
            bad.append((v.GetNetname(), p))
    rep.info("via-return", f"信号ビア {len(sig)} 本 / GND ビア {len(gnd)} 本")
    for net, p in bad[:20]:
        rep.ng("via-return",
               f"{net} のビア ({p[0]:.2f}, {p[1]:.2f}) の "
               f"{VIA_RETURN_MM}mm 以内に GND ビアが無い")
    if len(bad) > 20:
        rep.ng("via-return", f"... 他 {len(bad)-20} 本")


def chk_decap_via(bd, rep):
    """ハウスルール 3: デカップリング C の GND パッドから 1.0mm 以内にビア。

    デカップリングのビアは配線工程で打つものなので、
    **未配線 (ビアも配線も 0) の段階では判定しない。**
    """
    # 判定の起点は**配線の有無**。放熱ビア (tools/thermal_vias.py) は
    # 配置段階で打つので、ビアの有無で見ると未配線でも鳴ってしまう。
    if not bd.segs:
        rep.info("decap-via", "未配線なので判定しない（デカップリングのビアは配線時に打つ）")
        return
    targets = []
    for fp, pad in bd.pads():
        if not fp.GetReference().startswith("C"):
            continue
        if pad.GetNetname().upper().endswith("GND"):
            targets.append((fp.GetReference(), bd.xy(pad.GetCenter())))
    if not targets:
        rep.info("decap-via", "GND に繋がるコンデンサパッドが基板上に無い（未配置）")
        return
    vp = [bd.xy(v.GetStart()) for v in bd.vias]
    bad = [(r, p) for r, p in targets
           if not any(dist(p, q) <= DECAP_VIA_MM for q in vp)]
    rep.info("decap-via", f"対象パッド {len(targets)} 個 / ビア {len(vp)} 本")
    for r, p in bad[:20]:
        rep.ng("decap-via",
               f"{r} の GND パッド ({p[0]:.2f}, {p[1]:.2f}) の "
               f"{DECAP_VIA_MM}mm 以内にビアが無い")
    if len(bad) > 20:
        rep.ng("decap-via", f"... 他 {len(bad)-20} 個")


def chk_thermal_relief(bd, rep):
    """ハウスルール 4: 設定の一覧化まで。例外の妥当性は人が見る。"""
    zs = [z for z in bd.zones if not z.GetIsRuleArea()]
    if not zs:
        rep.info("thermal-relief", "ゾーンが無い（ベタ未作成）")
        return
    names = {0: "ソリッド", 1: "サーマル", 2: "接続しない", 3: "サーマル(THT のみ)"}
    for z in zs:
        try:
            c = int(z.GetPadConnection())
        except Exception:
            c = -1
        rep.info("thermal-relief",
                 f"{z.GetLayerName():<8} ネット {z.GetNetname():<12} "
                 f"パッド接続 = {names.get(c, c)}")
    rep.warn("thermal-relief",
             "バイパス C の GND/電源パッドと放熱パッドは"
             "個別にソリッド指定すること（衝突 2・3）。ゾーン設定では判定できない")


def chk_trace_width(bd, rep, currents):
    """ハウスルール 8: net-currents.csv の電流に対する実配線幅。"""
    if not currents:
        rep.ng("trace-width", "docs/pcb/net-currents.csv が読めない")
        return
    if not bd.segs:
        rep.info("trace-width", "配線が無い。必要幅の一覧のみ出す")
        for net, a in sorted(currents.items(), key=lambda x: -x[1])[:8]:
            rep.info("trace-width",
                     f"{net:<14} {a:>5.2f}A  外層 {ipc2221_width_mm(a):.3f}mm / "
                     f"内層 {ipc2221_width_mm(a, False):.3f}mm")
        return
    # **BGA のファンアウトスタブは対象外。**
    # ハウスルール 8 は「配電経路」の幅の話であって、BGA 1 ボールから
    # ビアへ落とす 0.5mm のスタブに 4A 分の幅を要求するのは誤り。
    # 電流は多数のボール／ビアに分かれて流れる。
    bga = []
    for fp in bd.fps:
        if len(list(fp.Pads())) >= 100:          # BGA とみなす
            bga.append(bd.box_of_fp(fp))

    def in_bga(s):
        p = s.GetStart()
        x, y = bd.mm(p.x), bd.mm(p.y)
        return any(a <= x <= c and b <= y <= d for a, b, c, d in bga)

    worst = {}
    skipped_stub = 0
    for s in bd.segs:
        net = s.GetNetname().lstrip("/")
        if net not in currents:
            continue
        if bd.mm(s.GetLength()) < 1.5 and in_bga(s):
            skipped_stub += 1
            continue
        ext = s.GetLayerName() in ("F.Cu", "B.Cu")
        w = bd.mm(s.GetWidth())
        need = ipc2221_width_mm(currents[net], ext)
        if w < need:
            k = (net, s.GetLayerName())
            if k not in worst or w < worst[k][0]:
                worst[k] = (w, need)
    for (net, lay), (w, need) in sorted(worst.items()):
        rep.ng("trace-width",
               f"{net} の {lay} に幅 {w:.3f}mm の配線がある。"
               f"{currents[net]}A には {need:.3f}mm 必要")
    if skipped_stub:
        rep.info("trace-width",
                 f"BGA のファンアウトスタブ {skipped_stub} 本は対象外にした"
                 "（配電経路ではないため）")
    if not worst:
        rep.info("trace-width", f"配線 {len(bd.segs)} 本すべて必要幅を満たす")


def chk_via_current(bd, rep, currents):
    """ハウスルール 9: 電流 / 0.5A 本以上のビア。"""
    if not currents:
        rep.ng("via-current", "docs/pcb/net-currents.csv が読めない")
        return
    cnt = {}
    for v in bd.vias:
        cnt[v.GetNetname().lstrip("/")] = cnt.get(v.GetNetname().lstrip("/"), 0) + 1
    if not bd.vias:
        rep.info("via-current", "ビアが無い。必要本数の一覧のみ出す")
        for net, a in sorted(currents.items(), key=lambda x: -x[1])[:8]:
            rep.info("via-current", f"{net:<14} {a:>5.2f}A  → {math.ceil(a/VIA_CURRENT)} 本以上")
        return
    for net, a in sorted(currents.items()):
        need = math.ceil(a / VIA_CURRENT)
        have = cnt.get(net, 0)
        if have == 0:
            continue        # そのネットが層を移動していないだけ
        if have < need:
            rep.ng("via-current",
                   f"{net} は {a}A なので {need} 本以上必要だが {have} 本しかない")
    rep.info("via-current",
             f"ビア総数 {len(bd.vias)} 本。"
             "**1 箇所に固めず電流の向きに沿って分散させること**（本数だけでは判定できない）")


def chk_thermal_pad_via(bd, rep):
    """ハウスルール 14 + 衝突 1: 放熱パッドのビアと THERMAL_VIA_OK。"""
    eps = []
    for fp, pad in bd.pads():
        try:
            smd = pad.GetAttribute() == bd.pcbnew.PAD_ATTRIB_SMD
        except Exception:
            smd = False
        if not smd:
            continue
        w, h = bd.mm(pad.GetSizeX()), bd.mm(pad.GetSizeY())
        if w >= 2.0 and h >= 2.0:        # 放熱パッドとみなす大きさ
            eps.append((fp.GetReference(), pad.GetNumber(), bd.xy(pad.GetCenter()), w, h))
    if not eps:
        rep.info("thermal-pad-via", "2mm 角以上の SMD パッドが基板上に無い（未配置）")
        return
    areas = bd.rule_areas("THERMAL_VIA_OK")
    rep.info("thermal-pad-via",
             f"放熱パッド候補 {len(eps)} 個 / THERMAL_VIA_OK ルールエリア {len(areas)} 個")
    vp = [bd.xy(v.GetStart()) for v in bd.vias]
    for ref, num, p, w, h in eps:
        inside = [q for q in vp
                  if abs(q[0]-p[0]) <= w/2 and abs(q[1]-p[1]) <= h/2]
        if not inside:
            rep.ng("thermal-pad-via",
                   f"{ref} パッド {num} ({w:.1f}x{h:.1f}mm) に放熱ビアが無い")
        elif not areas:
            rep.ng("thermal-pad-via",
                   f"{ref} パッド {num} にビア {len(inside)} 本があるが "
                   "THERMAL_VIA_OK ルールエリアが存在しない（衝突 1 の運用に反する）")


def chk_edge_stitching(bd, rep):
    """ハウスルール 15: 基板外周に約 10mm ピッチの GND ビア。

    ルール 15 は「**表層ベタ GND** の基板端に並べる」なので、
    表層ベタを貼る前（＝配線完了前）は判定対象にしない。
    """
    bb = bd.edge_bbox()
    if not bb:
        rep.ng("edge-stitching", "Edge.Cuts が無い")
        return
    if not [z for z in bd.zones
            if not z.GetIsRuleArea() and z.GetLayerName() in ("F.Cu", "B.Cu")]:
        rep.info("edge-stitching",
                 "表層ベタが無いので判定しない（ルール 2 の順序で配線完了後に貼る）")
        return
    x0, y0, x1, y1 = bb
    peri = 2 * ((x1 - x0) + (y1 - y0))
    need = math.ceil(peri / EDGE_PITCH_MM)
    band = 3.0        # 外周からこの距離までを「基板端」とみなす
    gnd = [bd.xy(v.GetStart()) for v in bd.vias
           if v.GetNetname() in ("GND", "/GND")]
    near = [p for p in gnd
            if min(p[0]-x0, x1-p[0], p[1]-y0, y1-p[1]) <= band]
    rep.info("edge-stitching",
             f"外形 {x1-x0:.1f} x {y1-y0:.1f}mm / 外周 {peri:.0f}mm → "
             f"{EDGE_PITCH_MM:.0f}mm ピッチなら {need} 本程度")
    if len(near) < need:
        rep.ng("edge-stitching",
               f"外周 {band}mm 以内の GND ビアが {len(near)} 本しかない（{need} 本程度必要）")


def chk_silk_visible(bd, rep):
    """ハウスルール 16: リファレンス文字が自身のコートヤード内にあるものを報告。"""
    if not bd.fps:
        rep.info("silk-visible", "フットプリントが無い（未配置）")
        return
    bad = []
    for fp in bd.fps:
        ref = fp.Reference()
        if not ref.IsVisible():
            continue
        try:
            cy = fp.GetCourtyard(bd.pcbnew.F_CrtYd)
            if cy.OutlineCount() == 0:
                cy = fp.GetCourtyard(bd.pcbnew.B_CrtYd)
            if cy.OutlineCount() == 0:
                continue
            p = ref.GetPosition()
            if cy.Contains(bd.pcbnew.VECTOR2I(p.x, p.y)):
                bad.append(fp.GetReference())
        except Exception:
            continue
    rep.info("silk-visible", f"フットプリント {len(bd.fps)} 個を確認")
    for r in bad[:30]:
        rep.ng("silk-visible", f"{r} のロケーションが自身のコートヤード内にある")
    if len(bad) > 30:
        rep.ng("silk-visible", f"... 他 {len(bad)-30} 個")


def chk_stitching(bd, rep):
    """ハウスルール 2: 表層ベタとステッチングビア。"""
    surf = [z for z in bd.zones
            if not z.GetIsRuleArea() and z.GetLayerName() in ("F.Cu", "B.Cu")]
    if not surf:
        rep.info("stitching", "表層にベタが無い（配線完了後に貼る）")
        return
    gnd = [v for v in bd.vias if v.GetNetname() in ("GND", "/GND")]
    rep.info("stitching", f"表層ベタ {len(surf)} 個 / GND ビア {len(gnd)} 本")
    if not gnd:
        rep.ng("stitching", "表層ベタがあるのに GND ビアが 1 本も無い")


def chk_density(bd, rep):
    """ハウスルール 18 の判断材料。閾値で自動判定はしない。"""
    bb = bd.edge_bbox()
    area = (bb[2]-bb[0]) * (bb[3]-bb[1]) / 100.0 if bb else 0.0   # cm2
    pins = sum(len(list(fp.Pads())) for fp in bd.fps)
    try:
        un = bd.b.GetConnectivity().GetUnconnectedCount(True)
    except Exception:
        try:
            un = bd.b.GetConnectivity().GetUnconnectedCount()
        except Exception:
            un = -1
    rep.info("density", f"銅箔 {bd.layers} 層 / 基板面積 {area:.1f} cm2")
    rep.info("density", f"フットプリント {len(bd.fps)} 個 / パッド {pins} 個")
    if area > 0:
        rep.info("density", f"パッド密度 {pins/area:.1f} 個/cm2")
    rep.info("density",
             f"未配線ラッツネスト {un if un >= 0 else '取得できず'}")
    rep.info("density", "**閾値で自動判定はしない。** 数字は議論の出発点として使う")


CHECKS = {
    "plane-split": None, "via-return": None, "decap-via": chk_decap_via,
    "thermal-relief": chk_thermal_relief, "trace-width": None,
    "via-current": None, "thermal-pad-via": chk_thermal_pad_via,
    "edge-stitching": chk_edge_stitching, "silk-visible": chk_silk_visible,
    "stitching": chk_stitching, "density": chk_density,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pcb", default=str(PCB))
    ap.add_argument("--stackup", type=int, default=6, choices=(4, 6))
    ap.add_argument("--check", action="append", choices=sorted(CHECKS),
                    help="省略すると全部")
    ap.add_argument("--warn-only", action="store_true",
                    help="違反があっても終了コード 0")
    a = ap.parse_args()

    path = pathlib.Path(a.pcb)
    if not path.exists():
        print(f"基板ファイルが無い: {path}", file=sys.stderr)
        return 2
    try:
        bd = Board(path)
    except ImportError:
        print("pcbnew が import できない。システムの python3 で実行すること",
              file=sys.stderr)
        return 2

    if bd.layers != a.stackup:
        print(f"※ 基板は {bd.layers} 層だが --stackup {a.stackup} が指定されている。"
              f"基板side を優先して {bd.layers} 層として判定する", file=sys.stderr)
        a.stackup = bd.layers

    want = a.check or sorted(CHECKS)
    rep = Report()
    currents = load_currents()
    print(f"基板: {path.name}  銅箔 {bd.layers} 層  "
          f"部品 {len(bd.fps)} / 配線 {len(bd.segs)} / ビア {len(bd.vias)}")

    for name in want:
        if name == "plane-split":
            chk_plane_split(bd, rep, a.stackup)
        elif name == "via-return":
            chk_via_return(bd, rep, a.stackup)
        elif name == "trace-width":
            chk_trace_width(bd, rep, currents)
        elif name == "via-current":
            chk_via_current(bd, rep, currents)
        else:
            CHECKS[name](bd, rep)

    rep.dump()
    ng = sum(1 for _, l, _ in rep.items if l == "NG")
    print(f"\n違反 {ng} 件")
    return 1 if (ng and not a.warn_only) else 0


if __name__ == "__main__":
    sys.exit(main())
