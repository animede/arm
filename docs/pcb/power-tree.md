# 電源ツリー — STM32MP255 SBC

入力 **DC 5V**、PMIC は **STPMIC25**。

構成は ST の 2 つのリファレンスを合成したもの:

- **AN5727 Fig.1** — 5V wall adapter 構成。レギュレータ定格とパワーシーケンスの根拠
- **AN5489 Fig.24** — LPDDR4 構成。DDR 系レールの割り当ての根拠

AN5727 は DDR4 前提、AN5489 Fig.24 は 1.8V I/O 前提なので、そのままでは使えない。
**本設計は「LPDDR4 の DDR 系」+「VDD = 3.3V の I/O 系」の組み合わせ**になる。
VDD = 3.3V は AN5489 Fig.40（Gigabit Ethernet PHY connection with VDD = 3.3V）が
そのものずばりの構成なので、Ethernet 側も問題ない。

---

## 1. 入力段

```
DC 5V ─┬─ 入力保護（逆接続・過電流・ESD・サージ）── VIN ── STPMIC25
       ├─ USB 電源スイッチ ──┬── VBUS_USB1  (Type-A #1)
       │  （過電流保護付き）  └── VBUS_USB2  (Type-A #2)
       └─ HDMI_5V ── HDMI コネクタ pin 18
```

- STPMIC25 の VIN 許容は **2.8–5.5V**。5V 構成での推奨は **4.1–5.5V**（AN5727）
- **VBUS は必ず電源スイッチ経由**。USB ポートを短絡してもシステムが落ちないこと。
  フォルト出力を GPIO で拾えるようにする
- HDMI の +5V（pin 18）は規格上 **55mA** 供給が要求される。過電流保護を入れる
- 入力保護の詳細（逆接続保護の方式、ポリスイッチ定格）は
  **総消費電流が確定してから**決める → `system-spec.md` 5.2

---

## 2. STPMIC25 の割り当て

定格は AN5727 Fig.1 の記載値。

| レギュレータ | 定格 | ネット | 電圧 | 供給先 |
|---|---|---|---|---|
| BUCK1 | 0.5–1.5V / **1A** | `VDDCPU` | 0.80V（OD 0.91V） | Cortex-A35 (D1 ドメイン) |
| BUCK2 | 0.5–1.5V / **2A** | `VDDCORE` | 0.82V（LP 0.67V） | D2 デジタル全般、DSI/LVDS/CSI/COMBOPHY コア |
| BUCK3 | 0.5–1.5V / **2A** | `VDDGPU` | 0.80V（OD 0.90V） | GPU / NPU |
| BUCK4 | 1.5–4.2V / **0.5A** | `VDD` | **3.3V** | MPU 汎用 I/O ドメイン（UART/I2C/GPIO ヘッダ、RGMII） |
| BUCK5 | 1.5–4.2V / **0.5A** | `VDDA1V8` | 1.8V | VDDA18PLL1/2/3, VDDA18USB, VDDA18DDR, VDDA18ADC, VDDA18DSI |
| BUCK6 | 0.5–1.5V / **1.5A** | `VDD2_DDR` | **1.1V** | LPDDR4 の VDD2/VDDQ + MPU の VDDQDDR。**16bit 構成なので MPU 側は 325mA、メモリに 1175mA 残る** |
| BUCK7 | 1.5–4.2V / **2.5A** | `+3V3` | 3.3V | 周辺 IC（Ethernet PHY、LT8912B、NOR）+ LDO7/8 の入力 |
| LDO1 | 1.8V / **20mA** | `VDDA1V8_AON` | 1.8V | VDDA18AON（常時オン） |
| LDO2 | 0.9–4V BP / **400mA** | `VCC_EMMC` | **3.3V** | eMMC の VCC（MTFC16GAPALBH-IT は 2.7–3.6V。3.3V にすると LDO 損失も 2.9V より小さい） |
| LDO3 | 0.9–4V BP / **120mA** | `VDD1_DDR` | **1.8V** | LPDDR4 の VDD1 |
| LDO4 | 3.3V / **50mA** | `VDD3V3_USB` | 3.3V | VDD33USB, VDD33UCPD |
| LDO5 | 0.9–4V BP / **400mA** | `VDDIO_EMMC` | **1.8V** | MPU の VDDIO2 + eMMC の VCCQ。**HS200 は 1.8V 信号なので VCCQ 1.8V** |
| LDO6 | 0.9–4V BP / **400mA** | `LT8912B_1V8` | 1.8V | LT8912B（1.8V 単一電源）。**1080p60 で 160mA、使用率 40%** |
| LDO7 | 0.9–4V BP / **400mA** | `VCC_SDCARD` | 3.3V | microSD カードの VDD |
| LDO8 | 0.9–4V BP / **150mA** | `VDDIO_SDCARD` | 3.3V ⇄ 1.8V 動的 | VDDIO1（SDMMC1 の I/O） |
| REFDDR | VOUT6 / 2 | — | — | **未使用（open）**。LPDDR4 では不要 |

