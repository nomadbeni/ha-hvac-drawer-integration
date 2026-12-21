"""Check that the shared display contract matches the card's and the plugin's copy.

Usage: python3 tools/check_contract.py [--card DIR] [--tessera DIR]

Defaults: the sibling folders ../ha-hvac-drawer and ../tessera-hvac-drawer. A
folder given on the command line must exist; a missing default is skipped. The
CI passes checkouts of the pinned refs (.github/workflows/validate.yml).
"""

from __future__ import annotations

import argparse
import difflib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
# (our file, the card's file, the plugin's file or None)
FILES = [
    ("docs/DISPLAY.md", "docs/DISPLAY.md", "docs/DISPLAY.md"),
    ("tests/fixtures/display-vectors.json", "test/fixtures/display-vectors.json", None),
]


def compare(ours: Path, theirs: Path) -> bool:
    """Print a diff and return False when the two files differ."""
    if not theirs.is_file():
        print(f"MISSING: {theirs}")
        return False
    a, b = ours.read_bytes(), theirs.read_bytes()
    if a == b:
        print(f"ok: {theirs}")
        return True
    print(f"DIFFERS: {ours.relative_to(ROOT)} <> {theirs}")
    sys.stdout.writelines(
        difflib.unified_diff(
            b.decode("utf-8", "replace").splitlines(keepends=True),
            a.decode("utf-8", "replace").splitlines(keepends=True),
            str(theirs),
            str(ours.relative_to(ROOT)),
        )
    )
    return False


def main() -> int:
    """Compare every shared file; exit 1 on any difference."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--card", type=Path)
    parser.add_argument("--tessera", type=Path)
    args = parser.parse_args()
    folders: dict[int, Path] = {}
    for column, given, default in (
        (1, args.card, "ha-hvac-drawer"),
        (2, args.tessera, "tessera-hvac-drawer"),
    ):
        folder = given or ROOT.parent / default
        if folder.is_dir():
            folders[column] = folder
        elif given is None:
            print(f"skipped (no folder): {folder}")
        else:
            print(f"MISSING: {folder}")
            return 1
    good = True
    for row in FILES:
        for column, folder in folders.items():
            if row[column] is not None:
                good &= compare(ROOT / row[0], folder / row[column])
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
