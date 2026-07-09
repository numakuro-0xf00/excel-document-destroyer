"""生成: 論理文書ツリー → Markdown。機械的な変換であり曖昧さを持ち込まない。

劣化マッピング(design.md §9): セル結合(rowspan/colspan)を含む表は
HTML テーブルとして埋め込み、結合のない格子表のみ GFM パイプ表にする。
画像ノードは `path` があれば `![alt](path)` として埋め込み(alt が空なら
name を代わりに使う)、`path` が null なら代替テキスト段落
`[画像: <alt または name>]` を出力する(サイドカー未書き出し時の劣化)。
"""

from __future__ import annotations

import html


def doc_to_md(doc: dict) -> str:
    out: list[str] = []
    counters: dict[int, int] = {}  # 順序付きリストの level → 連番
    in_list = False

    for block in doc["blocks"]:
        kind = block["type"]
        if kind == "list_item":
            if not in_list and out and out[-1] != "":
                out.append("")
            in_list = True
        elif kind != "code":  # リスト直下のコードは番号を切らない
            if in_list:
                out.append("")
            in_list = False
            counters = {}

        if kind == "heading":
            out += [f"{'#' * block['level']} {block['text']}", ""]
        elif kind == "paragraph":
            out += [block["text"], ""]
        elif kind == "labeled_value":
            out += [f"**{block['label']}**: {block['value']}", ""]
        elif kind == "quote":
            out += [f"> {line}" for line in block["text"].split("\n")]
            out.append("")
        elif kind == "list_item":
            level = block["level"]
            indent = "   " * (level - 1)
            for deeper in [lv for lv in counters if lv > level]:
                del counters[deeper]
            if block["ordered"]:
                counters[level] = counters.get(level, 0) + 1
                marker = f"{counters[level]}."
            else:
                marker = "-"
            out.append(f"{indent}{marker} {block['text']}")
        elif kind == "code":
            indent = "   " if in_list else ""
            out += ["", f"{indent}```"]
            out += [indent + line for line in block["text"].split("\n")]
            out += [f"{indent}```", ""]
        elif kind == "table":
            out += _table_md(block)
            out.append("")
        elif kind == "image":
            alt = block["alt"] or block["name"]
            if block["path"]:
                out += [f"![{alt}]({block['path']})", ""]
            else:
                out += [f"[画像: {alt}]", ""]

    text = "\n".join(out).rstrip("\n") + "\n"
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text


def _table_md(block: dict) -> list[str]:
    rows = block["rows"]
    has_span = any(c["rowspan"] > 1 or c["colspan"] > 1 for row in rows for c in row)
    if not has_span:
        return _gfm_table(rows)
    return _html_table(rows, block["header_rows"])


def _gfm_table(rows: list[list[dict]]) -> list[str]:
    def line(cells):
        return "| " + " | ".join(c["text"].replace("\n", " ") for c in cells) + " |"

    ncols = len(rows[0])
    out = [line(rows[0]), "| " + " | ".join(["---"] * ncols) + " |"]
    out += [line(r) for r in rows[1:]]
    return out


def _html_table(rows: list[list[dict]], header_rows: int) -> list[str]:
    out = ["<table>"]
    for i, row in enumerate(rows):
        tag = "th" if i < header_rows else "td"
        cells = []
        for c in row:
            attrs = ""
            if c["rowspan"] > 1:
                attrs += f' rowspan="{c["rowspan"]}"'
            if c["colspan"] > 1:
                attrs += f' colspan="{c["colspan"]}"'
            cells.append(f"<{tag}{attrs}>{html.escape(c['text'])}</{tag}>")
        out.append("  <tr>" + "".join(cells) + "</tr>")
    out.append("</table>")
    return out