### DDR 系が DDR4 と違う点

AN5727 は DDR4 前提なので、**そのまま流用すると 3 個のレギュレータを無駄にする。**

| レール | DDR4（AN5727） | **LPDDR4（本設計）** |
|---|---|---|
| VDD_DDR | BUCK6 → 1.2V | **BUCK6 → 1.1V**（`VDD2_DDR`、VDD2/VDDQ 兼用） |
| VDD1 | — | **LDO3 → 1.8V**（LPDDR4 固有） |
| VTT_DDR | LDO3 → 0.6V（sink-source 終端） | **不要**（LPDDR4 は終端しない） |
| VPP_DDR | LDO5 → 2.5V | **不要** |
| VREF_DDR | REFDDR → 0.6V | **不要**（REFDDR は open、MPU の DDR_VREF も未接続） |

MPU の `VDDQDDR` は DDR 種別で許容範囲が変わる（AN5489 4.x）:

- DDR3L: 1.283–1.45V（1.35V typ）
- DDR4: 1.14–1.26V（1.2V typ）
- **LPDDR4: 1.06–1.17V（1.1V typ）** ← 本設計

### I/O ドメインの割り当て

MPU の `VDD` は 1.8V か 3.3V の二択（AN5489 4.x）。**本設計は 3.3V。**
`VDDIO1`〜`VDDIO4` は 1.8V / 3.0V / 3.3V から個別に選べ、個別にシャットダウンできる。

| ピン | ネット | 電圧 | 用途 |
|---|---|---|---|
| `VDD` | `VDD` | **3.3V** | 汎用 I/O 全般。**UART × 2 / I2C × 2 / GPIO × 8 のヘッダはここ**。RGMII もここ |
| `VDDIO1` | `VDDIO_SDCARD` | 3.3V ⇄ 1.8V 動的 | SDMMC1（microSD、**PE2/PE3/PE4 ほか**）。UHS-I で 1.8V に切り替える |
| `VDDIO2` | `VDDIO_EMMC` | **1.8V**（LDO5） | SDMMC2（eMMC、**PE6〜PE15**）。**HS200 は 1.8V 信号なので 1.8V 固定** |
| `VDDIO3` | `+3V3` | **3.3V**（BUCK7 から直結） | OCTOSPIM_P1（NOR Flash、**PD0〜PD11**）。3.3V 品の NOR を使う |
| `VDDIO4` | — | — | OCTOSPIM_P2（**PB0〜PB11**）。**未使用 → シャットダウン** |

ピンとドメインの対応はデータシート **Table 6**（ブート ROM デフォルトピン、IO supply domain 列）で確認済み。

> **罠: ポート B はドメインが割れている。** `PB0〜PB11` は **VDDIO4**、`PB13 / PB14` は **VDD**。
> VDDIO4 をシャットダウンする本設計では **PB0〜PB11 に電源が来ない**。
> 「ポート B が空いているから使おう」とすると動かない。

> **排他関係（Table 6 脚注）:** FMC と SDMMC2 はピンを共有するため同時に使えない。
> 本設計は SDMMC2（eMMC）を使うので **FMC は使用不可**。
> また FMC 16bit と OCTOSPIM_P2 も排他。

**GPIO ヘッダにレベルシフタは不要。** VDD = 3.3V なので MPU から直接 3.3V が出る。

> **注意（AN5489 / ST コミュニティ）:** VDDIO1–4 を 3.0V/3.3V で使うか 1.8V で使うかは
> レジスタ設定と制御シーケンスの遵守が前提。**VDD = 3.3V なのに 1.8V モードを有効にすると I/O が壊れる。**
> ハードで電圧を決めたら、ブートローダ側の設定と必ず突き合わせること。

---

## 3. 周辺 IC の電源

