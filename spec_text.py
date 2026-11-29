"""Extract difference spans from paired requirement descriptions."""

import difflib
import re

WORD = re.compile(r"\w+|[^\w\s]")


def prose_tokens(prose):
    lines = [line for line in prose.splitlines() if not line.lstrip().startswith(">>>")]
    return WORD.findall(" ".join(lines))


def changed_spans(a, b):
    words = [prose_tokens(x["prose"]) for x in (a, b)]
    edits = difflib.SequenceMatcher(None, *[[w.casefold() for w in seq] for seq in words], autojunk=False)
    spans = []
    for tag, i, j, k, l in edits.get_opcodes():
        if tag == "equal":
            continue
        left, right = words[0][max(i - 3, 0):j + 3], words[1][max(k - 3, 0):l + 3]
        if not any(x.isalpha() for x in [*words[0][i:j], *words[1][k:l]]):
            continue
        spans.append({"a_excerpt": " ".join(left[:32]), "b_excerpt": " ".join(right[:32])})
    return spans[:12]
