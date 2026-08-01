#!/usr/bin/env python3
"""
DRC で表現できないハウスルールを機械的に検査する。

KiCad の DRC は「A と B が近すぎる」という禁止は書けるが、
「A の近くに B が存在すること」という要求は書けない。
バイパスコンデンサ近傍のビアや、ステッチングの密度はここで見る。

読み取り専用。ボードファイルは変更しないので、KiCad で開いたまま実行してよい。

使い方:
    python3 check_house_rules.py board.kicad_pcb
    python3 check_house_rules.py board.kicad_pcb --check decap-via --max-dist 0.8
    python3 check_house_rules.py board.kicad_pcb --json

前提:
    KiCad 同梱の Python から実行する。
      Linux/Windows: kicad-python / KiCad の Python 環境
      macOS: /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/.../python3

    SWIG バインディング (pcbnew) は KiCad 9 で非推奨、11 で削除予定。
    削除後は IPC API への移行が必要になる。
"""

import argparse
import json
import math
import sys

try:
    import pcbnew
except ImportError:
    sys.exit(
        "pcbnew モジュールが見つかりません。\n"
        "KiCad 同梱の Python インタプリタから実行してください。\n"
        "確認: python3 -c 'import pcbnew; print(pcbnew.GetBuildVersion())'"
    )

MM = 1_000_000  # KiCad 内部単位 (nm) → mm


def to_mm(iu):
    return iu / MM


def from_mm(mm):
    return int(mm * MM)


def dist_mm(a, b):
    return math.hypot(a.x - b.x, a.y - b.y) / MM


def collect_vias(board):
    vias = []
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            vias.append(t)
    return vias


# ---------------------------------------------------------------- チェック本体


def check_decap_via(board, max_dist_mm, gnd_names, ref_prefixes):
    """ハウスルール 3: バイパスコンデンサの GND パッド近傍にビアがあるか。"""
    findings = []
    vias = collect_vias(board)

    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if not any(ref.startswith(p) for p in ref_prefixes):
            continue

        for pad in fp.Pads():
            net = pad.GetNetname()
            if net not in gnd_names:
                continue

            pos = pad.GetPosition()
            near = [v for v in vias if v.GetNetname() == net]
            if not near:
                findings.append({
                    "severity": "error",
                    "ref": ref, "pad": pad.GetNumber(), "net": net,
                    "msg": "同一ネットのビアが基板上に 1 本も存在しない",
                })
                continue

            best = min(near, key=lambda v: dist_mm(pos, v.GetPosition()))
            d = dist_mm(pos, best.GetPosition())
            if d > max_dist_mm:
                findings.append({
                    "severity": "error",
                    "ref": ref, "pad": pad.GetNumber(), "net": net,
                    "distance_mm": round(d, 3),
                    "at": [round(to_mm(pos.x), 2), round(to_mm(pos.y), 2)],
                    "msg": f"最寄りの GND ビアまで {d:.2f}mm (上限 {max_dist_mm}mm)",
                })

    return findings


def check_via_in_pad(board, clearance_mm):
    """ハウスルール 4: SMD パッド上のビア。

    .kicad_dru を入れていれば DRC 側で検出されるが、
    ルール未導入のプロジェクトでも拾えるよう保険として実装する。
    """
    findings = []
    vias = collect_vias(board)
    tol = from_mm(clearance_mm)

    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            bbox = pad.GetBoundingBox()
            bbox.Inflate(tol)
            for v in vias:
                if bbox.Contains(v.GetPosition()):
                    p = v.GetPosition()
                    findings.append({
                        "severity": "error",
                        "ref": fp.GetReference(), "pad": pad.GetNumber(),
                        "net": pad.GetNetname(),
                        "at": [round(to_mm(p.x), 2), round(to_mm(p.y), 2)],
                        "msg": "SMD パッド上またはごく近傍にビアがある (via-in-pad)",
                    })
    return findings


