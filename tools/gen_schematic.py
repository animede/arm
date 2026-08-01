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


def sym_pins(lib, name):
    """{ピン番号: (x, y, 角度)} をシンボル座標系で返す。"""
    return {m.group(4): (float(m.group(1)), float(m.group(2)), int(m.group(3)))
            for m in PIN_RE.finditer(sym_block(lib, name))}


def lib_symbols_block(used):
    """lib_symbols セクション。lib_id を名前にして定義を埋め込む。"""
    out = ["\t(lib_symbols\n"]
    for lib, name in sorted(used):
        blk = sym_block(lib, name)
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
    ref, lib_id, value, fp, x, y, nets = part
    x, y = snap(x), snap(y)
    lib, name = lib_id.split(":", 1)
    pins = sym_pins(lib, name)
    o = [f'\t(symbol\n\t\t(lib_id "{lib_id}")\n\t\t(at {x} {y} 0)\n\t\t(unit 1)\n'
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
             f'\t\t\t\t\t(reference "{ref}")\n\t\t\t\t\t(unit 1)\n'
             f'\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n')

    # 各ピンの接続点にグローバルラベルを置く
    for num, net in nets.items():
        if num not in pins:
            raise KeyError(f"{ref} ({lib_id}) にピン {num} が無い。"
                           f"存在するのは {sorted(pins)}")
        px, py, pang = pins[num]
        sx, sy = round(x + px, 2), round(y - py, 2)     # 回路図は Y 反転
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
    P.append(("C1", "Device:C", "22uF/16V",
              "Capacitor_SMD:C_0805_2012Metric", x + 70, 40,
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
              "Package_SO:HVSSOP-8-1EP_3x3mm_P0.65mm_EP1.57x1.89mm_ThermalVias",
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


def main():
    SHEETDIR.mkdir(exist_ok=True)
    root_uuid = new_uuid()
    defs = [("01-power-input", "1. DC 入力と 5V 配電 / USB 電源スイッチ", sheet01)]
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
