"""合成サンプルの統合テスト: IR スキーマ検証とテキスト網羅。

- 全サンプルの IR が schema/ir.schema.json(契約、design.md §3)に適合すること。
- 入力に置いた文字列が IR に漏れなく現れること(網羅性の考え方は design.md §4.2)。
- 不可視要素が可視性フラグで区別されること(design.md §6)。
"""

import importlib.util
import json
import os
import sys

import pytest
from jsonschema import Draft202012Validator

from xdd.extract import extract_workbook
from xdd.ir import build_ir

REPO = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
GENERATORS_DIR = os.path.join(REPO, "samples", "_generators")


def _load_generators():
    # generate_all は import 時に自身のディレクトリを sys.path に足すので追加操作は不要
    spec = importlib.util.spec_from_file_location(
        "generate_all", os.path.join(GENERATORS_DIR, "generate_all.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = _load_generators()
SAMPLE_NAMES = list(GEN.GENERATORS)  # サンプル集合の単一の真実源


@pytest.fixture(scope="module")
def schema_validator():
    with open(os.path.join(REPO, "schema", "ir.schema.json")) as f:
        return Draft202012Validator(json.load(f))


@pytest.fixture(scope="module")
def irs(tmp_path_factory):
    """全サンプルを生成して IR にしたもの。"""
    out = {}
    for name, gen in GEN.GENERATORS.items():
        path = str(tmp_path_factory.mktemp(name) / "input.xlsx")
        gen(path)
        diags = []
        sheets = extract_workbook(path, on_diag=diags.append)
        assert diags == [], f"{name}: unexpected diagnostics {diags}"
        out[name] = build_ir(path, sheets)
    return out


def _all_text(ir) -> str:
    return "\n".join(
        line["text"] for s in ir["sheets"] for b in s["blocks"] for line in b["lines"]
    )


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_IRがスキーマに適合する(irs, schema_validator, name):
    errors = list(schema_validator.iter_errors(irs[name]))
    assert errors == []


COVERAGE = {
    "application-form": ["休暇取得申請書", "山田 太郎", "連続5日以上", "承認"],
    "procedure-manual": [
        "Webサーバー再起動手順書",
        "sudo systemctl restart nginx",
        "5xx が返る場合",
        "バックアップを取得すること",  # テキストボックス内(図形抽出の網羅)
    ],
    "design-doc": ["販売管理システム", "設定値", "prd-web01", "8vCPU / 32GB"],
    "mixed-layout": ["月次報告書", "12,300千円", "社外秘", "下書きメモ"],
}


def test_網羅リストは全サンプルを覆う():
    """サンプルを追加したら COVERAGE への登録漏れをここで検出する。"""
    assert set(COVERAGE) == set(SAMPLE_NAMES)


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_入力の文字列がIRに漏れなく現れる(irs, name):
    text = _all_text(irs[name])
    for needle in COVERAGE[name]:
        assert needle in text, f"missing: {needle!r}"


def test_不可視要素は事由付きで区別される(irs):
    ir = irs["mixed-layout"]
    hidden = {
        line["text"]: b["hidden_reasons"]
        for s in ir["sheets"]
        for b in s["blocks"]
        if not b["visible"]
        for line in b["lines"]
    }

    def _reasons_of(needle: str) -> list:
        matches = [r for t, r in hidden.items() if needle in t]
        assert matches, f"hidden block not found: {needle!r} (hidden={hidden})"
        return matches[0]

    assert _reasons_of("社外秘") == ["hidden_row"]
    assert _reasons_of("TODO") == ["white_text"]
    assert _reasons_of("下書きメモ") == ["hidden_sheet"]


def test_インデント階層は実効開始Xの段差として現れる(irs):
    """手順書の 手順(全角1) と 補足(全角2) が異なるXにクラスタ可能であること。"""
    ir = irs["procedure-manual"]
    xs = {}
    for s in ir["sheets"]:
        for b in s["blocks"]:
            for line in b["lines"]:
                if "作業予定をチーム" in line["text"]:
                    xs["step"] = line["effective_x_pt"]
                if "監視停止は最大30分" in line["text"]:
                    xs["note"] = line["effective_x_pt"]
    assert set(xs) == {"step", "note"}, f"対象行が見つからない: {xs}"
    assert xs["note"] > xs["step"]
