"""貼付画像(xdr:pic)のサイドカーファイル方式対応のテスト。

design.md §2.3[1]・§9、schema/ir.schema.json(kind: "image")の抽出側実装。

openpyxl は xdr:pic の中身(media・alt・name)を読めないため、テスト内で
xlsx を直接組み立てる(固定バイト列の極小 PNG をハードコードし、drawing の
OOXML・rels を手書きする)。conftest.broken_drawing_workbook と同じ流儀。
"""

import json
import os
import zipfile

import pytest
from conftest import REPO
from jsonschema import Draft202012Validator
from openpyxl import Workbook

from xdd.cli.xlsx2ir import main
from xdd.extract import extract_workbook
from xdd.ir import build_ir

# 1x1 の極小 PNG 2種(固定バイト列)。内容が異なるため sha256 も異なる。
_PNG_A = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a"
    "49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)  # 透明1px
_PNG_B = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c"
    "4944415478da63f8cfc0000003010100f70341430000000049454e44ae426082"
)  # 赤1px

_DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_DRAWING_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
_IMAGE_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"


def _pic_xml(
    shape_id: int, name: str, descr: str | None, rid: str | None, col: int, row: int
) -> str:
    descr_attr = f' descr="{descr}"' if descr is not None else ""
    blip = f'<a:blip r:embed="{rid}"/>' if rid is not None else "<a:blip/>"
    return (
        "<xdr:twoCellAnchor>"
        f"<xdr:from><xdr:col>{col}</xdr:col><xdr:colOff>0</xdr:colOff>"
        f"<xdr:row>{row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>"
        f"<xdr:to><xdr:col>{col + 2}</xdr:col><xdr:colOff>0</xdr:colOff>"
        f"<xdr:row>{row + 2}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>"
        "<xdr:pic>"
        "<xdr:nvPicPr>"
        f'<xdr:cNvPr id="{shape_id}" name="{name}"{descr_attr}/>'
        "<xdr:cNvPicPr/>"
        "</xdr:nvPicPr>"
        "<xdr:blipFill>"
        f"{blip}"
        "<a:stretch><a:fillRect/></a:stretch>"
        "</xdr:blipFill>"
        "<xdr:spPr>"
        '<a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        "</xdr:spPr>"
        "</xdr:pic>"
        "<xdr:clientData/>"
        "</xdr:twoCellAnchor>"
    )


def _graphic_frame_xml(shape_id: int, name: str, col: int = 0, row: int = 0) -> str:
    """xdr:graphicFrame(グラフ等の埋め込み)の twoCellAnchor。画像扱いされないことの検証用。"""
    return (
        "<xdr:twoCellAnchor>"
        f"<xdr:from><xdr:col>{col}</xdr:col><xdr:colOff>0</xdr:colOff>"
        f"<xdr:row>{row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>"
        f"<xdr:to><xdr:col>{col + 2}</xdr:col><xdr:colOff>0</xdr:colOff>"
        f"<xdr:row>{row + 2}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>"
        "<xdr:graphicFrame>"
        "<xdr:nvGraphicFramePr>"
        f'<xdr:cNvPr id="{shape_id}" name="{name}"/>'
        "<xdr:cNvGraphicFramePr/>"
        "</xdr:nvGraphicFramePr>"
        '<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
        "<a:graphic><a:graphicData/></a:graphic>"
        "</xdr:graphicFrame>"
        "<xdr:clientData/>"
        "</xdr:twoCellAnchor>"
    )


def _wrap_drawing(body: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<xdr:wsDr xmlns:xdr="{_DRAWING_NS}" xmlns:a="{_A_NS}" xmlns:r="{_R_NS}">'
        f"{body}"
        "</xdr:wsDr>"
    ).encode()


def _drawing_xml(pics: list[dict]) -> bytes:
    return _wrap_drawing("".join(_pic_xml(**p) for p in pics))


def _rels_xml(mapping: dict[str, tuple[str, str]]) -> bytes:
    rels = "".join(
        f'<Relationship Id="{rid}" Type="{typ}" Target="{target}"/>'
        for rid, (typ, target) in mapping.items()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_REL_NS}">{rels}</Relationships>'
    ).encode()


