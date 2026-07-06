"""抽出(ブロック化・結合・可視性・罫線・図形)のテスト。"""

import pytest
from openpyxl import Workbook
from openpyxl.styles import Border, Font, Side

from xdd.extract import extract_workbook

THIN = Side(style="thin")


@pytest.fixture
def save(tmp_path):
    def _save(wb) -> str:
        path = str(tmp_path / "t.xlsx")
        wb.save(path)
        return path

    return _save


def _blocks(sheets, sheet=0):
    return sheets[sheet]["blocks"]


def _find(blocks, text):
    for b in blocks:
        for line in b["lines"]:
            if text in line["text"]:
                return b
    raise AssertionError(f"block not found: {text!r}")


class TestMergedCells:
    def test_結合セルは1ブロックに畳み込まれる(self, save):
        wb = Workbook()
        wb.active.merge_cells("B2:D4")
        wb.active["B2"] = "タイトル"
        sheets = extract_workbook(save(wb))
        blocks = _blocks(sheets)
        assert len(blocks) == 1
        assert blocks[0]["grid_range"] == "B2:D4"

    def test_結合ブロックのbboxは単一セルより大きい(self, save):
        wb = Workbook()
        ws = wb.active
        ws.merge_cells("B2:D2")
        ws["B2"] = "merged"
        ws["B4"] = "single"
        sheets = extract_workbook(save(wb))
        merged = _find(_blocks(sheets), "merged")
        single = _find(_blocks(sheets), "single")
        assert merged["bbox_pt"]["w"] == pytest.approx(single["bbox_pt"]["w"] * 3)


class TestVisibility:
    def test_非表示行のブロックはhidden_rowで不可視になる(self, save):
        wb = Workbook()
        wb.active["A1"] = "見える"
        wb.active["A2"] = "見えない"
        wb.active.row_dimensions[2].hidden = True
        sheets = extract_workbook(save(wb))
        assert _find(_blocks(sheets), "見える")["visible"] is True
        hidden = _find(_blocks(sheets), "見えない")
        assert hidden["visible"] is False
        assert hidden["hidden_reasons"] == ["hidden_row"]

    def test_非表示列はhidden_colになる(self, save):
        wb = Workbook()
        wb.active["B1"] = "x"
        wb.active.column_dimensions["B"].hidden = True
        sheets = extract_workbook(save(wb))
        assert _find(_blocks(sheets), "x")["hidden_reasons"] == ["hidden_col"]

    def test_非表示シートの全ブロックはhidden_sheetになる(self, save):
        wb = Workbook()
        wb.active["A1"] = "visible sheet"
        ws2 = wb.create_sheet("裏")
        ws2["A1"] = "hidden sheet"
        ws2.sheet_state = "hidden"
        sheets = extract_workbook(save(wb))
        assert sheets[1]["visible"] is False
        assert _find(_blocks(sheets, 1), "hidden sheet")["hidden_reasons"] == ["hidden_sheet"]

    def test_白文字はwhite_textになる(self, save):
        wb = Workbook()
        wb.active["A1"] = "消し忘れ"
        wb.active["A1"].font = Font(color="FFFFFF")
        sheets = extract_workbook(save(wb))
        assert _find(_blocks(sheets), "消し忘れ")["hidden_reasons"] == ["white_text"]

    def test_塗りに対する白文字は不可視ではない(self, save):
        wb = Workbook()
        from openpyxl.styles import PatternFill

        wb.active["A1"] = "白抜き見出し"
        wb.active["A1"].font = Font(color="FFFFFF")
        wb.active["A1"].fill = PatternFill("solid", fgColor="4472C4")
        sheets = extract_workbook(save(wb))
        assert _find(_blocks(sheets), "白抜き見出し")["visible"] is True

    def test_複数の不可視事由は固定順で累積する(self, save):
        wb = Workbook()
        wb.active["A1"] = "表"  # ブックには可視シートを1枚残す
        ws2 = wb.create_sheet("裏")
        ws2.sheet_state = "hidden"
        ws2["A2"] = "多重に不可視"
        ws2["A2"].font = Font(color="FFFFFF")
        ws2.row_dimensions[2].hidden = True
        sheets = extract_workbook(save(wb))
        block = _find(_blocks(sheets, 1), "多重に不可視")
        assert block["hidden_reasons"] == ["hidden_sheet", "hidden_row", "white_text"]


class TestEmptyCells:
    def test_罫線付き空セルは記入欄としてブロックに残る(self, save):
        wb = Workbook()
        wb.active["B2"].border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        sheets = extract_workbook(save(wb))
        blocks = _blocks(sheets)
        assert len(blocks) == 1
        assert blocks[0]["lines"] == []

    def test_罫線なし空セルはブロックにならない(self, save):
        wb = Workbook()
        # B2 に値を置くと走査範囲が A1:B2 になり、空・罫線なしの A1/A2/B1 が
        # スキップ分岐を実際に通る
        wb.active["B2"] = "唯一の内容"
        sheets = extract_workbook(save(wb))
        blocks = _blocks(sheets)
        assert len(blocks) == 1
        assert blocks[0]["grid_range"] == "B2"


class TestBorders:
    def test_結合範囲の外周から罫線が拾われる(self, save):
        wb = Workbook()
        ws = wb.active
        ws.merge_cells("A1:B1")
        ws["A1"] = "見出し"
        for coord in ("A1", "B1"):
            ws[coord].border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        sheets = extract_workbook(save(wb))
        borders = _find(_blocks(sheets), "見出し")["borders"]
        assert borders == {"top": "thin", "bottom": "thin", "left": "thin", "right": "thin"}

    def test_外周の一部にだけある罫線も辺ごとに拾われる(self, save):
        wb = Workbook()
        ws = wb.active
        ws.merge_cells("A1:B1")
        ws["A1"] = "部分罫線"
        ws["A1"].border = Border(top=THIN, left=Side(style="medium"))
        ws["B1"].border = Border(right=Side(style="double"))
        sheets = extract_workbook(save(wb))
        borders = _find(_blocks(sheets), "部分罫線")["borders"]
        assert borders == {"top": "thin", "bottom": None, "left": "medium", "right": "double"}


class TestStyle:
    def test_フォントと塗りと配置がstyleに記録される(self, save):
        wb = Workbook()
        from openpyxl.styles import Alignment, PatternFill

        c = wb.active["A1"]
        c.value = "見出し"
        c.font = Font(size=16, bold=True)
        c.fill = PatternFill("solid", fgColor="DCE6F1")
        c.alignment = Alignment(horizontal="center", indent=1)
        sheets = extract_workbook(save(wb))
        style = _find(_blocks(sheets), "見出し")["style"]
        assert style["font_size_pt"] == 16.0
        assert style["bold"] is True
        assert style["fill_color"] == "#DCE6F1"
        assert style["align_h"] == "center"
        assert style["indent"] == 1


class TestDiagnostics:
    def test_正常なブックでは診断が出ない(self, save):
        wb = Workbook()
        wb.active["A1"] = "x"
        diags = []
        extract_workbook(save(wb), on_diag=diags.append)
        assert diags == []

    def test_壊れた図形パーツはスキップされ警告として報告される(self, broken_drawing_workbook):
        diags = []

        sheets = extract_workbook(broken_drawing_workbook(), on_diag=diags.append)

        assert diags, "壊れた図形が診断報告されていない"
        assert all(d["level"] == "warning" for d in diags), diags
        # ブック全体は道連れにならず、セルは抽出されている(design.md §5)
        assert _find(_blocks(sheets), "本文")["visible"] is True
