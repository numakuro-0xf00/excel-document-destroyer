"""doc-verify のコア: 生成物(Markdown)と IR の突合。

方式Cの安全装置(design.md §4.2)であり、パイプラインのゲート段(§2.3[5])。

- **網羅性**: IR の可視行の本文(行頭の箇条書き・番号マーカーを除く)が
  出力に含まれるか。欠落 = 脱落の疑い。
- **忠実性(幻覚検出)**: 出力の本文が IR のテキスト片の組み合わせで
  構成されているか。IR に由来しない残余 = 幻覚の疑い。
- **画像の網羅性**: IR 中の可視 `image` ブロックそれぞれについて、
  出力に対応する参照(`path` を含む画像参照、または `path` が null の
  場合は代替テキスト表現)が存在するか(design.md §2.3[5]・§9)。

構造解析は箇条書きマーカーの書き換え(「1)」→「1.」)やラベル:値の結合を
正当に行うため、突合はマーカー除去+正規化+貪欲最長一致の分解で行う。
判定は §6 に従い、既定で可視要素のみを対象とする。
"""

from __future__ import annotations

import re
import unicodedata

# 行頭の箇条書き・番号マーカー(構造解析が Markdown 記法へ書き換えてよいもの)
_MARKER_RE = re.compile(
    r"^(?:[・･※*\-–—▪‣]|\(?\d{1,3}[).。]?|[①-⑳]|[((]?[ア-ヴa-zA-Z][)).、])\s*"
)
# 幻覚判定で「IR 由来でなくてもよい」とみなす記号類
_ALLOWED_CHARS = set(" 　:,。、.・()():|〜~=-#*>`_")

# 画像ノードの出力行(design.md §9)。alt/path は IR の lines コーパスに
# 含まれないため、テキストベースの網羅性・忠実性チェックの対象から除外し、
# 専用の画像網羅性チェック(missing_image_refs)に委ねる。
_IMG_MD_RE = re.compile(r"^!\[.*\]\([^)]*\)$")
_IMG_ALT_RE = re.compile(r"^\[画像: .*\]$")

_SEP = "\x00"  # IR 行の連結境界(行を跨ぐ偶然一致を防ぐ)


def norm(s: str) -> str:
    """NFKC 正規化 + 空白除去。全半角・空白の差を吸収して突合する。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def strip_marker(s: str) -> str:
    return _MARKER_RE.sub("", s.strip())


def visible_texts(ir: dict, include_hidden: bool = False) -> list[str]:
    return [
        line["text"]
        for sheet in ir["sheets"]
        for block in sheet["blocks"]
        if include_hidden or block["visible"]
        for line in block["lines"]
    ]


def image_blocks(ir: dict, include_hidden: bool = False) -> list[dict]:
    """IR 中の image ブロック(既定で可視のもののみ)を返す。"""
    return [
        block
        for sheet in ir["sheets"]
        for block in sheet["blocks"]
        if block.get("kind") == "image" and (include_hidden or block["visible"])
    ]


def missing_image_refs(ir: dict, md: str, include_hidden: bool = False) -> list[dict]:
    """生成物に対応する参照が見つからない image ブロックを返す(design.md §9)。

    `path` があれば md 中にその文字列を含む画像参照が存在するか、
    `path` が null なら代替テキスト(alt または name)が存在するかを見る。
    """
    missing = []
    for block in image_blocks(ir, include_hidden):
        img = block["image"]
        if img["path"]:
            found = img["path"] in md
        else:
            label = img["alt"] or img["name"]
            found = bool(label) and norm(label) in norm(md)
        if not found:
            missing.append({"path": img["path"], "alt": img["alt"], "name": img["name"]})
    return missing


def content_chunks(md: str) -> list[str]:
    """Markdown から本文チャンクを取り出す(記法・骨格行を除去)。"""
    md = re.sub(r"<[^>]+>", " ", md)  # HTML タグ(劣化マッピングの表など)
    chunks: list[str] = []
    in_fence = False
    for raw in md.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if not line:
            continue
        if not in_fence:
            if re.fullmatch(r"\|?[\s:\-|]+\|?", line):  # 表の区切り行
                continue
            if _IMG_MD_RE.match(line) or _IMG_ALT_RE.match(line):  # 画像参照行
                continue
            line = re.sub(r"^#{1,6}\s+", "", line)  # 見出し
            line = re.sub(r"^>\s?", "", line)  # 引用
            line = re.sub(r"^(?:[-*+]|\d{1,3}[.)])\s+", "", line)  # リストマーカー
            line = line.replace("**", "").replace("`", "")
            if "|" in line:  # 表の行はセル単位のチャンクにする
                chunks.extend(c.strip() for c in line.split("|") if c.strip())
                continue
        if line:
            chunks.append(line)
    return chunks


def _longest_match(chunk: str, start: int, corpus: str) -> int:
    """corpus に部分文字列として存在する chunk[start:j] の最大 j を返す。

    部分文字列の存在は j について単調(長いものが在れば短いものも在る)なので
    二分探索できる。
    """
    if chunk[start] not in corpus:
        return start
    lo, hi = start + 1, len(chunk)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if chunk[start:mid] in corpus:
            lo = mid
        else:
            hi = mid - 1
    return lo


def find_residues(chunk_norm: str, corpus: str, min_run: int = 2) -> list[str]:
    """chunk のうち corpus(IR テキスト)の断片で覆えない残余を返す。

    残余 = 幻覚の疑い。min_run 未満の一致は偶然の一字一致とみなして覆いに使わない
    (チャンク全体が1文字の場合のみ1文字一致を許す)。
    """
    residues: list[str] = []
    current = ""
    i = 0
    n = len(chunk_norm)
    while i < n:
        ch = chunk_norm[i]
        if ch in _ALLOWED_CHARS:
            if current:
                residues.append(current)
                current = ""
            i += 1
            continue
        j = _longest_match(chunk_norm, i, corpus)
        matched = j - i
        if matched >= min_run or (matched == 1 and n == 1):
            if current:
                residues.append(current)
                current = ""
            i = j
        else:
            current += ch
            i += 1
    if current:
        residues.append(current)
    return [r for r in residues if len(r) >= min_run]


def verify(ir: dict, md: str, include_hidden: bool = False) -> dict:
    """網羅性・忠実性の検証レポートを返す。"""
    source_lines = visible_texts(ir, include_hidden)

    needles = []
    seen = set()
    for text in source_lines:
        needle = norm(strip_marker(text))
        if len(needle) >= 2 and needle not in seen:
            seen.add(needle)
            needles.append((needle, text))

    chunks = content_chunks(md)
    haystack = "".join(norm(c) for c in chunks)
    missing = [original for needle, original in needles if needle not in haystack]

    corpus = _SEP.join(norm(t) for t in source_lines)
    hallucinations = []
    for chunk in chunks:
        residues = find_residues(norm(chunk), corpus)
        if residues:
            hallucinations.append({"chunk": chunk, "residues": residues})

    images = image_blocks(ir, include_hidden)
    missing_images = missing_image_refs(ir, md, include_hidden)

    return {
        "coverage": {
            "total": len(needles),
            "hit": len(needles) - len(missing),
            "missing": missing,
        },
        "fidelity": {"hallucinations": hallucinations},
        "images": {
            "total": len(images),
            "hit": len(images) - len(missing_images),
            "missing": missing_images,
        },
        "pass": not missing and not hallucinations and not missing_images,
    }
