#!/usr/bin/env python3
"""KiCad プロジェクトの基盤を生成する (Phase A)。

生成物:
  arm.kicad_pro        ネットクラス / 設計ルール / ERC-DRC の重要度
  arm.kicad_sch        階層ルートシート (空)
  arm.kicad_pcb        6 層の空基板
  arm.kicad_dru カスタム設計ルール
  sym-lib-table / fp-lib-table  自作ライブラリの登録

配線幅は docs/pcb/net-currents.csv の宣言値から IPC-2221 で機械的に算出する
(ハウスルール 8 の [担保])。ビア数の目安 (ハウスルール 9) も併せて出す。

**インピーダンス制御が要る差動ペアの線幅・間隔はここでは決めない。**
docs/pcb/stackup.md のとおり、業者提示のスタックアップで計算してから
Board Setup > Physical Stackup と併せて入れる。
"""
import csv
import json
import math
import pathlib
import subprocess
import sys
import uuid

REPO = pathlib.Path(__file__).resolve().parent.parent
NETCSV = REPO / "docs/pcb/net-currents.csv"
PRO = REPO / "arm.kicad_pro"
SCH = REPO / "arm.kicad_sch"
PCB = REPO / "arm.kicad_pcb"
DRU = REPO / "arm.kicad_dru"

# --- 製造条件 (業者確定後に見直す) ---
DELTA_T = 10.0        # 温度上昇 [degC]  ハウスルール 8 の既定
COPPER_OZ = 1.0       # 35um = 1oz
MIN_TRACK = 0.1       # 最小線幅 [mm] 4mil。361 ボール 0.8mm ピッチ BGA の脱出用
MIN_CLEAR = 0.1       # 最小クリアランス [mm]
DEFAULT_TRACK = 0.15
VIA_DIA, VIA_DRILL = 0.6, 0.3   # ハウスルール 9 の 0.5A/個 はこの径が前提
VIA_CURRENT = 0.5     # ビア 1 個あたり [A]  ハウスルール 9


def ipc2221_width_mm(current_a, external=True):
    """IPC-2221 の外層/内層の必要線幅 [mm]。"""
    k = 0.048 if external else 0.024
    area_mils2 = (current_a / (k * DELTA_T ** 0.44)) ** (1 / 0.725)
    width_mils = area_mils2 / (COPPER_OZ * 1.378)
    return round(width_mils * 0.0254, 3)


def netclass(name, track, *, clearance=MIN_CLEAR, diff_w=0.2, diff_gap=0.2, prio=100):
    return {
        "bus_width": 12, "clearance": clearance,
        "diff_pair_gap": diff_gap, "diff_pair_via_gap": diff_gap,
        "diff_pair_width": diff_w, "line_style": 0,
        "microvia_diameter": 0.3, "microvia_drill": 0.1,
        "name": name, "pcb_color": "rgba(0, 0, 0, 0.000)",
        "priority": prio, "schematic_color": "rgba(0, 0, 0, 0.000)",
        "track_width": track, "via_diameter": VIA_DIA, "via_drill": VIA_DRILL,
        "wire_width": 6,
    }


def load_currents():
    rows = []
    with NETCSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(l for l in f if not l.startswith("#")):
            rows.append((r["net"], float(r["current_a"]), r["note"]))
    return rows


