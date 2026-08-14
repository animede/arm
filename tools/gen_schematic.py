#!/usr/bin/env python3
"""回路図シートを宣言的なネットリストから生成する。

方式: 配線を引かず、**各ピンの接続点にグローバルラベルを直接置く**。
KiCad はピン端点に置かれたラベルを接続として扱うので、
これだけで結線が成立し、ERC で検証できる。
シート間の結線もグローバルラベルなので階層ピンの配線が要らない。

出典: docs/pcb/schematic-design.md (接続仕様の正)
      docs/pcb/power-tree.md      (レール)
      STPMIC25 DS14278 Rev 6 Table 2 (外付け定数)
"""
import pathlib
import re
import sys
import uuid as U

REPO = pathlib.Path(__file__).resolve().parent.parent
SHEETDIR = REPO / "sheets"
KISYM = pathlib.Path("/usr/share/kicad/symbols")
OURSYM = REPO / "lib/arm-symbols.kicad_sym"

GRID = 1.27


def new_uuid():
    return str(U.uuid4())


# ---------- シンボルライブラリの読み取り ----------
_cache = {}


def sym_block(lib, name):
    """(symbol "NAME" ...) をライブラリから括弧対応で切り出す。"""
    key = (lib, name)
    if key in _cache:
        return _cache[key]
    path = OURSYM if lib == "arm-symbols" else KISYM / f"{lib}.kicad_sym"
    text = path.read_text(encoding="utf-8")
    i = text.find(f'(symbol "{name}"')
    if i < 0:
        raise KeyError(f"{lib}:{name} が見つからない")
    d, j = 0, i
    while True:
        if text[j] == "(":
            d += 1
        elif text[j] == ")":
            d -= 1
            if d == 0:
                break
        j += 1
    _cache[key] = text[i:j + 1]
    return _cache[key]


PIN_RE = re.compile(
    r'\(pin\s+\S+\s+\S+\s*\n\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)[\s\S]*?'
    r'\(number "([^"]*)"', re.M)


UNIT_RE = re.compile(r'\(symbol "([^"]+)_(\d+)_(\d+)"')


def sym_pins(lib, name, unit=1):
    """{ピン番号: (x, y, 角度)} をシンボル座標系で返す。

    マルチユニットのシンボルは "<name>_<unit>_<style>" のサブブロックに
    分かれているので、指定ユニットのものだけを見る。
    """
    blk = sym_block(lib, name)
    # 派生シンボル ((extends "親")) はピンを持たないので親をたどる
    ext = re.search(r'\(extends "([^"]+)"\)', blk)
    if ext:
        blk = sym_block(lib, ext.group(1))
    subs = [(m.start(), int(m.group(2))) for m in UNIT_RE.finditer(blk)]
    if subs:
        # ユニット 0 は全ユニット共通の図形。目的のユニットの範囲を切り出す
        want = [i for i, (_, u) in enumerate(subs) if u in (unit, 0)]
        seg = ""
        for i in want:
            start = subs[i][0]
            end = subs[i + 1][0] if i + 1 < len(subs) else len(blk)
            seg += blk[start:end]
        blk = seg
    return {m.group(4): (float(m.group(1)), float(m.group(2)), int(m.group(3)))
            for m in PIN_RE.finditer(blk)}


def lib_symbols_block(used):
    """lib_symbols セクション。lib_id を名前にして定義を埋め込む。"""
    out = ["\t(lib_symbols\n"]
    for lib, name in sorted(used):
        blk = sym_block(lib, name)
        # 派生シンボルは親の図形定義を取り込んで自己完結させる。
        # 取り込むのは親のサブシンボル ("<親>_<unit>_<style>") だけ。
        # 親の property まで持ってくると子の property と重複して
        # KiCad がシートごと読み込めなくなる。
        ext = re.search(r'\(extends "([^"]+)"\)', blk)
        if ext:
            pname = ext.group(1)
            parent = sym_block(lib, pname)
            subs = []
            for m in re.finditer(rf'\(symbol "{re.escape(pname)}_\d+_\d+"', parent):
                d, j = 0, m.start()
                while True:
                    if parent[j] == "(":
                        d += 1
                    elif parent[j] == ")":
                        d -= 1
                        if d == 0:
                            break
                    j += 1
                subs.append(parent[m.start():j + 1]
                            .replace(f'"{pname}_', f'"{name}_', 1))
            blk = (blk.replace(ext.group(0), "").rstrip().rstrip(")").rstrip()
                   + "\n\t\t" + "\n\t\t".join(subs) + "\n\t)")
        blk = blk.replace(f'(symbol "{name}"', f'(symbol "{lib}:{name}"', 1)
        out.append("\t\t" + blk.replace("\n", "\n\t\t") + "\n")
    out.append("\t)\n")
    return "".join(out)


# ---------- 部品とラベルの出力 ----------
def eff(just=None, hide=False):
    j = f'\n\t\t\t\t(justify {just})' if just else ""
    h = '\n\t\t\t\t(hide yes)' if hide else ""
    return (f'\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n'
            f'\t\t\t\t){j}{h}\n\t\t\t)\n')


def snap(v):
    """KiCad の接続グリッド (1.27mm) に乗せる。
    ここを外すと ERC が endpoint_off_grid を大量に出す。"""
    return round(round(v / GRID) * GRID, 2)


def emit_symbol(part, root_uuid):
    ref, lib_id, value, fp, x, y, nets = part[:7]
    unit = part[7] if len(part) > 7 else 1
    x, y = snap(x), snap(y)
    lib, name = lib_id.split(":", 1)
    pins = sym_pins(lib, name, unit)
    o = [f'\t(symbol\n\t\t(lib_id "{lib_id}")\n\t\t(at {x} {y} 0)\n\t\t(unit {unit})\n'
         '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n'
         '\t\t(dnp no)\n'
         f'\t\t(uuid "{new_uuid()}")\n']
    for k, v, dy, hide in (("Reference", ref, -5.08, False),
                           ("Value", value, -2.54, False),
                           ("Footprint", fp, 0, True),
                           ("Datasheet", "", 2.54, True),
                           ("Description", "", 5.08, True)):
        o.append(f'\t\t(property "{k}" "{v}"\n\t\t\t(at {x} {round(y+dy,2)} 0)\n'
                 + eff("left", hide) + '\t\t)\n')
    for num in pins:
        o.append(f'\t\t(pin "{num}"\n\t\t\t(uuid "{new_uuid()}")\n\t\t)\n')
    o.append(f'\t\t(instances\n\t\t\t(project "arm"\n'
             f'\t\t\t\t(path "/{root_uuid}"\n'
             f'\t\t\t\t\t(reference "{ref}")\n\t\t\t\t\t(unit {unit})\n'
             f'\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n')

    # 各ピンの接続点にグローバルラベルを置く。net が None なら no-connect。
    for num, net in ((str(k), v) for k, v in nets.items()):
        if num not in pins:
            raise KeyError(f"{ref} ({lib_id}) にピン {num} が無い。"
                           f"存在するのは {sorted(pins)}")
        px, py, pang = pins[num]
        sx, sy = round(x + px, 2), round(y - py, 2)     # 回路図は Y 反転
        if net is None:
            o.append(f'\t(no_connect\n\t\t(at {sx} {sy})\n'
                     f'\t\t(uuid "{new_uuid()}")\n\t)\n')
            continue
        lang = (pang + 180) % 360
        just = "right" if lang == 180 else ("left" if lang == 0 else None)
        o.append(f'\t(global_label "{net}"\n\t\t(shape bidirectional)\n'
                 f'\t\t(at {sx} {sy} {lang})\n\t\t(fields_autoplaced yes)\n'
                 f'\t\t(uuid "{new_uuid()}")\n'
                 f'\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n'
                 + (f'\t\t\t(justify {just})\n' if just else '') + '\t\t)\n\t)\n')
    return "".join(o)


