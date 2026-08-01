# システム仕様 — STM32MP255 SBC

シングルボードコンピュータ。要求 I/O は LAN / HDMI / USB2 × 2 / UART × 2 / I2C × 2 / GPIO × 8。

出典はすべて ST の公式ドキュメント。推測で埋めた値はない。
未確定の項目は「要確定」節に集約してある。**そこが埋まるまで回路図を起こさない。**

---

## 1. 確定仕様

| 項目 | 型番 / 内容 | 根拠 |
|---|---|---|
| SoC | **STM32MP255DAJ3**<br/>TFBGA361 16×16mm / 0.8mm ピッチ / 361 ボール<br/>Dual Cortex-A35 **1.5GHz** + Cortex-M33、3D GPU/NPU **900MHz**、TJ -40〜+125℃ | DS14285 Rev 5 発注情報 |
| DRAM | **Micron MT53E1G16D1**<br/>LPDDR4 16Gb = **2GB**、**x16（16bit）**、200-ball single-channel single-rank FBGA | DS14285 Table 3 |
| eMMC | **Micron MTFC16GAPALBH-IT**<br/>16GB、eMMC 5.1、**HS200**（MP25 は HS400 非対応）、153-ball TFBGA 11.5×13×1.1mm<br/>VCC 3.3V / VCCQ 1.8V、**-40〜+85℃** | Micron e.MMC (Industrial) Rev. C |
| microSD | プッシュプッシュ + カード検出スイッチのソケット（SDMMC1、UHS-I、VDDIO1 で 3.3V ⇄ 1.8V 動的切替）<br/>ESD 保護に **TI TPD6E05U06**（6ch、0.47pF） | — |
| QSPI NOR | **Winbond W25Q128JVSIQ**<br/>128Mbit (16MB)、2.7–3.6V、**133MHz** Quad SPI、SOIC-8、**-40〜+85℃** | W25Q128JV データシート |
| HDMI コンパニオン | **TI TPD12S016**<br/>DDC/HPD/CEC のレベル変換 + TMDS の ESD 保護 + 5V の 55mA 電流制限 | SLLSE96F |
| LAN | **1000BASE-T**、RGMII PHY = **RTL8211F(I)-CG**、マグネティクス内蔵 RJ45 | AN5489 Fig.40 |
| HDMI | **Lontium LT8912B**（MIPI DSI → HDMI 1.4）<br/>QFN64 7.5×7.5mm、**1.8V 単一電源**、-40〜+85℃ | LT8912B Product Brief R1.3 |
| USB | **USB2 Type-A × 2**（USB2H = HS Host、USB3DR = USB2 Host 構成） | AN5489 |
| USB 電源スイッチ | **TI TPS2052B**（2ch、500mA/ch、IOS 1.3A max、EN アクティブハイ）DGN または DRB | SLVS514P |
| PCIe | **未使用**（COMBOPHY は空き。将来転用可） | — |
| UART / I2C / GPIO | 2.54mm ヘッダに **3.3V** レベルで引き出し | AN5489 8.5 |
| 電源入力 | **DC 5V / 4A（20W）**（STPMIC25 の 5V wall adapter 構成）<br/>**Type-C 不可**（下記） | AN5727 / `power-budget.md` |
| 拡張ヘッダ | **Raspberry Pi 40 ピン配置互換**（電気的のみ、機構 HAT 互換なし）<br/>GPIO は 8 本実装、SPI0 / ID EEPROM は NC | `pin-assignment.md` 10 章 |
| PMIC | **STPMIC25D**（BUCK4 既定 3.3V。B は 1.8V 既定で使用不可） | AN5727 / AN5489 Fig.24 |
| 層構成 | 4 層（`docs/pcb/stackup.md`）。**361 ボール BGA のファンアウト次第で 6 層に上げる可能性が高い** | ハウスルール 18 |
| 基板の動作温度 | **-40〜+85℃**（**LT8912B が律速**。SoC 単体は TJ +125℃ まで） | 各部品 |