def build():
    currents = load_currents()
    classes = [netclass("Default", DEFAULT_TRACK, prio=2147483647)]
    patterns = []
    report = []

    # 電源ネット: 1 ネット 1 クラス。名前を見れば由来がわかるようにする
    for net, amp, _ in currents:
        w = max(ipc2221_width_mm(amp), MIN_TRACK)
        vias = math.ceil(amp / VIA_CURRENT)
        cname = f"PWR_{net.lstrip('+')}"
        classes.append(netclass(cname, w, prio=10))
        patterns.append({"netclass": cname, "pattern": net})
        report.append((net, amp, w, ipc2221_width_mm(amp, external=False), vias))

    # 信号系。インピーダンス制御が要るものは既定値のままにし、DRU にも注記する
    for cname, pats in [
        ("DDR_CA",        ["DDR_CA*", "DDR_CK_*", "DDR_CS*", "DDR_CKE*"]),
        ("DDR_DQ_BYTE0",  ["DDR_DQ[0-7]", "DDR_DQS0*", "DDR_DMI0"]),
        ("DDR_DQ_BYTE1",  ["DDR_DQ[8-9]", "DDR_DQ1[0-5]", "DDR_DQS1*", "DDR_DMI1"]),
        ("RGMII",         ["ETH1_RGMII_*", "ETH1_MDC", "ETH1_MDIO"]),
        ("USB_HS",        ["USB*_DP", "USB*_DM"]),
        ("TMDS",          ["TMDS_*"]),
        ("DSI",           ["DSI_D*", "DSI_CK*"]),
    ]:
        classes.append(netclass(cname, DEFAULT_TRACK, prio=20))
        for p in pats:
            patterns.append({"netclass": cname, "pattern": p})

    pro = {
        "board": {
            "design_settings": {
                "defaults": {},
                "diff_pair_dimensions": [],
                "drc_exclusions": [],
                "rules": {
                    "max_error": 0.005,
                    "min_clearance": MIN_CLEAR,
                    "min_connection": MIN_TRACK,
                    "min_copper_edge_clearance": 0.3,
                    "min_hole_clearance": 0.2,
                    "min_hole_to_hole": 0.2,
                    "min_microvia_diameter": 0.2,
                    "min_microvia_drill": 0.1,
                    "min_resolved_spokes": 2,
                    "min_silk_clearance": 0.0,
                    "min_text_height": 0.8,
                    "min_text_thickness": 0.08,
                    "min_through_hole_diameter": 0.3,
                    "min_track_width": MIN_TRACK,
                    "min_via_annular_width": 0.13,
                    "min_via_diameter": 0.45,
                    "solder_mask_to_copper_clearance": 0.0,
                    "use_height_for_length_calcs": True,
                },
                # ハウスルール 2 / 6 の [担保]: 見落とすと通ってしまう項目を Error に上げる
                "rule_severities": {
                    "isolated_copper": "error",       # 孤立した銅の島 (ハウスルール 2)
                    "missing_courtyard": "error",     # コートヤード無し (ハウスルール 6)
                    "courtyards_overlap": "error",    # フットプリント重なり (ハウスルール 6)
                    "silk_over_copper": "warning",
                    "silk_overlap": "warning",
                },
                "track_widths": [0, MIN_TRACK, DEFAULT_TRACK, 0.25, 0.5, 1.0, 2.0],
                "via_dimensions": [{"diameter": VIA_DIA, "drill": VIA_DRILL}],
            },
        },
        "boards": [],
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": "arm.kicad_pro", "version": 1},
        "net_settings": {
            "classes": classes,
            "netclass_patterns": patterns,
            "meta": {"version": 4},
        },
        "pcbnew": {"last_paths": {}, "page_layout_descr_file": ""},
        "schematic": {
            "legacy_lib_dir": "",
            "legacy_lib_list": [],
        },
        "sheets": [],
        "text_variables": {},
    }
    return pro, report


