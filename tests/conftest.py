"""テスト共通フィクスチャ。"""

import zipfile

import pytest
from openpyxl import Workbook

_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_DRAWING_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"


@pytest.fixture
def broken_drawing_workbook(tmp_path):
    """壊れた drawing パーツを参照する xlsx を作るファクトリ。

    部分失敗(スキップ+診断報告、design.md §5)の誘発用。セル側は正常なので、
    ブック全体を道連れにしない振る舞いを検証できる。
    """

    def _make() -> str:
        path = str(tmp_path / "broken.xlsx")
        wb = Workbook()
        wb.active["A1"] = "本文"
        wb.save(path)

        with zipfile.ZipFile(path) as zf:
            entries = {n: zf.read(n) for n in zf.namelist()}
        entries["xl/worksheets/_rels/sheet1.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{_REL_NS}">'
            f'<Relationship Id="rId9" Type="{_DRAWING_REL}" Target="../drawings/drawing1.xml"/>'
            "</Relationships>"
        ).encode()
        entries["xl/drawings/drawing1.xml"] = b"<broken"
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in entries.items():
                zf.writestr(name, data)
        return path

    return _make