### パッケージ選定が DDR 幅を決めている

データシート Table 3 より、**LPDDR4 の 32bit モードは VFBGA424 / TFBGA436 でしか使えない。**
TFBGA361（AJ）と VFBGA361（AL）は **16bit のみ、最大 2GB**。

TFBGA361（AJ、0.8mm ピッチ）を選んだ結果:

- LPDDR4 は **16bit / 2GB**。帯域 4.8 GB/s（32bit なら 9.6 GB/s）
- **DQ が 16 本、DQS が 2 ペア。** 等長グループが半分になり配線が大幅に楽
- DDR 系の消費電流が下がった（IVDDQDDR write max 545mA → **325mA**、BUCK6 使用率 36%→22%）
- 0.5mm ピッチ品（AK / AL）は**ハウスルール 5（面実装パッドにビアを打たない）と正面衝突**するため除外した

### USB の構成についての注意

STM32MP25 の USB は **USB2H（Host 専用・USB2 のみ）** と **USB3DR（Dual-Role）** の 2 ポート。
SuperSpeed の COMBOPHY は 1 レーンしかなく USB3DR と PCIe で排他共有される。

本設計では **USB3DR を USB 2.0 Host モードで使う**ため、
COMBOPHY は未使用のまま残る。結果として:

- SuperSpeed 差動配線が一切発生しない（配線難度が大きく下がる）
- Type-A 2 ポートはどちらも 480Mbps 上限
- 将来 PCIe（M.2 等）を追加する余地が構造的に残る

### HDMI についての注意

**STM32MP25 に HDMI トランスミッタは内蔵されていない。**
表示系は LTDC（24bit パラレル RGB）/ MIPI DSI / LVDS の 3 つのみ。
HDMI 出力は **DSI → HDMI ブリッジ IC が必須**で、LT8912B をそこに置く。

### LT8912B の制約（プロダクトブリーフ Rev 1.3 で判明）

**回路と機能に直接効く。設計前に必ず確認すること。**

1. **DDC を内蔵していない。**
   ブリーフに「**No DDC and HDCP support for LT8912B**」と明記されている。
   EDID を読むには **HDMI コネクタの DDC（SCL/SDA）を MPU の I2C に直結する**必要がある。
   HDMI の DDC は +5V 系でプルアップされるため、**3.3V の MPU I2C との間にレベル変換が要る**。
   これを見落とすと「モニタの解像度が読めない」基板になる。

   > **→ TPD12S016 で解決した。** 下記「HDMI コンパニオン IC」参照。

2. **HDCP 非対応。** 保護コンテンツの再生ができない。用途上問題ないか確認する

3. **DSI は連続クロックモードのみ。**（"Only Continuous clock mode supported"）
   デバイスツリー側で non-continuous clock を有効にしてはいけない

4. **1.8V 単一電源、1080p60 で 160mA。**
   ブリーフに電流の記載はなく、フルデータシートは Lontium との NDA が必要だったが、
   **LT8912B を採用した市販アダプタ（Toradex Colibri iMX8X DSI to HDMI Adapter）の
   データシート 4.2 から実測値を取得した**（1080p60 ~160mA / 720p60 ~120mA / 480p60 ~90mA）。
   **LDO6（400mA）に対し使用率 40% で足りる。**

4a. **HDMI の HPD（Hot Plug Detect）を GPIO に引く必要がある。**
   同アダプタの構成図（Fig.1）は HDMI コネクタの HPD を GPIO へ配線している。
   **HPD は HDMI 側が 5V 系**なので、DDC と同様に**レベル変換または分圧**が要る。
   これを忘れるとモニタの抜き差しを検出できない

5. **動作温度 -40〜+85℃。** SoC（TJ +125℃）より狭く、**この基板の動作温度上限を決めている**

6. **HDMI 1.4 / 1080p60 8bit まで。** それ以上の解像度は出ない