DRU_TEXT = """(version 1)

# ハウスルール由来のカスタム設計ルール。
# 出典: docs/pcb/layout-rules.md の各項の [担保]
#
# ここに書けるのは「形状で判定できる」ものだけ。
# 「A の近くに B が存在すること」(デカップリングのビア距離など) は
# DRC の制約モデルに乗らないため、別途チェックスクリプトで見る。

# --- ハウスルール 5: 面実装パッドにビアを打たない -----------------------
# 例外は放熱パッドのみ。THERMAL_VIA_OK という名前のルールエリアで
# 明示的に囲んだ範囲だけ免除する (layout-rules.md 衝突 1)。
(rule "no_via_in_smd_pad"
	(constraint physical_hole_clearance (min 0.05mm))
	(condition "A.Type == 'Via' && B.Type == 'Pad' && B.Pad_Type == 'SMD' && !A.insideArea('THERMAL_VIA_OK')")
	(severity error))

# --- ハウスルール 15: 基板端の GND ステッチング -------------------------
# 「約 10mm 間隔で並べる」は DRC では書けない。
# check_house_rules.py --check edge-stitching に委ねる。

# --- 差動ペアのインピーダンス制御 ---------------------------------------
# !! 未確定 !!
# docs/pcb/stackup.md の指示どおり、業者提示のスタックアップで
# 線幅と間隔を計算し、Board Setup > Physical Stackup を埋めてから
# 下記のルールを有効にすること。埋めずに値を決めてはいけない。
#
# 対象と目標インピーダンス:
#   LPDDR4  55 ohm シングルエンド / 100 ohm 差動 (AN5489 Fig.26)
#   USB2 HS 90 ohm 差動
#   HDMI TMDS 100 ohm 差動
#   MIPI DSI 100 ohm 差動
#
# (rule "ddr_diff"
# 	(constraint diff_pair_gap (min X) (opt X) (max X))
# 	(constraint track_width  (min Y) (opt Y) (max Y))
# 	(condition "A.NetClass == 'DDR_DQ_BYTE0' || A.NetClass == 'DDR_DQ_BYTE1'"))

# --- 等長 / スキュー -----------------------------------------------------
# !! 未確定 !!
# LPDDR4 と RGMII の等長・スキュー上限は、選定部品のタイミングバジェットから
# 決める。数値が出るまでルールを書かない (推測値を入れると誤った安心につながる)。
#
# (rule "ddr_byte0_skew"
# 	(constraint skew (max Xmm))
# 	(condition "A.NetClass == 'DDR_DQ_BYTE0'"))
"""


def sexp_sch():
    return (f'(kicad_sch\n\t(version 20250901)\n\t(generator "arm/tools/gen_project.py")\n'
            f'\t(generator_version "10.0")\n\t(uuid "{uuid.uuid4()}")\n'
            f'\t(paper "A3")\n'
            f'\t(title_block\n\t\t(title "STM32MP255 SBC")\n\t\t(rev "A")\n'
            f'\t\t(comment 1 "docs/pcb/schematic-design.md を正とする")\n\t)\n'
            f'\t(lib_symbols)\n'
            f'\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n'
            f'\t(embedded_fonts no)\n)\n')


# --- 基板外形 (docs/pcb/placement.md) ---
BOARD_W, BOARD_H = 95.0, 70.0    # 筐体なし。100x100mm の試作枠に収めた
HOLE_INSET = 3.5                 # 基板端から取付穴中心まで [mm]
HOLE_FP = "MountingHole:MountingHole_3.2mm_M3"