@pytest.fixture
def image_workbook(tmp_path):
    """貼付画像入り xlsx を組み立てるファクトリ。

    シート「本文」(可視): 同一画像(PNG_A)を参照する pic を2つ配置(重複排除の検証用)。
    シート「裏」(非表示): 別内容の画像(PNG_B)を参照する pic を1つ配置
    (非表示シート上の画像の可視性フラグの検証用)。descr 属性を省略し、
    alt が空文字になることも併せて検証する。
    """

    def _make() -> str:
        path = str(tmp_path / "images.xlsx")
        wb = Workbook()
        wb.active.title = "本文"
        wb.active["A1"] = "本文中のテキスト"
        ws2 = wb.create_sheet("裏")
        ws2["A1"] = "隠れているテキスト"
        ws2.sheet_state = "hidden"
        wb.save(path)

        with zipfile.ZipFile(path) as zf:
            entries = {n: zf.read(n) for n in zf.namelist()}

        entries["xl/media/image1.png"] = _PNG_A
        entries["xl/media/image2.png"] = _PNG_B

        entries["xl/drawings/drawing1.xml"] = _drawing_xml(
            [
                {
                    "shape_id": 2,
                    "name": "写真1",
                    "descr": "正面図の写真",
                    "rid": "rId1",
                    "col": 1,
                    "row": 1,
                },
                {
                    "shape_id": 3,
                    "name": "写真1コピー",
                    "descr": "正面図の写真(複製)",
                    "rid": "rId1",
                    "col": 4,
                    "row": 1,
                },
            ]
        )
        entries["xl/drawings/_rels/drawing1.xml.rels"] = _rels_xml(
            {"rId1": (_IMAGE_REL_TYPE, "../media/image1.png")}
        )
        entries["xl/worksheets/_rels/sheet1.xml.rels"] = _rels_xml(
            {"rId9": (_DRAWING_REL_TYPE, "../drawings/drawing1.xml")}
        )

        entries["xl/drawings/drawing2.xml"] = _drawing_xml(
            [{"shape_id": 2, "name": "Picture 2", "descr": None, "rid": "rId1", "col": 0, "row": 0}]
        )
        entries["xl/drawings/_rels/drawing2.xml.rels"] = _rels_xml(
            {"rId1": (_IMAGE_REL_TYPE, "../media/image2.png")}
        )
        entries["xl/worksheets/_rels/sheet2.xml.rels"] = _rels_xml(
            {"rId9": (_DRAWING_REL_TYPE, "../drawings/drawing2.xml")}
        )

        with zipfile.ZipFile(path, "w") as zf:
            for name, data in entries.items():
                zf.writestr(name, data)
        return path

    return _make


def _image_blocks(sheets: list[dict], sheet_name: str) -> list[dict]:
    for s in sheets:
        if s["name"] == sheet_name:
            return [b for b in s["blocks"] if b["kind"] == "image"]
    raise AssertionError(f"sheet not found: {sheet_name!r}")