7. パッケージは **QFN64 7.5×7.5mm**。QFN なのでサーマルパッドを GND に落とす（ハウスルール 14）

> **DDC と NDA が許容できない場合の代替**: ADI **ADV7535**（DSI→HDMI）は
> データシートが公開されており DDC も内蔵する。ただし LT8912B より高価で、
> ST/Digi の MP25 リファレンス実績は LT8912B 側にある。

### ストレージ

#### QSPI NOR は「ブート ROM が読めること」が最優先の要件

ST コミュニティによれば、STM32MP2 のブート ROM は OCTOSPI をこう使う:

> 電源投入時、ROM コードは OCTOSPI を **Legacy SPI モード・32MHz** で初期化し、
> その後 **QUADSPI の 1-1-4（QREAD）モード・133MHz** に切り替えてブートローダを読む。

したがって NOR は **(a) 素の SPI リード、(b) 1-1-4 Quad Read（0x6B）を 133MHz** の両方に
対応している必要がある。

**Winbond W25Q128JVSIQ** はこれを満たす:

| 項目 | 値 |
|---|---|
| 容量 | 128Mbit = **16MB**（TF-A + FIP には十分すぎる） |
| 電源 | 2.7–3.6V → **VDDIO3 = `+3V3` に直結** |
| 最大クロック | **133MHz** ← ブート ROM の QREAD クロックと一致 |
| モード | Single / Dual / **Quad SPI**、QPI、DTR |
| 消去単位 | 4KB セクタ / 32KB・64KB ブロック |
| 温度 | **-40〜+85℃** |
| パッケージ | SOIC-8 |

> **参考: ST の STM32MP257F-EV1 は Macronix MX66L5xx（512Mbit = 64MB）を載せている。**
> 本設計の 16MB はブートローダ専用なので十分。**容量を増やすなら同系列の上位品で足りる**。
>
> SOIC-8 は面積を食う。**WSON-8 品に変えると小型化できる**が、
> パッケージ型番と footprint を確認すること。

#### microSD

- **プッシュプッシュ方式 + カード検出（CD）スイッチ**。CD は GPIO に引く
- **ESD 保護が必須**（ユーザーが触るコネクタ）。**TI TPD6E05U06**（6ch = CLK/CMD/D0-D3、
  **I/O 容量 0.47pF**、6Gbps 対応）を推奨。UHS-I の SDR104（208MHz）でも容量が効かない
  - 代替: ST **EMIF06-MSD03F3**（EMI フィルタ + ESD、SD 3.0 UHS-I 向け）。
    EMI 対策も欲しい場合。ただしフィルタの分だけ容量が増える
- **外部レベルシフタは不要。** UHS-I の電圧切替は `VDDIO_SDCARD`（LDO8）を
  3.3V ⇄ 1.8V に振ることで行う。SDMMC1 の DIR ピン（PD8〜PD11）は使わない
- **カード電源はソフトで落とせること。** `VCC_SDCARD` は LDO7 なので PMIC の I2C で制御できる
- ソケットの具体型番は機構要求（実装高さ、挿入方向、基板端からの位置）で決まるため未定

### HDMI コンパニオン IC — TPD12S016

**LT8912B の弱点（DDC 非対応・HPD・5V 保護）を 1 個で全部埋める。**

出典: TI **TPD12S016** データシート **SLLSE96F**

| 機能 | 内容 | 解決した課題 |
|---|---|---|
| **DDC レベル変換** | 自動方向検知の双方向 I2C レベルシフタ。**750pF の長い HDMI ケーブルを駆動できる one-shot 回路つき** | LT8912B の DDC 非対応 |
| **HPD レベル変換** | HPD_B に**グリッチフィルタ内蔵**（コネクタ挿抜のバウンス対策） | HPD の 5V→3.3V 変換 |
| **HDMI 5V 出力** | **55mA 電流制限つきロードスイッチ**。逆電流ブロックあり | HDMI 規格の 55mA 供給 + 過電流保護 |
| **ESD 保護** | **TMDS 4 差動ペア（8ch）+ 計 12ch**。差動容量マッチング 0.05pF、IEC 61000-4-2 **±8kV 接触** | HDMI コネクタの ESD |
| プルアップ/ダウン | **HDMI 規格どおりの値を内蔵** | 外付け抵抗が不要 |
| CEC | CEC_B は内部 3.3V にプルアップ | CEC を使う場合 |

