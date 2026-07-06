"""doc-verify(網羅性・忠実性の検証ゲート、design.md §2.3[5])のテスト。"""

import json
import os

import pytest
from conftest import REPO, SAMPLE_NAMES

from xdd.cli.doc_verify import main
from xdd.verify import content_chunks, verify


def make_ir(visible_texts=(), hidden_texts=()):
    """verify が参照する最小限の IR を組み立てる。"""

    def block(text, visible):
        return {
            "visible": visible,
            "lines": [{"text": t} for t in text.split("\n")],
        }

    return {
        "ir_version": "1.0",
        "sheets": [
            {
                "blocks": [block(t, True) for t in visible_texts]
                + [block(t, False) for t in hidden_texts]
            }
        ],
    }


class TestCoverage:
    def test_出力に無い可視行は欠落として報告される(self):
        ir = make_ir(["見出し", "本文です。"])
        report = verify(ir, "# 見出し\n")
        assert report["coverage"]["missing"] == ["本文です。"]
        assert report["pass"] is False

    def test_箇条書きマーカーの書き換えは欠落にならない(self):
        ir = make_ir(["　1) 作業を周知する。", "　　・補足がある。"])
        md = "1. 作業を周知する。\n   - 補足がある。\n"
        report = verify(ir, md)
        assert report["coverage"]["missing"] == []

    def test_全角半角と空白の差は吸収される(self):
        ir = make_ir(["提出日:2026年6月30日"])  # 全角コロン
        report = verify(ir, "提出日: 2026年6月30日\n")  # 半角コロン+空白
        assert report["coverage"]["missing"] == []

    def test_不可視要素は既定で突合対象にならない(self):
        ir = make_ir(["本文"], hidden_texts=["(社外秘)重要な数字"])
        report = verify(ir, "本文\n")
        assert report["pass"] is True

    def test_include_hiddenで不可視要素も対象になる(self):
        ir = make_ir(["本文"], hidden_texts=["(社外秘)重要な数字"])
        report = verify(ir, "本文\n", include_hidden=True)
        assert report["coverage"]["missing"] == ["(社外秘)重要な数字"]


class TestFidelity:
    def test_IRに由来しない文は幻覚として検出される(self):
        ir = make_ir(["業績は堅調に推移した。"])
        md = "業績は堅調に推移した。\nなお経費は大幅に削減された。\n"
        report = verify(ir, md)
        assert len(report["fidelity"]["hallucinations"]) == 1
        assert "経費は大幅に削減" in report["fidelity"]["hallucinations"][0]["chunk"]
        assert report["pass"] is False

    def test_ラベルと値の結合はIR断片の組み合わせなので幻覚にならない(self):
        ir = make_ir(["氏名", "山田 太郎"])
        report = verify(ir, "**氏名**: 山田 太郎\n")
        assert report["fidelity"]["hallucinations"] == []
        assert report["pass"] is True

    def test_行を跨ぐ偶然の一致は覆いに使われない(self):
        # 「所属長」は 所属/長期 の2行を跨いでしか作れない → 幻覚として残る
        ir = make_ir(["所属", "長期休暇"])
        report = verify(ir, "所属長の承認\n")
        assert report["fidelity"]["hallucinations"] != []


class TestContentChunks:
    def test_表の区切り行と空行は本文にならない(self):
        md = "| 月 | 売上 |\n| --- | --- |\n| 5月 | 100 |\n\n"
        chunks = content_chunks(md)
        assert chunks == ["月", "売上", "5月", "100"]

    def test_コードフェンスの中身は本文として残る(self):
        md = "```\nsudo restart\n```\n"
        assert content_chunks(md) == ["sudo restart"]

    def test_見出しと引用とリストのマーカーは剥がされる(self):
        md = "## 見出し\n> 引用文\n- 項目\n"
        assert content_chunks(md) == ["見出し", "引用文", "項目"]

    def test_HTMLタグは除去され中身が残る(self):
        md = "<table><tr><td>ホスト名</td><td>dev-web01</td></tr></table>\n"
        assert content_chunks(md) == ["ホスト名  dev-web01"]


class TestCli:
    def _write(self, tmp_path, ir, md):
        ir_path = tmp_path / "ir.json"
        md_path = tmp_path / "out.md"
        ir_path.write_text(json.dumps(ir), encoding="utf-8")
        md_path.write_text(md, encoding="utf-8")
        return str(ir_path), str(md_path)

    def test_合格時は終了コード0でレポートを出す(self, tmp_path, capsys):
        ir_path, md_path = self._write(tmp_path, make_ir(["本文"]), "本文\n")
        code = main([md_path, "--ir", ir_path])
        report = json.loads(capsys.readouterr().out)
        assert code == 0
        assert report["pass"] is True

    def test_幻覚検出時は終了コード1で大声で失敗する(self, tmp_path, capsys):
        ir_path, md_path = self._write(tmp_path, make_ir(["本文"]), "本文\n捏造された文章がある。\n")
        code = main([md_path, "--ir", ir_path])
        assert code == 1
        assert json.loads(capsys.readouterr().out)["pass"] is False

    def test_未知のIRメジャー版は拒否して終了コード2(self, tmp_path, capsys):
        ir = make_ir(["本文"])
        ir["ir_version"] = "2.0"
        ir_path, md_path = self._write(tmp_path, ir, "本文\n")
        code = main([md_path, "--ir", ir_path])
        captured = capsys.readouterr()
        assert code == 2
        assert captured.out == ""
        assert "ir_version" in captured.err


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_期待出力は検証ゲートを通る(sample_irs, name):
    """expected.md が IR に対して脱落も幻覚もないこと(期待出力自体の忠実性担保)。"""
    md = open(os.path.join(REPO, "samples", name, "expected.md"), encoding="utf-8").read()
    report = verify(sample_irs[name], md)
    assert report["coverage"]["missing"] == []
    assert report["fidelity"]["hallucinations"] == []
