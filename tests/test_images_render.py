"""画像ノード({type: "image"})の Markdown 生成(render_md.doc_to_md)のテスト。

劣化マッピング(design.md §9): path があれば `![alt](path)` として埋め込み
(alt が空なら name を代わりに使う)、path が null なら代替テキスト段落
`[画像: <alt または name>]` を出力する。
"""

from xdd.render_md import doc_to_md


def make_doc(blocks):
    return {"doc_version": "1.0", "blocks": blocks}


class TestImageRender:
    def test_pathがある場合は画像参照になる(self):
        doc = make_doc([
            {"type": "image", "path": "assets/img-abc123.png", "alt": "社印", "name": "Picture 1"}
        ])
        assert doc_to_md(doc) == "![社印](assets/img-abc123.png)\n"

    def test_altが空ならnameを代わりに使う(self):
        doc = make_doc([
            {"type": "image", "path": "assets/img-abc123.png", "alt": "", "name": "Picture 1"}
        ])
        assert doc_to_md(doc) == "![Picture 1](assets/img-abc123.png)\n"

    def test_pathがnullなら代替テキスト段落になる(self):
        doc = make_doc([{"type": "image", "path": None, "alt": "社印", "name": "Picture 1"}])
        assert doc_to_md(doc) == "[画像: 社印]\n"

    def test_pathがnullでaltも空ならnameで代替テキストになる(self):
        doc = make_doc([{"type": "image", "path": None, "alt": "", "name": "Picture 1"}])
        assert doc_to_md(doc) == "[画像: Picture 1]\n"

    def test_前後の段落との間に空行を挟んで配置される(self):
        doc = make_doc([
            {"type": "paragraph", "text": "本文", "bold": False},
            {"type": "image", "path": "assets/img.png", "alt": "図", "name": "Picture 1"},
            {"type": "paragraph", "text": "続き", "bold": False},
        ])
        assert doc_to_md(doc) == "本文\n\n![図](assets/img.png)\n\n続き\n"

    def test_altにMarkdown記法文字を含んでもエスケープされない_現状仕様の固定(self):
        """alt 中の `]` 等はエスケープしない。paragraph 等の既存ノードと同様、
        Markdown 記法文字をエスケープしないのは意図的な現状の制限であり、
        この振る舞いをピン留めする(壊れた Markdown が出力されうることの記録)。
        """
        doc = make_doc([
            {"type": "image", "path": "assets/img.png", "alt": "図1]注記", "name": "Picture 1"}
        ])
        assert doc_to_md(doc) == "![図1]注記](assets/img.png)\n"

    def test_順序付きリストの間にimageが挟まると番号は1から振り直される_現状仕様の固定(self):
        """image ブロックはリスト外ノードとして扱われ counters をリセットするため、
        list_item - image - list_item という並びでは後続の番号が1から再開する。
        意図的な設計変更ではなく現状挙動のピン留め(design.md の解釈対象外)。
        """
        doc = make_doc([
            {"type": "list_item", "level": 1, "ordered": True, "text": "手順1"},
            {"type": "list_item", "level": 1, "ordered": True, "text": "手順2"},
            {"type": "image", "path": "assets/img.png", "alt": "図", "name": "Picture 1"},
            {"type": "list_item", "level": 1, "ordered": True, "text": "手順3"},
        ])
        assert doc_to_md(doc) == (
            "1. 手順1\n2. 手順2\n\n![図](assets/img.png)\n\n1. 手順3\n"
        )