def check_stitching(board, gnd_names, layers):
    """ハウスルール 2: 表層ベタ GND のステッチング状況。

    ゾーンの塗りつぶし多角形ごとに、その中にビアかスルーホールパッドが
    1 つ以上あるかを見る。ゼロなら孤立島の疑い。
    """
    findings = []
    vias = collect_vias(board)
    gnd_via_pts = [v.GetPosition() for v in vias if v.GetNetname() in gnd_names]

    for zone in board.Zones():
        if zone.GetNetname() not in gnd_names:
            continue
        for layer in layers:
            if not zone.IsOnLayer(layer):
                continue
            lname = board.GetLayerName(layer)
            try:
                polys = zone.GetFilledPolysList(layer)
            except Exception as e:
                findings.append({
                    "severity": "info",
                    "msg": f"{lname}: 塗りつぶし形状を取得できず ({e})。"
                           "再フィルしてから保存し直してください",
                })
                continue

            n = polys.OutlineCount()
            if n == 0:
                findings.append({
                    "severity": "warning", "layer": lname,
                    "msg": "GND ゾーンが未フィル。Edit > Fill All Zones を実行してください",
                })
                continue

            orphan = 0
            for i in range(n):
                sub = polys.Subset(i, i + 1)
                if not any(sub.Contains(p) for p in gnd_via_pts):
                    orphan += 1
            if orphan:
                findings.append({
                    "severity": "error", "layer": lname,
                    "islands": n, "orphan_islands": orphan,
                    "msg": f"GND ベタ {n} 島のうち {orphan} 島にビアが 1 本もない"
                           "(孤立銅の疑い)",
                })
            else:
                findings.append({
                    "severity": "info", "layer": lname, "islands": n,
                    "msg": f"GND ベタ {n} 島すべてにビアあり",
                })

    # 密度の目安
    bbox = board.GetBoardEdgesBoundingBox()
    area_cm2 = (to_mm(bbox.GetWidth()) * to_mm(bbox.GetHeight())) / 100.0
    if area_cm2 > 0:
        findings.append({
            "severity": "info",
            "msg": f"GND ビア {len(gnd_via_pts)} 本 / 基板面積 {area_cm2:.1f}cm² "
                   f"= {len(gnd_via_pts)/area_cm2:.1f} 本/cm²",
        })
    return findings


def check_plane_split(board, signal_layer, plane_layer, sample_mm, gnd_names):
    """スタックアップ規約: 電源プレーン層の分割をまたぐ信号の検出。

    B.Cu の信号にとっての基準面は In2.Cu (電源プレーン)。
    分割をまたぐとリターンパスが迂回する。

    各配線を一定間隔でサンプリングし、直下のプレーン所属ネットが
    途中で変化するものを報告する。
    """
    findings = []
    planes = []
    for zone in board.Zones():
        if not zone.IsOnLayer(plane_layer):
            continue
        try:
            polys = zone.GetFilledPolysList(plane_layer)
        except Exception:
            continue
        if polys.OutlineCount():
            planes.append((zone.GetNetname(), polys))

    if not planes:
        return [{"severity": "info",
                 "msg": f"{board.GetLayerName(plane_layer)} に塗りつぶし済みゾーンがなく、"
                        "分割チェックを実行できません"}]

    step = from_mm(sample_mm)

    def net_under(pt):
        for name, polys in planes:
            if polys.Contains(pt):
                return name
        return None  # プレーンなし

    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T or t.GetLayer() != signal_layer:
            continue
        if t.GetNetname() in gnd_names:
            continue

        a, b = t.GetStart(), t.GetEnd()
        length = math.hypot(b.x - a.x, b.y - a.y)
        n = max(2, int(length / step) + 1)
        seen = []
        for i in range(n):
            f = i / (n - 1)
            pt = pcbnew.VECTOR2I(int(a.x + (b.x - a.x) * f),
                                 int(a.y + (b.y - a.y) * f))
            u = net_under(pt)
            if not seen or seen[-1] != u:
                seen.append(u)

        if len(seen) > 1:
            findings.append({
                "severity": "warning",
                "net": t.GetNetname(),
                "layer": board.GetLayerName(signal_layer),
                "at": [round(to_mm(a.x), 2), round(to_mm(a.y), 2)],
                "crosses": [s or "(プレーンなし)" for s in seen],
                "msg": "配線が電源プレーンの分割をまたいでいます",
            })

    return findings


