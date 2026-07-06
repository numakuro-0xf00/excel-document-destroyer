"""正規化(行分割・実効開始X・行中タブ)のテスト。

正規化は中立な事実のみを出力する(design.md §8)。
"""

import datetime

import pytest

from xdd.geometry import WidthModel
from xdd.normalize import text_lines, value_to_text

MODEL = WidthModel()


class TestTextLines:
    def test_セル内改行で行ごとに分割され行単位でインデントが計算される(self):
        lines = text_lines("見出し\n　本文1\n　　本文2", 100.0, 10.0, 0, MODEL)
        assert [l["text"] for l in lines] == ["見出し", "　本文1", "　　本文2"]
        assert [l["effective_x_pt"] for l in lines] == [100.0, 110.0, 120.0]

    def test_実効開始Xはブロック位置とindent属性と行頭空白の合算になる(self):
        (line,) = text_lines("　x", origin_x_pt=50.0, font_size_pt=10.0, indent_attr=2, model=MODEL)
        # 50 + 2*1.0em*10pt + 1.0em*10pt = 80
        assert line["effective_x_pt"] == pytest.approx(80.0)

    def test_生テキストがstripされずに保持される(self):
        (line,) = text_lines("　　値  ", 0.0, 11.0, 0, MODEL)
        assert line["text"] == "　　値  "

    def test_行中タブの位置が記録される(self):
        (line,) = text_lines("売上高:\t123", 0.0, 11.0, 0, MODEL)
        assert line["inline_tabs"] == [4]

    def test_行頭タブは行中タブに含まれない(self):
        (line,) = text_lines("\t\tラベル\t値", 0.0, 11.0, 0, MODEL)
        assert line["inline_tabs"] == [5]
        assert line["leading_ws_pt"] == pytest.approx(2 * 2.0 * 11.0)


class TestValueToText:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (12, "12"),
            (12.0, "12"),
            (12.5, "12.5"),
            (True, "TRUE"),
            (False, "FALSE"),
            ("そのまま", "そのまま"),
            (datetime.datetime(2026, 7, 1), "2026-07-01"),
            (datetime.datetime(2026, 7, 1, 9, 30, 0), "2026-07-01 09:30:00"),
            (datetime.date(2026, 7, 1), "2026-07-01"),
            (datetime.time(9, 30, 0), "09:30:00"),
        ],
    )
    def test_表示テキスト近似(self, value, expected):
        assert value_to_text(value) == expected