- **「外付け部品なしで HDMI コンプライアンステストに適合する」**とデータシートが明記
- VCCA（システム側）**1.1〜3.6V** → 本設計の 3.3V で動く。VCC5V は 4.5〜5.5V
- **HDMI 1.4 のデータレート対応** — LT8912B の 1080p60 と整合
- パッケージ: **RKT（24ピン UQFN、4.00 × 2.00mm）** または PW（24-TSSOP、7.80 × 6.40mm）。
  **面積優先なら RKT。** TMDS のピン容量は PW 1.0pF / RKT 1.2pF で、1080p60 ならどちらでも問題ない
- **制御に GPIO が 2 本要る**: `CT_HPD`（5V_OUT と HPD を有効化。リンク確立前に効かせる）と
  `LS_OE`（レベルシフタの出力イネーブル）

**これにより「HDMI +5V に過電流保護を入れる」「DDC のレベル変換」「HPD の処理」
「HDMI コネクタの ESD 保護」が 1 個に集約された。**

---

## 2. ブロック図

```mermaid
flowchart LR
    PWR["DC 5V 入力<br/>(コネクタ + 保護)"] --> PMIC["STPMIC25<br/>PMIC"]
    PWR --> USBPWR["USB 電源スイッチ<br/>(過電流保護)"]
    PWR --> HDMI5V["HDMI +5V<br/>(pin 18)"]

    PMIC -->|"I2C7 + PWR_ON<br/>PWR_CPU_ON / NRSTC1MS"| MPU
    PMIC -->|"各電源レール"| MPU["STM32MP255<br/>Dual A35 + M33<br/>GPU / NPU"]

    MPU <-->|"LPDDR4 16bit<br/>1ch x 16bit"| DRAM["MT53E1G16D1<br/>LPDDR4 2GB x16"]
    MPU -->|"SDMMC2 HS200"| EMMC["eMMC"]
    MPU <-->|"SDMMC1 UHS-I"| SD["microSD スロット"]
    MPU -->|"OCTOSPI"| NOR["QSPI/OSPI NOR<br/>ブートローダ保険"]

    MPU -->|"MIPI DSI 4 lane<br/>連続クロックモード"| LT["LT8912B<br/>DSI → HDMI<br/>1.8V 単一電源"]
    LT -->|"TMDS 3 pair + CLK"| HDMICON["HDMI Type-A<br/>コネクタ"]
    MPU <-->|"I2C (EDID 読み出し)"| LVLSFT["レベル変換<br/>3.3V ⇄ 5V"]
    LVLSFT <-->|"DDC SCL/SDA"| HDMICON
    HDMI5V --> HDMICON

    MPU -->|"RGMII + MDIO<br/>22Ω 直列"| PHY["RTL8211F(I)-CG<br/>10/100/1000M PHY"]
    PHY -->|"MDI 4 pair"| RJ45["RJ45<br/>マグネティクス内蔵"]

    MPU -->|"USB2H (HS)"| UA1["Type-A #1"]
    MPU -->|"USB3DR (HS モード)"| UA2["Type-A #2"]
    USBPWR --> UA1
    USBPWR --> UA2

    MPU -->|"UART x2 / I2C x2 / GPIO x8<br/>3.3V"| HDR["拡張ヘッダ 2.54mm"]
    MPU -->|"SWD/JTAG + コンソール"| DBG["デバッグ<br/>(要確定)"]
```

---

## 3. 電源

