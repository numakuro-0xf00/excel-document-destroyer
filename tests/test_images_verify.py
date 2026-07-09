"""doc-verify の画像網羅性チェック(verify.verify の "images" セクション)のテスト。

design.md §2.3[5]・§9: IR 中の可視 image ブロックそれぞれについて、生成物中に
対応する画像参照(path を含む参照、または path が null の場合は代替テキスト
表現)が存在するかを検査する。欠落は不合格(pass: False)とする。
"""

from xdd.verify import verify


def make_ir(images=(), texts=()):
    """verify が参照する最小限の IR を組み立てる。"""

    def img_block(spec):
        return {
            "kind": "image",
            "visible": spec.get("visible", True),
            "lines": [],
            "image": {
                "path": spec.get("path"),
                "sha256": "0" * 64,
                "ext": "png",
                "alt": spec.get("alt", ""),
                "name": spec.get("name", "Picture 1"),
            },
        }

    def text_block(text):
        return {"kind": "cell", "visible": True, "lines": [{"text": text}]}

    blocks = [img_block(spec) for spec in images] + [text_block(t) for t in texts]
    return {"ir_version": "1.1", "sheets": [{"blocks": blocks}]}


class TestImageCoverage:
    def test_pathがある画像はmd中に参照があれば合格(self):
        ir = make_ir(images=[{"path": "assets/img-abc.png", "alt": "社印"}])
        report = verify(ir, "![社印](assets/img-abc.png)\n")
        assert report["images"] == {"total": 1, "hit": 1, "missing": []}
        assert report["pass"] is True

    def test_pathがある画像の参照がmdに無ければ欠落として報告される(self):
        ir = make_ir(images=[{"path": "assets/img-abc.png", "alt": "社印"}])
        report = verify(ir, "本文のみ\n")
        assert report["images"]["missing"] == [
            {"path": "assets/img-abc.png", "alt": "社印", "name": "Picture 1"}
        ]
        assert report["pass"] is False

    def test_pathがnullの画像は代替テキストがあれば合格(self):
        ir = make_ir(images=[{"path": None, "alt": "社印"}])
        report = verify(ir, "[画像: 社印]\n")
        assert report["images"]["missing"] == []
        assert report["pass"] is True

    def test_pathがnullで代替テキストも無ければ欠落として報告される(self):
        ir = make_ir(images=[{"path": None, "alt": "社印"}])
        report = verify(ir, "本文のみ\n")
        assert report["images"]["missing"] == [{"path": None, "alt": "社印", "name": "Picture 1"}]
        assert report["pass"] is False

    def test_altが空の場合はnameで代替テキストの有無が判定される(self):
        ir = make_ir(images=[{"path": None, "alt": "", "name": "Picture 2"}])
        report = verify(ir, "[画像: Picture 2]\n")
        assert report["images"]["missing"] == []
        assert report["pass"] is True

    def test_不可視画像は網羅性チェックの対象にならない(self):
        ir = make_ir(images=[{"path": "assets/img-hidden.png", "alt": "非表示", "visible": False}])
        report = verify(ir, "")
        assert report["images"] == {"total": 0, "hit": 0, "missing": []}
        assert report["pass"] is True

    def test_include_hiddenで不可視画像も対象になる(self):
        ir = make_ir(images=[{"path": "assets/img-hidden.png", "alt": "非表示", "visible": False}])
        report = verify(ir, "", include_hidden=True)
        assert report["images"]["total"] == 1
        assert report["images"]["missing"] != []
        assert report["pass"] is False

    def test_複数画像のうち1枚だけ欠落した場合は欠落分だけがmissingに載る(self):
        ir = make_ir(images=[
            {"path": "assets/img-aaa.png", "alt": "捺印", "name": "Picture 1"},
            {"path": "assets/img-bbb.png", "alt": "現場写真", "name": "Picture 2"},
        ])
        md = "![捺印](assets/img-aaa.png)\n"
        report = verify(ir, md)
        assert report["images"] == {
            "total": 2,
            "hit": 1,
            "missing": [{"path": "assets/img-bbb.png", "alt": "現場写真", "name": "Picture 2"}],
        }
        assert report["pass"] is False

    def test_画像参照行は幻覚検出の対象にならない(self):
        # path のハッシュ付きファイル名や alt は IR の lines コーパスに無いため、
        # 専用の images チェックに委ね、忠実性(幻覚)チェックの対象から除外する。
        ir = make_ir(images=[{"path": "assets/img-9f8e7d6c5b4a.png", "alt": "受領印の写真"}],
                     texts=["本文です。"])
        md = "本文です。\n\n![受領印の写真](assets/img-9f8e7d6c5b4a.png)\n"
        report = verify(ir, md)
        assert report["fidelity"]["hallucinations"] == []
        assert report["images"]["missing"] == []
        assert report["pass"] is True
