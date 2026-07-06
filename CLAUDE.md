# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## プロジェクトの目的

このリポジトリでは、日本の企業で多く使われている Excel を使用したドキュメント(いわゆる「Excel方眼紙」「神Excel」)を、Markdown や HTML など標準的に扱える形式に変換する手法の検証と確立を行う。

「Excel方眼紙」とは、セルを正方形に近い小さなグリッドとして敷き詰め、セル結合・罫線・配置を駆使して紙の帳票やワープロ文書のようにレイアウトされた Excel ファイルを指す。データとしての表ではなく「レイアウトのためのグリッド」として使われているため、通常の表形式データ抽出(単純なセル→行列マッピング)では意味のある構造を復元できないのが本質的な課題である。

## コマンド

パッケージ管理は uv(`~/.local/bin/uv`。PATH に無ければ `export PATH="$HOME/.local/bin:$PATH"`)。

```bash
uv sync                                            # 依存関係の同期
uv run pytest -q                                   # 全テスト実行
uv run pytest tests/test_extract.py -q             # 単一ファイル
uv run pytest -k 白文字 -q                          # テスト名で絞り込み(テスト名は日本語)
uv run python samples/_generators/generate_all.py  # 合成サンプル生成
uv run xlsx2ir samples/design-doc/input.xlsx --pretty  # xlsx → IR(JSON)
uv run doc-verify --ir out/ir.json out/out.md          # 検証ゲート(0=合格/1=不合格/2=エラー)
uv run xdd-eval --write-md out/                        # 全サンプル一括評価(方式A)
```

方式A(ルールベース)の変換は純線形パイプで実行できる:

```bash
uv run xlsx2ir input.xlsx | uv run ir2doc-rule | uv run doc2md > out.md
```

## アーキテクチャ

設計の正典は `doc/design.md`(必読)。要点:

- **4段パイプライン + 前後段**: 形式正規化 → 抽出 → 正規化 → 構造解析 → 生成 → 検証ゲート(doc-verify)。曖昧な解釈は構造解析段だけに閉じ込め、他の段は決定的に保つ。
- **IR は版付きの契約**: `schema/ir.schema.json` が正。破壊的変更はメジャー版を上げる。
- **CLI 規約**: stdout はデータのみ、診断は stderr に JSON 行、終了コード 0/3(部分失敗)/1(致命)。
- **不可視要素**(非表示行列・白文字・非表示シート)は抽出するが可視性フラグで区別し、既定の変換対象から外す(機微情報対策)。

実装は `src/xdd/`:

- `geometry.py` — 幅モデル(WidthModel、決定的だが近似。フォント依存パラメータはここに集約)
- `extract.py` — openpyxl でセル・書式・結合・可視性を読む
- `drawings.py` — 図形・テキストボックスの OOXML 直接パース(openpyxl では読めない)
- `normalize.py` — 行分割と実効開始X座標(解釈はしない。中立な事実のみ)
- `cli/xlsx2ir.py` — CLI エントリポイント

サンプルは合成のみ(実物の神Excel は機密のため置かない)。`samples/_generators/` から決定的に生成し、`expected.md` の正準形規約は `samples/README.md` を参照。

## 変換における主要な技術課題

Excel方眼紙の変換手法を設計・検証する際は、以下の点を考慮する必要がある:

- **セル結合の解釈**: 結合セルはレイアウト上の「ブロック」を表す。結合範囲から論理的な文書構造(見出し、段落、表のヘッダなど)を推定する必要がある。
- **レイアウトからの構造復元**: フォントサイズ・太字・背景色・罫線・インデント(空セルによる字下げ)などの視覚的手がかりから、見出しレベル・箇条書き・表領域を判別する。
- **「本物の表」とレイアウトグリッドの区別**: 1つのシート内に、レイアウト目的のグリッドと実データの表が混在することが多い。罫線パターンやデータの規則性から表領域を検出する。
- **図形・テキストボックス**: 内容がセルではなく図形(Shape)やテキストボックスに入っているケースがあり、セル走査だけでは内容を取りこぼす。
- **印刷範囲・複数シート**: 1ブック内に複数の文書ページが複数シートや印刷範囲として分割されていることがある。

## 検証作業の進め方

- 変換手法の検証結果(何を試し、何がうまくいき、何が課題として残ったか)はドキュメントとして残し、再現可能な形で蓄積する。
- サンプルとなる Excel ファイルと、期待される変換結果(Markdown / HTML)をペアで管理し、手法の比較評価に使えるようにする。