def check_thermal_pad_via(board, min_area_mm2, min_vias):
    """ハウスルール 14: 半導体のサーマルパッドに複数の放熱ビアがあるか。

    大面積の SMD パッドを放熱パッドとみなす。閾値は --thermal-pad-area で調整。
    """
    findings = []
    vias = collect_vias(board)

    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            sz = pad.GetSize()
            area = to_mm(sz.x) * to_mm(sz.y)
            if area < min_area_mm2:
                continue

            bbox = pad.GetBoundingBox()
            n = sum(1 for v in vias if bbox.Contains(v.GetPosition()))
            p = pad.GetPosition()
            entry = {
                "ref": fp.GetReference(), "pad": pad.GetNumber(),
                "net": pad.GetNetname(),
                "area_mm2": round(area, 1), "vias": n,
                "at": [round(to_mm(p.x), 2), round(to_mm(p.y), 2)],
            }
            if n < min_vias:
                entry["severity"] = "error"
                entry["msg"] = (f"放熱パッド ({area:.1f}mm²) のビアが {n} 本"
                                f" (最低 {min_vias} 本)")
            else:
                entry["severity"] = "info"
                entry["msg"] = f"放熱パッド ({area:.1f}mm²) にビア {n} 本"
            findings.append(entry)

    if not findings:
        findings.append({"severity": "info",
                         "msg": f"面積 {min_area_mm2}mm² 以上の SMD パッドなし"})
    return findings


def check_edge_stitching(board, pitch_mm, gnd_names):
    """ハウスルール 15: 基板外周に沿った GND ビアが約 1cm ピッチで並んでいるか。

    外周を pitch/2 間隔でサンプリングし、最寄りの GND ビアが
    pitch を超えて離れている区間を報告する。
    """
    outline = pcbnew.SHAPE_POLY_SET()
    try:
        ok = board.GetBoardPolygonOutlines(outline)
    except Exception as e:
        return [{"severity": "info", "msg": f"基板外形を取得できません: {e}"}]
    if not ok or outline.OutlineCount() == 0:
        return [{"severity": "warning",
                 "msg": "Edge.Cuts が閉じた外形になっていない可能性があります"}]

    gnd_pts = [v.GetPosition() for v in collect_vias(board)
               if v.GetNetname() in gnd_names]
    if not gnd_pts:
        return [{"severity": "error", "msg": "GND ビアが 1 本もありません"}]

    limit = from_mm(pitch_mm)
    step = limit / 2
    findings = []

    for oi in range(outline.OutlineCount()):
        line = outline.Outline(oi)
        pts = [line.CPoint(i) for i in range(line.PointCount())]
        pts.append(pts[0])

        gaps, run_start, run_len = [], None, 0.0
        for a, b in zip(pts, pts[1:]):
            seg = math.hypot(b.x - a.x, b.y - a.y)
            n = max(1, int(seg / step))
            for i in range(n):
                f = i / n
                px = a.x + (b.x - a.x) * f
                py = a.y + (b.y - a.y) * f
                d = min(math.hypot(px - q.x, py - q.y) for q in gnd_pts)
                if d > limit:
                    if run_start is None:
                        run_start = (px, py)
                    run_len += seg / n
                else:
                    if run_start is not None and run_len > limit:
                        gaps.append((run_start, run_len))
                    run_start, run_len = None, 0.0
        if run_start is not None and run_len > limit:
            gaps.append((run_start, run_len))

        for (px, py), ln in gaps:
            findings.append({
                "severity": "warning",
                "at": [round(to_mm(px), 1), round(to_mm(py), 1)],
                "msg": f"外形 {oi}: 約 {to_mm(ln):.0f}mm にわたり "
                       f"{pitch_mm}mm 以内に GND ビアがありません",
            })

    if not findings:
        findings.append({"severity": "info",
                         "msg": f"外周のステッチングは {pitch_mm}mm ピッチを満たしています"})
    return findings


