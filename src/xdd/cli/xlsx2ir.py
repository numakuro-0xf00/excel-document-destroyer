"""xlsx2ir: xlsx → IR(JSON)。

CLI 規約(design.md §5):
- stdout にはデータ(IR JSON)のみ。診断は stderr に構造化 JSON 行。
- 終了コード: 0=成功 / 3=部分失敗(一部要素をスキップ) / 1=致命的失敗。
"""

from __future__ import annotations

import argparse
import json
import sys

from ..extract import extract_workbook
from ..ir import build_ir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="xlsx2ir", description="Excel方眼紙 xlsx を中間表現(IR JSON)に変換する"
    )
    parser.add_argument("input", help="入力 .xlsx ファイル")
    parser.add_argument("--pretty", action="store_true", help="整形して出力する")
    args = parser.parse_args(argv)

    diagnostics: list[dict] = []

    def on_diag(d: dict) -> None:
        diagnostics.append(d)
        print(json.dumps({"tool": "xlsx2ir", **d}, ensure_ascii=False), file=sys.stderr)

    try:
        sheets = extract_workbook(args.input, on_diag=on_diag)
        ir = build_ir(args.input, sheets)
    except Exception as e:
        print(
            json.dumps(
                {"tool": "xlsx2ir", "level": "fatal", "where": "workbook", "error": str(e)},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1

    json.dump(ir, sys.stdout, ensure_ascii=False, indent=2 if args.pretty else None)
    sys.stdout.write("\n")
    return 3 if diagnostics else 0


if __name__ == "__main__":
    sys.exit(main())
