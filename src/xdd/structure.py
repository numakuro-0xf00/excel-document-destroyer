"""構造解析(方式A: ルールベース)。IR → 論理文書ツリー。

曖昧な解釈をこの段に閉じ込める(design.md §2.3[3])。v1 のルール:

- 罫線ブロックを矩形の隣接で領域にまとめ、2列でラベル側に塗りがあれば
  ラベル:値フォーム、それ以外は表とする。ヘッダ行は塗りの連続行。
- 罫線のないブロックはフロー(見出し・段落・リスト・コード)として、
  フォントサイズ・太字・塗り・実効開始Xのクラスタから判定する。
- 図形(テキストボックス)は引用ブロックにする。
- 画像ブロック(kind: "image")は解釈せず image ノードにそのまま変換する。

既知の限界(v1): 行中タブの疑似表は段落のまま。番号・記号の種別は保存しない。
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter

X_TOL = 3.0  # 実効開始Xのクラスタ許容幅 (pt)

_ORDERED_RE = re.compile(r"^\(?\d{1,3}[).。]\s*")
_BULLET_RE = re.compile(r"^[・･\-*]\s*")
_NOTE_RE = re.compile(r"^※\s*")
_ASCII_RE = re.compile(r"^[\x20-\x7E]+$")
_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")


def ir_to_doc(ir: dict) -> dict:
    blocks: list[dict] = []
    for sheet in ir["sheets"]:
        if not sheet["visible"]:
            continue
        visible = [b for b in sheet["blocks"] if b["visible"]]
        blocks.extend(_sheet_to_blocks(visible))
    return {"doc_version": "1.0", "blocks": blocks}


# ---------------------------------------------------------------- 領域分割


def _rect(block: dict) -> tuple[int, int, int, int]:
    """grid_range → (min_row, min_col, max_row, max_col)。"""
    parts = block["grid_range"].split(":")
    r1, c1 = _ref(parts[0])
    r2, c2 = _ref(parts[-1])
    return (r1, c1, r2, c2)


def _ref(ref: str) -> tuple[int, int]:
    m = _REF_RE.match(ref)
    letters, digits = m.group(1), m.group(2)
    col = 0
    for ch in letters:
        col = col * 26 + (ord(ch) - 64)
    return int(digits), col


def _adjacent(a: tuple, b: tuple) -> bool:
    """矩形 a を1マス広げたとき b と交差するか。"""
    ar1, ac1, ar2, ac2 = a
    br1, bc1, br2, bc2 = b
    return not (ar2 + 1 < br1 or br2 + 1 < ar1 or ac2 + 1 < bc1 or bc2 + 1 < ac1)


def _regions(bordered: list[dict]) -> list[list[dict]]:
    """罫線ブロックを隣接でグルーピングする(BFS)。"""
    rects = [_rect(b) for b in bordered]
    unvisited = set(range(len(bordered)))
    regions = []
    while unvisited:
        queue = [unvisited.pop()]
        member = list(queue)
        while queue:
            i = queue.pop()
            for j in list(unvisited):
                if _adjacent(rects[i], rects[j]):
                    unvisited.discard(j)
                    queue.append(j)
                    member.append(j)
        regions.append([bordered[i] for i in member])
    return regions


def _block_text(block: dict) -> str:
    return "\n".join(line["text"] for line in block["lines"]).strip()


def _grid(region: list[dict]) -> tuple[list[list[dict]], int]:
    """領域を論理グリッドに正規化し、(行のリスト, ヘッダ行数) を返す。"""
    rects = {id(b): _rect(b) for b in region}
    row_starts = sorted({r[0] for r in rects.values()})
    col_starts = sorted({r[1] for r in rects.values()})

    rows: list[list[dict]] = [[] for _ in row_starts]
    for b in region:
        r1, c1, r2, c2 = rects[id(b)]
        ri = row_starts.index(r1)
        ci = col_starts.index(c1)
        rowspan = bisect_right(row_starts, r2) - ri
        colspan = bisect_right(col_starts, c2) - ci
        rows[ri].append(
            {
                "col": ci,
                "text": _block_text(b),
                "rowspan": rowspan,
                "colspan": colspan,
                "fill": b["style"]["fill_color"] is not None,
            }
        )
    for row in rows:
        row.sort(key=lambda c: c["col"])

    header_rows = 0
    for row in rows:
        if row and all(c["fill"] for c in row):
            header_rows += 1
        else:
            break
    return rows, header_rows


def _region_blocks(region: list[dict]) -> list[dict]:
    """罫線領域 → labeled_value 列または table。"""
    rows, header_rows = _grid(region)
    is_labeled = (
        len(rows) >= 1
        and all(len(r) == 2 for r in rows)
        and all(r[0]["fill"] and not r[1]["fill"] for r in rows)
    )
    if is_labeled:
        return [
            {"type": "labeled_value", "label": r[0]["text"], "value": r[1]["text"]}
            for r in rows
        ]
    cells = [
        [{"text": c["text"], "rowspan": c["rowspan"], "colspan": c["colspan"]} for c in row]
        for row in rows
    ]
    return [{"type": "table", "header_rows": header_rows, "rows": cells}]


# ---------------------------------------------------------------- フロー解析


def _cluster_rank(x: float, clusters: list[float]) -> int:
    """x より確実に左にあるクラスタの数 = ネストの深さ(0始まり)。"""
    return sum(1 for c in clusters if c < x - X_TOL)


def _clusters(xs: list[float]) -> list[float]:
    clusters: list[float] = []
    for x in sorted(xs):
        if not clusters or x - clusters[-1] > X_TOL:
            clusters.append(x)
    return clusters


def _flow_blocks(flow: list[dict]) -> list[tuple[float, float, dict]]:
    """フロー行 → (y, x, docブロック) のリスト。"""
    out: list[tuple[float, float, dict]] = []
    lines = []  # (y, x_eff, line, style, kind)
    for b in flow:
        if b["kind"] == "image":
            # 貼付画像は解釈せずそのまま doc ノードへ通す(design.md §2.3[3])
            img = b["image"]
            out.append((b["bbox_pt"]["y"], b["bbox_pt"]["x"], {
                "type": "image",
                "path": img["path"],
                "alt": img["alt"],
                "name": img["name"],
            }))
            continue
        if b["kind"] == "shape":
            # テキストボックスは複数行まとめて1つの引用ブロックにする
            text = "\n".join(line["text"] for line in b["lines"]).strip()
            if text:
                out.append((b["bbox_pt"]["y"], b["bbox_pt"]["x"], {"type": "quote", "text": text}))
            continue
        for i, line in enumerate(b["lines"]):
            if not line["text"].strip():
                continue
            y = b["bbox_pt"]["y"] + i * 0.01  # セル内の行順を保つ
            lines.append((y, line["effective_x_pt"], line, b["style"], b["kind"]))

    cell_lines = [(y, x, line["text"], style, kind) for y, x, line, style, kind in lines]
    body_size = _body_size(cell_lines)
    heading_sizes = sorted(
        {l[3]["font_size_pt"] for l in cell_lines if l[3]["font_size_pt"] > body_size},
        reverse=True,
    )
    # リストレベルの基準クラスタ。※(注記)や太字疑似見出しは含めない
    marker_xs = _clusters(
        [x for _, x, text, style, kind in cell_lines
         if kind == "cell"
         and (_ORDERED_RE.match(text.strip()) or _BULLET_RE.match(text.strip()))
         and not style["bold"]
         and not _is_heading(style, body_size, heading_sizes)]
    )

    for y, x, line, style, kind in lines:
        text = line["text"]
        stripped = text.strip()
        if _is_heading(style, body_size, heading_sizes):
            level = (
                heading_sizes.index(style["font_size_pt"]) + 1
                if style["font_size_pt"] in heading_sizes
                else len(heading_sizes) + 1
            )
            # 太字の疑似見出し(「・全体所感」)はマーカーを剥がす
            out.append((y, x, {"type": "heading", "level": level, "text": _BULLET_RE.sub("", stripped)}))
        elif _BULLET_RE.match(stripped) and style["bold"]:
            # 太字のビュレット行は疑似見出し(「・全体所感」パターン)
            out.append((y, x, {
                "type": "heading",
                "level": len(heading_sizes) + 1,
                "text": _BULLET_RE.sub("", stripped),
            }))
        elif _ORDERED_RE.match(stripped) or _BULLET_RE.match(stripped):
            level = _cluster_rank(x, marker_xs) + 1
            body = _ORDERED_RE.sub("", stripped) if _ORDERED_RE.match(stripped) else _BULLET_RE.sub("", stripped)
            out.append((y, x, {
                "type": "list_item",
                "level": level,
                "ordered": bool(_ORDERED_RE.match(stripped)),
                "text": body,
            }))
        elif _NOTE_RE.match(stripped) and marker_xs and x > marker_xs[0] + X_TOL:
            # リストより深い位置の「※」は注記のネスト項目
            out.append((y, x, {
                "type": "list_item",
                "level": _cluster_rank(x, marker_xs) + 1,
                "ordered": False,
                "text": stripped,
            }))
        elif _ASCII_RE.match(stripped) and marker_xs and x > marker_xs[-1] + X_TOL:
            # リストより深い位置の ASCII 行はコマンド等のコード
            out.append((y, x, {"type": "code", "text": stripped}))
        elif len(line["inline_tabs"]) == 1:
            # 行中タブ1つはラベル:値の疑似表(design.md §8)
            pos = line["inline_tabs"][0]
            out.append((y, x, {
                "type": "labeled_value",
                "label": text[:pos].strip().rstrip(":: "),
                "value": text[pos + 1:].strip(),
            }))
        else:
            out.append((y, x, {"type": "paragraph", "text": stripped, "bold": style["bold"]}))
    return out


def _is_marked(text: str) -> bool:
    return bool(_ORDERED_RE.match(text) or _BULLET_RE.match(text) or _NOTE_RE.match(text))


def _is_heading(style: dict, body_size: float, heading_sizes: list[float]) -> bool:
    return style["font_size_pt"] > body_size or (style["bold"] and style["fill_color"] is not None) or (
        style["bold"] and style["font_size_pt"] == body_size and heading_sizes == []
    )


def _body_size(cell_lines: list) -> float:
    """本文のフォントサイズ = 最頻値。同数なら小さい方(本文は見出しより小さい)。"""
    sizes = Counter(l[3]["font_size_pt"] for l in cell_lines)
    if not sizes:
        return 11.0
    top = max(sizes.values())
    return min(size for size, count in sizes.items() if count == top)


# ---------------------------------------------------------------- シート統合


def _sheet_to_blocks(visible: list[dict]) -> list[dict]:
    cells = [b for b in visible if b["kind"] == "cell"]
    shapes = [b for b in visible if b["kind"] == "shape"]
    images = [b for b in visible if b["kind"] == "image"]
    bordered = [b for b in cells if any(v for v in b["borders"].values())]
    flow = [b for b in cells if b not in bordered] + shapes + images

    entries: list[tuple[float, float, dict]] = []
    for region in _regions(bordered):
        y = min(b["bbox_pt"]["y"] for b in region)
        x = min(b["bbox_pt"]["x"] for b in region)
        for i, blk in enumerate(_region_blocks(region)):
            entries.append((y + i * 0.01, x, blk))
    entries.extend(_flow_blocks(flow))

    entries.sort(key=lambda e: (e[0], e[1]))
    return _merge_paragraphs([e[2] for e in entries])


def _merge_paragraphs(blocks: list[dict]) -> list[dict]:
    """連続する段落を1つに畳む(ソフト改行で連結)。

    太字の段落はラベル的な独立行(「※ 注意事項」等)なので畳まない。
    """
    out: list[dict] = []
    for b in blocks:
        if (
            b["type"] == "paragraph"
            and not b.get("bold")
            and out
            and out[-1]["type"] == "paragraph"
            and not out[-1].get("bold")
        ):
            out[-1]["text"] += "\n" + b["text"]
        else:
            out.append(b)
    return out
