"""構造解析(方式A: ルールベース)と生成のテスト。

サンプル統合テストは「expected.md と完全一致」を回帰として固定する。
expected.md は正準形の単一の真実源(samples/README.md)であり、
ルールを変えて出力が変わる場合は expected 側の改訂とセットで行うこと。
"""

import os

import pytest
from conftest import REPO, SAMPLE_NAMES

from xdd.render_md import doc_to_md
from xdd.structure import ir_to_doc


def make_ir(blocks):
    return {"ir_version": "1.0", "sheets": [{"name": "S", "visible": True, "blocks": blocks}]}


def make_block(text, *, x=10.0, y=10.0, size=11.0, bold=False, fill=None,
               borders=None, kind="cell", inline_tabs=None, grid_range="B2"):
    lines = []
    for i, t in enumerate(text.split("\n")):
        lines.append({
            "text": t,
            "effective_x_pt": x,
            "leading_ws_pt": 0.0,
            "inline_tabs": inline_tabs or [],
        })
    return {
        "id": "t",
        "kind": kind,
        "grid_range": grid_range if kind == "cell" else None,
        "bbox_pt": {"x": x, "y": y, "w": 100.0, "h": 14.0},
        "visible": True,
        "hidden_reasons": [],
        "style": {
            "font_name": None, "font_size_pt": size, "bold": bold,
            "font_color": None, "fill_color": fill,
            "align_h": None, "align_v": None, "indent": 0, "wrap": False,
        },
        "borders": borders or {"top": None, "bottom": None, "left": None, "right": None},
        "lines": lines,
    }


class TestFlowRules:
    def test_太字のビュレット行は疑似見出しになる(self):
        ir = make_ir([
            make_block("タイトル", size=16.0, y=1.0),
            make_block("・全体所感", bold=True, y=10.0),
        ])
        doc = ir_to_doc(ir)
        assert doc["blocks"][1] == {"type": "heading", "level": 2, "text": "全体所感"}

    def test_行中タブ1つはラベルと値に分解される(self):
        ir = make_ir([make_block("売上高:\t12,300千円", inline_tabs=[4])])
        (block,) = ir_to_doc(ir)["blocks"]
        assert block == {"type": "labeled_value", "label": "売上高", "value": "12,300千円"}

    def test_テキストボックスは1つの引用ブロックになる(self):
        ir = make_ir([make_block("【重要】\n必ず確認すること。", kind="shape")])
        (block,) = ir_to_doc(ir)["blocks"]
        assert block["type"] == "quote"
        assert doc_to_md({"doc_version": "1.0", "blocks": [block]}) == (
            "> 【重要】\n> 必ず確認すること。\n"
        )

    def test_非表示シートのブロックは文書に含まれない(self):
        ir = make_ir([make_block("本文")])
        ir["sheets"][0]["visible"] = False
        assert ir_to_doc(ir)["blocks"] == []


class TestTableRules:
    BORDER = {"top": "thin", "bottom": "thin", "left": "thin", "right": "thin"}

    def test_2列で左に塗りがある罫線領域はラベルと値のフォームになる(self):
        ir = make_ir([
            make_block("氏名", fill="#D9D9D9", borders=self.BORDER, grid_range="B2:C3"),
            make_block("山田 太郎", borders=self.BORDER, grid_range="D2:H3"),
        ])
        (block,) = ir_to_doc(ir)["blocks"]
        assert block == {"type": "labeled_value", "label": "氏名", "value": "山田 太郎"}

    def test_結合セルを含む表はHTMLテーブルで生成される(self):
        ir = make_ir([
            make_block("項目", fill="#eee", borders=self.BORDER, grid_range="B2:B3"),
            make_block("値", fill="#eee", borders=self.BORDER, grid_range="C2:D2"),
            make_block("a", fill="#eee", borders=self.BORDER, grid_range="C3"),
            make_block("b", fill="#eee", borders=self.BORDER, grid_range="D3"),
            make_block("行1", borders=self.BORDER, grid_range="B4"),
            make_block("x", borders=self.BORDER, grid_range="C4"),
            make_block("y", borders=self.BORDER, grid_range="D4"),
        ])
        md = doc_to_md(ir_to_doc(ir))
        assert "<table>" in md
        assert 'rowspan="2"' in md
        assert 'colspan="2"' in md

    def test_結合のない格子表はGFMパイプ表で生成される(self):
        ir = make_ir([
            make_block("月", fill="#eee", borders=self.BORDER, grid_range="B2"),
            make_block("売上", fill="#eee", borders=self.BORDER, grid_range="C2"),
            make_block("5月", borders=self.BORDER, grid_range="B3"),
            make_block("100", borders=self.BORDER, grid_range="C3"),
        ])
        md = doc_to_md(ir_to_doc(ir))
        assert "| 月 | 売上 |" in md
        assert "| 5月 | 100 |" in md
        assert "<table>" not in md


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_ルールベース変換はexpectedと完全一致する(sample_irs, name):
    md = doc_to_md(ir_to_doc(sample_irs[name]))
    expected = open(os.path.join(REPO, "samples", name, "expected.md"), encoding="utf-8").read()
    assert md == expected
