"""doc-verify: 生成物(Markdown)を IR と突合する検証ゲート(design.md §2.3[5])。

使い方: doc-verify --ir out/ir.json out/out.md   (md を省略すると stdin)

CLI 規約:
- stdout には機械可読レポート(JSON)のみ。人間レビューの作業リストになる(§5)。
- 終了コード: 0=合格 / 1=不合格(脱落または幻覚を検出、大声で失敗する) /
  2=実行エラー(入力が読めない等)。
"""

from __future__ import annotations

import argparse
import json
import sys

from ..verify import verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="doc-verify", description="生成 Markdown を IR と突合し、脱落・幻覚を検出する"
    )
    parser.add_argument("md", nargs="?", default="-", help="検証する Markdown(省略時 stdin)")
    parser.add_argument("--ir", required=True, help="突合先の IR JSON")
    parser.add_argument(
        "--include-hidden", action="store_true", help="不可視要素も突合対象に含める(§6)"
    )
    args = parser.parse_args(argv)

    try:
        with open(args.ir, encoding="utf-8") as f:
            ir = json.load(f)
        if args.md == "-":
            md = sys.stdin.read()
        else:
            with open(args.md, encoding="utf-8") as f:
                md = f.read()
    except Exception as e:
        print(
            json.dumps(
                {"tool": "doc-verify", "level": "fatal", "error": str(e)}, ensure_ascii=False
            ),
            file=sys.stderr,
        )
        return 2

    major = ir.get("ir_version", "").split(".")[0]
    if major != "1":  # 未知のメジャー版は拒否する(design.md §3)
        print(
            json.dumps(
                {"tool": "doc-verify", "level": "fatal",
                 "error": f"unsupported ir_version: {ir.get('ir_version')!r}"},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2

    report = verify(ir, md, include_hidden=args.include_hidden)
    json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
