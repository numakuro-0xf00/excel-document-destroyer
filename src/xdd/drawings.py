"""図形・テキストボックス抽出: xl/drawings/*.xml を直接パースする。

openpyxl は図形の中身を読めないため OOXML を直接読む(design.md §2.3[1])。
神Excel では本文が図形に入っているケースが多く、ここを落とすと致命的。
"""

from __future__ import annotations

import posixpath
import xml.etree.ElementTree as ET
import zipfile

_NS = {
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}
_R_ID = f"{{{_NS['r']}}}id"

_ANCHOR_TAGS = [f"{{{_NS['xdr']}}}{t}" for t in ("twoCellAnchor", "oneCellAnchor", "absoluteAnchor")]


def sheet_shapes(xlsx_path: str) -> dict[str, list[dict]]:
    """シート名 → 生シェイプのリスト。

    生シェイプ: {"anchor": {...}, "text": str, "font_size_pt": float}
    anchor は "from"(col, col_off_emu, row, row_off_emu)を必ず持ち、
    "to"(同形式)または "ext"(cx, cy EMU)のどちらかを持つ。
    absoluteAnchor は "pos"(x, y EMU)+ "ext"。
    """
    out: dict[str, list[dict]] = {}
    with zipfile.ZipFile(xlsx_path) as zf:
        names = set(zf.namelist())
        for sheet_name, sheet_part in _sheet_parts(zf):
            drawing_part = _drawing_part(zf, names, sheet_part)
            if drawing_part is None or drawing_part not in names:
                continue
            shapes = _parse_drawing(zf.read(drawing_part))
            if shapes:
                out[sheet_name] = shapes
    return out


def _sheet_parts(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    """workbook.xml + rels から (シート名, シートのパーツパス) を order どおり得る。"""
    rels = _relationships(zf, "xl/_rels/workbook.xml.rels")
    root = ET.fromstring(zf.read("xl/workbook.xml"))
    parts = []
    for sheet in root.iterfind("m:sheets/m:sheet", _NS):
        target = rels.get(sheet.get(_R_ID))
        if target:
            parts.append((sheet.get("name"), _resolve(target, base="xl")))
    return parts


def _drawing_part(zf: zipfile.ZipFile, names: set[str], sheet_part: str) -> str | None:
    """シートの rels から drawing パーツのパスを引く。"""
    d, f = posixpath.split(sheet_part)
    rels_path = f"{d}/_rels/{f}.rels"
    if rels_path not in names:
        return None
    root = ET.fromstring(zf.read(rels_path))
    for rel in root.iterfind("rel:Relationship", _NS):
        if rel.get("Type", "").endswith("/drawing"):
            return _resolve(rel.get("Target"), base=d)
    return None


def _relationships(zf: zipfile.ZipFile, rels_path: str) -> dict[str, str]:
    root = ET.fromstring(zf.read(rels_path))
    return {r.get("Id"): r.get("Target") for r in root.iterfind("rel:Relationship", _NS)}


def _resolve(target: str, base: str) -> str:
    if target.startswith("/"):
        return target[1:]
    return posixpath.normpath(posixpath.join(base, target))


def _parse_drawing(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    shapes = []
    for anchor in root:
        if anchor.tag not in _ANCHOR_TAGS:
            continue
        anc = _parse_anchor(anchor)
        if anc is None:
            continue
        # grpSp 内も含め、テキストを持ちうる sp をすべて拾う
        for sp in anchor.iter(f"{{{_NS['xdr']}}}sp"):
            shapes.append(
                {
                    "anchor": anc,
                    "text": _shape_text(sp),
                    "font_size_pt": _font_size(sp),
                }
            )
        # 画像・グラフ等テキストなしの図形要素も、図領域として記録する
        for tag in ("pic", "graphicFrame"):
            for _ in anchor.iter(f"{{{_NS['xdr']}}}{tag}"):
                shapes.append({"anchor": anc, "text": "", "font_size_pt": 11.0})
    return shapes


def _parse_anchor(anchor: ET.Element) -> dict | None:
    tag = anchor.tag.split("}")[1]
    if tag == "absoluteAnchor":
        pos = anchor.find("xdr:pos", _NS)
        ext = anchor.find("xdr:ext", _NS)
        if pos is None or ext is None:
            return None
        return {
            "pos": (int(pos.get("x")), int(pos.get("y"))),
            "ext": (int(ext.get("cx")), int(ext.get("cy"))),
        }
    frm = anchor.find("xdr:from", _NS)
    if frm is None:
        return None
    anc: dict = {"from": _marker(frm)}
    to = anchor.find("xdr:to", _NS)
    ext = anchor.find("xdr:ext", _NS)
    if to is not None:
        anc["to"] = _marker(to)
    elif ext is not None:
        anc["ext"] = (int(ext.get("cx")), int(ext.get("cy")))
    else:
        return None
    return anc


def _marker(el: ET.Element) -> tuple[int, int, int, int]:
    def _get(name: str) -> int:
        child = el.find(f"xdr:{name}", _NS)
        return int(child.text) if child is not None and child.text else 0

    return (_get("col"), _get("colOff"), _get("row"), _get("rowOff"))


def _shape_text(sp: ET.Element) -> str:
    """txBody の段落を改行で連結する。テキストは生のまま。"""
    tx = sp.find("xdr:txBody", _NS)
    if tx is None:
        return ""
    paragraphs = []
    for p in tx.iterfind("a:p", _NS):
        paragraphs.append("".join(t.text or "" for t in p.iterfind(".//a:t", _NS)))
    return "\n".join(paragraphs)


def _font_size(sp: ET.Element) -> float:
    for rpr in sp.iterfind(f".//{{{_NS['a']}}}rPr"):
        sz = rpr.get("sz")
        if sz:
            return int(sz) / 100.0
    return 11.0
