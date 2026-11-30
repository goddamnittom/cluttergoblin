#!/usr/bin/env python3
"""cluttergoblin: untangles a messy folder by rule, and shows you the mess first.

    goblin.py --root ~/Downloads --dry-run
    goblin.py --root ~/Downloads --apply

Rules come from a small TOML file. Without one, the built-in defaults apply.
Nothing is ever moved without --apply, and dry-run is the default.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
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

    Categories you write come first, in the order you wrote them, because the
    first category that claims an extension wins it. Anything you define
    replaces that category wholesale; categories you never mention keep their
    defaults, appended after yours. No file, no problem.
    """
    defaults = {k: list(v) for k, v in DEFAULT_RULES.items()}
    if path is None or not path.exists():
        return defaults
    if tomllib is None:
        raise SystemExit("cluttergoblin: reading rules.toml needs python 3.11+")
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    rules: dict[str, list[str]] = {}
    for category, exts in data.get("rules", {}).items():
        rules[category] = [e.lower() if e.startswith(".") else f".{e.lower()}" for e in exts]
    for category, exts in defaults.items():
        rules.setdefault(category, exts)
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


def plan(
    root: Path,
    rules: dict[str, list[str]],
    keep: frozenset[Path] = frozenset(),
) -> list[Move]:
    """Decide where everything goes. Touches nothing.

    `keep` is for files that must not move whatever the rules say, like the
    rules file being read.
    """
    taken: set[Path] = set()
    moves: list[Move] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() or entry.name.startswith("."):
            continue  # folders and dotfiles stay put on purpose
        if entry.resolve() in keep:
            continue  # never file the rulebook you are reading
        folder = root / classify(entry.name, rules)
        dst = _free_name(folder, entry.name, taken)
        taken.add(dst)
        moves.append(Move(src=entry, dst=dst))
    return moves


def _mkdirs(folder: Path) -> list[Path]:
    """mkdir -p, but tells you which folders it actually had to invent."""
    missing: list[Path] = []
    walk = folder
    while not walk.exists():
        missing.append(walk)
        walk = walk.parent
    created: list[Path] = []
    for folder in reversed(missing):
        folder.mkdir()
        created.append(folder)
    return created


def apply(moves: list[Move]) -> list[Path]:
    """Move every file. Returns the folders that had to be created for it."""
    created: list[Path] = []
    for move in moves:
        for folder in _mkdirs(move.dst.parent):
            if folder not in created:
                created.append(folder)
        move.src.replace(move.dst)
    return created


# --- the undo journal -------------------------------------------------------
#
# Moving someone's files is a promise you have to be able to take back. Every
# --apply writes one small journal outside the sorted folder, and --undo reads
# it and puts the files where they were. Only the last apply is undoable, on
# purpose: a stack of undos is a lie about how much state we kept.

JOURNAL_VERSION = 1


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "cluttergoblin"


def journal_path(root: Path) -> Path:
    key = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    return state_dir() / f"last-apply-{key}.json"


def write_journal(root: Path, moves: list[Move], created: list[Path]) -> Path:
    path = journal_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "tool": "cluttergoblin",
        "version": JOURNAL_VERSION,
        "root": str(root),
        "applied_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "moves": [
            {"src": str(m.src.relative_to(root)), "dst": str(m.dst.relative_to(root))}
            for m in moves
        ],
        "created_dirs": sorted({str(d.relative_to(root)) for d in created if d != root}),
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n")
    os.replace(tmp, path)
    return path


def undo(journal: Path) -> int:
    """Put the files back. Never overwrites, never deletes anything but empty folders."""
    if not journal.exists():
        print(f"cluttergoblin: nothing to undo. no journal at {journal}", file=sys.stderr)
        return 2
    data = json.loads(journal.read_text())
    if data.get("tool") != "cluttergoblin" or data.get("version") != JOURNAL_VERSION:
        print(f"cluttergoblin: {journal} is not a journal I wrote.", file=sys.stderr)
        return 2

    root = Path(data["root"])
    if not root.is_dir():
        print(f"cluttergoblin: the folder that was sorted is gone: {root}", file=sys.stderr)
        return 2

    taken: set[Path] = set()
    put_back = missing = 0
    for entry in reversed(data["moves"]):
        src = root / entry["src"]
        dst = root / entry["dst"]
        if not dst.exists():
            print(f"gone already: {entry['dst']}")
            missing += 1
            continue
        if src.exists():
            # something took the old name back while the file was away
            src = _free_name(src.parent, src.name, taken)
        taken.add(src)
        src.parent.mkdir(parents=True, exist_ok=True)
        dst.replace(src)
        print(f"{entry['dst']}  ->  {src.relative_to(root)}")
        put_back += 1

    removed = 0
    for rel in sorted(data["created_dirs"], key=lambda r: -len(Path(r).parts)):
        folder = root / rel
        try:
            folder.rmdir()  # only ever removes it if it is empty
            removed += 1
        except (FileNotFoundError, OSError):
            pass

    print(f"\nput back {put_back} file(s), removed {removed} empty folder(s).")
    if missing:
        print(f"{missing} file(s) were no longer where I left them, so I left the hole alone.")
    print(f"journal kept at {journal}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cluttergoblin", description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=None,
                        help="folder to untangle (defaults to the current one)")
    parser.add_argument("--root", type=Path, default=None, help="same thing, if you prefer flags")
    parser.add_argument("--rules", type=Path, default=None, help="rules.toml (optional)")
    parser.add_argument("--apply", action="store_true", help="actually move the files")
    parser.add_argument("--undo", action="store_true", help="put back the last --apply")
    parser.add_argument("--journal", type=Path, default=None,
                        help="journal to undo from (defaults to the last apply of this folder)")
    args = parser.parse_args(argv)

    if args.folder is not None and args.root is not None:
        parser.error("give me one folder, not two. positional or --root, pick.")
    if args.apply and args.undo:
        parser.error("--apply and --undo do opposite things. pick one.")

    root = (args.folder if args.folder is not None else args.root or Path.cwd()).expanduser().resolve()
    if args.undo:
        journal = (args.journal or journal_path(root)).expanduser()
        return undo(journal)
    if args.journal is not None:
        parser.error("--journal only means something with --undo.")
    if not root.is_dir():
        print(f"cluttergoblin: no such folder: {root}", file=sys.stderr)
        return 2

    keep = frozenset({args.rules.resolve()}) if args.rules is not None else frozenset()
    moves = plan(root, load_rules(args.rules), keep)
    if not moves:
        print("nothing to do. either it's clean or I'm blind.")
        return 0

    for move in moves:
        print(move)

    if args.apply:
        created = apply(moves)
        journal = write_journal(root, moves, created)
        print(f"\nmoved {len(moves)} file(s).")
        print(f"if it was a mistake: cluttergoblin {root} --undo")
    else:
        print(f"\n{len(moves)} file(s) would move. add --apply when it looks right.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())