# カスタムデザインルール (.kicad_dru)

プロジェクトルートの `<project>.kicad_dru` に置く。基板データと一緒に
バージョン管理される。KiCad の Board Setup > Custom Rules からも編集できるが、
テキストで書いてコミットするほうが差分が追える。

## 基本構造

```
(version 1)

(rule "ルール名"
    (constraint <種類> <値>)
    (condition "<式>")
)
```

- `constraint` — 何を制約するか（clearance, track_width, via_diameter,
  hole_size, annular_width, diff_pair_gap, length, skew, via_count,
  disallow, edge_clearance, silk_clearance, thermal_relief_gap ほか）
- `condition` — どの対象に適用するか。省略すると全体に適用される。
- 値は `(min X)` `(max X)` `(opt X)` を組み合わせる。

後に書いたルールが優先される。緩いルールを先、厳しい例外を後に書く。

## 式で使える主なもの

| 式 | 意味 |
|---|---|
| `A.NetClass == 'HV'` | ネットクラス |
| `A.NetName == '+3V3'` | ネット名 |
| `A.Type == 'Via'` | オブジェクト種別 (Track, Via, Pad, Zone, Text) |
| `A.Layer == 'F.Cu'` | レイヤ |
| `A.insideArea('HV_KEEPOUT')` | 指定名のエリア内 |
| `A.memberOfFootprint('U1')` | 特定フットプリント所属 |
| `A.intersectsCourtyard('U1')` | コートヤード干渉 |
| `A.NetClass == B.NetClass` | 2 オブジェクト間の比較 |

`A` と `B` は制約の対象になる 2 つのオブジェクト。クリアランス系は A と B の
組み合わせに対して評価される。

## 定番パターン

### 高電圧部の沿面距離

```
(rule "HV clearance"
    (constraint clearance (min 3.0mm))
    (condition "A.NetClass == 'HV' && B.NetClass != 'HV'")
)
```

規格要求の数値は、適用規格・汚損度・過電圧カテゴリで変わる。
値を決めるときは必ずユーザーに条件を確認する。推測した数値を書かない。

### 差動ペア

```
(rule "USB diff pair gap"
    (constraint diff_pair_gap (min 0.15mm) (opt 0.15mm) (max 0.2mm))
    (condition "A.NetClass == 'USB'")
)

(rule "USB diff pair skew"
    (constraint skew (max 0.1mm))
    (condition "A.NetClass == 'USB'")
)
```

### 電源ネットの最小配線幅

```
(rule "power track width"
    (constraint track_width (min 0.5mm))
    (condition "A.NetClass == 'Power'")
)
```

### 特定エリアへのビア禁止（アンテナ直下など）

```
(rule "no via under antenna"
    (constraint disallow via track zone)
    (condition "A.insideArea('ANTENNA_KEEPOUT')")
)
```

`ANTENNA_KEEPOUT` はレイアウト上にルールエリアを描き、名前を付けておく必要がある。
エリアが存在しないとルールは無言で効かないので、必ず存在確認する。

### 基板端からの距離

```
(rule "edge clearance"
    (constraint edge_clearance (min 0.5mm))
)
```

### BGA 直下だけクリアランスを緩める

```
(rule "BGA escape"
    (constraint clearance (min 0.09mm))
    (constraint track_width (min 0.09mm))
    (condition "A.intersectsCourtyard('U1')")
)
```

製造クラスの最小値を下回っていないか必ず確認する。ここを緩めた結果、
基板全体が高精度クラス扱いになってコストが跳ねることがある。

## 書いたあと必ずやること

1. `kicad-cli pcb drc --refill-zones --severity-all` を実行する。
2. ルールが**発火することを確認する**。意図的に違反する配線を一時的に作って
   検出されるか見るのが確実。構文エラーがなくても condition が
   何にもマッチしていないケースが非常に多い。
3. 既存設計に対して大量の新規違反が出た場合、ルールが厳しすぎるのか
   設計が実際に問題なのかを切り分けてから報告する。