def sexp_outline():
    """Edge.Cuts の外形と M3 取付穴 4 個。"""
    o = []
    pts = [(0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H), (0, 0)]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        o.append(f'\t(gr_line\n\t\t(start {x1} {y1})\n\t\t(end {x2} {y2})\n'
                 f'\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type default)\n\t\t)\n'
                 f'\t\t(layer "Edge.Cuts")\n\t\t(uuid "{uuid.uuid4()}")\n\t)\n')
    def font():
        return ('\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1 1)\n'
                '\t\t\t\t\t(thickness 0.15)\n\t\t\t\t)\n\t\t\t)\n')

    for i, (x, y) in enumerate(
            [(HOLE_INSET, HOLE_INSET), (BOARD_W - HOLE_INSET, HOLE_INSET),
             (HOLE_INSET, BOARD_H - HOLE_INSET),
             (BOARD_W - HOLE_INSET, BOARD_H - HOLE_INSET)], start=1):
        # 中身は標準の MountingHole_3.2mm_M3 と同じ (コートヤード付き)。
        # リファレンスだけ F.Fab に置く。基板端に近く、シルクだと必ず切れるため。
        o.append(
            f'\t(footprint "{HOLE_FP}"\n\t\t(layer "F.Cu")\n'
            f'\t\t(uuid "{uuid.uuid4()}")\n\t\t(at {x} {y})\n'
            f'\t\t(descr "M3 取付穴。コネクタ挿抜の応力をここで受ける")\n'
            f'\t\t(tags "mountinghole M3")\n'
            f'\t\t(attr exclude_from_pos_files exclude_from_bom)\n'
            f'\t\t(property "Reference" "H{i}"\n\t\t\t(at 0 -4.15 0)\n'
            f'\t\t\t(layer "F.Fab")\n\t\t\t(uuid "{uuid.uuid4()}")\n' + font() + '\t\t)\n'
            f'\t\t(property "Value" "MountingHole_3.2mm_M3"\n\t\t\t(at 0 4.15 0)\n'
            f'\t\t\t(layer "F.Fab")\n\t\t\t(uuid "{uuid.uuid4()}")\n'
            f'\t\t\t(hide yes)\n' + font() + '\t\t)\n'
            f'\t\t(fp_circle\n\t\t\t(center 0 0)\n\t\t\t(end 3.2 0)\n'
            f'\t\t\t(stroke\n\t\t\t\t(width 0.15)\n\t\t\t\t(type solid)\n\t\t\t)\n'
            f'\t\t\t(fill no)\n\t\t\t(layer "Cmts.User")\n'
            f'\t\t\t(uuid "{uuid.uuid4()}")\n\t\t)\n'
            f'\t\t(fp_circle\n\t\t\t(center 0 0)\n\t\t\t(end 3.45 0)\n'
            f'\t\t\t(stroke\n\t\t\t\t(width 0.05)\n\t\t\t\t(type solid)\n\t\t\t)\n'
            f'\t\t\t(fill no)\n\t\t\t(layer "F.CrtYd")\n'
            f'\t\t\t(uuid "{uuid.uuid4()}")\n\t\t)\n'
            f'\t\t(pad "" np_thru_hole circle\n\t\t\t(at 0 0)\n'
            f'\t\t\t(size 3.2 3.2)\n\t\t\t(drill 3.2)\n'
            f'\t\t\t(layers "*.Cu" "*.Mask")\n\t\t\t(uuid "{uuid.uuid4()}")\n\t\t)\n'
            f'\t)\n')
    return "".join(o)


def sexp_pcb():
    """6 層。層構成は docs/pcb/stackup.md。外形は docs/pcb/placement.md。"""
    return (f'(kicad_pcb\n\t(version 20250907)\n\t(generator "arm/tools/gen_project.py")\n'
            f'\t(generator_version "10.0")\n'
            f'\t(general\n\t\t(thickness 1.6)\n\t\t(legacy_teardrops no)\n\t)\n'
            f'\t(paper "A3")\n'
            f'\t(layers\n'
            f'\t\t(0 "F.Cu" signal)\n'
            f'\t\t(1 "In1.Cu" signal)\n'
            f'\t\t(2 "In2.Cu" signal)\n'
            f'\t\t(3 "In3.Cu" signal)\n'
            f'\t\t(4 "In4.Cu" signal)\n'
            f'\t\t(31 "B.Cu" signal)\n'
            f'\t\t(32 "B.Adhes" user "B.Adhesive")\n'
            f'\t\t(33 "F.Adhes" user "F.Adhesive")\n'
            f'\t\t(34 "B.Paste" user)\n\t\t(35 "F.Paste" user)\n'
            f'\t\t(36 "B.SilkS" user "B.Silkscreen")\n'
            f'\t\t(37 "F.SilkS" user "F.Silkscreen")\n'
            f'\t\t(38 "B.Mask" user)\n\t\t(39 "F.Mask" user)\n'
            f'\t\t(40 "Dwgs.User" user "User.Drawings")\n'
            f'\t\t(41 "Cmts.User" user "User.Comments")\n'
            f'\t\t(42 "Eco1.User" user "User.Eco1")\n'
            f'\t\t(43 "Eco2.User" user "User.Eco2")\n'
            f'\t\t(44 "Edge.Cuts" user)\n'
            f'\t\t(45 "Margin" user)\n'
            f'\t\t(46 "B.CrtYd" user "B.Courtyard")\n'
            f'\t\t(47 "F.CrtYd" user "F.Courtyard")\n'
            f'\t\t(48 "B.Fab" user)\n\t\t(49 "F.Fab" user)\n'
            f'\t)\n'
            f'\t(setup\n\t\t(pad_to_mask_clearance 0)\n\t)\n'
            + sexp_outline() +
            f'\t(embedded_fonts no)\n)\n')