`docs/pcb/power-tree.md` を参照。電流の宣言は `docs/pcb/net-currents.csv`。

要点だけ:

- 入力 5V は **STPMIC25 の VIN**（5V 構成の推奨範囲 4.1–5.5V、デバイス許容 2.8–5.5V）
- **USB の VBUS と HDMI の +5V は入力 5V から直接取る**。昇圧回路は不要
- VBUS は **TPS2052B**（2ch USB 電源スイッチ）を経由させる。ポート短絡でシステムが落ちないこと。
  **配線幅は 500mA ではなく短絡時の IOS 最大 1.3A で設計する**（`power-budget.md` 7 章）
- 消費電力の見積もりと AC アダプタ定格は `docs/pcb/power-budget.md`。**5V / 4A（20W）**。
  総計 約 2.9A（確定分 1.48A + 未確定分 0.7A + 拡張ヘッダ枠 0.69A）に対し余裕 28%
- LPDDR4 は **VDD2/VDDQ = 1.1V（BUCK6）+ VDD1 = 1.8V（LDO3）** の 2 系統。
  DDR4 と違い **VTT 終端・VPP・VREFCA は不要**（REFDDR は open のまま）

---

## 4. レイアウト上の主要な制約

`docs/pcb/layout-rules.md` に対する、この基板固有の適用。

### 4.1 LPDDR4（ハウスルール 12）

**16bit 構成なので、32bit の半分の規模で済む。** 1 チャネル（DQ 16 本 + DQS 2 ペア）のみ。

- 特性インピーダンス **55Ω シングルエンド / 100Ω 差動**（AN5489 Fig.26）
- CLK（CK_t/CK_c）と DQS（DQS_t/DQS_c）は差動ペア。ハウスルール 11 が効く
- 等長グループ（ネットクラス）は 3 つに切る:
  - `DDR_CA`（CA[5:0], CS, CKE, CLK）
  - `DDR_DQ_BYTE0`（DQ[7:0] + DQS0 + DMI0）
  - `DDR_DQ_BYTE1`（DQ[15:8] + DQS1 + DMI1）
- **グループをまたいだ等長は不要**（ハウスルール 12）
- **バイト内のビットスワップは可**（AN5489 Fig.26 に "bits swap allowed" と明記）。
  配線を楽にするため積極的に使う。バイトをまたぐスワップは不可
- `DDR_ZQ` — VSS 間に **240Ω 1%**。LPDDR4 部品側の ZQ 抵抗と**共用しない**（別々に 240Ω）
- MPU の `DDR_VREF` は **未接続**のまま

### 4.2 RGMII（ハウスルール 13 の例外）

AN5489 Fig.40 は RGMII 全線と MDC/MDIO に **22Ω の直列抵抗**を指定している。

**ハウスルール 13 の既定値 33Ω ではなく 22Ω を使う。**
ハウスルール 7（指定部品はデータシートの推奨に従う）が 13 に優先する。

- 抵抗は**出力ドライバ側のピアの近く**に置く（Fig.40 の注記）
- GTX_CLK / RX_CLK は 125MHz。等長とスキューの管理対象
- RTL8211F のストラップピン（PHY_AD[2:0], RXDLY, TXDLY, PLLOFF, CFG_LDO[1:0], CFG_EXT）は
  LED と兼用。**4.7k のプルアップ/プルダウンで確定させる**。LED の 510Ω と干渉しないこと
- ~~MDI 4 ペアに ESD 保護~~ → **入れない（決定済み）**。`schematic-design.md` 4.4

### 4.3 高速信号の層割り当て

4 層では L1 の基準面のみが連続 GND（`docs/pcb/stackup.md`）。したがって:

- **LPDDR4 / RGMII / DSI / TMDS / USB2 の差動は原則 L1 に配線する**
- L4 に落とす場合は L3 の電源分割をまたがないこと
- L1↔L4 の貫通が必要なら近傍にステッチングコンデンサ（0.1uF）

