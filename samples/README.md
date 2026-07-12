# サンプル

変換手法の比較評価に使うサンプル集(design.md §11)。実物の神Excel は機密を
含むためリポジトリには置かず、典型パターンを再現した**合成サンプル**を使う。
実物での評価はローカル環境で別管理とする。

## 生成

`input.xlsx` は `_generators/` のスクリプトから決定的に生成する:

```
uv run python samples/_generators/generate_all.py
```

openpyxl はそのままでは保存のたびに docProps/core.xml の created/modified や
zip エントリのタイムスタンプに現在時刻を書き込み非決定的になるため、
`_generators/common.py` の `new_workbook()` / `normalize_xlsx()` で固定日時
(2026-01-01T00:00:00Z)に正規化している。2回連続実行してもバイト同一になる
ことは `tests/test_sample_generation.py` で回帰的に確認する。

## サンプル一覧

| 名前 | パターン | 検証している神Excel手法 |
|---|---|---|
| application-form | 帳票/申請書 | ラベル:値フォーム、罫線記入欄(空セル)、全角スペースインデント |
| procedure-manual | 手順書 | 見出し階層(フォント/塗り)、多段インデント、セル内改行、テキストボックス |
| design-doc | 設計書 | 折り返し段落、結合ヘッダを持つ実表 |
| mixed-layout | 表混在 | 混在インデント(全角+半角)、行中タブ疑似表、実表、不可視要素 |
| embedded-image | 画像添付文書 | 貼付画像(`xdr:pic`)2枚、alt テキスト有り/無し |

## expected.md の規約(暫定)

expected.md は正解の**暫定的な正準形**である。構造一致度の評価には許容幅を
定義する(design.md §11)ため、ここでの選択が唯一解ではない。

- ラベル:値フォーム → `**ラベル**: 値` の段落(GFM 表はヘッダ行を強制するため)
- 結合セルを含む表 → HTML テーブル(design.md §9)。結合のない格子表のみ GFM 表
- テキストボックス → blockquote
- 見出し → フォントサイズ・太字・塗りから推定した ATX 見出し
- 不可視要素(非表示行・白文字・非表示シート)→ **出力に含めない**(design.md §6)
- 貼付画像(`xdr:pic`)→ expected.md は `--assets-dir` **省略時**(標準のパイプ
  `xlsx2ir | ir2doc-rule | doc2md`、CLAUDE.md のコマンド例と同じ)の出力を
  正準形とする。画像の `path` は書き出されないため、劣化形の代替テキスト段落
  `[画像: alt]`(alt が空なら図形名 `name`)を使う(design.md §9)。
  `xlsx2ir --assets-dir DIR` / `xdd-eval --assets-dir DIR` を指定した場合は
  代わりに `![alt](DIR/img-<sha256先頭12桁>.<拡張子>)` が出力される。ファイル名は
  画像バイナリの内容ハッシュで決まるため、`path` の実値は `DIR` に依存しても
  ファイル名部分は決定的である(この差はテキスト網羅性の評価には影響しない。
  画像参照行は構造一致度の比較対象からも除外される)。
