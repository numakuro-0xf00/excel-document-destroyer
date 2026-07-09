"""xlsx2ir: xlsx → IR(JSON)。

CLI 規約(design.md §5):
- stdout にはデータ(IR JSON)のみ。診断は stderr に構造化 JSON 行。
- 終了コード: 0=成功 / 3=部分失敗(一部要素をスキップ) / 1=致命的失敗。

--assets-dir を指定すると、貼付画像(kind: "image")のサイドカーファイルを
DIR に書き出し、IR の image.path に記録する(design.md §2.3[1]・§9)。
省略時はファイルを書き出さず path は null のまま、検出済み・未書き出しの旨を
stderr に診断行として出す(情報レベルであり、終了コードには影響しない)。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile

from ..extract import extract_workbook
from ..ir import build_ir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="xlsx2ir", description="Excel方眼紙 xlsx を中間表現(IR JSON)に変換する"
    )
    parser.add_argument("input", help="入力 .xlsx ファイル")
    parser.add_argument("--pretty", action="store_true", help="整形して出力する")
    parser.add_argument(
        "--assets-dir",
        metavar="DIR",
        help="貼付画像のサイドカーファイル書き出し先(省略時は path: null のまま)",
    )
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

    image_blocks = [
        block for sheet in ir["sheets"] for block in sheet["blocks"] if block["kind"] == "image"
    ]
    if image_blocks:
        if args.assets_dir:
            _write_assets(image_blocks, args.input, args.assets_dir)
        else:
            for block in image_blocks:
                print(
                    json.dumps(
                        {
                            "tool": "xlsx2ir",
                            "level": "info",
                            "where": block["id"],
                            "note": "image detected but not written (specify --assets-dir)",
                        },
                        ensure_ascii=False,
                    ),
                    file=sys.stderr,
                )

    json.dump(ir, sys.stdout, ensure_ascii=False, indent=2 if args.pretty else None)
    sys.stdout.write("\n")
    return 3 if diagnostics else 0


def _write_assets(image_blocks: list[dict], xlsx_path: str, assets_dir: str) -> None:
    """image ブロックが参照する画像バイナリを内容ハッシュ名で assets_dir に書き出す。

    同一内容(同一 sha256)は同一ファイル名になるため、書き込みは自動的に
    重複排除される。対応する media が見つからない場合は path を null のままにする。
    """
    os.makedirs(assets_dir, exist_ok=True)
    needed = {block["image"]["sha256"] for block in image_blocks}
    hash_to_bytes: dict[str, bytes] = {}
    with zipfile.ZipFile(xlsx_path) as zf:
        for name in zf.namelist():
            if not name.startswith("xl/media/"):
                continue
            data = zf.read(name)
            digest = hashlib.sha256(data).hexdigest()
            if digest in needed and digest not in hash_to_bytes:
                hash_to_bytes[digest] = data

    written: dict[str, str] = {}
    for block in image_blocks:
        img = block["image"]
        sha256 = img["sha256"]
        if sha256 not in written:
            data = hash_to_bytes.get(sha256)
            if data is None:
                continue
            filename = f"img-{sha256[:12]}.{img['ext']}"
            out_path = os.path.join(assets_dir, filename)
            with open(out_path, "wb") as f:
                f.write(data)
            written[sha256] = out_path
        if sha256 in written:
            img["path"] = written[sha256]


if __name__ == "__main__":
    sys.exit(main())
