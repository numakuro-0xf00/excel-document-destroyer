"""抽出: xlsx を読み、IR のシート/ブロック構造に落とす。

- セル・書式・結合範囲・可視性は openpyxl で読む。
- 図形・テキストボックス・貼付画像は drawings.py が OOXML を直接読む。
- 貼付画像(xdr:pic)は kind: "image" ブロックとして格納する。sha256 は
  zip 内の画像バイナリから計算する(design.md §2.3[1])。
- 不可視要素(非表示シート・非表示行列・白文字)も抽出するが、
  可視性フラグで区別する(design.md §2.3[1], §6)。貼付画像も同様。
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import xml.etree.ElementTree as ET
import zipfile
from typing import Callable

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from . import drawings
from .geometry import SheetGeometry, WidthModel, emu_to_pt
from .normalize import text_lines, value_to_text

Diag = Callable[[dict], None]


def extract_workbook(path: str, model: WidthModel | None = None, on_diag: Diag | None = None) -> list[dict]:
    """ワークブック → IR シートのリスト。要素単位の失敗はスキップして診断を出す。"""
    model = model or WidthModel()
    diag = on_diag or (lambda d: None)

    wb = _load_workbook_resilient(path, diag)
    try:
        shapes_by_sheet = drawings.sheet_shapes(path)
    except Exception as e:  # 図形パーツの破損はブック全体を道連れにしない(§5)
        diag({"level": "warning", "where": "drawings", "error": str(e)})
        shapes_by_sheet = {}

    media_cache = _load_media_info(path, shapes_by_sheet, diag)

    sheets = []
    for index, ws in enumerate(wb.worksheets):
        try:
            sheets.append(
                _extract_sheet(
                    ws, index, shapes_by_sheet.get(ws.title, []), model, diag, media_cache
                )
            )
        except Exception as e:
            diag({"level": "error", "where": f"sheet:{ws.title}", "error": str(e)})
    return sheets


def _load_media_info(path: str, shapes_by_sheet: dict[str, list[dict]], diag: Diag) -> dict[str, dict]:
    """貼付画像が参照する media パス → {"sha256", "ext"} のキャッシュ。

    複数シート・複数シェイプが同一画像を参照しても zip 読み取りは1回で済む。
    """
    media_paths = {
        shape["image"]["media_path"]
        for shapes in shapes_by_sheet.values()
        for shape in shapes
        if shape.get("image") and shape["image"].get("media_path")
    }
    if not media_paths:
        return {}
    cache: dict[str, dict] = {}
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            for media_path in media_paths:
                if media_path not in names:
                    continue
                data = zf.read(media_path)
                cache[media_path] = {
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "ext": posixpath.splitext(media_path)[1].lstrip("."),
                }
    except Exception as e:  # 画像バイナリが読めなくてもセル抽出は続行する(§5)
        diag({"level": "warning", "where": "media", "error": str(e)})
    return cache


def _extract_sheet(ws, index: int, raw_shapes: list[dict], model: WidthModel, diag: Diag,
                   media_cache: dict[str, dict]) -> dict:
    sheet_visible = ws.sheet_state == "visible"
    max_row = max(ws.max_row or 1, 1)
    max_col = max(ws.max_column or 1, 1)

    # 図形アンカーはセル使用範囲の外に及びうるため、ジオメトリを拡張する
    shape_rows, shape_cols = _anchor_extent(raw_shapes)
    geo_rows = max(max_row, shape_rows)
    geo_cols = max(max_col, shape_cols)

    col_widths, col_hidden = _column_widths(ws, geo_cols, model)
    row_heights, row_hidden = _row_heights(ws, geo_rows, model)
    geo = SheetGeometry(
        [model.col_chars_to_pt(0.0 if h else w) for w, h in zip(col_widths, col_hidden)],
        [0.0 if h else h_pt for h_pt, h in zip(row_heights, row_hidden)],
    )

    merged = {}  # top-left coord -> range
    covered = set()  # top-left 以外の被結合セル
    for rng in ws.merged_cells.ranges:
        merged[(rng.min_row, rng.min_col)] = rng
        for row in range(rng.min_row, rng.max_row + 1):
            for col in range(rng.min_col, rng.max_col + 1):
                if (row, col) != (rng.min_row, rng.min_col):
                    covered.add((row, col))

    blocks = []
    for row_cells in ws.iter_rows(min_row=1, max_row=max_row, max_col=max_col):
        for cell in row_cells:
            key = (cell.row, cell.column)
            if key in covered:
                continue
            # 空セルでも罫線があれば残す: 申請書の「記入欄」など、
            # 罫線付き空欄はフォーム・表領域検出の材料になる
            if cell.value is None and not _has_border(cell):
                continue
            try:
                blocks.append(
                    _cell_block(ws, cell, merged.get(key), geo, index, model,
                                sheet_visible, row_hidden, col_hidden)
                )
            except Exception as e:
                diag({"level": "warning", "where": f"sheet:{ws.title}!{cell.coordinate}", "error": str(e)})

    for i, shape in enumerate(raw_shapes):
        try:
            blocks.append(_shape_block(shape, geo, index, i, model, sheet_visible, media_cache))
        except Exception as e:
            diag({"level": "warning", "where": f"sheet:{ws.title}#shape{i}", "error": str(e)})

    return {
        "name": ws.title,
        "visible": sheet_visible,
        "print_area": ws.print_area,
        "blocks": blocks,
    }


def _cell_block(ws, cell, rng, geo: SheetGeometry, sheet_index: int, model: WidthModel,
                sheet_visible: bool, row_hidden: list[bool], col_hidden: list[bool]) -> dict:
    if rng is not None:
        bounds = (rng.min_row, rng.min_col, rng.max_row, rng.max_col)
        grid_range = str(rng)
    else:
        bounds = (cell.row, cell.column, cell.row, cell.column)
        grid_range = cell.coordinate
    bbox = geo.bbox_pt(*bounds)

    font = cell.font
    font_size = float(font.sz or 11.0)
    font_rgb = _rgb(font.color)
    fill_rgb = _fill_rgb(cell.fill)
    align = cell.alignment
    indent_attr = int(align.indent or 0)

    hidden_reasons = []
    if not sheet_visible:
        hidden_reasons.append("hidden_sheet")
    if row_hidden[bounds[0] - 1]:
        hidden_reasons.append("hidden_row")
    if col_hidden[bounds[1] - 1]:
        hidden_reasons.append("hidden_col")
    if font_rgb == "#FFFFFF" and fill_rgb in (None, "#FFFFFF"):
        hidden_reasons.append("white_text")

    if cell.value is None:
        lines = []
    else:
        text = value_to_text(cell.value)
        lines = text_lines(text, bbox["x"], font_size, indent_attr, model)
    return {
        "id": f"s{sheet_index}:{grid_range}",
        "kind": "cell",
        "grid_range": grid_range,
        "bbox_pt": bbox,
        "visible": not hidden_reasons,
        "hidden_reasons": hidden_reasons,
        "style": {
            "font_name": font.name,
            "font_size_pt": font_size,
            "bold": bool(font.b),
            "font_color": font_rgb,
            "fill_color": fill_rgb,
            "align_h": align.horizontal,
            "align_v": align.vertical,
            "indent": indent_attr,
            "wrap": bool(align.wrapText),
        },
        "borders": _perimeter_borders(ws, *bounds),
        "lines": lines,
    }


def _shape_block(shape: dict, geo: SheetGeometry, sheet_index: int, ordinal: int,
                 model: WidthModel, sheet_visible: bool, media_cache: dict[str, dict]) -> dict:
    bbox = _shape_bbox(shape["anchor"], geo)
    font_size = shape["font_size_pt"]
    hidden_reasons = [] if sheet_visible else ["hidden_sheet"]
    image_info = shape.get("image")
    if image_info is not None:
        return _image_block(
            image_info, bbox, font_size, sheet_index, ordinal, hidden_reasons, media_cache
        )
    return {
        "id": f"s{sheet_index}:shape{ordinal}",
        "kind": "shape",
        "grid_range": None,
        "bbox_pt": bbox,
        "visible": not hidden_reasons,
        "hidden_reasons": hidden_reasons,
        "style": {
            "font_name": None,
            "font_size_pt": font_size,
            "bold": False,
            "font_color": None,
            "fill_color": None,
            "align_h": None,
            "align_v": None,
            "indent": 0,
            "wrap": True,
        },
        "borders": {"top": None, "bottom": None, "left": None, "right": None},
        "lines": text_lines(shape["text"], bbox["x"], font_size, 0, model),
    }


def _image_block(image_info: dict, bbox: dict, font_size: float, sheet_index: int, ordinal: int,
                 hidden_reasons: list[str], media_cache: dict[str, dict]) -> dict:
    """貼付画像(xdr:pic)由来の image ブロック(design.md §2.3[1]、schema kind: "image")。

    media 解決に失敗した場合(壊れた r:embed、media が zip 内に無い等)は
    例外を送出し、呼び出し元(_extract_sheet)の try/except で当該シェイプを
    スキップさせる(design.md §5、他の破損要素と同じ扱い)。
    """
    media_path = image_info.get("media_path")
    meta = media_cache.get(media_path) if media_path else None
    if meta is None:
        raise ValueError(f"unresolved image media: {media_path!r}")
    return {
        "id": f"s{sheet_index}:shape{ordinal}",
        "kind": "image",
        "grid_range": None,
        "bbox_pt": bbox,
        "visible": not hidden_reasons,
        "hidden_reasons": hidden_reasons,
        "style": {
            "font_name": None,
            "font_size_pt": font_size,
            "bold": False,
            "font_color": None,
            "fill_color": None,
            "align_h": None,
            "align_v": None,
            "indent": 0,
            "wrap": True,
        },
        "borders": {"top": None, "bottom": None, "left": None, "right": None},
        "lines": [],
        "image": {
            "path": None,
            "sha256": meta["sha256"],
            "ext": meta["ext"],
            "alt": image_info.get("alt") or "",
            "name": image_info.get("name") or "",
        },
    }


def _shape_bbox(anchor: dict, geo: SheetGeometry) -> dict:
    if "pos" in anchor:
        x, y = (emu_to_pt(v) for v in anchor["pos"])
        w, h = (emu_to_pt(v) for v in anchor["ext"])
    else:
        col, col_off, row, row_off = anchor["from"]
        x = geo.col_x(col + 1) + emu_to_pt(col_off)
        y = geo.row_y(row + 1) + emu_to_pt(row_off)
        if "to" in anchor:
            tcol, tcol_off, trow, trow_off = anchor["to"]
            w = geo.col_x(tcol + 1) + emu_to_pt(tcol_off) - x
            h = geo.row_y(trow + 1) + emu_to_pt(trow_off) - y
        else:
            w, h = (emu_to_pt(v) for v in anchor["ext"])
    return {"x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2)}


def _load_workbook_resilient(path: str, diag: Diag):
    """openpyxl は壊れた drawing パーツで load 自体が倒れる。

    その場合は drawing パーツを取り除いたコピーで再読込し、セル抽出を続行する
    (壊れた図形はブック全体を道連れにしない — design.md §5)。
    """
    try:
        return load_workbook(path, data_only=True)
    except Exception as first:
        try:
            wb = load_workbook(_strip_drawing_parts(path), data_only=True)
        except Exception:
            raise first
        diag(
            {
                "level": "warning",
                "where": "workbook",
                "error": f"drawing parts unreadable; stripped for cell extraction: {first}",
            }
        )
        return wb


def _strip_drawing_parts(path: str) -> io.BytesIO:
    """xl/drawings/* と、それを指す Relationship を除去したコピーを作る。"""
    with zipfile.ZipFile(path) as zf:
        entries = {n: zf.read(n) for n in zf.namelist()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zout:
        for name, data in entries.items():
            if name.startswith("xl/drawings/"):
                continue
            if name.startswith("xl/worksheets/_rels/"):
                data = _drop_drawing_rels(data)
            zout.writestr(name, data)
    out.seek(0)
    return out


def _drop_drawing_rels(data: bytes) -> bytes:
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    ET.register_namespace("", rel_ns)
    root = ET.fromstring(data)
    for rel in list(root):
        if rel.get("Type", "").endswith("/drawing"):
            root.remove(rel)
    return ET.tostring(root, xml_declaration=True, encoding="UTF-8")


def _anchor_extent(raw_shapes: list[dict]) -> tuple[int, int]:
    """図形アンカーが届く最大行・列(1-indexed、終端セルの次まで)。"""
    rows = cols = 0
    for shape in raw_shapes:
        for key in ("from", "to"):
            marker = shape["anchor"].get(key)
            if marker:
                col, _, row, _ = marker
                cols = max(cols, col + 2)
                rows = max(rows, row + 2)
    return rows, cols


def _column_widths(ws, max_col: int, model: WidthModel) -> tuple[list[float], list[bool]]:
    default = ws.sheet_format.defaultColWidth or model.default_col_width_chars
    widths = [default] * max_col
    hidden = [False] * max_col
    for dim in ws.column_dimensions.values():
        lo, hi = dim.min, dim.max
        if lo is None or hi is None:
            continue
        for col in range(lo, min(hi, max_col) + 1):
            if dim.width is not None:
                widths[col - 1] = dim.width
            hidden[col - 1] = bool(dim.hidden)
    return widths, hidden


def _row_heights(ws, max_row: int, model: WidthModel) -> tuple[list[float], list[bool]]:
    default = ws.sheet_format.defaultRowHeight or model.default_row_height_pt
    heights = [default] * max_row
    hidden = [False] * max_row
    for row, dim in ws.row_dimensions.items():
        if row <= max_row:
            if dim.height is not None:
                heights[row - 1] = dim.height
            hidden[row - 1] = bool(dim.hidden)
    return heights, hidden


def _perimeter_borders(ws, min_row: int, min_col: int, max_row: int, max_col: int) -> dict:
    """結合範囲の外周セルから辺ごとの罫線スタイルを拾う(最初の非 None)。"""

    def _first(cells, side: str):
        for c in cells:
            style = _side_style(c.border, side)
            if style:
                return style
        return None

    return {
        "top": _first((ws.cell(min_row, c) for c in range(min_col, max_col + 1)), "top"),
        "bottom": _first((ws.cell(max_row, c) for c in range(min_col, max_col + 1)), "bottom"),
        "left": _first((ws.cell(r, min_col) for r in range(min_row, max_row + 1)), "left"),
        "right": _first((ws.cell(r, max_col) for r in range(min_row, max_row + 1)), "right"),
    }


def _side_style(border, side: str) -> str | None:
    """辺の罫線スタイル。一部の辺だけ定義された Border では他の辺が None になりうる。"""
    s = getattr(border, side, None)
    return s.style if s is not None else None


def _has_border(cell) -> bool:
    return any(_side_style(cell.border, side) for side in ("top", "bottom", "left", "right"))


def _rgb(color) -> str | None:
    if color is None or color.type != "rgb" or not isinstance(color.rgb, str):
        return None  # theme カラーは v1 では未解決(既知の制限)
    return "#" + color.rgb[-6:].upper()


def _fill_rgb(fill) -> str | None:
    if fill is None or fill.patternType != "solid":
        return None
    return _rgb(fill.fgColor)
