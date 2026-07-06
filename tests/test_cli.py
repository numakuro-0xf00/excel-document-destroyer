"""xlsx2ir CLI の規約(design.md §5)のテスト: stdout/stderr 分離と終了コード。"""

import json

from openpyxl import Workbook

from xdd.cli.xlsx2ir import main


def test_成功時は終了コード0でstdoutにIRのみを出す(tmp_path, capsys):
    path = str(tmp_path / "ok.xlsx")
    wb = Workbook()
    wb.active["A1"] = "内容"
    wb.save(path)

    code = main([path])

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    ir = json.loads(captured.out)
    assert ir["ir_version"] == "1.0"


def test_部分失敗時は終了コード3でIRと診断の両方を出す(broken_drawing_workbook, capsys):
    code = main([broken_drawing_workbook()])

    captured = capsys.readouterr()
    assert code == 3
    ir = json.loads(captured.out)  # 部分失敗でも stdout には完全な IR が出る
    assert ir["ir_version"] == "1.0"
    diag = json.loads(captured.err.strip().splitlines()[0])
    assert diag["level"] == "warning"
    assert diag["tool"] == "xlsx2ir"


def test_開けないファイルは終了コード1でstderrに構造化診断を出す(tmp_path, capsys):
    code = main([str(tmp_path / "nonexistent.xlsx")])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    diag = json.loads(captured.err.strip().splitlines()[0])
    assert diag["level"] == "fatal"