LPDDR4 の BGA ファンアウトが 4 層で抜けない場合は 6 層へ（ハウスルール 18）。
**判断は配置を煮詰めた後**に行い、理由をここに記録する。

### 4.4 コネクタと機構

RJ45 / HDMI / USB Type-A × 2 / DC ジャック / microSD は全て**表面（F）**に配置（ハウスルール 6）。

**外形は 95 × 70mm、筐体なし（むき出し運用）。** 詳細は `docs/pcb/placement.md`。
筐体がないため、**コネクタ挿抜の応力を 4 隅の取付穴で受ける**設計とし、
**挿抜部の近くに MLCC を置かない**（`parts.md` の規約）。

---

## 5. 要確定

**回路図に入る前に埋める。推測で埋めない（CLAUDE.md）。**

### 5.1 部品

| 項目 | 内容 |
|---|---|
| ~~STM32MP255 の型番~~ | **決着済み: STM32MP255DAJ3**（TFBGA361 0.8mm、1.5GHz/900MHz、TJ -40〜+125℃） |
| ~~LPDDR4 の型番~~ | **決着済み: Micron MT53E1G16D1**（16Gb=2GB、x16、200-ball）。**発注可能な完全型番（速度グレード・温度グレード）の確定は残る** |
| ~~eMMC~~ | **決着済み: Micron MTFC16GAPALBH-IT**（16GB、**HS200**、VCC 3.3V / VCCQ 1.8V、-40〜+85℃）。**153-ball は JEDEC 標準footprint なので、容量変更は基板改版なしで可能** |
| ~~QSPI/OSPI NOR~~ | **決着済み: Winbond W25Q128JVSIQ**（16MB / 3.3V / 133MHz Quad / SOIC-8 / -40〜+85℃）。ブート ROM の QREAD 133MHz と整合 |
| microSD ソケット | 型番未定（プッシュプッシュ + CD、機構要求次第）。ESD は **TPD6E05U06** |
| ~~LT8912B~~ | **決着済み**（1.8V 単一、1080p60 で 160mA）。DDC/HPD は **TPD12S016** で解決 |
| DC 入力コネクタ | **バレルジャック または ターミナルブロック。** **USB Type-C は使用不可** — USB-C / PD の固定 PDO は 5V で 3A が上限で、5V/4A は標準プロファイルに存在しない |
| ~~HDMI DDC のレベル変換~~ | **決着済み: TI TPD12S016**。DDC/HPD/CEC のレベル変換、TMDS の ESD 保護、5V の 55mA 電流制限を 1 個で賄う |

### 5.2 電源

| 項目 | 内容 |
|---|---|
| ~~5V 入力の総電流~~ | **決着済み: 5V / 4A（20W）。** 総計 約 2.9A。拡張ヘッダに 5V 500mA / 3V3 250mA の枠を確保した結果（`power-budget.md` 6.1） |
| eMMC の VCC | LDO2 を 2.9V（AN5489 Fig.24）にするか 3.3V にするか。eMMC 型番次第 |
| VDDIO2（eMMC IO） | **決着済み: 1.8V 固定。** MP25 は HS400 非対応で HS200 が上限、HS200 は 1.8V 信号 |
| VDDIO3/4（OCTOSPI IO） | NOR の品種に合わせて 1.8V か 3.3V |
| バックアップ電池 | VBAT に電池を付けるか、VDD に落とすか（付けないなら VDD 接続を推奨、AN5489） |

### 5.3 I/O の割り当て

**ボールレベルの割り当てと BGA フロアプランは `docs/pcb/pin-assignment.md` にまとめた。**