def build_sheet(parts, title, root_uuid, sheet_uuid):
    used = {tuple(p[1].split(":", 1)) for p in parts}
    o = [f'(kicad_sch\n\t(version 20250901)\n'
         f'\t(generator "arm/tools/gen_schematic.py")\n'
         f'\t(generator_version "10.0")\n\t(uuid "{sheet_uuid}")\n\t(paper "A3")\n'
         f'\t(title_block\n\t\t(title "{title}")\n\t\t(rev "A")\n'
         f'\t\t(comment 1 "docs/pcb/schematic-design.md を正とする")\n\t)\n']
    o.append(lib_symbols_block(used))
    for p in parts:
        o.append(emit_symbol(p, root_uuid))
    o.append('\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n'
             '\t(embedded_fonts no)\n)\n')
    return "".join(o)


def build_root(sheets, root_uuid):
    o = [f'(kicad_sch\n\t(version 20250901)\n'
         f'\t(generator "arm/tools/gen_schematic.py")\n'
         f'\t(generator_version "10.0")\n\t(uuid "{root_uuid}")\n\t(paper "A3")\n'
         f'\t(title_block\n\t\t(title "STM32MP255 SBC")\n\t\t(rev "A")\n'
         f'\t\t(comment 1 "docs/pcb/schematic-design.md を正とする")\n\t)\n'
         f'\t(lib_symbols)\n']
    y = 25.4
    for i, (fname, title, suuid) in enumerate(sheets):
        o.append(f'\t(sheet\n\t\t(at 25.4 {y})\n\t\t(size 100 20)\n'
                 f'\t\t(fields_autoplaced yes)\n'
                 f'\t\t(stroke\n\t\t\t(width 0.1524)\n\t\t\t(type solid)\n\t\t)\n'
                 f'\t\t(fill\n\t\t\t(color 0 0 0 0.0000)\n\t\t)\n'
                 f'\t\t(uuid "{suuid}")\n'
                 f'\t\t(property "Sheetname" "{title}"\n\t\t\t(at 25.4 {y-0.7} 0)\n'
                 + eff("left") + '\t\t)\n'
                 f'\t\t(property "Sheetfile" "sheets/{fname}.kicad_sch"\n'
                 f'\t\t\t(at 25.4 {y+21} 0)\n' + eff("left") + '\t\t)\n'
                 f'\t\t(instances\n\t\t\t(project "arm"\n'
                 f'\t\t\t\t(path "/{root_uuid}"\n\t\t\t\t\t(page "{i+2}")\n'
                 f'\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n')
        y += 30
    o.append('\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n'
             '\t(embedded_fonts no)\n)\n')
    return "".join(o)


# =====================================================================
# ネットリスト定義
# =====================================================================
def sheet01():
    """DC 入力と 5V 配電、USB 電源スイッチ (schematic-design.md 1章 / 6章)"""
    P, x = [], 30.0
    P.append(("J1", "Connector:Barrel_Jack", "DC_5V_4A",
              "Connector_BarrelJack:BarrelJack_Horizontal", x, 40,
              {"1": "+5V_JACK", "2": "GND"}))
    P.append(("F1", "Device:Fuse", "FHC32 402 XD 4.0A",
              "Fuse:Fuse_1206_3216Metric", x + 40, 40,
              {"1": "+5V_JACK", "2": "+5V_IN"}))
    # 入力バルクは 1uF。小さくすることで突入電流を抑え、F1 の I2t 余裕を稼ぐ。
    # PMIC 側に CVIN 4.7uF と CBUCKxIN 10uF x7 があるので局所デカップリングは足りる。
    P.append(("C1", "Device:C", "1uF/16V",
              "Capacitor_SMD:C_0603_1608Metric", x + 70, 40,
              {"1": "+5V_IN", "2": "GND"}))
    P.append(("C2", "Device:C", "0.1uF/16V",
              "Capacitor_SMD:C_0402_1005Metric", x + 90, 40,
              {"1": "+5V_IN", "2": "GND"}))
    # 5V 入力を電源源として ERC に認識させる
    P.append(("#FLG1", "power:PWR_FLAG", "PWR_FLAG", "", x + 110, 40,
              {"1": "+5V_IN"}))
    P.append(("#FLG2", "power:PWR_FLAG", "PWR_FLAG", "", x + 130, 40,
              {"1": "GND"}))

    # USB 電源スイッチ
    y = 110
    P.append(("U1", "arm-symbols:TPS2052B", "TPS2052B",
              "Package_SO:HVSSOP-8-1EP_3x3mm_P0.65mm_EP1.57x1.89mm",
              x + 60, y,
              {"2": "+5V_IN", "1": "GND", "9": "GND",
               "3": "USB1_EN", "4": "USB2_EN",
               "7": "VBUS_USB1", "6": "VBUS_USB2",
               "8": "USB1_OC", "5": "USB2_OC"}))
    P.append(("C3", "Device:C", "0.1uF/16V",
              "Capacitor_SMD:C_0402_1005Metric", x + 110, y,
              {"1": "+5V_IN", "2": "GND"}))
    for i, (ref, net) in enumerate([("C4", "VBUS_USB1"), ("C5", "VBUS_USB2")]):
        P.append((ref, "Device:C", "22uF/16V",
                  "Capacitor_SMD:C_0805_2012Metric", x + 130 + i * 20, y,
                  {"1": net, "2": "GND"}))
    for i, (ref, net) in enumerate([("C6", "VBUS_USB1"), ("C7", "VBUS_USB2")]):
        P.append((ref, "Device:C", "0.1uF/16V",
                  "Capacitor_SMD:C_0402_1005Metric", x + 170 + i * 20, y,
                  {"1": net, "2": "GND"}))
    # EN はプルダウン (リセット直後にポートを OFF に固定する)
    for i, (ref, net) in enumerate([("R1", "USB1_EN"), ("R2", "USB2_EN")]):
        P.append((ref, "Device:R", "100k",
                  "Resistor_SMD:R_0402_1005Metric", x, y + 40 + i * 20,
                  {"1": net, "2": "GND"}))
    # OC はオープンドレインなので VDD へプルアップ
    for i, (ref, net) in enumerate([("R3", "USB1_OC"), ("R4", "USB2_OC")]):
        P.append((ref, "Device:R", "100k",
                  "Resistor_SMD:R_0402_1005Metric", x + 40, y + 40 + i * 20,
                  {"1": net, "2": "VDD"}))
    return P


