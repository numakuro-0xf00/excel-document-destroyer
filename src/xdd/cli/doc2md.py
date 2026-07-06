"""doc2md: 論理文書ツリー(stdin)→ Markdown(stdout)。機械的な生成段。"""

from __future__ import annotations

import argparse
import json
import sys

from ..render_md import doc_to_md


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="doc2md", description="論理文書ツリーから Markdown を生成する"
    ).parse_args(argv)

    try:
        doc = json.load(sys.stdin)
        md = doc_to_md(doc)
    except Exception as e:
        print(
            json.dumps({"tool": "doc2md", "level": "fatal", "error": str(e)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1

    sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
