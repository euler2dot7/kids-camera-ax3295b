#!/usr/bin/env python3
"""Checks that need neither camera nor compiler; also run by GitHub Actions.

    python3 -I tools/check_repo.py

1. No firmware, dump or build product is tracked by git.
2. Every relative link and picture in the Markdown files exists.
3. Every Python file compiles.
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE = re.compile(r"^(dump|listings|images|build|toolchain)/|/out/|\.(bin|BIN|elf|o|MP3|DAT)$")
LINK = re.compile(r"\]\(([^)\s]+)\)|src=\"([^\"]+)\"")


def main():
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout.decode().split("\0")
    names = [n for n in names if n]
    bad = ["must not be published: " + n for n in names if PRIVATE.search(n)]
    for n in names:
        path = os.path.join(ROOT, n)
        if n.endswith(".py"):
            with open(path, "rb") as f:
                try:
                    compile(f.read(), n, "exec")
                except SyntaxError as e:
                    bad.append("%s: %s" % (n, e))
        elif n.endswith(".md") and "third_party" not in n:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for a, b in LINK.findall(text):
                target = (a or b).split("#")[0]
                if target and "://" not in target and not os.path.exists(os.path.join(os.path.dirname(path), target)):
                    bad.append("%s: broken link %s" % (n, target))
    print("\n".join(bad) or "%d files: OK" % len(names))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