class TestExtraction:
    def test_picからimageブロックの基本フィールドが取得できる(self, image_workbook):
        sheets = extract_workbook(image_workbook())
        blocks = _image_blocks(sheets, "本文")
        assert len(blocks) == 2
        first = blocks[0]
        assert first["kind"] == "image"
        assert first["grid_range"] is None
        assert first["image"]["alt"] == "正面図の写真"
        assert first["image"]["name"] == "写真1"
        assert first["image"]["ext"] == "png"
        assert first["image"]["path"] is None
        assert len(first["image"]["sha256"]) == 64

        # 同シートの通常セルも kind: "cell" として共存して抽出されている(画像と共存する回帰確認)。
        sheet = next(s for s in sheets if s["name"] == "本文")
        cell_blocks = [b for b in sheet["blocks"] if b["kind"] == "cell"]
        assert any(
            b["grid_range"] == "A1" and b["lines"][0]["text"] == "本文中のテキスト"
            for b in cell_blocks
        )

    def test_descrが無い場合altは空文字になる(self, image_workbook):
        sheets = extract_workbook(image_workbook())
        blocks = _image_blocks(sheets, "裏")
        assert blocks[0]["image"]["alt"] == ""
        assert blocks[0]["image"]["name"] == "Picture 2"

    def test_sha256は画像バイナリの内容ハッシュと一致する(self, image_workbook):
        import hashlib

        sheets = extract_workbook(image_workbook())
        blocks = _image_blocks(sheets, "本文")
        assert blocks[0]["image"]["sha256"] == hashlib.sha256(_PNG_A).hexdigest()

    def test_同一画像を参照する2つのpicは同じsha256を持つ(self, image_workbook):
        sheets = extract_workbook(image_workbook())
        blocks = _image_blocks(sheets, "本文")
        assert blocks[0]["image"]["sha256"] == blocks[1]["image"]["sha256"]

    def test_非表示シート上の画像はhidden_sheetで不可視になる(self, image_workbook):
        sheets = extract_workbook(image_workbook())
        blocks = _image_blocks(sheets, "裏")
        assert blocks[0]["visible"] is False
        assert blocks[0]["hidden_reasons"] == ["hidden_sheet"]

    def test_graphicFrameは画像扱いにならない(self, tmp_path):
        """既存の graphicFrame(グラフ等)は従来通り kind: shape のまま。"""
        path = str(tmp_path / "chart.xlsx")
        wb = Workbook()
        wb.active["A1"] = "本文"
        wb.save(path)
        with zipfile.ZipFile(path) as zf:
            entries = {n: zf.read(n) for n in zf.namelist()}
        entries["xl/worksheets/_rels/sheet1.xml.rels"] = _rels_xml(
            {"rId9": (_DRAWING_REL_TYPE, "../drawings/drawing1.xml")}
        )
        entries["xl/drawings/drawing1.xml"] = _wrap_drawing(_graphic_frame_xml(2, "グラフ 1"))
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in entries.items():
                zf.writestr(name, data)

        sheets = extract_workbook(path)
        kinds = {b["kind"] for b in sheets[0]["blocks"]}
        assert "image" not in kinds
        assert "shape" in kinds

    def test_media解決失敗時は診断が出てimageブロックは生成されない(self, tmp_path):
        """rels は解決できるが xl/media/image1.png が zip 内に存在しないケース。"""
        path = str(tmp_path / "missing_media.xlsx")
        wb = Workbook()
        wb.active.title = "本文"
        wb.active["A1"] = "本文中のテキスト"
        wb.save(path)

        with zipfile.ZipFile(path) as zf:
            entries = {n: zf.read(n) for n in zf.namelist()}
        # xl/media/image1.png はあえて含めない(rels 上は解決できるが実体が無い)
        entries["xl/drawings/drawing1.xml"] = _drawing_xml(
            [
                {
                    "shape_id": 2,
                    "name": "写真1",
                    "descr": "正面図の写真",
                    "rid": "rId1",
                    "col": 1,
                    "row": 1,
                }
            ]
        )
        entries["xl/drawings/_rels/drawing1.xml.rels"] = _rels_xml(
            {"rId1": (_IMAGE_REL_TYPE, "../media/image1.png")}
        )
        entries["xl/worksheets/_rels/sheet1.xml.rels"] = _rels_xml(
            {"rId9": (_DRAWING_REL_TYPE, "../drawings/drawing1.xml")}
        )
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in entries.items():
                zf.writestr(name, data)

        diags = []
        sheets = extract_workbook(path, on_diag=diags.append)

        warnings = [d for d in diags if d["level"] == "warning"]
        assert len(warnings) == 1
        assert "unresolved image media" in warnings[0]["error"]

        blocks = sheets[0]["blocks"]
        assert [b for b in blocks if b["kind"] == "image"] == []
        cell_blocks = [b for b in blocks if b["kind"] == "cell"]
        assert any(
            b["grid_range"] == "A1" and b["lines"][0]["text"] == "本文中のテキスト"
            for b in cell_blocks
        )

    def test_r_embed属性が無い場合も診断されimageブロックは生成されない(self, tmp_path):
        """a:blip に r:embed 属性が無いケース(media_path が解決不能)。"""
        path = str(tmp_path / "no_embed.xlsx")
        wb = Workbook()
        wb.active.title = "本文"
        wb.active["A1"] = "本文中のテキスト"
        wb.save(path)

        with zipfile.ZipFile(path) as zf:
            entries = {n: zf.read(n) for n in zf.namelist()}
        entries["xl/drawings/drawing1.xml"] = _drawing_xml(
            [
                {
                    "shape_id": 2,
                    "name": "写真1",
                    "descr": "正面図の写真",
                    "rid": None,
                    "col": 1,
                    "row": 1,
                }
            ]
        )
        entries["xl/worksheets/_rels/sheet1.xml.rels"] = _rels_xml(
            {"rId9": (_DRAWING_REL_TYPE, "../drawings/drawing1.xml")}
        )
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in entries.items():
                zf.writestr(name, data)

        diags = []
        sheets = extract_workbook(path, on_diag=diags.append)

        warnings = [d for d in diags if d["level"] == "warning"]
        assert len(warnings) == 1
        assert "unresolved image media" in warnings[0]["error"]
        assert [b for b in sheets[0]["blocks"] if b["kind"] == "image"] == []


