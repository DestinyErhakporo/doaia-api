"""Flags filler phrases and em dashes in the docs.

This is a small safety net, not a judge of style. The style guide lists the same habits and
explains why they matter. The style guide itself is skipped because it quotes the phrases.
"""
import re
import sys
from pathlib import Path

PHRASES = [
    "stands as a testament", "plays a vital role", "plays a crucial role", "pivotal",
    "delve", "delves", "tapestry", "seamless", "seamlessly", "robust", "cutting-edge",
    "game-changer", "game changer", "moreover", "furthermore", "it is important to note",
    "it's important to note", "it is worth noting", "it's worth noting", "in conclusion",
    "in summary", "unlock", "empower", "empowers", "leverage", "leverages", "streamline",
    "streamlines",
]
EM_DASH = "\u2014"
SKIP = {Path("docs/style-guide.mdx")}


def files() -> list[Path]:
    found = sorted(Path("docs").rglob("*.mdx")) + [Path("README.md")]
    return [f for f in found if f not in SKIP and f.exists()]


def main() -> int:
    patterns = [(p, re.compile(r"\b" + re.escape(p) + r"\b", re.IGNORECASE)) for p in PHRASES]
    hits = 0
    for path in files():
        in_code = False
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if line.lstrip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            for phrase, pattern in patterns:
                if pattern.search(line):
                    print(f"{path}:{number}: filler phrase '{phrase}'")
                    hits += 1
            if EM_DASH in line:
                print(f"{path}:{number}: em dash, use a comma or a period")
                hits += 1
    if hits:
        print(f"{hits} wording issue(s). See docs/style-guide.mdx, section Wording.")
        return 1
    print("Wording check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
