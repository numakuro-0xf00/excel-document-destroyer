"""幅モデル(決定的だが近似)と物理座標ルックアップのテスト。"""

import pytest

from xdd.geometry import SheetGeometry, WidthModel, emu_to_pt


class TestColCharsToPt:
    def test_Excel既定の列幅8_43文字は44_25ptに換算される(self):
        model = WidthModel(mdw_px=7)
        assert model.col_chars_to_pt(8.43) == pytest.approx(44.25)

    def test_方眼紙の狭い列幅2_5文字は12_75ptに換算される(self):
        model = WidthModel(mdw_px=7)
        assert model.col_chars_to_pt(2.5) == pytest.approx(12.75)

    def test_幅0の列は0ptになる(self):
        assert WidthModel().col_chars_to_pt(0.0) == 0.0


class TestLeadingWs:
    def test_全角スペースは1emとして数える(self):
        pt, n = WidthModel().leading_ws_pt("　　・項目", font_size_pt=11.0)
        assert pt == pytest.approx(22.0)
        assert n == 2

    def test_半角スペースは05emとして数える(self):
        pt, n = WidthModel().leading_ws_pt(" 　x", font_size_pt=11.0)
        assert pt == pytest.approx(16.5)  # 0.5em + 1.0em
        assert n == 2

    def test_タブはtab_emとして数える(self):
        pt, n = WidthModel(tab_em=2.0).leading_ws_pt("\tx", font_size_pt=10.0)
        assert pt == pytest.approx(20.0)
        assert n == 1

    def test_行頭に空白がなければ幅0(self):
        pt, n = WidthModel().leading_ws_pt("項目　あり", font_size_pt=11.0)
        assert pt == 0.0
        assert n == 0

    def test_空行は幅0(self):
        pt, n = WidthModel().leading_ws_pt("", font_size_pt=11.0)
        assert pt == 0.0
        assert n == 0


class TestIndentPt:
    def test_indent属性はem単位で加算される(self):
        assert WidthModel(indent_unit_em=1.0).indent_pt(2, 11.0) == pytest.approx(22.0)


class TestSheetGeometry:
    def test_列のx座標は左隣までの幅の累積になる(self):
        geo = SheetGeometry([10.0, 20.0, 30.0], [15.0])
        assert geo.col_x(1) == 0.0
        assert geo.col_x(2) == 10.0
        assert geo.col_x(3) == 30.0

    def test_結合範囲のbboxは範囲全体を覆う(self):
        geo = SheetGeometry([10.0, 10.0, 10.0], [15.0, 15.0])
        bbox = geo.bbox_pt(1, 2, 2, 3)  # B1:C2
        assert bbox == {"x": 10.0, "y": 0.0, "w": 20.0, "h": 30.0}

    def test_範囲外の列は最後の列にクランプされる(self):
        geo = SheetGeometry([10.0, 20.0, 30.0], [15.0])
        assert geo.col_x(100) == geo.col_x(3) == 30.0


def test_emuからptへの換算():
    assert emu_to_pt(12700) == 1.0