def check_silk_visible(board):
    """ハウスルール 16: ロケーション (R1, C1 など) が部品の下に隠れていないか。

    ロケーションのテキスト中心が自身のコートヤード内にあるものを報告する。
    近似なので、小型部品では正常でも引っかかることがある。
    """
    findings = []
    for fp in board.GetFootprints():
        ref = fp.Reference()
        if not ref.IsVisible():
            findings.append({
                "severity": "warning", "ref": fp.GetReference(),
                "msg": "ロケーションが非表示になっています",
            })
            continue
        try:
            layer = pcbnew.F_CrtYd if fp.GetLayer() == pcbnew.F_Cu else pcbnew.B_CrtYd
            cy = fp.GetCourtyard(layer)
            if cy.OutlineCount() == 0:
                findings.append({
                    "severity": "warning", "ref": fp.GetReference(),
                    "msg": "コートヤードが未定義で判定できません",
                })
                continue
            if cy.Contains(ref.GetPosition()):
                p = ref.GetPosition()
                findings.append({
                    "severity": "warning", "ref": fp.GetReference(),
                    "at": [round(to_mm(p.x), 2), round(to_mm(p.y), 2)],
                    "msg": "ロケーションが自身のコートヤード内にあり、"
                           "実装後に隠れる可能性があります",
                })
        except Exception as e:
            findings.append({"severity": "info", "ref": fp.GetReference(),
                             "msg": f"判定失敗: {e}"})
    if not findings:
        findings.append({"severity": "info", "msg": "ロケーションの位置に指摘なし"})
    return findings


def check_thermal_relief(board, gnd_names):
    """ハウスルール 4: サーマル処理の設定状況を一覧化する。

    設定がどうなっているかまでを機械的に出す。
    例外（バイパスコンデンサ・放熱パッドをソリッドにする）の妥当性は人が見る。
    """
    names = {}
    for attr in dir(pcbnew):
        if attr.startswith("ZONE_CONNECTION_"):
            names[getattr(pcbnew, attr)] = attr.replace("ZONE_CONNECTION_", "")

    findings = []
    for zone in board.Zones():
        if zone.GetNetname() not in gnd_names:
            continue
        conn = zone.GetPadConnection()
        label = names.get(conn, str(conn))
        findings.append({
            "severity": "info" if label == "THERMAL" else "warning",
            "net": zone.GetNetname(),
            "msg": f"GND ゾーンの Pad connection = {label}"
                   + ("" if label == "THERMAL" else " (規約は THERMAL)"),
        })

    overrides = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetname() not in gnd_names:
                continue
            try:
                local = pad.GetLocalZoneConnection()
            except Exception:
                continue
            label = names.get(local, str(local))
            if label not in ("INHERITED", "0"):
                overrides.append(f"{fp.GetReference()}.{pad.GetNumber()}={label}")

    findings.append({
        "severity": "info",
        "msg": (f"個別上書きされたパッド {len(overrides)} 件: "
                + (", ".join(overrides[:20]) + (" ..." if len(overrides) > 20 else "")
                   if overrides else "なし")),
    })
    findings.append({
        "severity": "info",
        "msg": "バイパスコンデンサの GND/電源パッドと放熱パッドは "
               "FULL (ソリッド) であるべきです。上のリストを確認してください",
    })
    return findings


STACKUPS = {
    # 信号層 -> その層の基準面となるプレーン層
    4: {
        "signal_refs": lambda: {
            pcbnew.F_Cu: ("In1.Cu", "GND"),
            pcbnew.B_Cu: ("In2.Cu", "POWER"),
        },
        "split_check": lambda: (pcbnew.B_Cu, pcbnew.In2_Cu),
    },
    6: {
        "signal_refs": lambda: {
            pcbnew.F_Cu: ("In1.Cu", "GND"),
            pcbnew.In2_Cu: ("In1.Cu", "GND"),
            pcbnew.In3_Cu: ("In4.Cu", "GND"),
            pcbnew.B_Cu: ("In4.Cu", "GND"),
        },
        "split_check": lambda: None,  # 全信号層が GND を基準面に持つため不要
    },
}


