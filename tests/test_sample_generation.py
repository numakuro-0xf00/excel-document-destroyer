"""合成サンプル生成器の決定性テスト。

CLAUDE.md・samples/README.md は「サンプルは決定的に生成する」ことを規約として
いる。openpyxl は既定で docProps/core.xml の created/modified や zip エントリの
タイムスタンプに現在時刻を書き込むため、素朴には非決定的になる
(samples/_generators/common.py の new_workbook/normalize_xlsx で固定化している)。
ここでは実際に同じ生成器を2回呼び、出力バイトが完全一致することを回帰的に守る。
"""

from conftest import GEN


def test_生成器は2回呼んでもバイト同一のxlsxを作る(tmp_path):
    """生成が速い application-form を代表として使う(全サンプル分は不要)。"""
    gen = GEN.GENERATORS["application-form"]
    path_a = tmp_path / "a.xlsx"
    path_b = tmp_path / "b.xlsx"

    gen(str(path_a))
    gen(str(path_b))

    assert path_a.read_bytes() == path_b.read_bytes()
