"""IR の組み立て。IR は版付きの第一級契約である(design.md §3)。

スキーマは schema/ir.schema.json。互換性方針: マイナー版は後方互換の追加のみ、
破壊的変更はメジャー版を上げ、消費側は未知のメジャー版を拒否する。
"""

from __future__ import annotations

import hashlib
import os

from . import __version__

IR_VERSION = "1.1"


def build_ir(source_path: str, sheets: list[dict]) -> dict:
    return {
        "ir_version": IR_VERSION,
        "source": {
            "filename": os.path.basename(source_path),
            "sha256": _sha256(source_path),
        },
        "generator": {"tool": "xlsx2ir", "version": __version__},
        "sheets": sheets,
    }


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
