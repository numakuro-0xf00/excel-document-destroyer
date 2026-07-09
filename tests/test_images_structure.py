"""画像ブロック(kind: "image")の構造解析(structure.ir_to_doc)のテスト。

design.md §2.3[3]: image ブロックは解釈せず、既存の y/x 座標順ソートに
従って文書フロー内に配置し、doc ノード {type: "image", path, alt, name} へ
機械的に変換するだけでよい(schema/ir.schema.json の block.image が正)。
"""

from xdd.structure import ir_to_doc

_STYLE = {
    "font_name": None, "font_size_pt": 11.0, "bold": False,
    "font_color": None, "fill_color": None,
    "align_h": None, "align_v": None, "indent": 0, "wrap": False,
}
_BORDERS = {"top": None, "bottom": None, "left": None, "right": None}


def make_ir(blocks):
    return {"ir_version": "1.1", "sheets": [{"name": "S", "visible": True, "blocks": blocks}]}


def make_image_block(*, x=10.0, y=10.0, path="assets/img-abc123.png", alt="", name="Picture 1",
                      visible=True, hidden_reasons=None):
    return {
        "id": "img1",
        "kind": "image",
        "grid_range": None,
        "bbox_pt": {"x": x, "y": y, "w": 100.0, "h": 60.0},
        "visible": visible,
        "hidden_reasons": hidden_reasons or [],
        "style": _STYLE,
        "borders": _BORDERS,
        "lines": [],
        "image": {"path": path, "sha256": "0" * 64, "ext": "png", "alt": alt, "name": name},
    }


def make_text_block(text, *, x=10.0, y=10.0):
    return {
        "id": "t",
        "kind": "cell",
        "grid_range": "B2",
        "bbox_pt": {"x": x, "y": y, "w": 100.0, "h": 14.0},
        "visible": True,
        "hidden_reasons": [],
        "style": _STYLE,
        "borders": _BORDERS,
        "lines": [{"text": text, "effective_x_pt": x, "leading_ws_pt": 0.0, "inline_tabs": []}],
    }


class TestImageToDocNode:
    def test_画像ブロックはimageノードに変換される(self):
        ir = make_ir([make_image_block(path="assets/img-abc.png", alt="社印", name="Picture 1")])
        (block,) = ir_to_doc(ir)["blocks"]
        assert block == {
            "type": "image", "path": "assets/img-abc.png", "alt": "社印", "name": "Picture 1",
        }

    def test_pathがnullの画像ブロックもそのまま通す(self):
        ir = make_ir([make_image_block(path=None, alt="", name="Picture 2")])
        (block,) = ir_to_doc(ir)["blocks"]
        assert block == {"type": "image", "path": None, "alt": "", "name": "Picture 2"}

    def test_不可視画像は文書に含まれない(self):
        ir = make_ir([make_image_block(visible=False, hidden_reasons=["hidden_row"])])
        assert ir_to_doc(ir)["blocks"] == []

    def test_非表示シートの画像も文書に含まれない(self):
        ir = make_ir([make_image_block()])
        ir["sheets"][0]["visible"] = False
        assert ir_to_doc(ir)["blocks"] == []

    def test_画像はy座標順で文書フローに配置される(self):
        ir = make_ir([
            make_text_block("本文", y=20.0),
            make_image_block(y=5.0, path="assets/img-top.png"),
        ])
        doc = ir_to_doc(ir)["blocks"]
        assert doc[0] == {
            "type": "image", "path": "assets/img-top.png", "alt": "", "name": "Picture 1",
        }
        assert doc[1]["type"] == "paragraph"

    def test_同一y座標ではx座標順で配置される(self):
        ir = make_ir([
            make_image_block(x=50.0, y=10.0, path="assets/img-right.png"),
            make_image_block(x=5.0, y=10.0, path="assets/img-left.png"),
        ])
        doc = ir_to_doc(ir)["blocks"]
        assert [b["path"] for b in doc] == ["assets/img-left.png", "assets/img-right.png"]
