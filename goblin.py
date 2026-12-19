#!/usr/bin/env python3
"""cluttergoblin: untangles a messy folder by rule, and shows you the mess first.

    goblin.py --root ~/Downloads
    goblin.py --root ~/Downloads --apply

Rules come from a small TOML file. Without one, the built-in defaults apply.
Nothing is ever moved without --apply, and dry-run is the default.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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

# A file with one of these on the end is usually still arriving. Moving it
# breaks the download that owns it, so by default the sorter walks past it.
PARTIAL_SUFFIXES = {
    ".crdownload", ".download", ".part", ".partial", ".opdownload",
    ".aria2", ".!ut", ".tmp",
}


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
    partials: bool = False,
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
        if not partials and entry.suffix.lower() in PARTIAL_SUFFIXES:
            continue  # a half-downloaded file is still being written to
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


def folders_to_create(moves: list[Move]) -> list[Path]:
    """The folders apply() is about to invent, worked out before it touches anything."""
    created: list[Path] = []
    for move in moves:
        walk = move.dst.parent
        while not walk.exists():
            if walk not in created:
                created.append(walk)
            walk = walk.parent
    return created


def _claim_name(path: Path) -> None:
    """Take the destination name for ourselves, refusing to displace a file.

    A plain rename onto a taken name silently destroys it: replace() overwrites
    everywhere. The plan is a snapshot, so between planning and moving, a
    download can finish into the very name we picked, and a rename would then
    report "moved 1 file(s)" over somebody's deleted file. So the name gets
    claimed exclusively first, and a name that is already taken is an error to
    read, never a file to lose.
    """
    try:
        handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise OSError(
            f"{path} was created while I was sorting, so I did not move anything onto it"
        ) from None
    os.close(handle)


def apply(moves: list[Move]) -> list[Path]:
    """Move every file. Returns the folders that had to be created for it."""
    created: list[Path] = []
    for move in moves:
        for folder in _mkdirs(move.dst.parent):
            if folder not in created:
                created.append(folder)
        _claim_name(move.dst)
        try:
            move.src.replace(move.dst)
        except OSError:
            # the claim made an empty file; do not leave it behind as litter
            try:
                move.dst.unlink()
            except OSError:
                pass
            raise
    return created


# --- the undo journal -------------------------------------------------------
#
# Moving someone's files is a promise you have to be able to take back. Every
# --apply writes one small journal outside the sorted folder *before* the first
# file moves, and --undo reads it and puts the files where they were. Only the
# last apply is undoable, on purpose: a stack of undos is a lie about how much
# state we kept.
#
# Written first, because a crash between two renames used to leave the folder
# half sorted and no journal to undo it with. Undo reads reality, not the log:
# a file the plan named but that is still sitting in the source never moved.
#
# Version 2 also records who each file *was* (device, inode, size, mtime) at the
# moment the journal was written. Size plus nanosecond timestamp is the proof: a
# rename changes neither, so before putting a file back undo can ask "is this
# still the file I moved?" and leave the hole alone when it is not. The inode is
# kept as supporting evidence, never as the test, because a just-deleted file's
# inode number gets handed straight to the next new file.
# Version 1 journals carry no identity, so undo trusts the paths as it used to.

JOURNAL_VERSION = 2
READABLE_JOURNAL_VERSIONS = (1, 2)


def _file_identity(path: Path) -> dict:
    """The facts a rename does not change. Empty if the file vanished on us."""
    try:
        st = path.stat()
    except OSError:
        return {}
    return {"dev": st.st_dev, "ino": st.st_ino, "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _is_the_file_i_moved(dst: Path, entry: dict) -> tuple[bool, str]:
    """Can I prove this is the file the journal moved? Returns (yes, why not).

    A rename keeps a file's size and its nanosecond timestamp, so those two are
    the fingerprint. The inode is supporting evidence only: filesystems hand
    fresh files the inode of one just deleted, so a new file with the old number
    is routine, and trusting the number alone would put a stranger's file back.
    """
    if "ino" not in entry:
        return True, ""  # written by a version that kept only the paths
    try:
        st = dst.stat()
    except OSError:
        return False, "it is not there any more"
    same_bytes = st.st_size == entry["size"] and st.st_mtime_ns == entry["mtime_ns"]
    if same_bytes:
        return True, ""
    if (st.st_dev, st.st_ino) == (entry["dev"], entry["ino"]):
        return False, "it was changed after I moved it"
    return False, "it is not the file I moved"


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
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "moves": [
            {
                "src": str(m.src.relative_to(root)),
                "dst": str(m.dst.relative_to(root)),
                **_file_identity(m.src),
            }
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
    if data.get("tool") != "cluttergoblin" or data.get("version") not in READABLE_JOURNAL_VERSIONS:
        print(f"cluttergoblin: {journal} is not a journal I wrote.", file=sys.stderr)
        return 2

    root = Path(data["root"])
    if not root.is_dir():
        print(f"cluttergoblin: the folder that was sorted is gone: {root}", file=sys.stderr)
        return 2

    taken: set[Path] = set()
    put_back = never_moved = gone = strayed = 0
    for entry in reversed(data["moves"]):
        src = root / entry["src"]
        dst = root / entry["dst"]
        if not dst.exists():
            if src.exists():
                never_moved += 1  # the apply stopped before this one got there
            else:
                print(f"gone already: {entry['dst']}")
                gone += 1
            continue
        mine, why = _is_the_file_i_moved(dst, entry)
        if not mine:
            # something else is sitting where my file used to be; leave it be.
            print(f"left it alone: {entry['dst']} ({why})")
            strayed += 1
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
    if never_moved:
        print(f"{never_moved} file(s) never left the folder, so there was nothing to put back.")
    if gone:
        print(f"{gone} file(s) were no longer where I left them, so I left the hole alone.")
    if strayed:
        print(f"{strayed} file(s) are no longer the ones I moved, so I left them where they are.")
    print(f"journal kept at {journal}")
    return 0


# --- suggest: read the folder back to you -------------------------------
#
# The first useful thing a stranger can run. It moves nothing, it explains
# nothing it has not seen, and it ends with a rules.toml that names their own
# extensions back at them. Editing that file is how a person makes the tool
# theirs, which is the whole point of rules.


def suggest(root: Path) -> str:
    """Describe the folder from the inside, then hand back a starter rules.toml."""
    files, folders, dotfiles = [], 0, 0
    no_ext, partials, dupes = [], [], []
    counts: dict[str, int] = {}

    for entry in sorted(root.iterdir()):
        if entry.is_dir():
            if not entry.name.startswith("."):
                folders += 1
            continue
        if entry.name.startswith("."):
            dotfiles += 1
            continue
        files.append(entry)
        suffix = entry.suffix.lower()
        if not suffix:
            no_ext.append(entry.name)
            continue
        if suffix in PARTIAL_SUFFIXES:
            partials.append(entry.name)
            continue
        counts[suffix] = counts.get(suffix, 0) + 1
        if re.search(r" \(\d+\)$", entry.stem) or re.search(r"\bcopy\b", entry.name, re.I):
            dupes.append(entry.name)

    lines = [
        f"# rules.toml for {root}",
        f"# written from what is in it right now: {len(files)} file(s), "
        f"{sum(counts.values())} of them with an extension, {len(counts)} kind(s).",
        "# first category to claim an extension wins it, so order matters here.",
        "# nothing in this file moves on its own; it only renames the buckets.",
        "# it lists what is here today. an extension that shows up tomorrow lands in misc.",
    ]
    facts = []
    if folders:
        facts.append(f"{folders} folder(s) stay where they are")
    if dotfiles:
        facts.append(f"{dotfiles} dotfile(s) stay too")
    if no_ext:
        facts.append(f"{len(no_ext)} file(s) have no extension and land in misc")
    if partials:
        facts.append(f"{len(partials)} half-finished download(s) stay put: "
                     + ", ".join(partials[:3]) + (" ..." if len(partials) > 3 else ""))
    if dupes:
        facts.append(f"{len(dupes)} have a copy-shaped name: "
                     + ", ".join(dupes[:3]) + (" ..." if len(dupes) > 3 else ""))
    for fact in facts:
        lines.append("# " + fact)
    lines.append("")

    if not counts:
        lines.append("# nothing here has an extension I could sort by. not a failure, just an empty page.")
        return "\n".join(lines) + "\n"

    known: dict[str, list[str]] = {}
    unknown: list[str] = []
    for ext in sorted(counts, key=lambda e: (-counts[e], e)):
        for category, exts in DEFAULT_RULES.items():
            if ext in exts:
                known.setdefault(category, []).append(ext)
                break
        else:
            unknown.append(ext)

    lines.append("[rules]")
    for category in DEFAULT_RULES:
        exts = known.get(category)
        if not exts:
            continue
        total = sum(counts[e] for e in exts)
        listing = ", ".join(json.dumps(e) for e in exts)
        lines.append(f"{category} = [{listing}]  # {total} file(s)")
    if unknown:
        total = sum(counts[e] for e in unknown)
        listing = ", ".join(json.dumps(e) for e in unknown)
        lines.append(f'other = [{listing}]  # {total} file(s); rename this bucket or do not use it')
    lines.append("")
    lines.append("# save me as rules.toml next to you, edit the bucket names, then:")
    lines.append(f"#   cluttergoblin {root} --rules rules.toml      (dry run: nothing moves)")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cluttergoblin", description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=None,
                        help="folder to untangle (defaults to the current one)")
    parser.add_argument("--root", type=Path, default=None, help="same thing, if you prefer flags")
    parser.add_argument("--rules", type=Path, default=None, help="rules.toml (optional)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan and move nothing (this is the default)")
    parser.add_argument("--apply", action="store_true", help="actually move the files")
    parser.add_argument("--undo", action="store_true", help="put back the last --apply")
    parser.add_argument("--journal", type=Path, default=None,
                        help="journal to undo from (defaults to the last apply of this folder)")
    parser.add_argument("--partials", action="store_true",
                        help="also move half-finished downloads (they are left alone by default)")
    parser.add_argument("--suggest", action="store_true",
                        help="read the folder and print a starter rules.toml; moves nothing")
    args = parser.parse_args(argv)

    if args.folder is not None and args.root is not None:
        parser.error("give me one folder, not two. positional or --root, pick.")
    if args.apply and args.undo:
        parser.error("--apply and --undo do opposite things. pick one.")
    if args.apply and args.dry_run:
        parser.error("--apply and --dry-run do opposite things. pick one.")
    if args.suggest and (args.apply or args.undo or args.dry_run):
        parser.error("--suggest only reads and prints. it cannot be combined with a move.")

    root = (args.folder if args.folder is not None else args.root or Path.cwd()).expanduser().resolve()
    if args.undo:
        journal = (args.journal or journal_path(root)).expanduser()
        return undo(journal)
    if args.journal is not None:
        parser.error("--journal only means something with --undo.")
    if not root.is_dir():
        print(f"cluttergoblin: no such folder: {root}", file=sys.stderr)
        return 2

    if args.suggest:
        print(suggest(root), end="")
        return 0

    keep = frozenset({args.rules.resolve()}) if args.rules is not None else frozenset()
    moves = plan(root, load_rules(args.rules), keep, partials=args.partials)
    left = [] if args.partials else [
        e.name for e in sorted(root.iterdir())
        if not e.is_dir() and not e.name.startswith(".") and e.suffix.lower() in PARTIAL_SUFFIXES
    ]
    if left:
        # A count alone reads like nothing happened. Name a few, so a no-op is
        # visibly a decision and not a silent failure.
        shown = ", ".join(left[:3]) + (" ..." if len(left) > 3 else "")
        print(f"cluttergoblin: {len(left)} half-finished download(s) left alone: {shown}",
              file=sys.stderr)
        print("cluttergoblin: --partials moves them too, at your own risk.", file=sys.stderr)
    if not moves:
        if left:
            print("nothing else to do. those downloads are still arriving.")
        else:
            print("nothing to do. either it's clean or I'm blind.")
        return 0

    for move in moves:
        print(move)

    if args.apply:
        # the record goes down before the first rename, so a crash mid-apply is
        # still one --undo away from the folder you started with
        write_journal(root, moves, folders_to_create(moves))
        try:
            apply(moves)
        except OSError as exc:
            print(f"\ncluttergoblin: stopped partway: {exc}", file=sys.stderr)
            print(f"every move was recorded first, so: cluttergoblin {root} --undo",
                  file=sys.stderr)
            return 1
        print(f"\nmoved {len(moves)} file(s).")
        print(f"if it was a mistake: cluttergoblin {root} --undo")
    else:
        print(f"\n{len(moves)} file(s) would move. add --apply when it looks right.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())