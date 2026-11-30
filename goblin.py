#!/usr/bin/env python3
"""cluttergoblin: untangles a messy folder by rule, and shows you the mess first.

    goblin.py --root ~/Downloads --dry-run
    goblin.py --root ~/Downloads --apply

Rules come from a small TOML file. Without one, the built-in defaults apply.
Nothing is ever moved without --apply, and dry-run is the default.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - python < 3.11
    tomllib = None


DEFAULT_RULES: dict[str, list[str]] = {
    "images": [
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".heif",
        ".svg", ".tif", ".tiff", ".bmp", ".avif",
    ],
    "documents": [
        ".pdf", ".doc", ".docx", ".pages", ".rtf", ".odt", ".txt", ".md",
        ".epub", ".ppt", ".pptx", ".key",
    ],
    "sheets": [".csv", ".xls", ".xlsx", ".ods", ".numbers"],
    "audio": [".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aiff", ".opus"],
    "video": [".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".srt"],
    "archives": [".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"],
    "installers": [".dmg", ".pkg", ".mpkg", ".exe", ".msi", ".deb", ".rpm", ".appimage"],
    "code": [
        ".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".rb", ".sh",
        ".json", ".toml", ".yaml", ".yml", ".html", ".css", ".c", ".h",
        ".cpp", ".java", ".php", ".sql", ".xml", ".ipynb",
    ],
}

MISC = "misc"


@dataclass(frozen=True)
class Move:
    src: Path
    dst: Path

    def __str__(self) -> str:
        return f"{self.src.name}  ->  {self.dst.parent.name}/{self.dst.name}"


def load_rules(path: Path | None) -> dict[str, list[str]]:
    """Read rules from TOML, falling back to defaults.

    Anything the file defines replaces that category wholesale; categories it
    never mentions keep their defaults. No file, no problem.
    """
    rules = {k: list(v) for k, v in DEFAULT_RULES.items()}
    if path is None or not path.exists():
        return rules
    if tomllib is None:
        raise SystemExit("cluttergoblin: reading rules.toml needs python 3.11+")
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    for category, exts in data.get("rules", {}).items():
        rules[category] = [e.lower() if e.startswith(".") else f".{e.lower()}" for e in exts]
    return rules


def classify(name: str, rules: dict[str, list[str]]) -> str:
    suffix = Path(name).suffix.lower()
    if not suffix:
        return MISC
    for category, exts in rules.items():
        if suffix in exts:
            return category
    return MISC


def _free_name(folder: Path, name: str, taken: set[Path]) -> Path:
    """Find a name in `folder` that collides with neither the disk nor the plan."""
    candidate = folder / name
    if not candidate.exists() and candidate not in taken:
        return candidate
    stem = Path(name).stem
    suffix = Path(name).suffix
    n = 2
    while True:
        candidate = folder / f"{stem} ({n}){suffix}"
        if not candidate.exists() and candidate not in taken:
            return candidate
        n += 1


def plan(root: Path, rules: dict[str, list[str]]) -> list[Move]:
    """Decide where everything goes. Touches nothing."""
    taken: set[Path] = set()
    moves: list[Move] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() or entry.name.startswith("."):
            continue  # folders and dotfiles stay put on purpose
        folder = root / classify(entry.name, rules)
        dst = _free_name(folder, entry.name, taken)
        taken.add(dst)
        moves.append(Move(src=entry, dst=dst))
    return moves


def apply(moves: list[Move]) -> None:
    for move in moves:
        move.dst.parent.mkdir(parents=True, exist_ok=True)
        move.src.replace(move.dst)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cluttergoblin", description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=None,
                        help="folder to untangle (defaults to the current one)")
    parser.add_argument("--root", type=Path, default=None, help="same thing, if you prefer flags")
    parser.add_argument("--rules", type=Path, default=None, help="rules.toml (optional)")
    parser.add_argument("--apply", action="store_true", help="actually move the files")
    args = parser.parse_args(argv)

    if args.folder is not None and args.root is not None:
        parser.error("give me one folder, not two. positional or --root, pick.")

    root = (args.folder if args.folder is not None else args.root or Path.cwd()).expanduser().resolve()
    if not root.is_dir():
        print(f"cluttergoblin: no such folder: {root}", file=sys.stderr)
        return 2

    moves = plan(root, load_rules(args.rules))
    if not moves:
        print("nothing to do. either it's clean or I'm blind.")
        return 0

    for move in moves:
        print(move)

    if args.apply:
        apply(moves)
        print(f"\nmoved {len(moves)} file(s).")
    else:
        print(f"\n{len(moves)} file(s) would move. add --apply when it looks right.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())