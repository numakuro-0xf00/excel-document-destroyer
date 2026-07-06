"""物理座標モデル: セル座標 → pt への変換。

このモジュールの幅モデルは「決定的だが近似」である(design.md §2.3[2])。
フォント依存のパラメータは WidthModel に集約し、PDF 座標との突合(design.md §7
用途3)を回帰テストとして精度を検証・調整する。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

EMU_PER_PT = 12700
PX_TO_PT = 0.75  # 96dpi 前提

# 行頭の空白run(全角スペース・半角スペース・タブ)
_LEADING_WS_RE = re.compile(r"^[　 \t]*")


@dataclass(frozen=True)
class WidthModel:
    """幅計算の可調整パラメータ。

    em 系の値は「フォントサイズ pt = 全角1文字幅」という CJK 近似に基づく。
    """

    mdw_px: int = 7  # 標準フォントの最大数字幅 Maximum Digit Width (px)
    default_col_width_chars: float = 8.43
    default_row_height_pt: float = 13.5
    tab_em: float = 2.0  # タブ1つ = 全角2文字分
    indent_unit_em: float = 1.0  # Excel indent 属性 1 = 全角1文字分

    def col_chars_to_pt(self, width_chars: float) -> float:
        """列幅(文字数単位)→ pt。ECMA-376 のピクセル換算式を経由する。"""
        px = int((256 * width_chars + int(128 / self.mdw_px)) / 256 * self.mdw_px)
        return px * PX_TO_PT

    def leading_ws_pt(self, line: str, font_size_pt: float) -> tuple[float, int]:
        """行頭空白 run の物理幅(pt)と、run の文字数を返す。

        全角スペース=1em、半角スペース=0.5em、タブ=tab_em。
        """
        run = _LEADING_WS_RE.match(line).group(0)
        em = 0.0
        for ch in run:
            if ch == "　":
                em += 1.0
            elif ch == " ":
                em += 0.5
            else:  # \t
                em += self.tab_em
        return em * font_size_pt, len(run)

    def indent_pt(self, indent_attr: int, font_size_pt: float) -> float:
        """Excel の indent 属性 → pt。"""
        return indent_attr * self.indent_unit_em * font_size_pt


class SheetGeometry:
    """1シートの列幅・行高から物理座標を引くためのルックアップ。

    列・行とも 1-indexed(openpyxl と同じ)。
    """

    def __init__(self, col_widths_pt: list[float], row_heights_pt: list[float]):
        self._col_x = _cumulative(col_widths_pt)
        self._row_y = _cumulative(row_heights_pt)
        self._col_widths = col_widths_pt
        self._row_heights = row_heights_pt

    def col_x(self, col: int) -> float:
        """列 col の左端 x (pt)。"""
        return self._col_x[min(col - 1, len(self._col_x) - 1)]

    def row_y(self, row: int) -> float:
        """行 row の上端 y (pt)。"""
        return self._row_y[min(row - 1, len(self._row_y) - 1)]

    def bbox_pt(
        self, min_row: int, min_col: int, max_row: int, max_col: int
    ) -> dict[str, float]:
        """セル範囲のバウンディングボックス {x, y, w, h} (pt)。"""
        x = self.col_x(min_col)
        y = self.row_y(min_row)
        w = self.col_x(max_col) + self._width_of(max_col) - x
        h = self.row_y(max_row) + self._height_of(max_row) - y
        return {"x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2)}

    def _width_of(self, col: int) -> float:
        i = min(col - 1, len(self._col_widths) - 1)
        return self._col_widths[i]

    def _height_of(self, row: int) -> float:
        i = min(row - 1, len(self._row_heights) - 1)
        return self._row_heights[i]


def _cumulative(values: list[float]) -> list[float]:
    acc, out = 0.0, []
    for v in values:
        out.append(acc)
        acc += v
    return out or [0.0]


def emu_to_pt(emu: int) -> float:
    return emu / EMU_PER_PT
