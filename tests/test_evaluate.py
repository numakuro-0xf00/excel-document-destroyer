"""xdd-eval(cli/evaluate.py)の --assets-dir 統合テスト。

design.md §11・§2.3[1]: embedded-image サンプルに対して assets-dir を指定して
実行し、貼付画像のサイドカーファイルが実際に書き出されること、および
検証ゲート(doc-verify 相当)を通ることを、公開インターフェース
evaluate_sample 経由で確認する。
"""

import os

from conftest import REPO

from xdd.cli.evaluate import evaluate_sample


class TestEvaluateAssetsDir:
    def test_embeddedImageサンプルはassetsDir指定で画像が書き出されゲートを通る(self, tmp_path):
        sample_dir = os.path.join(REPO, "samples", "embedded-image")
        assets_dir = str(tmp_path / "assets")

        result, md = evaluate_sample(sample_dir, assets_dir=assets_dir)

        assert result["gate_pass"] is True

        written = os.listdir(assets_dir)
        assert len(written) == 2  # サンプルの画像2枚分
        for name in written:
            assert os.path.isfile(os.path.join(assets_dir, name))
            # 書き出したファイルへの参照が生成物(md)に含まれる(path が非 null で埋まっている)
            assert name in md

        # path 未解決時の代替テキスト表現(劣化マッピング)は残っていない
        assert "[画像:" not in md
