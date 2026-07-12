"""サンプル生成の共通ヘルパー。

神Excel の典型手法(方眼紙グリッド、セル結合、全角スペースインデント、
罫線フォーム、テキストボックス)を再現する。
"""

from __future__ import annotations

import datetime
import re
import zipfile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, range_boundaries

THIN = Side(style="thin")
BORDER_ALL = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)

# サンプルは完全に決定的に生成する規約(CLAUDE.md・samples/README.md)。
# openpyxl は既定で docProps/core.xml の created/modified に現在時刻を書き込み、
# zipfile も各エントリの mtime に現在時刻を書き込むため、両方を固定日時にする。
#
# 注意: openpyxl の save_workbook() は保存直前に
# `workbook.properties.modified = datetime.now(...)` を無条件に上書きするため
# (openpyxl/writer/excel.py)、保存前に wb.properties.modified を設定しても
# 効果がない。そのため modified は保存後に docProps/core.xml のテキストを
# 直接書き換えて固定する(created は上書きされないが、念のため同じ処理で揃える)。
FIXED_DATETIME = datetime.datetime(2026, 1, 1, 0, 0, 0)
_FIXED_ZIP_DATE_TIME = (2026, 1, 1, 0, 0, 0)
_FIXED_CORE_TIMESTAMP = b"2026-01-01T00:00:00Z"
_CORE_TIMESTAMP_RE = re.compile(
    rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)"
)


def new_workbook() -> Workbook:
    """docProps の created を固定日時にした Workbook を作る(modified は normalize_xlsx で固定)。"""
    wb = Workbook()
    wb.properties.created = FIXED_DATETIME
    wb.properties.modified = FIXED_DATETIME
    return wb


def normalize_xlsx(path: str) -> None:
    """保存済み xlsx の非決定要素(zip タイムスタンプ・docProps の日時)を固定する。

    openpyxl(および本モジュールの add_textbox/add_images)は zip 書き込み時に
    zipfile 標準の挙動で各エントリへ現在時刻を書き込み、さらに
    docProps/core.xml の created/modified にも現在時刻を書き込む。内容(CRC・
    順序)は変えずにこれらのタイムスタンプだけを固定し、再生成のたびにバイト
    差分が出るのを防ぐ。
    """
    with zipfile.ZipFile(path) as zf:
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]
    entries = [
        (info, _CORE_TIMESTAMP_RE.sub(rb"\g<1>" + _FIXED_CORE_TIMESTAMP + rb"\g<2>", data))
        if info.filename == "docProps/core.xml"
        else (info, data)
        for info, data in entries
    ]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for info, data in entries:
            new_info = zipfile.ZipInfo(info.filename, date_time=_FIXED_ZIP_DATE_TIME)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            zf.writestr(new_info, data)


_DRAWING_CT = "application/vnd.openxmlformats-officedocument.drawing+xml"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_DRAWING_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
_IMAGE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"


def grid(ws, ncols: int = 30, width: float = 2.5) -> None:
    """方眼紙グリッド: 全列を狭い等幅にする。"""
    for i in range(1, ncols + 1):
        ws.column_dimensions[get_column_letter(i)].width = width


def put(
    ws,
    ref: str,
    text=None,
    *,
    size: float = 11,
    bold: bool = False,
    fill: str | None = None,
    color: str | None = None,
    halign: str = "left",
    valign: str = "center",
    wrap: bool = False,
    border: bool = False,
):
    """ref("B2" または "B2:D4")にテキストと書式を置く。範囲なら結合する。"""
    if ":" in ref:
        ws.merge_cells(ref)
    cell = ws[ref.split(":")[0]]
    if text is not None:
        cell.value = text
    cell.font = Font(
        name="MS PGothic", size=size, bold=bold, color=color.lstrip("#") if color else None
    )
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill.lstrip("#"))
    cell.alignment = Alignment(horizontal=halign, vertical=valign, wrap_text=wrap)
    if border:
        box(ws, ref)
    return cell