# 本プロジェクトが使う標準ライブラリ。
# グローバルのライブラリテーブルに依存せず、プロジェクト単体で解決できるようにする
# (kicad-cli をクリーンな環境で回しても通るようにするため)。
STD_SYM = ["Device", "power", "Connector", "Connector_Generic", "Connector_Generic_Shielded", "Mechanical",
           "Memory_Flash", "Power_Management", "Power_Protection",
           "Interface_Ethernet", "Interface_HDMI", "Interface_USB",
           "Regulator_Switching", "Switch", "LED", "Transistor_FET", "Diode"]
STD_FP = ["MountingHole", "Package_BGA", "Package_DFN_QFN", "Package_SON",
          "Package_SO", "Package_TO_SOT_SMD", "Capacitor_SMD", "Resistor_SMD",
          "Inductor_SMD", "Crystal", "LED_SMD", "Diode_SMD", "Fuse",
          "Button_Switch_SMD",
          "Connector_PinHeader_2.54mm", "Connector_USB", "Connector_RJ",
          "Connector_Video", "Connector_Card", "Connector_BarrelJack",
          "TestPoint", "Fiducial"]


def lib_tables():
    sym = ['(sym_lib_table\n\t(version 7)\n',
           '\t(lib (name "arm-symbols")(type "KiCad")'
           '(uri "${KIPRJMOD}/lib/arm-symbols.kicad_sym")'
           '(options "")(descr "本プロジェクトの自作シンボル"))\n']
    for n in STD_SYM:
        sym.append(f'\t(lib (name "{n}")(type "KiCad")'
                   f'(uri "${{KICAD10_SYMBOL_DIR}}/{n}.kicad_sym")(options "")(descr ""))\n')
    sym.append(')\n')

    fp = ['(fp_lib_table\n\t(version 7)\n',
          '\t(lib (name "arm-footprints")(type "KiCad")'
          '(uri "${KIPRJMOD}/lib/arm-footprints.pretty")'
          '(options "")(descr "本プロジェクトの自作フットプリント"))\n']
    for n in STD_FP:
        fp.append(f'\t(lib (name "{n}")(type "KiCad")'
                  f'(uri "${{KICAD10_FOOTPRINT_DIR}}/{n}.pretty")(options "")(descr ""))\n')
    fp.append(')\n')
    return {"sym-lib-table": "".join(sym), "fp-lib-table": "".join(fp)}


def main():
    pro, report = build()
    PRO.write_text(json.dumps(pro, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # ルート回路図は gen_schematic.py がシート参照つきで書く。
    # 既にシートがあるなら潰さない (空のルートで上書きすると回路が全部消える)。
    if SCH.exists() and "(sheet\n" in SCH.read_text(encoding="utf-8"):
        print("  arm.kicad_sch はシート参照を持つので上書きしない "
              "(更新は tools/gen_schematic.py)")
    else:
        SCH.write_text(sexp_sch(), encoding="utf-8")
    PCB.write_text(sexp_pcb(), encoding="utf-8")
    DRU.write_text(DRU_TEXT, encoding="utf-8")
    for name, text in lib_tables().items():
        (REPO / name).write_text(text, encoding="utf-8")

    print("生成:")
    for p in (PRO, SCH, PCB, DRU, REPO / "sym-lib-table", REPO / "fp-lib-table"):
        print(f"  {p.relative_to(REPO)}")

    print(f"\nIPC-2221 による配線幅 (温度上昇 {DELTA_T:.0f}degC / {COPPER_OZ:.0f}oz / "
          f"最小 {MIN_TRACK}mm でクランプ):")
    print(f"  {'ネット':<14} {'電流':>6}  {'外層':>7} {'内層':>7}  {'ビア数':>5}")
    for net, amp, wo, wi, vias in report:
        print(f"  {net:<14} {amp:>5.3f}A  {wo:>6.3f}mm {wi:>6.3f}mm  {vias:>4}本")
    print(f"\n  ネットクラス {len(pro['net_settings']['classes'])} 個 / "
          f"パターン {len(pro['net_settings']['netclass_patterns'])} 個")
    return 0


if __name__ == "__main__":
    sys.exit(main())
