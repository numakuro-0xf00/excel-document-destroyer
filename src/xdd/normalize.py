"""正規化: ブロック内テキストを行単位に分割し、実効開始X座標を計算する。

この段が出力するのは中立な事実(実効開始X、行中タブ位置)のみであり、
それが何を意味するか(ネストか、疑似表か)の解釈は構造解析段の責務
(design.md §2.3[2], §8)。テキストは生のまま保持し、strip しない。
"""

from __future__ import annotations

import datetime as _dt

from .geometry import WidthModel


def text_lines(
    text: str,
    origin_x_pt: float,
    font_size_pt: float,
    indent_attr: int,
    model: WidthModel,
) -> list[dict]:
    """テキストを行に分割し、行ごとの実効開始X・行頭空白幅・行中タブ位置を計算する。

    実効開始X = ブロック物理X + indent属性×単位幅 + 行頭空白の幅(design.md §8)。
    """
    indent_pt = model.indent_pt(indent_attr, font_size_pt)
    lines = []
    for raw in text.split("\n"):
        ws_pt, ws_len = model.leading_ws_pt(raw, font_size_pt)
        lines.append(
            {
                "text": raw,
                "effective_x_pt": round(origin_x_pt + indent_pt + ws_pt, 2),
                "leading_ws_pt": round(ws_pt, 2),
                "inline_tabs": [
                    i for i, ch in enumerate(raw) if ch == "\t" and i >= ws_len
                ],
            }
        )
    return lines


def value_to_text(value) -> str:
    """セル値の表示テキスト近似。

    number_format は未適用(既知の近似)。書式適用済み表示文字列が必要になった
    時点で幅モデルと同様に可調整コンポーネントとして扱う。
    """
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, _dt.datetime):
        if value.time() == _dt.time(0, 0):
            return value.strftime("%Y-%m-%d")
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, _dt.date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, _dt.time):
        return value.strftime("%H:%M:%S")
    return str(value)
