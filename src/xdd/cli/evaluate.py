"""xdd-eval: 評価ハーネス(design.md §11)。

各サンプルをパイプライン(現状は方式Aのみ)で変換し、以下を測定する:
- 検証ゲート(doc-verify 相当): テキスト網羅・幻覚
- 構造一致度: expected.md との本文チャンク列の類似度(SequenceMatcher)。
  正解は一意でないため参考値として扱う(§11 の許容幅は今後定義)。

実行構成メタデータ(バックエンド・ツール版・入力ハッシュ)をレポートに含める。
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import json
import os
import sys

from .. import __version__
from ..extract import extract_workbook
from ..ir import IR_VERSION, build_ir
from ..render_md import doc_to_md
from ..structure import ir_to_doc
from ..verify import content_chunks, norm, verify
from .xlsx2ir import _write_assets


def evaluate_sample(sample_dir: str, assets_dir: str | None = None) -> dict:
    xlsx = os.path.join(sample_dir, "input.xlsx")
    expected_path = os.path.join(sample_dir, "expected.md")

    diags: list[dict] = []
    sheets = extract_workbook(xlsx, on_diag=diags.append)
    ir = build_ir(xlsx, sheets)
    if assets_dir:
        # xlsx2ir --assets-dir と同じサイドカー書き出し(design.md §2.3[1])。
        # 全サンプル共有の1ディレクトリでよい: ファイル名は内容ハッシュなので
        # サンプルをまたいだ重複も自動的に排除される。
        image_blocks = [
            block for sheet in ir["sheets"] for block in sheet["blocks"] if block["kind"] == "image"
        ]
        if image_blocks:
            _write_assets(image_blocks, xlsx, assets_dir)
    md = doc_to_md(ir_to_doc(ir))
    report = verify(ir, md)

    result = {
        "sample": os.path.basename(sample_dir),
        "gate_pass": report["pass"],
        "coverage": f"{report['coverage']['hit']}/{report['coverage']['total']}",
        "missing": report["coverage"]["missing"],
        "hallucinations": [h["residues"] for h in report["fidelity"]["hallucinations"]],
        "extract_diagnostics": len(diags),
        "input_sha256": ir["source"]["sha256"],
    }
    if os.path.exists(expected_path):
        with open(expected_path, encoding="utf-8") as f:
            expected = f.read()
        a = [norm(c) for c in content_chunks(md)]
        b = [norm(c) for c in content_chunks(expected)]
        result["structure_similarity"] = round(difflib.SequenceMatcher(None, a, b).ratio(), 3)
    return result, md


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="xdd-eval", description="サンプル一括評価")
    parser.add_argument("samples_dir", nargs="?", default="samples")
    parser.add_argument("--write-md", metavar="DIR", help="変換結果の Markdown を保存する")
    parser.add_argument(
        "--assets-dir",
        metavar="DIR",
        help="貼付画像のサイドカーファイル書き出し先(xlsx2ir --assets-dir と同じ挙動。"
        "省略時は画像 path が null のまま代替テキストで評価する)",
    )
    args = parser.parse_args(argv)

    names = sorted(
        d for d in os.listdir(args.samples_dir)
        if not d.startswith("_") and os.path.isdir(os.path.join(args.samples_dir, d))
    )
    results = []
    for name in names:
        result, md = evaluate_sample(os.path.join(args.samples_dir, name), args.assets_dir)
        results.append(result)
        if args.write_md:
            os.makedirs(args.write_md, exist_ok=True)
            with open(os.path.join(args.write_md, f"{name}.md"), "w", encoding="utf-8") as f:
                f.write(md)

    json.dump(
        {
            "meta": {
                "backend": "rule-v1",
                "model": None,
                "prompt": None,
                "tool_version": __version__,
                "ir_version": IR_VERSION,
                "timestamp": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            },
            "results": results,
        },
        sys.stdout,
        ensure_ascii=False,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