def sheet02():
    """STPMIC25D と外付け部品 (schematic-design.md 2章 / DS14278 Table 2)"""
    P = []
    C0402 = "Capacitor_SMD:C_0402_1005Metric"
    C0603 = "Capacitor_SMD:C_0603_1608Metric"
    C0805 = "Capacitor_SMD:C_0805_2012Metric"
    # Murata DFE201610E (2.0x1.6x1.0mm) / DFE252012F (2.5x2.0x1.2mm)。
    # KiCad に DFE のフットプリントが無いため寸法の合うものを暫定で当てている。
    # !! ハウスルール 7 に従い、Murata の推奨ランドパターンに差し替えること !!
    L0806 = "Inductor_SMD:L_Cenker_CKCS201610"
    L1008 = "Inductor_SMD:L_1008_2520Metric"

    # (番号, 出力ネット, IN, VLX, PGND, VOUT, インダクタ値, Lフットプリント,
    #  出力コンデンサ個数, 出力コンデンサ値, Cフットプリント)
    BUCKS = [
        (1, "VDDCPU",   39, 40, 41, 42, "0.68uH", L0806, 3, "22uF/6.3V", C0603),
        (2, "VDDCORE",  25, 26, 27, 28, "0.68uH", L1008, 4, "22uF/6.3V", C0603),
        (3, "VDDGPU",   24, 23, 22, 21, "0.68uH", L1008, 4, "22uF/6.3V", C0603),
        (4, "VDD",      20, 19, 18, 17, "2.2uH",  L0806, 3, "22uF/10V",  C0805),
        (5, "VDDA1V8",  38, 37, 36, 35, "2.2uH",  L0806, 3, "22uF/10V",  C0805),
        (6, "VDD2_DDR", 49, 48, 47, 46, "0.68uH", L0806, 3, "22uF/6.3V", C0603),
        (7, "+3V3",     50, 51, 52, 53, "0.68uH", L0806, 4, "22uF/10V",  C0805),
    ]
    # (出力ピン, 出力ネット, 入力ピン or None, 入力ネット)
    LDOS = [
        (14, "VDDA1V8_AON", 15, "+5V_IN"),   # LDO1 (LDO12IN 共通)
        (16, "VCC_EMMC",  None, None),        # LDO2 (LDO12IN 共通)
        (44, "VDD1_DDR",    43, "+3V3"),      # LDO3
        (13, "VDD3V3_USB", None, None),       # LDO4 (入力は VIN 内部)
        (7,  "VDDIO_EMMC",   6, "+3V3"),      # LDO5 (LDO56IN 共通)
        (5,  "LT8912B_1V8", None, None),      # LDO6 (LDO56IN 共通)
        (4,  "VCC_SDCARD",   3, "+3V3"),      # LDO7 (LDO78IN 共通)
        (2,  "VDDIO_SDCARD", None, None),     # LDO8 (LDO78IN 共通)
    ]

    pmic = {11: "+5V_IN", 29: "VDD",
            10: "GND", 9: "GND", 57: "GND",
            33: "I2C7_SCL", 34: "I2C7_SDA",
            31: "PMIC_RSTN", 32: "PMIC_INTN",
            56: "PWR_ON", 55: "PWR_CPU_ON", 54: "NRSTC1MS",
            8: "INTLDO",
            # 未使用 (DS14278 Table 3 の "Not used pin connection" に従う)
            1: None,    # PONKEYn  AUTO_TURN_ON が有効なのでボタン不要
            30: None,   # WAKEUPn  ウェイクアップは MPU 側 PWR_WKUP6 を使う
            12: None,   # VBUS     USB PD を使わない
            45: None,   # VREFDDR  LPDDR4 では未使用
            }
    for n, out, i_, lx, pg, vo, *_ in BUCKS:
        pmic[i_] = "+5V_IN"
        pmic[lx] = f"LX{n}"
        pmic[pg] = "GND"
        pmic[vo] = out
    for op, onet, ip, inet in LDOS:
        pmic[op] = onet
        if ip:
            pmic[ip] = inet
    P.append(("U2", "arm-symbols:STPMIC25D", "STPMIC25D",
              "arm-footprints:ST_VQFN-56-1EP_6.5x6.5mm_P0.4mm_EP4.5x4.5mm",
              120, 120, pmic))

    n = 1
    def C(val, fp, a, b, x, y):
        nonlocal n
        P.append((f"C1{n:02d}", "Device:C", val, fp, x, y, {"1": a, "2": b}))
        n += 1

    # VIN と INTLDO (Table 2)
    C("4.7uF/6.3V", C0402, "+5V_IN", "GND", 20, 30)
    C("4.7uF/6.3V", C0402, "INTLDO", "GND", 40, 30)
    # 各 BUCK: 入力 10uF、インダクタ、出力 22uF x N
    for k, (num, out, i_, lx, pg, vo, lval, lfp, ncap, cval, cfp) in enumerate(BUCKS):
        y = 200 + k * 30
        C("10uF/10V", C0603, "+5V_IN", "GND", 20, y)
        P.append((f"L{num}", "Device:L", lval, lfp, 60, y,
                  {"1": f"LX{num}", "2": out}))
        for j in range(ncap):
            C(cval, cfp, out, "GND", 100 + j * 20, y)
    # 各 LDO: 入力 1uF (共通入力ピンのみ)、出力 4.7uF
    for k, (op, onet, ip, inet) in enumerate(LDOS):
        y = 420 + k * 25
        if ip:
            C("1uF/25V", C0402, inet, "GND", 20, y)
        C("4.7uF/6.3V", C0402, onet, "GND", 60, y)
    # I2C7 プルアップ (AN5489 Fig.24) と INTn プルアップ
    for k, (ref, net) in enumerate([("R11", "I2C7_SCL"), ("R12", "I2C7_SDA")]):
        P.append((ref, "Device:R", "1.5k", "Resistor_SMD:R_0402_1005Metric",
                  200, 420 + k * 20, {"1": net, "2": "VDD"}))
    P.append(("R13", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric",
              200, 470, {"1": "PMIC_INTN", "2": "VDD"}))
    # NRST は 0 オームを挟む (AN5727。RMA 手順で外す)
    P.append(("R14", "Device:R", "0R", "Resistor_SMD:R_0402_1005Metric",
              200, 500, {"1": "PMIC_RSTN", "2": "NRST"}))
    # BUCK 出力を ERC に「電源源」と認識させる。
    # VLX -> インダクタ -> 出力 の経路は passive なので、これが無いと
    # 下流の power_in ピンが power_pin_not_driven になる。
    # LDO 出力は LDOxOUT が power_out なので PWR_FLAG を付けない
    # (付けると power_out 同士の衝突になる)。
    for k, net in enumerate([b[1] for b in BUCKS]):
        P.append((f"#FLG{k+10}", "power:PWR_FLAG", "PWR_FLAG", "",
                  260 + (k % 5) * 25, 200 + (k // 5) * 25, {"1": net}))
    # --- MPU の REXT (AN5489: 200Ω 1% を VSS へ) ---
    P.append(("R96", "Device:R", "200/1%", "Resistor_SMD:R_0402_1005Metric",
              700, 60, {"1": "DSI_REXT", "2": "GND"}))
    # CSI_REXT は付けない。CSI は未使用で MPU 側を NC にしているため
    # (AN5489 の 200Ω は CSI を使う場合の指定)。COMBOPHY_REXT も同様に不要
    # (SuperSpeed を使わないため)。
    # --- ウェイクアップ釦 (PWR_WKUP6 = PG3)。押すと GND に落ちる ---
    P.append(("SW2", "Switch:SW_Push", "ウェイクアップ",
              "Button_Switch_SMD:SW_SPST_TL3342", 700, 140,
              {"1": "PWR_WKUP6", "2": "GND"}))
    P.append(("R97", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric",
              700, 180, {"1": "PWR_WKUP6", "2": "VDD"}))
    P.append(("C20", "Device:C", "100pF/16V", "Capacitor_SMD:C_0402_1005Metric",
              700, 210, {"1": "PWR_WKUP6", "2": "GND"}))
    return P


def sheet03():
    """STM32MP255 の電源ピンと GND (pin-assignment.md 5章 Table 9)"""
    import csv
    balls = {r["ball"]: r["pin"] for r in csv.DictReader(
        l for l in (REPO / "tools/data/mp255-tfbga361-balls.csv")
        .open(encoding="utf-8") if not l.startswith("#"))}

    # ピン名 -> 接続するレール。
    # VDDCSI/VDDDSI/VDDLVDS/VDDCOMBOPHY/VDDCOMBOPHYTX/VDDPCIECLK を
    # VDDCORE に繋ぐのは DS14285 4.x の指示による。
    RAIL = {
        "VDDCPU": "VDDCPU", "VDDCORE": "VDDCORE", "VDDGPU": "VDDGPU",
        "VDD": "VDD", "VDDQDDR": "VDD2_DDR",
        "VDDIO1": "VDDIO_SDCARD", "VDDIO2": "VDDIO_EMMC", "VDDIO3": "+3V3",
        "VDDIO4": "VDDIO4_UNUSED",          # 未使用。処理は要確定
        "VDD33USB": "VDD3V3_USB",
        "VDDA18AON": "VDDA1V8_AON",
        "VBAT": "VDD",                       # バックアップ電池なし (AN5489 推奨)
        "VDDCSI": "VDDCORE", "VDDDSI": "VDDCORE", "VDDLVDS": "VDDCORE",
        "VDDCOMBOPHY": "VDDCORE", "VDDCOMBOPHYTX": "VDDCORE",
        "VDDPCIECLK": "VDDCORE",
        "VREF+": "VREFP", "VREF-": "GND",
        "V08CAP": "V08CAP",
    }
    P = []
    u1, u2 = {}, {}
    for ball, pin in balls.items():
        if pin.startswith("VSS"):
            u2[ball] = "GND"
        elif pin.startswith("VDDA18"):
            u1[ball] = RAIL.get(pin, "VDDA1V8")
        elif pin in RAIL:
            u1[ball] = RAIL[pin]
    P.append(("U3", "arm-symbols:STM32MP255DAJ3", "STM32MP255DAJ3",
              "arm-footprints:ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm",
              120, 120, u1, 1))
    P.append(("U3", "arm-symbols:STM32MP255DAJ3", "STM32MP255DAJ3",
              "arm-footprints:ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm",
              300, 120, u2, 2))
    # V08CAP は内部 0.8V レギュレータの安定化コンデンサ。10uF。
    # 0.1uF 超なのでハウスルール 17 のサイズ指定対象外。
    # 10uF を 0402 で持つと DC バイアスで実効容量が落ちるので 0805 にする。
    P.append(("C200", "Device:C", "10uF/6.3V",
              "Capacitor_SMD:C_0805_2012Metric", 420, 40,
              {"1": "V08CAP", "2": "GND"}))

    # ユニット 7 (専用ピン)。PMIC との制御線がここにあるので電源シートに置く。
    # ここに置かないと PWR_ON などが駆動されず ERC が pin_not_driven を出す。
    # 他シートで使う信号にはネット名を付けておく (グローバルラベルで繋がる)。
    # 本設計で使わない専用ピンは no-connect にする。
    UNUSED = ("LVDS1_", "CSI_", "PCIE_", "UCPD1_", "COMBOPHY_", "ANA")
    u7 = {}
    for ball, pin in balls.items():
        if pin.startswith(("VDD", "VSS")) or not any(
                pin.startswith(p) for p in
                ("DSI_", "USB", "JT", "NJTRST", "NRST", "PWR_", "BOOT", "OSC",
                 "PDR_ON") + UNUSED):
            continue
        if pin == "PDR_ON":
            # AN5489 Fig.24 注記 1: PDR_ON は VDDA18AON へ**直結**する。
            u7[ball] = "VDDA1V8_AON"
            continue
        u7[ball] = None if pin.startswith(UNUSED) or pin.endswith("TXRTUNE") else pin
    P.append(("U3", "arm-symbols:STM32MP255DAJ3", "STM32MP255DAJ3",
              "arm-footprints:ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm",
              480, 120, u7, 7))

    # BOOT[3:0] ストラップ (AN5489 Rev 6 Figure 8)。
    # MPU 側に内蔵プルダウン (RPD) があるので外付けプルダウンは不要。
    # 1 にするときだけ VDD へ 1k + スイッチで引く。
    # Cortex-A35 master / OTP 既定 (0b00) での対応 (同 Table 11):
    #   0 = UART/USB リカバリ / 1 = SD-Card / 2 = e-MMC / 4 = Serial NOR / 15 = リカバリ
    P.append(("SW1", "Switch:SW_DIP_x04", "BOOT[3:0]",
              "Button_Switch_SMD:SW_DIP_SPSTx04_Slide_9.78x12.34mm_W8.61mm_P2.54mm",
              640, 60,
              {"1": "BOOT0_SW", "8": "BOOT0",
               "2": "BOOT1_SW", "7": "BOOT1",
               "3": "BOOT2_SW", "6": "BOOT2",
               "4": "BOOT3_SW", "5": "BOOT3"}))
    for i in range(4):
        P.append((f"R2{i}", "Device:R", "1k",
                  "Resistor_SMD:R_0402_1005Metric", 700, 60 + i * 20,
                  {"1": f"BOOT{i}_SW", "2": "VDD"}))
    # HSE 水晶 25MHz。DS14285 Table 42 の fHSE = 16〜48MHz に収まる。
    # 負荷容量 10pF。CL = C/2 + Cstray なので **CL 約 8pF の水晶**を選ぶこと
    # (Cstray を 3pF と見た場合)。水晶の MPN 選定時にここを再確認する。
    P.append(("Y1", "Device:Crystal", "25MHz",
              "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", 640, 160,
              {"1": "OSC_IN", "2": "OSC_OUT"}))
    for k, (r, n) in enumerate((("C25", "OSC_IN"), ("C26", "OSC_OUT"))):
        P.append((r, "Device:C", "10pF/50V C0G", "Capacitor_SMD:C_0402_1005Metric",
                  560 + k * 40, 170, {"1": n, "2": "GND"}))
    # UART ブート時に TX が浮くのを防ぐプルアップ (ST の推奨)
    P.append(("R25", "Device:R", "10k",
              "Resistor_SMD:R_0402_1005Metric", 700, 160,
              {"1": "UART5_TX", "2": "VDD"}))
    # LSE 水晶 32.768kHz (RTC 用)。周波数は規格で一意
    P.append(("Y2", "Device:Crystal", "32.768kHz",
              "Crystal:Crystal_SMD_3215-2Pin_3.2x1.5mm", 640, 200,
              {"1": "OSC32_IN", "2": "OSC32_OUT"}))
    # PDR_ON は **VDDA1V8_AON へ直結**。
    # AN5489 Fig.24 の注記 1:「PDR_ON must always be connected to VDDA18AON」。
    # 抵抗を挟んだり VDD (3.3V) へ引いたりしてはいけない。
    # 直結なので部品は無い。MPU 側でネットを繋ぐ (sheet03 の PDR_ON 割り当て)。
    # デバッグコネクタ (schematic-design.md 8.2)。
    # SWD + JTAG + コンソール UART5 + リセットを 1 個にまとめる。
    # UART5 はブート ROM 対応なので STM32CubeProgrammer の書き込みにも使える。
    P.append(("J9", "Connector_Generic:Conn_02x05_Odd_Even", "Debug 2x5 1.27mm",
              "Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical",
              700, 200,
              {"1": "VDD",          "2": "JTMS-SWDIO",
               "3": "GND",          "4": "JTCK-SWCLK",
               "5": "GND",          "6": "JTDO-TRACESWO",
               "7": "NJTRST",       "8": "JTDI",
               "9": "UART5_TX",     "10": "UART5_RX"}))
    P.append(("J10", "Connector_Generic:Conn_01x03", "Console/Reset",
              "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
              760, 200, {"1": "NRST", "2": "GND", "3": "VDD"}))
    # リセット釦。J10 の 1-2 番に外部釦を付けるのと並列。
    # NRST は MPU 内部でプルアップされているので外付けプルアップは不要。
    P.append(("SW3", "Switch:SW_Push", "リセット",
              "Button_Switch_SMD:SW_SPST_TL3342", 760, 240,
              {"1": "NRST", "2": "GND"}))
    P.append(("C27", "Device:C", "100nF/16V",
              "Capacitor_SMD:C_0402_1005Metric", 760, 270,
              {"1": "NRST", "2": "GND"}))
    # 未使用ピンを ERC 上の電源源として宣言する。
    # !! いずれも処理が未確定。ネット名で見えるようにしてある !!
    for k, net in enumerate(["VDDIO4_UNUSED", "VREFP"]):
        P.append((f"#FLG3{k}", "power:PWR_FLAG", "PWR_FLAG", "",
                  820, 60 + k * 20, {"1": net}))
    return P


def sheet04():
    """LPDDR4 16bit (AN5489 Rev 6 Table 18 / schematic-design.md 3章)

    本設計は x16 単一チャネルなので **チャネル A のみ**を使う。
    Table 18 はチャネル A/B 両方 (32bit) の対応表なので、A 側だけを取る。
    """
    import csv
    balls = {r["pin"]: r["ball"] for r in csv.DictReader(
        l for l in (REPO / "tools/data/mp255-tfbga361-balls.csv")
        .open(encoding="utf-8") if not l.startswith("#"))}

    # MPU 側 DDR ピン -> ネット (Table 18 のチャネル A)
    mpu = {balls["DDR_RESETN"]: "DDR_RESETN",
           balls["DDR_ZQ"]: "DDR_ZQ_MPU",
           balls["DDR_VREF"]: None,          # 未接続のままにすること (AN5489)
           balls["DDR_A0"]: "DDR_CKE",
           balls["DDR_A4"]: "DDR_CK_P", balls["DDR_A5"]: "DDR_CK_N",
           balls["DDR_A6"]: "DDR_CS"}
    for i, a in enumerate([2, 3, 8, 9, 10, 11]):      # CA0..CA5
        mpu[balls[f"DDR_A{a}"]] = f"DDR_CA{i}"
    for i in range(16):
        mpu[balls[f"DDR_DQ{i}"]] = f"DDR_DQ{i}"
    for i in range(2):
        mpu[balls[f"DDR_DQM{i}"]] = f"DDR_DMI{i}"
        mpu[balls[f"DDR_DQS{i}P"]] = f"DDR_DQS{i}_T"
        mpu[balls[f"DDR_DQS{i}N"]] = f"DDR_DQS{i}_C"
    # 16bit では使わない DDR ピンは開放 (Table 18 注記 2)
    for pin, ball in balls.items():
        if pin.startswith("DDR_") and ball not in mpu:
            mpu[ball] = None

    P = [("U3", "arm-symbols:STM32MP255DAJ3", "STM32MP255DAJ3",
          "arm-footprints:ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm",
          60, 120, mpu, 3)]

    # LPDDR4 側
    from importlib import import_module
    lp = import_module("gen_lpddr4")
    sig2balls = {}
    for r in lp.ROWS:
        for c, s in zip(lp.COLS, lp.BALLMAP[r].split()):
            sig2balls.setdefault(s, []).append(f"{r}{c}")

    NET = {"RESET_n": "DDR_RESETN", "ZQ": "DDR_ZQ_MEM",
           "ODT_CA": "VDD2_DDR",
           "CK_t": "DDR_CK_P", "CK_c": "DDR_CK_N",
           "CS": "DDR_CS", "CKE": "DDR_CKE",
           "VDD1": "VDD1_DDR", "VDD2": "VDD2_DDR", "VDDQ": "VDD2_DDR",
           "VSS": "GND"}
    for i in range(6):
        NET[f"CA{i}"] = f"DDR_CA{i}"
    for i in range(16):
        NET[f"DQ{i}"] = f"DDR_DQ{i}"
    for i in range(2):
        NET[f"DMI{i}"] = f"DDR_DMI{i}"
        NET[f"DQS{i}_t"] = f"DDR_DQS{i}_T"
        NET[f"DQS{i}_c"] = f"DDR_DQS{i}_C"

    for ui, (label, pred) in enumerate(lp.UNITS, start=1):
        nets = {}
        for sig, bl in sig2balls.items():
            for i, (_, p) in enumerate(lp.UNITS):
                if p(sig):
                    if i + 1 == ui:
                        for b in bl:
                            nets[b] = NET.get(sig)   # NC/DNU は None
                    break
        P.append(("U4", "arm-symbols:MT53E1G16D1", "MT53E1G16D1",
                  "Package_BGA:BGA-200_10x14.5mm_Layout12x22_P0.8x0.65mm",
                  300 + (ui - 1) * 130, 120, nets, ui))

    # ZQ キャリブレーション抵抗。MPU 側とメモリ側で共用しないこと (AN5489 8.7)
    P.append(("R30", "Device:R", "240R 1%", "Resistor_SMD:R_0402_1005Metric",
              60, 420, {"1": "DDR_ZQ_MPU", "2": "GND"}))
    P.append(("R31", "Device:R", "240R 1%", "Resistor_SMD:R_0402_1005Metric",
              100, 420, {"1": "DDR_ZQ_MEM", "2": "VDD2_DDR"}))
    # RESET_n は 10k でメモリの VSS へプルダウン (Table 18)
    P.append(("R32", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric",
              140, 420, {"1": "DDR_RESETN", "2": "GND"}))
    return P


# MPU のポートピン割り当て (docs/pcb/pin-assignment.md)。
# ポート名 -> ネット名。ここに無いポートピンは開放 (no-connect)。
PORT_NETS = {
    # --- Ethernet ETH1 (pin-assignment.md 3章、p.59/61/69 で確認) ---
    "PA15": "ETH1_RGMII_TXD0",  "PC1": "ETH1_RGMII_TXD1",
    "PH10": "ETH1_RGMII_TXD2",  "PH11": "ETH1_RGMII_TXD3",
    "PA13": "ETH1_RGMII_TX_CTL", "PC0": "ETH1_RGMII_GTX_CLK",
    "PF1": "ETH1_RGMII_RXD0",   "PC2": "ETH1_RGMII_RXD1",
    "PH12": "ETH1_RGMII_RXD2",  "PH13": "ETH1_RGMII_RXD3",
    "PA11": "ETH1_RGMII_RX_CTL", "PA14": "ETH1_RGMII_RX_CLK",
    "PF0": "ETH1_MDC",          "PF2": "ETH1_MDIO",
    "PA12": "ETH1_PHY_INTN",
    # --- I2C 5 系統 (pin-assignment.md 7章) ---
    "PH3": "I2C7_SCL", "PH7": "I2C7_SDA",          # PMIC
    "PG13": "I2C1_SCL", "PI1": "I2C1_SDA",         # ヘッダ #1
    "PG6": "I2C6_SCL", "PG5": "I2C6_SDA",          # ヘッダ #2
    "PC6": "I2C4_SCL", "PC5": "I2C4_SDA",          # LT8912B 制御
    "PG1": "I2C3_SCL", "PG2": "I2C3_SDA",          # HDMI DDC
    # --- UART ---
    "PA0": "UART5_TX", "PB15": "UART5_RX",         # コンソール / ブート ROM
    "PF5": "USART6_TX", "PF4": "USART6_RX",        # ヘッダ
    # --- 制御 ---
    "PG3": "PWR_WKUP6",                            # スタンバイ復帰
    "PF3": "PHY_RSTN",                             # RTL8211F リセット
    "PI7": "HDMI_CT_HPD", "PI6": "HDMI_LS_OE",     # TPD12S016
    "PI0": "LT8912B_RSTN", "PI2": "HDMI_HPD",      # LT8912B / HPD 入力
    "PI3": "SD_CD", "PI4": "EMMC_RSTN",            # カード検出 / eMMC リセット
    # --- 拡張ヘッダ GPIO 8 本 (pin-assignment.md 10章) ---
    "PG14": "GPIO1", "PG9": "GPIO2", "PG10": "GPIO3", "PG11": "GPIO4",
    "PF14": "GPIO5", "PG7": "GPIO6", "PG12": "GPIO7", "PF13": "GPIO8",
    # --- QSPI NOR (OCTOSPIM_P1、Table 6) ---
    "PD0": "NOR_CLK", "PD3": "NOR_NCS",
    "PD4": "NOR_IO0", "PD5": "NOR_IO1", "PD6": "NOR_IO2", "PD7": "NOR_IO3",
    # --- microSD (SDMMC1) ---
    "PE0": "SD_D2", "PE1": "SD_D3", "PE2": "SD_CMD",
    "PE3": "SD_CK", "PE4": "SD_D0", "PE5": "SD_D1",
    # --- eMMC (SDMMC2, 8bit HS200。MP25 は HS400 非対応) ---
    "PE13": "EMMC_D0", "PE11": "EMMC_D1", "PE8": "EMMC_D2", "PE12": "EMMC_D3",
    "PE10": "EMMC_D4", "PE9": "EMMC_D5", "PE6": "EMMC_D6", "PE7": "EMMC_D7",
    "PE15": "EMMC_CMD", "PE14": "EMMC_CK",
}


def sheet05():
    """MPU のポートピン (ユニット 4/5/6)。

    ポートユニットはここに 1 回だけ置き、他シートはグローバルラベルで参照する。
    ユニットは 1 箇所にしか配置できないため、機能ごとにシートを分けると
    同じユニットを複数シートに置けなくなる。
    """
    import csv
    balls = {r["pin"]: r["ball"] for r in csv.DictReader(
        l for l in (REPO / "tools/data/mp255-tfbga361-balls.csv")
        .open(encoding="utf-8") if not l.startswith("#"))}
    import re as _re
    groups = {4: _re.compile(r"^P[ABC]\d"), 5: _re.compile(r"^P[DEFG]\d"),
              6: _re.compile(r"^P[HIZ]\d")}
    P = []
    for ui, pat in groups.items():
        nets = {balls[p]: PORT_NETS.get(p)      # 割り当てが無ければ開放
                for p in balls if pat.match(p)}
        P.append(("U3", "arm-symbols:STM32MP255DAJ3", "STM32MP255DAJ3",
                  "arm-footprints:ST_TFBGA-361_16x16mm_Layout19x19_P0.8mm",
                  60 + (ui - 4) * 200, 120, nets, ui))
    return P


def sheet06():
    """拡張ヘッダ (Raspberry Pi 40 ピン配置互換) — pin-assignment.md 10章"""
    HDR = {1: "+3V3", 2: "+5V_IN", 3: "I2C1_SDA", 4: "+5V_IN",
           5: "I2C1_SCL", 6: "GND", 7: "GPIO1", 8: "USART6_TX",
           9: "GND", 10: "USART6_RX", 11: "GPIO2", 12: "GPIO3",
           13: "GPIO4", 14: "GND", 15: "GPIO5", 16: "GPIO6",
           17: "+3V3", 18: "GPIO7", 20: "GND", 22: "GPIO8",
           27: "I2C6_SDA", 28: "I2C6_SCL",
           25: "GND", 30: "GND", 34: "GND", 39: "GND"}
    # Pi の SPI0 (19/21/23/24/26) と ID EEPROM (27/28) は意図的に NC。
    # 素の GPIO を割り当てると SPI を期待する HAT が誤動作するため。
    for p in range(1, 41):
        HDR.setdefault(p, None)
    P = [("J20", "Connector_Generic:Conn_02x20_Odd_Even",
          "RPi 40pin 互換 (GPIO 8 本実装)",
          "Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Vertical",
          80, 120, HDR)]
    # ヘッダ 3V3 は BUCK7 (+3V3) から取る。VDD (BUCK4 0.5A) から取ってはいけない
    P.append(("C300", "Device:C", "10uF/10V",
              "Capacitor_SMD:C_0805_2012Metric", 200, 60,
              {"1": "+3V3", "2": "GND"}))
    P.append(("C301", "Device:C", "10uF/16V",
              "Capacitor_SMD:C_0805_2012Metric", 240, 60,
              {"1": "+5V_IN", "2": "GND"}))
    return P


def sheet07():
    """USB Type-A x2 と ESD 保護 — schematic-design.md 6章"""
    P = []
    # 信号の並びは MPU -> コモンモードチョーク -> ESD -> コネクタ。
    # ESD はサージの入口であるコネクタに最も近い位置に置く。
    for i, (dp, dm, vbus) in enumerate(
            [("USBH_HS_DP", "USBH_HS_DM", "VBUS_USB1"),
             ("USB3DR_DP", "USB3DR_DM", "VBUS_USB2")], start=1):
        y = 100 + (i - 1) * 120
        cdp, cdm = f"USB{i}_DP_CON", f"USB{i}_DM_CON"
        # コモンモードチョーク。ACM2012 のパッドは 1-4 / 2-3 が各巻線なので
        # シンボルは L_Coupled_1423 (1-4 が上の巻線、2-3 が下の巻線) を使う。
        P.append((f"L9{i-1}", "Device:L_Coupled_1423", "90ohm@100MHz (USB2.0 用)",
                  "Inductor_SMD:L_CommonModeChoke_Coilank_ACM2012", 60, y,
                  {"1": dp, "4": cdp, "2": dm, "3": cdm}))
        # 筐体が無く人が直接触るので ESD 保護は必須 (placement.md 4章)
        P.append((f"U1{i}0", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6",
                  "Package_TO_SOT_SMD:SOT-23-6", 140, y,
                  {"1": cdm, "6": cdm, "3": cdp, "4": cdp,
                   "2": "GND", "5": vbus}))
        P.append((f"J3{i}", "Connector:USB_A", f"USB2.0 Type-A #{i}",
                  "Connector_USB:USB_A_Molex_67643_Horizontal", 220, y,
                  {"1": vbus, "2": cdm, "3": cdp, "4": "GND", "SH": "GND"}))
    return P


def sheet08():
    """QSPI NOR — schematic-design.md 7.3"""
    return [
        ("U20", "Memory_Flash:W25Q128JVS", "W25Q128JVSIQ",
         "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm", 100, 120,
         {"1": "NOR_NCS", "2": "NOR_IO1", "3": "NOR_IO2", "4": "GND",
          "5": "NOR_IO0", "6": "NOR_CLK", "7": "NOR_IO3", "8": "+3V3"}),
        ("C310", "Device:C", "0.1uF/16V",
         "Capacitor_SMD:C_0402_1005Metric", 200, 120,
         {"1": "+3V3", "2": "GND"}),
    ]


def sheet09():
    """Ethernet RTL8211F(I)-CG — schematic-design.md 4章 / AN5489 Fig.40"""
    R0402 = "Resistor_SMD:R_0402_1005Metric"
    C0402 = "Capacitor_SMD:C_0402_1005Metric"
    P = []
    phy = {
        # RGMII は PHY 側で直列 22R を通した後のネットに繋ぐ
        20: "PHY_TXC", 19: "PHY_TXCTL",
        18: "PHY_TXD0", 17: "PHY_TXD1", 16: "PHY_TXD2", 15: "PHY_TXD3",
        27: "PHY_RXC", 26: "PHY_RXCTL",
        25: "PHY_RXD0", 24: "PHY_RXD1", 23: "PHY_RXD2", 22: "PHY_RXD3",
        13: "PHY_MDC", 14: "PHY_MDIO",
        12: "PHY_RSTN", 31: "ETH1_PHY_INTN",
        # MDI
        1: "MDI0_P", 2: "MDI0_N", 4: "MDI1_P", 5: "MDI1_N",
        6: "MDI2_P", 7: "MDI2_N", 9: "MDI3_P", 10: "MDI3_N",
        39: "PHY_RSET",
        36: "PHY_XTAL_IN", 37: "PHY_XTAL_OUT",
        35: None,                       # CLKOUT 未使用
        32: "PHY_CFG_EXT", 33: "PHY_CFG_LDO0", 34: "PHY_CFG_LDO1",
        30: "PHY_REG_OUT",
        # 電源。1.0V 系は内蔵スイッチングレギュレータから自給
        29: "+3V3", 28: "+3V3", 11: "+3V3", 40: "+3V3",
        21: "PHY_1V0", 3: "PHY_1V0", 8: "PHY_1V0", 38: "PHY_1V0",
        41: "GND",
    }
    P.append(("U30", "arm-symbols:RTL8211F-CG", "RTL8211F(I)-CG",
              "Package_DFN_QFN:QFN-40-1EP_6x6mm_P0.5mm_EP4.6x4.6mm",
              200, 160, phy))

    # RGMII の直列 22R。ハウスルール 13 の既定 33R ではなく AN5489 Fig.40 の 22R。
    # ハウスルール 7 (指定部品はデータシート優先) が 13 に優先する。
    RG = [("TXD0",), ("TXD1",), ("TXD2",), ("TXD3",), ("TX_CTL",), ("GTX_CLK",),
          ("RXD0",), ("RXD1",), ("RXD2",), ("RXD3",), ("RX_CTL",), ("RX_CLK",)]
    PHYSIG = {"TX_CTL": "TXCTL", "GTX_CLK": "TXC",
              "RX_CTL": "RXCTL", "RX_CLK": "RXC"}
    for i, (sig,) in enumerate(RG):
        P.append((f"R{40+i}", "Device:R", "22R", R0402, 60, 60 + i * 15,
                  {"1": f"ETH1_RGMII_{sig}",
                   "2": f"PHY_{PHYSIG.get(sig, sig)}"}))
    for i, (a, b) in enumerate([("ETH1_MDC", "PHY_MDC"), ("ETH1_MDIO", "PHY_MDIO")]):
        P.append((f"R{52+i}", "Device:R", "22R", R0402, 60, 250 + i * 15,
                  {"1": a, "2": b}))

    # ストラップ (AN5489 Fig.40)。LED と兼用なので 4.7k で確定させる。
    # PHY_AD[2:0] = 0b001 -> アドレス 1
    # CFG_EXT=1 / CFG_LDO[1:0]=00 -> IO パッドに外部 3.3V を使う (VDD=3.3V に一致)
    # !! RXDLY / TXDLY は PHY 側で 2ns 遅延を入れる設定。
    #    MPU 側 SYSCFG の RGMII_ID と二重にかけないこと (要ソフト突合) !!
    STRAP = [("PHY_RXD3", "VDD"),    # PHY_AD0 = 1
             ("PHY_RXC", "GND"),     # PHY_AD1 = 0
             ("PHY_RXCTL", "GND"),   # PHY_AD2 = 0
             ("PHY_RXD0", "VDD"),    # RXDLY = 1
             ("PHY_RXD1", "VDD"),    # TXDLY = 1
             ("PHY_RXD2", "GND"),    # PLLOFF = 0
             ("PHY_CFG_EXT", "VDD"),
             ("PHY_CFG_LDO0", "GND"),
             ("PHY_CFG_LDO1", "GND")]
    for i, (net, to) in enumerate(STRAP):
        P.append((f"R{54+i}", "Device:R", "4.7k", R0402, 340, 60 + i * 15,
                  {"1": net, "2": to}))
    # LED (510R 直列、Fig.40)
    for i, (net, col) in enumerate([("PHY_CFG_EXT", "緑"), ("PHY_CFG_LDO0", "黄"),
                                    ("PHY_CFG_LDO1", "緑")]):
        P.append((f"R{63+i}", "Device:R", "510R", R0402, 400, 60 + i * 25,
                  {"1": net, "2": f"LED_A{i}"}))
        P.append((f"D{30+i}", "Device:LED", col,
                  "LED_SMD:LED_0603_1608Metric", 440, 60 + i * 25,
                  {"1": f"LED_A{i}", "2": "+3V3"}))

    # 25MHz 水晶 (Table 54: 25MHz +/-50ppm、基本波 AT カット)
    P.append(("Y3", "Device:Crystal", "25MHz +/-50ppm",
              "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", 60, 300,
              {"1": "PHY_XTAL_IN", "2": "PHY_XTAL_OUT"}))
    # REG_OUT の 1.0V 系 (データシート 9.1: 2.2uH または 4.7uH)
    # !! 効率 75% 以上になるインダクタを選ぶこと。ESR で効率が変わる (9.1.4) !!
    P.append(("L10", "Device:L", "4.7uH", "Inductor_SMD:L_1008_2520Metric",
              400, 200, {"1": "PHY_REG_OUT", "2": "PHY_1V0"}))
    P.append(("C320", "Device:C", "10uF/6.3V (X5R 0603)",
              "Capacitor_SMD:C_0603_1608Metric", 440, 200,
              {"1": "PHY_1V0", "2": "GND"}))
    # 入力コンデンサは DVDD33 ピンの近くに置く (入力オーバーシュートを 4V 以下に)
    for i in range(3):
        P.append((f"C32{i+1}", "Device:C", "0.1uF/16V", C0402,
                  340, 250 + i * 15, {"1": "+3V3", "2": "GND"}))
    P.append(("C325", "Device:C", "10uF/16V",
              "Capacitor_SMD:C_0805_2012Metric", 340, 310,
              {"1": "+3V3", "2": "GND"}))
    # RSET (外部基準抵抗) 2.43k 1%
    P.append(("R70", "Device:R", "2.43k/1%", R0402, 60, 340,
              {"1": "PHY_RSET", "2": "GND"}))
    # RJ45 (マグネティクス内蔵)。型番未定なので汎用 8 ピンで置く
    P.append(("#FLG40", "power:PWR_FLAG", "PWR_FLAG", "", 460, 200,
              {"1": "PHY_1V0"}))
    # **RJHSE5380-08 は 8 連結タイプ (71 パッド / 129mm 幅)。単体品は RJHSE5380。**
    # シールドは GND へ落とす (筐体が無く人が触る)。
    P.append(("J40", "Connector_Generic_Shielded:Conn_01x08_Shielded",
              "RJ45 マグネティクス内蔵 (型番未定)",
              "Connector_RJ:RJ45_Amphenol_RJHSE5380", 500, 160,
              {"1": "MDI0_P", "2": "MDI0_N", "3": "MDI1_P", "4": "MDI1_N",
               "5": "MDI2_P", "6": "MDI2_N", "7": "MDI3_P", "8": "MDI3_N",
               "SH": "GND"}))
    return P


def sheet10():
    """HDMI: LT8912B + TPD12S016 + コネクタ — schematic-design.md 5章"""
    C0402 = "Capacitor_SMD:C_0402_1005Metric"
    R0402 = "Resistor_SMD:R_0402_1005Metric"
    V18 = "LT8912B_1V8"
    lt = {
        # MIPI DSI 入力 (内部 100R 終端あり、外付け終端不要)
        1: "DSI_D0P", 2: "DSI_D0N", 3: "DSI_D1P", 4: "DSI_D1N",
        7: "DSI_CKP", 8: "DSI_CKN", 9: "DSI_D2P", 10: "DSI_D2N",
        11: "DSI_D3P", 12: "DSI_D3N",
        13: "LT_R6K", 35: "LT_LPF",
        53: "LT_XTALI", 54: "LT_XTALO", 55: None,     # REFCLK 未使用
        61: "I2C4_SDA", 62: "I2C4_SCL", 63: "LT8912B_INT",
        64: "LT8912B_RSTN", 14: None,                  # HPD_CBUS は未使用
        # HDMI TMDS 出力 -> TPD12S016 の A 側
        22: "TMDS_CKP", 21: "TMDS_CKN",
        25: "TMDS_D0P", 24: "TMDS_D0N",
        28: "TMDS_D1P", 27: "TMDS_D1N",
        31: "TMDS_D2P", 30: "TMDS_D2N",
        # 未使用 (LVDS / USB / オーディオ)
        **{p: None for p in (37, 38, 39, 40, 43, 44, 45, 46, 47, 48,
                             15, 16, 19, 20, 58, 59, 60)},
        # 電源。すべて 1.8V 系
        **{p: V18 for p in (5, 18, 26, 33, 34, 41, 50, 52, 57)},
        **{p: "GND" for p in (6, 17, 23, 29, 32, 36, 42, 49, 51, 56, 65)},
    }
    P = [("U40", "arm-symbols:LT8912B", "LT8912B",
          "arm-footprints:Lontium_QFN-64-1EP_7.5x7.5mm_P0.4mm_EP6.2x6.2mm",
          140, 200, lt)]
    # 必須の外付け (データシート R1.7 3.2.2)
    P.append(("R80", "Device:R", "6k 1%", R0402, 60, 400,
              {"1": "LT_R6K", "2": "GND"}))
    P.append(("C400", "Device:C", "2nF", C0402, 100, 400,
              {"1": "LT_LPF", "2": "GND"}))
    # LT8912B の基準クロック 25MHz。負荷容量は水晶の CL から算出する。
    # データシート 7.6: XTALI/XTALO は極力短く、ノイズ源から離すこと。
    P.append(("Y4", "Device:Crystal", "25MHz",
              "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", 140, 400,
              {"1": "LT_XTALI", "2": "LT_XTALO"}))
    for k, (r, n) in enumerate((("C420", "LT_XTALI"), ("C421", "LT_XTALO"))):
        P.append((r, "Device:C", "10pF/50V C0G", C0402,
                  60 + k * 40, 440, {"1": n, "2": "GND"}))
    for i in range(6):
        P.append((f"C4{i+1:02d}", "Device:C", "0.1uF/6.3V", C0402,
                  200 + i * 20, 400, {"1": V18, "2": "GND"}))
    P.append(("R81", "Device:R", "10k", R0402, 60, 430,
              {"1": "LT8912B_INT", "2": V18}))

    # HDMI コンパニオン
    tpd = {
        2: "I2C3_SCL", 3: "I2C3_SDA", 4: "HDMI_HPD", 1: None,   # CEC_A 未使用
        5: "HDMI_LS_OE", 12: "HDMI_CT_HPD",
        16: "TMDS_CKP", 15: "TMDS_CKN",
        18: "TMDS_D0P", 17: "TMDS_D0N",
        21: "TMDS_D1P", 20: "TMDS_D1N",
        23: "TMDS_D2P", 22: "TMDS_D2N",
        8: "HDMI_SCL", 9: "HDMI_SDA", 10: "HDMI_HPD_CON", 7: None,  # CEC_B 未使用
        13: "HDMI_5V",
        24: "+3V3", 11: "+5V_IN",
        6: "GND", 14: "GND", 19: "GND",
    }
    P.append(("U41", "arm-symbols:TPD12S016", "TPD12S016 (PW)",
              "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", 400, 200, tpd))
    for i in range(2):
        P.append((f"C4{10+i}", "Device:C", "0.1uF/16V", C0402,
                  480 + i * 20, 400, {"1": "+3V3" if i == 0 else "+5V_IN", "2": "GND"}))

    # HDMI Type-A コネクタ。シールドはコネクタ側の GND へ
    P.append(("J50", "Connector:HDMI_A", "HDMI Type-A",
              "Connector_Video:HDMI_A_Amphenol_10029449-x01xLF_Horizontal", 560, 200,
              {"1": "TMDS_D2P", "3": "TMDS_D2N", "2": "GND",
               "4": "TMDS_D1P", "6": "TMDS_D1N", "5": "GND",
               "7": "TMDS_D0P", "9": "TMDS_D0N", "8": "GND",
               "10": "TMDS_CKP", "12": "TMDS_CKN", "11": "GND",
               "13": None, "14": None,
               "15": "HDMI_SCL", "16": "HDMI_SDA", "17": "GND",
               "18": "HDMI_5V", "19": "HDMI_HPD_CON", "SH": "GND"}))
    return P


def sheet11():
    """ストレージ: eMMC と microSD — schematic-design.md 7章"""
    C0402 = "Capacitor_SMD:C_0402_1005Metric"
    R0402 = "Resistor_SMD:R_0402_1005Metric"
    P = []
    # --- eMMC (SDMMC2, 8bit HS200。MP25 は HS400 非対応) ---
    sig = {"A3": "EMMC_D0", "A4": "EMMC_D1", "A5": "EMMC_D2",
           "B2": "EMMC_D3", "B3": "EMMC_D4", "B4": "EMMC_D5",
           "B5": "EMMC_D6", "B6": "EMMC_D7",
           "M5": "EMMC_CMD", "M6": "EMMC_CK",
           "K5": "EMMC_RSTN",
           # DS は MP25 の SDMMC2 に相手が無い (HS400 非対応) ので未接続
           "H5": None}
    # VCC=3.3V / VCCQ=1.8V。注記 2 より VCC/VCCQ/VSS/VSSQ は全ボール接続する
    pwr = {}
    for b, n in [("E6", "VCC_EMMC"), ("F5", "VCC_EMMC"), ("J10", "VCC_EMMC"),
                 ("K9", "VCC_EMMC"),
                 ("C6", "VDDIO_EMMC"), ("M4", "VDDIO_EMMC"),
                 ("N4", "VDDIO_EMMC"), ("P3", "VDDIO_EMMC"), ("P5", "VDDIO_EMMC"),
                 ("A6", "GND"), ("E7", "GND"), ("G5", "GND"), ("H10", "GND"),
                 ("J5", "GND"), ("K8", "GND"),
                 ("C4", "GND"), ("N2", "GND"), ("N5", "GND"),
                 ("P4", "GND"), ("P6", "GND"),
                 ("C2", "VDDIM")]:
        pwr[b] = n
    P.append(("U50", "arm-symbols:MTFC16GAPALBH", "MTFC16GAPALBH-IT",
              "Package_BGA:LFBGA-153_11.5x13mm_Layout14x14_P0.5mm",
              80, 120, sig, 1))
    P.append(("U50", "arm-symbols:MTFC16GAPALBH", "MTFC16GAPALBH-IT",
              "Package_BGA:LFBGA-153_11.5x13mm_Layout14x14_P0.5mm",
              220, 120, pwr, 2))
    # VSF1..7 と RFU/NC は開放 (データシート注記 1: RFU はフローティングにする)
    P.append(("U50", "arm-symbols:MTFC16GAPALBH", "MTFC16GAPALBH-IT",
              "Package_BGA:LFBGA-153_11.5x13mm_Layout14x14_P0.5mm",
              360, 120, {}, 3))
    # VDDIM は内部レギュレータ用。GND へコンデンサ
    P.append(("C500", "Device:C", "0.1uF/6.3V", C0402, 500, 60,
              {"1": "VDDIM", "2": "GND"}))
    for i in range(3):
        P.append((f"C50{i+1}", "Device:C", "0.1uF/16V", C0402, 500, 90 + i * 20,
                  {"1": "VCC_EMMC", "2": "GND"}))
    P.append(("C504", "Device:C", "10uF/16V",
              "Capacitor_SMD:C_0805_2012Metric", 500, 160,
              {"1": "VCC_EMMC", "2": "GND"}))
    for i in range(2):
        P.append((f"C50{5+i}", "Device:C", "0.1uF/6.3V", C0402, 560, 90 + i * 20,
                  {"1": "VDDIO_EMMC", "2": "GND"}))

    # --- microSD (SDMMC1, UHS-I) ---
    # レベルシフタは不要。VDDIO_SDCARD (LDO8) を 3.3V/1.8V に振って切り替える
    # **カード検出スイッチは 2 端子 (パッド 9/10)。**
    # Micro_SD_Card_Det1 だとパッド 10 が未接続になり、スイッチが開放のまま
    # 検出が一切働かない。Det2 (9=DET_B / 10=DET_A) を使う。
    # 片側を GND に落とし、もう片側を R95 でプルアップして読む。
    # **挿入時にスイッチが閉じるか開くかは DM3D-SF のデータシートで要確認**
    # (配線はどちらでも同じ。ソフト側の極性が変わる)。
    P.append(("J60", "Connector:Micro_SD_Card_Det_Hirose_DM3AT",
              "microSD (Hirose DM3AT-SF-PEJM5、プッシュプル)",
              "Connector_Card:microSD_HC_Hirose_DM3AT-SF-PEJM5", 80, 320,
              {"1": "SD_D2", "2": "SD_D3", "3": "SD_CMD", "4": "VCC_SDCARD",
               "5": "SD_CK", "6": "GND", "7": "SD_D0", "8": "SD_D1",
               "9": "SD_CD", "10": "GND", "SH": "GND"}))
    # CMD/DAT のプルアップは VDDIO_SDCARD (信号レベルと同じ電圧) へ
    for i, n in enumerate(["SD_CMD", "SD_D0", "SD_D1", "SD_D2", "SD_D3"]):
        P.append((f"R9{i}", "Device:R", "10k", R0402, 220, 300 + i * 15,
                  {"1": n, "2": "VDDIO_SDCARD"}))
    # カード検出はカード無しで High になるようプルアップ
    P.append(("R95", "Device:R", "10k", R0402, 220, 390,
              {"1": "SD_CD", "2": "VDDIO_SDCARD"}))
    for i in range(2):
        P.append((f"C51{i}", "Device:C", "0.1uF/16V", C0402, 300, 300 + i * 20,
                  {"1": "VCC_SDCARD", "2": "GND"}))
    P.append(("C512", "Device:C", "10uF/16V",
              "Capacitor_SMD:C_0805_2012Metric", 300, 350,
              {"1": "VCC_SDCARD", "2": "GND"}))
    P.append(("C513", "Device:C", "0.1uF/6.3V", C0402, 300, 380,
              {"1": "VDDIO_SDCARD", "2": "GND"}))
    return P


def main():
    SHEETDIR.mkdir(exist_ok=True)
    root_uuid = new_uuid()
    defs = [("01-power-input", "1. DC 入力と 5V 配電 / USB 電源スイッチ", sheet01),
            ("02-pmic", "2. PMIC STPMIC25D", sheet02),
            ("03-mpu-power", "3. STM32MP255 電源ピン", sheet03),
            ("04-ddr", "4. LPDDR4 MT53E1G16D1 (16bit)", sheet04),
            ("05-mpu-io", "5. STM32MP255 I/O ポート", sheet05),
            ("06-header", "6. 拡張ヘッダ (RPi 40pin 配置互換)", sheet06),
            ("07-usb", "7. USB Type-A x2 と ESD 保護", sheet07),
            ("08-nor", "8. QSPI NOR W25Q128JVSIQ", sheet08),
            ("09-ethernet", "9. Ethernet RTL8211F(I)-CG", sheet09),
            ("10-hdmi", "10. HDMI LT8912B + TPD12S016", sheet10),
            ("11-storage", "11. ストレージ eMMC / microSD", sheet11)]
    sheets = []
    for fname, title, fn in defs:
        su = new_uuid()
        parts = fn()
        (SHEETDIR / f"{fname}.kicad_sch").write_text(
            build_sheet(parts, title, root_uuid, su), encoding="utf-8")
        sheets.append((fname, title, su))
        print(f"生成: sheets/{fname}.kicad_sch  部品 {len(parts)} 個 / "
              f"ネット {len({n for p in parts for n in p[6].values()})} 本")
    (REPO / "arm.kicad_sch").write_text(build_root(sheets, root_uuid),
                                        encoding="utf-8")
    print(f"生成: arm.kicad_sch (ルート、シート {len(sheets)} 枚)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