def check_via_return(board, stackup, max_dist_mm, gnd_names):
    """貫通ビアで基準面が変わる箇所に、リターンパスの受け皿があるか。

    4 層: L1(基準 L2=GND) から L4(基準 L3=電源) への貫通は基準面が
          GND から電源に変わる。GND ビアでは解決せず、
          近傍にステッチングコンデンサ (GND-電源間) が要る。
    6 層: L1(基準 L2=GND) から L6(基準 L5=GND) への貫通は両方 GND なので、
          近傍の GND ビアで解決する。
    """
    refs = STACKUPS[stackup]["signal_refs"]()
    findings = []

    gnd_vias = [v.GetPosition() for v in collect_vias(board)
                if v.GetNetname() in gnd_names]
    # ステッチングコンデンサ候補: GND ネットに繋がるコンデンサのパッド位置
    caps = []
    for fp in board.GetFootprints():
        if not fp.GetReference().startswith("C"):
            continue
        for pad in fp.Pads():
            if pad.GetNetname() in gnd_names:
                caps.append(pad.GetPosition())
                break

    limit = from_mm(max_dist_mm)

    for v in collect_vias(board):
        net = v.GetNetname()
        if not net or net in gnd_names:
            continue
        top, bot = v.TopLayer(), v.BottomLayer()
        rt, rb = refs.get(top), refs.get(bot)
        if not rt or not rb or rt[0] == rb[0]:
            continue  # 基準面が変わらない

        p = v.GetPosition()
        kinds = {rt[1], rb[1]}
        if kinds == {"GND"}:
            near = gnd_vias
            need = "GND ビア"
        else:
            near = caps
            need = "ステッチングコンデンサ (GND-電源間)"

        d = min((math.hypot(p.x - q.x, p.y - q.y) for q in near), default=None)
        if d is None or d > limit:
            findings.append({
                "severity": "warning", "net": net,
                "at": [round(to_mm(p.x), 2), round(to_mm(p.y), 2)],
                "msg": f"{board.GetLayerName(top)}→{board.GetLayerName(bot)} で "
                       f"基準面が {rt[0]}({rt[1]})→{rb[0]}({rb[1]}) に変わりますが、"
                       + (f"{max_dist_mm}mm 以内に{need}がありません"
                          if d is None else
                          f"最寄りの{need}まで {to_mm(d):.1f}mm "
                          f"(上限 {max_dist_mm}mm)"),
            })

    if not findings:
        findings.append({"severity": "info",
                         "msg": f"{stackup} 層構成として、基準面が変わる貫通ビアに指摘なし"})
    return findings


def check_density(board):
    """6 層移行の判断材料を出す。閾値判定はしない。"""
    bbox = board.GetBoardEdgesBoundingBox()
    area_cm2 = (to_mm(bbox.GetWidth()) * to_mm(bbox.GetHeight())) / 100.0

    pads = smd = th = 0
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            pads += 1
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                smd += 1
            else:
                th += 1

    vias = len(collect_vias(board))
    track_mm = sum(to_mm(t.GetLength()) for t in board.GetTracks()
                   if t.Type() != pcbnew.PCB_VIA_T)

    try:
        unrouted = board.GetConnectivity().GetUnconnectedCount()
    except Exception:
        unrouted = None

    out = [
        {"severity": "info",
         "msg": f"基板外形 {to_mm(bbox.GetWidth()):.1f} x "
                f"{to_mm(bbox.GetHeight()):.1f} mm = {area_cm2:.1f} cm²"},
        {"severity": "info",
         "msg": f"部品 {len(list(board.GetFootprints()))} 点 / "
                f"パッド {pads} (SMD {smd} / スルーホール {th})"},
        {"severity": "info",
         "msg": f"ピン密度 {pads/area_cm2:.1f} 個/cm²" if area_cm2 else "面積不明"},
        {"severity": "info",
         "msg": f"ビア {vias} 本 / 配線長 {track_mm/1000:.2f} m / "
                f"層数 {board.GetCopperLayerCount()}"},
    ]
    if unrouted is None:
        out.append({"severity": "info",
                    "msg": "未配線ラッツネスト数を取得できませんでした"})
    else:
        out.append({
            "severity": "warning" if unrouted else "info",
            "msg": f"未配線ラッツネスト {unrouted} 本",
        })
    out.append({
        "severity": "info",
        "msg": "これらの数字で層数を自動判定しません。密度が高くても配置次第で"
               "通ることがあり、逆も起きます。まず配置と配線方向を見直してください",
    })
    return out


# ---------------------------------------------------------------- 実行


CHECKS = ("decap-via", "via-in-pad", "stitching", "plane-split", "via-return",
          "thermal-pad-via", "edge-stitching", "silk-visible", "thermal-relief",
          "density")