def box(ws, ref: str) -> None:
    """範囲内の全セルに罫線を引く。"""
    min_col, min_row, max_col, max_row = range_boundaries(ref if ":" in ref else f"{ref}:{ref}")
    for row in range(min_row, max_row + 1):
        for col in range(min_col, max_col + 1):
            ws.cell(row, col).border = BORDER_ALL


def add_textbox(
    xlsx_path: str,
    lines: list[str],
    *,
    sheet_no: int = 1,
    from_cell: tuple[int, int] = (1, 18),
    to_cell: tuple[int, int] = (12, 22),
    font_size_pt: float = 11.0,
) -> None:
    """保存済み xlsx にテキストボックスを注入する。

    openpyxl は図形を書けないため、OOXML パーツ(drawing XML・rels・
    Content_Types)を直接追加する。from_cell / to_cell は (col, row) の 0-index。
    """
    sheet_part = f"xl/worksheets/sheet{sheet_no}.xml"
    rels_part = f"xl/worksheets/_rels/sheet{sheet_no}.xml.rels"

    with zipfile.ZipFile(xlsx_path) as zf:
        entries = {n: zf.read(n) for n in zf.namelist()}

    entries["xl/drawings/drawing1.xml"] = _drawing_xml(lines, from_cell, to_cell, font_size_pt)

    ct = entries["[Content_Types].xml"].decode("utf-8")
    override = f'<Override PartName="/xl/drawings/drawing1.xml" ContentType="{_DRAWING_CT}"/>'
    entries["[Content_Types].xml"] = ct.replace("</Types>", override + "</Types>").encode("utf-8")

    rel = f'<Relationship Id="rIdDrw1" Type="{_DRAWING_REL}" Target="../drawings/drawing1.xml"/>'
    if rels_part in entries:
        rels = entries[rels_part].decode("utf-8").replace("</Relationships>", rel + "</Relationships>")
    else:
        rels = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_REL_NS}">{rel}</Relationships>'
    entries[rels_part] = rels.encode("utf-8")

    sheet = entries[sheet_part].decode("utf-8")
    drawing_el = (
        '<drawing xmlns:rr="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        ' rr:id="rIdDrw1"/>'
    )
    sheet = re.sub(r"</worksheet>\s*$", drawing_el + "</worksheet>", sheet)
    entries[sheet_part] = sheet.encode("utf-8")

    with zipfile.ZipFile(xlsx_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def add_images(
    xlsx_path: str,
    images: list[dict],
    *,
    sheet_no: int = 1,
) -> None:
    """保存済み xlsx に貼付画像(xdr:pic)を注入する。

    openpyxl は画像貼付を`ws.add_image`で行えるが、代替テキスト(`cNvPr@descr`)
    を確実に制御するため、テキストボックス(add_textbox)と同様に OOXML
    パーツを直接追加する(design.md §2.3[1] の xdr:pic 構造をそのまま再現する)。

    images の各要素は次のキーを持つ辞書:
    - "data": 画像バイナリ(bytes)。拡張子は常に png として扱う。
    - "name": `xdr:cNvPr@name`
    - "alt": `xdr:cNvPr@descr`。空文字/省略なら descr 属性自体を出力しない
      (「altテキストなし」の画像を再現する)。
    - "from_cell" / "to_cell": (col, row) の 0-index アンカー範囲。
    """
    sheet_part = f"xl/worksheets/sheet{sheet_no}.xml"
    rels_part = f"xl/worksheets/_rels/sheet{sheet_no}.xml.rels"

    with zipfile.ZipFile(xlsx_path) as zf:
        entries = {n: zf.read(n) for n in zf.namelist()}

    for i, img in enumerate(images, start=1):
        entries[f"xl/media/image{i}.png"] = img["data"]

    entries["xl/drawings/drawing1.xml"] = _pics_drawing_xml(images)

    ct = entries["[Content_Types].xml"].decode("utf-8")
    if 'Extension="png"' not in ct:
        insert_at = ct.index(">", ct.index("<Types")) + 1
        ct = ct[:insert_at] + '<Default Extension="png" ContentType="image/png"/>' + ct[insert_at:]
    override = f'<Override PartName="/xl/drawings/drawing1.xml" ContentType="{_DRAWING_CT}"/>'
    if override not in ct:
        ct = ct.replace("</Types>", override + "</Types>")
    entries["[Content_Types].xml"] = ct.encode("utf-8")

    drawing_rels = "".join(
        f'<Relationship Id="rId{i}" Type="{_IMAGE_REL}" Target="../media/image{i}.png"/>'
        for i in range(1, len(images) + 1)
    )
    entries["xl/drawings/_rels/drawing1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_REL_NS}">{drawing_rels}</Relationships>'
    ).encode("utf-8")

    rel = f'<Relationship Id="rIdDrw1" Type="{_DRAWING_REL}" Target="../drawings/drawing1.xml"/>'
    if rels_part in entries:
        rels = entries[rels_part].decode("utf-8").replace("</Relationships>", rel + "</Relationships>")
    else:
        rels = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_REL_NS}">{rel}</Relationships>'
    entries[rels_part] = rels.encode("utf-8")

    sheet = entries[sheet_part].decode("utf-8")
    drawing_el = (
        '<drawing xmlns:rr="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        ' rr:id="rIdDrw1"/>'
    )
    sheet = re.sub(r"</worksheet>\s*$", drawing_el + "</worksheet>", sheet)
    entries[sheet_part] = sheet.encode("utf-8")

    with zipfile.ZipFile(xlsx_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def _pics_drawing_xml(images: list[dict]) -> bytes:
    anchors = []
    for i, img in enumerate(images, start=1):
        fc, fr = img["from_cell"]
        tc, tr = img["to_cell"]
        descr = f' descr="{_esc(img["alt"])}"' if img.get("alt") else ""
        anchors.append(f"""
  <xdr:twoCellAnchor>
    <xdr:from><xdr:col>{fc}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{fr}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
    <xdr:to><xdr:col>{tc}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{tr}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
    <xdr:pic>
      <xdr:nvPicPr>
        <xdr:cNvPr id="{i + 1}" name="{_esc(img['name'])}"{descr}/>
        <xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr>
      </xdr:nvPicPr>
      <xdr:blipFill>
        <a:blip xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:embed="rId{i}"/>
        <a:stretch><a:fillRect/></a:stretch>
      </xdr:blipFill>
      <xdr:spPr>
        <a:xfrm><a:off x="0" y="0"/><a:ext cx="1" cy="1"/></a:xfrm>
        <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
      </xdr:spPr>
    </xdr:pic>
    <xdr:clientData/>
  </xdr:twoCellAnchor>""")
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        + "".join(anchors)
        + "</xdr:wsDr>"
    )
    return xml.encode("utf-8")


def _drawing_xml(
    lines: list[str], from_cell: tuple[int, int], to_cell: tuple[int, int], font_size_pt: float
) -> bytes:
    sz = int(font_size_pt * 100)
    paragraphs = "".join(
        f'<a:p><a:r><a:rPr lang="ja-JP" sz="{sz}"/><a:t>{_esc(line)}</a:t></a:r></a:p>'
        for line in lines
    )
    fc, fr = from_cell
    tc, tr = to_cell
    xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
          xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
  <xdr:twoCellAnchor>
    <xdr:from><xdr:col>{fc}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{fr}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
    <xdr:to><xdr:col>{tc}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{tr}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
    <xdr:sp macro="" textlink="">
      <xdr:nvSpPr><xdr:cNvPr id="2" name="TextBox 1"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr>
      <xdr:spPr>
        <a:xfrm><a:off x="0" y="0"/><a:ext cx="1" cy="1"/></a:xfrm>
        <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
      </xdr:spPr>
      <xdr:txBody><a:bodyPr/><a:lstStyle/>{paragraphs}</xdr:txBody>
    </xdr:sp>
    <xdr:clientData/>
  </xdr:twoCellAnchor>
</xdr:wsDr>"""
    return xml.encode("utf-8")


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