| 項目 | 内容 |
|---|---|
| ~~ETH のポート~~ | **決着済み: ETH1。** RGMII 14 本が行 P〜W × 列 7〜11 に完全集中する。ETH2 は RXD0 だけが BGA 反対側（G5）に飛び、USB3DR とも兼用で不利 |
| ~~UART × 2~~ | **決着済み: UART5（コンソール、PA0/PB15）+ USART6（汎用、PF5/PF4）。** どちらもブート ROM 対応なので、**同じヘッダで STM32CubeProgrammer のシリアル書き込みができる** |
| ~~I/O 電源ドメイン~~ | **決着済み（Table 6）。** VDDIO1=SDMMC1 / VDDIO2=SDMMC2 / VDDIO3=OCTOSPIM_P1 / VDDIO4=OCTOSPIM_P2（未使用）。ヘッダの UART/I2C/GPIO は **VDD（3.3V）** で正しい。**ただし PB0〜PB11 は VDDIO4 なので使用不可** |
| デバッグ | SWD / JTAG を出すか。コンソールを USB シリアル変換で出すか、ピンヘッダ直出しか |
| ヘッダのピン配置 | Raspberry Pi 40 ピン互換にするか独自か。GPIO 8 本の機能（PWM/割り込み等）の要否 |
| STM32CubeMX での検証 | AF 番号の整合とピン衝突の網羅チェック。**回路図を起こす前に必ず通す** |

### 5.4 機構

| 項目 | 内容 |
|---|---|
| ~~基板外形~~ | **決着済み: 95 × 70mm、筐体なし**（`placement.md`）。100×100mm の試作料金枠に収めた |
| ~~取付穴~~ | **決着済み: 4 隅 M3（φ3.2mm）**。コネクタ挿抜の応力をここで受ける |
| ~~コネクタ位置~~ | **決着済み**（`placement.md` 3 章）。上辺=HDMI/microSD、左辺=ヘッダ、下辺=RJ45/USB/DC、**右辺は DDR 用に空ける** |
| **USB D+/D- の ESD 保護** | **要追加。** 筐体なしで人が直接触るため。USBLC6-2SC6 等をポートごとに 1 個 |
| DC 入力のサージ・逆接続保護 | 方式が未確定 |
| ~~動作温度範囲~~ | **決着済み: -40〜+85℃。** STM32MP255 は温度グレードが `3`（TJ -40〜+125℃）の 1 種類しかなく選択肢がない。基板としての上限は **LT8912B の +85℃ が律速**。他部品も -40〜+85℃ 品で揃える |
| ヒートシンク | SoC 上に載せる前提で電力を見積もっている（`power-budget.md`）。形状と固定方法 |

---

## 参照ドキュメント

- AN5489 — Getting started with STM32MP23/25xx MPUs hardware development
  （電源ドメイン定義 4.x、LPDDR4 接続例 8.7 / Fig.26、PMIC 電源例 8.5.2 / Fig.24、
  Gigabit Ethernet 接続例 8.15.2 / Fig.40）
- AN5727 Rev 3 — How to use STPMIC25 to develop a wall adapter powered application on STM32MP25 MPUs
  （5V 入力の電源ツリー、レギュレータ定格、パワーシーケンス）
- **STM32MP255 データシート DS14285 Rev 5** — Table 1/3（パッケージ別の差異、**DDR 幅の制約**）、
  Table 22〜27（Run mode 消費電流）、LPDDR4 16bit の DDR PHY 電流、6.3.5.1（測定条件）、
  8 章（発注情報、温度グレード）
- STPMIC25 データシート（入力範囲 2.8–5.5V、各レギュレータ定格）
- **RTL8211F(I)/RTL8211FD(I) データシート Rev 1.1** — 9.1.4 効率測定（ギガビット時 101mA @3.3V）、
  ストラップピン、10.x 特性
- **TI TPS20xxB データシート SLVS514P**（2024年8月改訂）— IOS、EN/OC 極性、熱抵抗、推奨回路
- **Lontium LT8912B Product Brief Rev 1.3** — 1.8V 単一電源、QFN64 7.5×7.5mm、-40〜+85℃、
  **DDC/HDCP 非対応**、DSI 連続クロックモードのみ、HDMI 1.4 1080p60 8bit まで
