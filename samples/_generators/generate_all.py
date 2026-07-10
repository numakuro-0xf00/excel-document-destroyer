"""合成サンプルの一括生成。

使い方: uv run python samples/_generators/generate_all.py

典型4パターン(design.md §11)を samples/<name>/input.xlsx に生成する。
実物の神Excel は機密を含むためリポジトリに置かず、合成サンプルで代替する。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from common import add_images, add_textbox, box, grid, new_workbook, normalize_xlsx, put

SAMPLES_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))

# 貼付画像サンプル用の固定バイト列(1x1 PNG、決定的生成のためハードコード)。
# 内容が異なれば sha256 が変わり、サイドカーファイル名(img-<先頭12桁>.png)も
# 変わることを確認するため、画素値の異なる2枚を用意する。
_PNG_STAMP = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
    b"\x90wS\xde\x00\x00\x00\x0cIDATx\xdac8!'\x07\x00\x02\xb6\x01\x05\n[\xa6\x06\x00\x00\x00\x00IEND\xaeB`\x82"
)  # 赤系1x1。sha256=1db7d0d116a2861ae3ec18d9aa050f56a515c689b89ba5f8bdba68745296632f
_PNG_PHOTO = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
    b"\x90wS\xde\x00\x00\x00\x0cIDATx\xdac\x90\x93;\x01\x00\x01b\x01\x05/\xe6p\x8d\x00\x00\x00\x00IEND\xaeB`\x82"
)  # 青系1x1。sha256=cc6f83637294e16672f74db7860c8bec9b12615197224ad39f22677cacd5a297


def gen_application_form(path: str) -> None:
    """帳票/申請書: ラベル:値フォーム、罫線記入欄、全角スペースインデントの注意書き。"""
    wb = new_workbook()
    ws = wb.active
    ws.title = "申請書"
    grid(ws, 24, 2.5)

    put(ws, "B2:S3", "休暇取得申請書", size=16, bold=True, halign="center")
    # 右揃えテキストは結合範囲より広いと左端が切れて描画されるため、幅に余裕を取る
    put(ws, "H5:S5", "提出日:2026年6月30日", halign="right")

    rows = [
        ("氏名", "山田 太郎"),
        ("所属", "総務部 総務課"),
        ("申請期間", "2026年7月10日 〜 2026年7月11日(2日間)"),
        ("事由", "私用のため"),
    ]
    r = 7
    for label, value in rows:
        put(ws, f"B{r}:E{r + 1}", label, fill="#D9D9D9", halign="center", border=True)
        put(ws, f"F{r}:S{r + 1}", value, border=True)
        r += 2

    put(ws, "B16", "※ 注意事項", bold=True)
    put(ws, "B17", "　申請は取得日の3営業日前までに提出すること。")
    put(ws, "B18", "　　・半日単位の取得は所属長の承認を要する。")
    put(ws, "B19", "　　・連続5日以上の場合は人事部にも届け出ること。")

    # 承認欄: 見出し行 + 空の記入欄(罫線のみ)からなる小さな実表。
    # 注意書き行(16-19行)のオーバーフロー描画と衝突しないよう下に離す
    put(ws, "N22:O22", "承認", fill="#D9D9D9", halign="center", border=True)
    put(ws, "P22:Q22", "確認", fill="#D9D9D9", halign="center", border=True)
    put(ws, "R22:S22", "担当", fill="#D9D9D9", halign="center", border=True)
    for c1, c2 in (("N", "O"), ("P", "Q"), ("R", "S")):
        ws.merge_cells(f"{c1}23:{c2}26")
        box(ws, f"{c1}23:{c2}26")

    wb.save(path)
    normalize_xlsx(path)


def gen_procedure_manual(path: str) -> None:
    """手順書: 見出し階層、番号付き手順の全角インデント、セル内改行、テキストボックス。"""
    wb = new_workbook()
    ws = wb.active
    ws.title = "手順書"
    grid(ws, 20, 3.0)

    put(ws, "B2:R3", "Webサーバー再起動手順書", size=16, bold=True, halign="center")

    put(ws, "B5:R5", "1. 事前準備", size=13, bold=True, fill="#DCE6F1")
    put(ws, "B6", "　1) 作業予定をチームに周知する。")
    put(ws, "B7", "　2) 監視を一時停止する。")
    put(ws, "B8", "　　※ 監視停止は最大30分まで。")

    put(ws, "B10:R10", "2. 再起動手順", size=13, bold=True, fill="#DCE6F1")
    put(ws, "B11", "　1) サーバーにログインする。")
    put(ws, "B12", "　2) 次のコマンドを実行する。")
    put(ws, "B13", "　　　sudo systemctl restart nginx")

    put(ws, "B15:R15", "3. 確認", size=13, bold=True, fill="#DCE6F1")
    put(ws, "B16", "　1) ステータスを確認する。")
    # セル内改行(Alt+Enter): 行ごとにインデントが異なる
    put(ws, "B17:R17", "　2) 応答を確認する。\n　　※ 5xx が返る場合は手順2をやり直す。", wrap=True)

    wb.save(path)
    add_textbox(
        path,
        ["【重要】", "作業前に必ず設定ファイルのバックアップを取得すること。"],
        from_cell=(1, 19),
        to_cell=(14, 22),
    )
    normalize_xlsx(path)


def gen_design_doc(path: str) -> None:
    """設計書: 見出し階層、折り返し段落、結合ヘッダを持つ実表。"""
    wb = new_workbook()
    ws = wb.active
    ws.title = "設計書"
    grid(ws, 22, 3.0)

    put(ws, "B2:T3", "販売管理システム 基盤設計書", size=16, bold=True, halign="center")

    put(ws, "B5:T5", "1. 概要", size=13, bold=True, fill="#DCE6F1")
    put(
        ws,
        "B6:T8",
        "本書は販売管理システムの基盤構成を定義する。対象範囲は Web サーバーおよび"
        "データベースサーバーとし、ネットワーク機器は対象外とする。",
        wrap=True,
        valign="top",
    )

    put(ws, "B10:T10", "2. 環境一覧", size=13, bold=True, fill="#DCE6F1")
    # 結合ヘッダを持つ実表: 「設定値」が開発/本番の2列にまたがる
    put(ws, "B12:E13", "項目", fill="#D9D9D9", halign="center", border=True)
    put(ws, "F12:M12", "設定値", fill="#D9D9D9", halign="center", border=True)
    put(ws, "F13:I13", "開発", fill="#D9D9D9", halign="center", border=True)
    put(ws, "J13:M13", "本番", fill="#D9D9D9", halign="center", border=True)
    table = [
        ("ホスト名", "dev-web01", "prd-web01"),
        ("OS", "Ubuntu 24.04", "Ubuntu 24.04"),
        ("CPU/メモリ", "2vCPU / 4GB", "8vCPU / 32GB"),
    ]
    r = 14
    for item, dev, prd in table:
        put(ws, f"B{r}:E{r}", item, border=True)
        put(ws, f"F{r}:I{r}", dev, border=True)
        put(ws, f"J{r}:M{r}", prd, border=True)
        r += 1

    wb.save(path)
    normalize_xlsx(path)


def gen_mixed_layout(path: str) -> None:
    """表混在 + 不可視要素: 混在インデント、行中タブ、実表、非表示行、白文字、非表示シート。"""
    wb = new_workbook()
    ws = wb.active
    ws.title = "報告書"
    grid(ws, 20, 3.0)

    put(ws, "B2:R3", "月次報告書(2026年6月)", size=16, bold=True, halign="center")

    put(ws, "B5", "・全体所感", bold=True)
    put(ws, "B6", "　業績は堅調に推移した。")
    put(ws, "B7", " 　特に新規契約の伸長が寄与した。")  # 半角+全角の混在インデント

    # 行中タブ: 1セル内の疑似表(ラベル→値)
    put(ws, "B9", "売上高:\t12,300千円")
    put(ws, "B10", "経費:\t8,100千円")

    # 実表
    put(ws, "B13:E13", "月", fill="#D9D9D9", halign="center", border=True)
    put(ws, "F13:I13", "売上(千円)", fill="#D9D9D9", halign="center", border=True)
    put(ws, "J13:M13", "経費(千円)", fill="#D9D9D9", halign="center", border=True)
    for i, (m, sales, cost) in enumerate([("5月", "11,800", "7,900"), ("6月", "12,300", "8,100")]):
        r = 14 + i
        put(ws, f"B{r}:E{r}", m, halign="center", border=True)
        put(ws, f"F{r}:I{r}", sales, halign="right", border=True)
        put(ws, f"J{r}:M{r}", cost, halign="right", border=True)

    # 不可視要素(design.md §6: 既定で変換対象外)
    put(ws, "B20", "(社外秘)粗利率は32%で前月比+2ptである。")
    ws.row_dimensions[20].hidden = True
    put(ws, "B22", "TODO: 提出前にこの行を消す", color="#FFFFFF")

    ws2 = wb.create_sheet("作業用")
    ws2["A1"] = "下書きメモ: 数値は経理部の速報値ベース。"
    ws2.sheet_state = "hidden"

    wb.save(path)
    normalize_xlsx(path)


def gen_embedded_image(path: str) -> None:
    """画像添付文書: 見出し+段落+貼付画像2枚(alt付き1枚・altなし1枚)。"""
    wb = new_workbook()
    ws = wb.active
    ws.title = "資料"
    grid(ws, 20, 2.5)

    put(ws, "B2:R3", "受領確認書(画像添付)", size=16, bold=True, halign="center")

    put(ws, "B5:R5", "1. 概要", size=13, bold=True, fill="#DCE6F1")
    put(
        ws,
        "B6:R8",
        "本書は貼付画像を含む文書の変換検証用サンプルである。"
        "捺印画像および現場写真を証跡として添付する。",
        wrap=True,
        valign="top",
    )

    put(ws, "B10:R10", "2. 添付資料", size=13, bold=True, fill="#DCE6F1")
    put(ws, "B11", "・捺印(承認印)")
    put(ws, "B16", "・現場写真")

    wb.save(path)
    add_images(
        path,
        [
            {
                "data": _PNG_STAMP,
                "name": "Picture 1",
                "alt": "承認印の画像",
                "from_cell": (1, 11),
                "to_cell": (5, 14),
            },
            {
                "data": _PNG_PHOTO,
                "name": "Picture 2",
                "alt": "",
                "from_cell": (1, 16),
                "to_cell": (5, 19),
            },
        ],
    )
    normalize_xlsx(path)


GENERATORS = {
    "application-form": gen_application_form,
    "procedure-manual": gen_procedure_manual,
    "design-doc": gen_design_doc,
    "mixed-layout": gen_mixed_layout,
    "embedded-image": gen_embedded_image,
}


def main() -> None:
    for name, gen in GENERATORS.items():
        out_dir = os.path.join(SAMPLES_DIR, name)
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, "input.xlsx")
        gen(out)
        print(f"generated: {os.path.relpath(out, SAMPLES_DIR)}")


if __name__ == "__main__":
    main()