| 部品 | レール | 備考 |
|---|---|---|
| RTL8211F(I)-CG | `+3V3` → DVDD_RG(28), AVDD3V3(11,40), DVDD3V3(29) | 1.0V 系（AVDD10, DVDD10）は **PHY 内蔵 REG_OUT(30) から自給**。外部レギュレータ不要 |
| RTL8211F 水晶 | — | 25MHz。RCC から 25MHz を出せるなら水晶を省ける（AN5489 Fig.40） |
| LT8912B | `LT8912B_1V8`（LDO6） | **1.8V 単一電源**（Product Brief R1.3）。**1080p60 で 160mA**（Toradex DSI-HDMI アダプタ実測値）。QFN64 のサーマルパッドを GND へ |
| **TPD12S016**（HDMI コンパニオン） | VCCA = `+3V3`（1.1–3.6V 対応）<br/>VCC5V = 入力 5V（4.5–5.5V） | **DDC/HPD/CEC のレベル変換 + TMDS の ESD 保護 + HDMI 5V の 55mA 電流制限**を 1 個で賄う |
| eMMC（MTFC16GAPALBH-IT） | VCC = `VCC_EMMC`（LDO2, 3.3V）<br/>VCCQ = `VDDIO_EMMC`（LDO5, 1.8V） | **HS200** read で ICC 80mA / ICCQ 110mA |
| QSPI NOR | `+3V3`（VDDIO3 と同電位） | 3.3V 品を選ぶ |
| eMMC | `VCC_EMMC`（LDO2）+ `VDDIO_EMMC`（VCCQ） | VCC と VCCQ は別レール |
| microSD | `VCC_SDCARD`（LDO7）+ `VDDIO_SDCARD`（LDO8） | カード挿抜があるので **VCC 側はソフトで落とせること** |
| QSPI/OSPI NOR | `VDDIO_NOR` | 品種で 1.8V / 3.3V |
| USB Type-A × 2 | `VBUS_USB1` / `VBUS_USB2` | 入力 5V から電源スイッチ経由 |

---

## 4. パワーシーケンスと制御

PMIC と MPU の間は I2C + サイドバンド信号で結ぶ（AN5727 / AN5489 Fig.24）。**配線を忘れやすい。**

| MPU 側 | PMIC 側 | 役割 |
|---|---|---|
| I2C7_SDA / I2C7_SCL | SDA / SCL | レギュレータ制御。**1.5k プルアップ** |
| `PWR_ON` | PWRCTRL1 | D2 ドメイン（VDDCORE / 1V8 / 3V3）の制御 |
| `PWR_CPU_ON` | PWRCTRL2 | D1 ドメイン（VDDCPU）の制御 |
| `NRSTC1MS` | PWRCTRL3 | — |
| `NRST` | RST_N | **0Ω を挟む**（RMA 手順で外す。AN5727） |
| `PA0 (PWR_WKUP1)` | — | ウェイクアップ |
| `PWR_LP` | — | 未使用なら **10k でプルして open** |
| `PDR_ON` | — | **`VDDA1V8_AON` へ直結**（AN5489 Fig.24 注記 1） |

電源投入時に PMIC が自動で立ち上げるのは **VDDCPU / VDDCORE / VDD / 1V8 / 3V3 と、
ブートに要る VCC_eMMC・VDD3V3_USB** まで。
**DDR 系（BUCK6 / LDO3）と VDDGPU（BUCK3）は自動起動しない。**
ブートローダが I2C コマンドで順次投入する。

---

## 5. デカップリング

- STM32MP255 のデカップリングは **AN5489 のデカップリングスキームに従う**（ハウスルール 7）。
  ここを自己流にしない
- STPMIC25 の外付け部品定数は **STPMIC25 データシートの推奨値**に従う
- 全てのバイパスコンデンサは **GND / 電源パッドをソリッド接続**にし、
  パッドから **1.0mm 以内**にビアを打つ（ハウスルール 3・衝突 2）
- 電解コンデンサは使わない。MLCC または POSCAP（ハウスルール 10）。
  **MLCC の DC バイアス特性**に注意。5V 系に 10V 品を使うと実効容量が数分の一になる

---

## 6. 未確定

`system-spec.md` 5.2 と同じ。ここに再掲する:

- ~~**5V 入力の総電流**~~ — **決着済み。`docs/pcb/power-budget.md`。確定分 7.4W = 5V×1.48A、5V/3A 推奨**
- ~~**LT8912B の消費電流**~~ — **決着済み。1080p60 で 160mA、LDO6（400mA）に対し 40%**
- ~~**eMMC の VCC / VDDIO_EMMC**~~ — **決着済み。VCC = 3.3V（LDO2）、VCCQ = 1.8V（LDO5）**
- ~~**VDDIO_NOR**~~ — **決着済み。3.3V 品を使い VDDIO3 は BUCK7 の `+3V3` に直結**
- **LDO3 の 120mA が LPDDR4 の VDD1 に足りるか** — 選定した LPDDR4 の IDD 仕様と突き合わせる。
  AN5489 Fig.24 が同じ構成を採っているので大枠は問題ないはずだが、部品確定後に確認する
- **VBAT の扱い** — バックアップ電池を付けるか。付けないなら VDD に接続（AN5489 推奨）