def _plane_split(board, args, gnd):
    """層構成に応じて plane-split を実行するか決める。"""
    spec = STACKUPS[args.stackup]["split_check"]()
    if spec is None:
        return [{"severity": "info",
                 "msg": f"{args.stackup} 層構成では全ての信号層がソリッド GND を"
                        "基準面に持つため、電源プレーン分割の問題は発生しません。"
                        "このチェックは省略します"}]
    signal_layer, plane_layer = spec
    return check_plane_split(board, signal_layer, plane_layer, args.sample, gnd)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("--check", action="append", choices=CHECKS,
                    help="実行するチェック (既定: 全部)")
    ap.add_argument("--max-dist", type=float, default=1.0,
                    help="バイパスコンデンサ GND パッド → ビアの許容距離 mm (既定 1.0)")
    ap.add_argument("--pad-clearance", type=float, default=0.15,
                    help="via-in-pad 判定のマージン mm (既定 0.15)")
    ap.add_argument("--gnd-nets", default="GND,GNDA,AGND,DGND,PGND",
                    help="GND とみなすネット名のカンマ区切り")
    ap.add_argument("--decap-refs", default="C",
                    help="コンデンサのリファレンス接頭辞のカンマ区切り (既定 C)")
    ap.add_argument("--sample", type=float, default=0.5,
                    help="プレーン分割チェックのサンプリング間隔 mm (既定 0.5)")
    ap.add_argument("--thermal-pad-area", type=float, default=4.0,
                    help="放熱パッドとみなす SMD パッド面積 mm² (既定 4.0)")
    ap.add_argument("--thermal-pad-vias", type=int, default=4,
                    help="放熱パッドに要求するビア本数 (既定 4)")
    ap.add_argument("--edge-pitch", type=float, default=10.0,
                    help="基板端ステッチングビアのピッチ mm (既定 10.0)")
    ap.add_argument("--stackup", type=int, choices=(4, 6), default=4,
                    help="層構成。plane-split と via-return の判定が変わる (既定 4)")
    ap.add_argument("--return-dist", type=float, default=2.0,
                    help="基準面が変わる貫通ビアからリターン経路までの上限 mm (既定 2.0)")
    ap.add_argument("--json", action="store_true", help="JSON で出力")
    args = ap.parse_args()

    checks = args.check or list(CHECKS)
    gnd = set(n.strip() for n in args.gnd_nets.split(","))
    refs = tuple(p.strip() for p in args.decap_refs.split(","))

    board = pcbnew.LoadBoard(args.board)
    results = {}

    runners = {
        "decap-via": lambda: check_decap_via(board, args.max_dist, gnd, refs),
        "via-in-pad": lambda: check_via_in_pad(board, args.pad_clearance),
        "stitching": lambda: check_stitching(board, gnd,
                                             [pcbnew.F_Cu, pcbnew.B_Cu]),
        "plane-split": lambda: _plane_split(board, args, gnd),
        "via-return": lambda: check_via_return(board, args.stackup,
                                               args.return_dist, gnd),
        "density": lambda: check_density(board),
        "thermal-pad-via": lambda: check_thermal_pad_via(
            board, args.thermal_pad_area, args.thermal_pad_vias),
        "edge-stitching": lambda: check_edge_stitching(board, args.edge_pitch, gnd),
        "silk-visible": lambda: check_silk_visible(board),
        "thermal-relief": lambda: check_thermal_relief(board, gnd),
    }

    for name in checks:
        try:
            results[name] = runners[name]()
        except Exception as e:
            results[name] = [{"severity": "info",
                              "msg": f"チェック実行に失敗: {type(e).__name__}: {e}"}]

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        errors = 0
        for name, items in results.items():
            print(f"\n=== {name} ===")
            if not items:
                print("  指摘なし")
                continue
            for f in items:
                sev = f.get("severity", "info")
                if sev == "error":
                    errors += 1
                loc = ""
                if "ref" in f:
                    loc = f" [{f['ref']}.{f.get('pad', '')}]"
                elif "net" in f:
                    loc = f" [{f['net']}]"
                elif "layer" in f:
                    loc = f" [{f['layer']}]"
                at = f" @({f['at'][0]}, {f['at'][1]})" if "at" in f else ""
                print(f"  [{sev}]{loc} {f['msg']}{at}")

        print(f"\nerror 件数: {errors}")
        print("これは DRC の代わりではありません。DRC と併せて実行してください。")

    return 1 if any(f.get("severity") == "error"
                    for items in results.values() for f in items) else 0


if __name__ == "__main__":
    sys.exit(main())
