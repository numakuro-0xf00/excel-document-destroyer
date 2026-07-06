"""ir2doc-rule: 構造解析(方式A: ルールベース)。IR(stdin)→ 論理文書ツリー(stdout)。

方式Aは画像を必要とせず、純粋な線形パイプとして合成できる(design.md §2.1):
    xlsx2ir input.xlsx | ir2doc-rule | doc2md
"""

from __future__ import annotations

import argparse
import json
import sys

from ..structure import ir_to_doc


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="ir2doc-rule", description="IR から論理文書ツリーを復元する(ルールベース)"
    ).parse_args(argv)

    try:
        ir = json.load(sys.stdin)
        major = ir.get("ir_version", "").split(".")[0]
        if major != "1":  # 未知のメジャー版は拒否(design.md §3)
            raise ValueError(f"unsupported ir_version: {ir.get('ir_version')!r}")
        doc = ir_to_doc(ir)
    except Exception as e:
        print(
            json.dumps({"tool": "ir2doc-rule", "level": "fatal", "error": str(e)},
                       ensure_ascii=False),
            file=sys.stderr,
        )
        return 1

    json.dump(doc, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