class TestSchema:
    def test_imageブロックはIRスキーマに適合する(self, image_workbook):
        with open(os.path.join(REPO, "schema", "ir.schema.json")) as f:
            validator = Draft202012Validator(json.load(f))
        path = image_workbook()
        sheets = extract_workbook(path)
        ir = build_ir(path, sheets)
        errors = list(validator.iter_errors(ir))
        assert errors == []
        kinds = {b["kind"] for s in ir["sheets"] for b in s["blocks"]}
        assert "image" in kinds


class TestAssetsDir:
    def test_assetsDir指定時にハッシュ名で書き出されpathに記録される(self, image_workbook, tmp_path, capsys):
        xlsx_path = image_workbook()
        assets_dir = str(tmp_path / "assets")

        code = main([xlsx_path, "--assets-dir", assets_dir])

        captured = capsys.readouterr()
        assert code == 0
        assert captured.err == ""
        ir = json.loads(captured.out)
        blocks = [
            b for s in ir["sheets"] for b in s["blocks"] if b["kind"] == "image"
        ]
        assert len(blocks) == 3
        for b in blocks:
            assert b["image"]["path"] is not None
            expected_name = f"img-{b['image']['sha256'][:12]}.{b['image']['ext']}"
            assert b["image"]["path"] == os.path.join(assets_dir, expected_name)
            assert os.path.isfile(b["image"]["path"])

    def test_同一内容の画像は同一ファイルに重複排除される(self, image_workbook, tmp_path, capsys):
        xlsx_path = image_workbook()
        assets_dir = str(tmp_path / "assets")

        main([xlsx_path, "--assets-dir", assets_dir])
        captured = capsys.readouterr()
        ir = json.loads(captured.out)

        honbun_blocks = [
            b for s in ir["sheets"] if s["name"] == "本文" for b in s["blocks"] if b["kind"] == "image"
        ]
        assert len(honbun_blocks) == 2
        assert honbun_blocks[0]["image"]["path"] == honbun_blocks[1]["image"]["path"]
        assert len(os.listdir(assets_dir)) == 2  # PNG_A用1つ + PNG_B用1つ(3ブロック→2ファイル)

        ura_blocks = [
            b for s in ir["sheets"] if s["name"] == "裏" for b in s["blocks"] if b["kind"] == "image"
        ]
        assert ura_blocks[0]["image"]["path"] != honbun_blocks[0]["image"]["path"]

    def test_書き出したファイルの内容は元画像バイナリと一致する(self, image_workbook, tmp_path, capsys):
        xlsx_path = image_workbook()
        assets_dir = str(tmp_path / "assets")

        main([xlsx_path, "--assets-dir", assets_dir])
        captured = capsys.readouterr()
        ir = json.loads(captured.out)

        honbun_block = next(
            b for s in ir["sheets"] if s["name"] == "本文" for b in s["blocks"] if b["kind"] == "image"
        )
        with open(honbun_block["image"]["path"], "rb") as f:
            assert f.read() == _PNG_A

    def test_assetsDir省略時はpathがnullでstderrに検出診断が出る(self, image_workbook, capsys):
        xlsx_path = image_workbook()

        code = main([xlsx_path])

        captured = capsys.readouterr()
        assert code == 0  # 未書き出しは失敗ではない(情報レベルの診断)
        ir = json.loads(captured.out)
        blocks = [b for s in ir["sheets"] for b in s["blocks"] if b["kind"] == "image"]
        assert len(blocks) == 3
        assert all(b["image"]["path"] is None for b in blocks)

        diag_lines = [json.loads(line) for line in captured.err.strip().splitlines()]
        assert len(diag_lines) == 3
        for d in diag_lines:
            assert d["tool"] == "xlsx2ir"
            assert d["level"] == "info"
