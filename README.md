# cluttergoblin

Untangles a messy folder by rule, and shows you the mess before it touches anything.

Single file, standard library only, Python 3.11+.

## Install

One line, downloads the tool, checks for Python 3.11+ (installing it with your package
manager if it's missing), puts `cluttergoblin` on your PATH, and then runs it once on a
scratch folder so you know it works:

```sh
curl -fsSL https://raw.githubusercontent.com/goddamnittom/cluttergoblin/main/install.sh | sh
```

No pip, no venv, no packages to resolve: the whole dependency list is Python 3.11+
because `tomllib` is stdlib. Files land in `~/.local/share/cluttergoblin`, the command in
`~/.local/bin`. Override with `CLUTTERGOBLIN_HOME` / `CLUTTERGOBLIN_BIN`, pin a ref with
`CLUTTERGOBLIN_VERSION`. Undo it with `sh install.sh --uninstall`.

## Run it

```sh
cluttergoblin ~/Downloads                # dry run: prints the plan, moves nothing
cluttergoblin ~/Downloads --apply        # does it
cluttergoblin --root ~/Downloads         # --root works too, no folder means the one you're in
```

Straight from the repo, no install:

```sh
python3 goblin.py ~/Downloads --apply
```

Output is one line per file:

```
IMG_0032.HEIC  ->  images/IMG_0032.HEIC
invoice.pdf    ->  documents/invoice.pdf
```

## Undo

`--apply` writes one small journal outside the folder it sorted (in
`~/.local/state/cluttergoblin/`, or `$XDG_STATE_HOME` if you set one) **before
the first file moves**, and `--undo` reads it and puts every file back:

```sh
cluttergoblin ~/Downloads --undo
```

It restores the names, removes only the empty folders it invented, and never
overwrites: if you made a new `a.png` while the old one was filed away, the old
one comes back as `a (2).png`. If a file has wandered off since, it says so and
leaves the hole alone, and a file the journal names but that never left the
folder is left exactly where it is. The journal also records each file's size
and nanosecond timestamp at the moment it was written, so a file that was
replaced or edited in the meantime is recognised as no longer mine and left
where it is, with a line telling you why. Since the record lands before the
first rename, a crash halfway through a sort is still one `--undo` from undone.
Only the **last** apply of a folder is undoable, on purpose; point it elsewhere
with `--journal path/to/journal.json`.

## Read your folder back first

```sh
cluttergoblin ~/Downloads --suggest > rules.toml
```

`--suggest` counts what is actually in the folder and prints a starter `rules.toml`
written from your own files: your extensions, how many of each, and one `other`
bucket for the ones no default covers. It also names the things that will not move
(folders, dotfiles, extensionless files), the half-finished downloads it walked past,
and the copy-shaped names like `invoice (1).pdf`. It never moves anything.

The file describes today's folder; an extension that shows up tomorrow lands in
`misc` until you add it to a bucket. Rename the buckets, then run the now-familiar:

```sh
cluttergoblin ~/Downloads --rules rules.toml
```

## Rules

Without a rules file everything is sorted by extension into `images`, `documents`,
`sheets`, `audio`, `video`, `archives`, `installers`, `code`, and `misc`.
The defaults cover Mac and Linux formats too (`.pages`, `.numbers`, `.key`,
`.dmg`, `.pkg`, `.deb`, `.rpm`, `.appimage`), and anything with no extension
or an extension nothing claims lands in `misc`.
Override any of it with `--rules rules.toml`:

```toml
[rules]
models = ["stl", ".obj"]
documents = [".pdf", ".txt", ".md"]
```

Categories you write come first, in the order you wrote them, because the **first
category that claims an extension wins it**. So `client-docs = [".pdf"]` takes PDFs
away from `documents`. Anything you define replaces that category outright;
categories you never mention keep their defaults, appended after yours. The rules
file itself never gets filed.

## When a sorter dies halfway

If a sort stops in the middle, the folder usually looks fine. That is the problem:
half the files are filed, half are not, and nothing says which. Three things are
worth checking before anything else:

1. **Is a batch still being written?** A `.crdownload` or `.part` file is a
download in progress, not a finished file. Moving one breaks the browser that is
still writing to it.
2. **Was there a manifest, and was it written before or after the moves?** A
manifest written at the end is the first thing lost when the run dies, which
leaves the folder sorted with nothing to put it back.
3. **Does a re-run overwrite?** If the plan reuses names, the second run can drop
one file on top of another.

What this tool does about those: the journal lands **before** the first rename and
keeps each file's original path; `--undo` puts things back by checking what is on
disk, not by trusting the log; in-flight downloads are skipped and named; nothing
is overwritten, including by a file that appears at the destination between the
plan and the move; and a re-run plans against what is actually there.

## What it deliberately will not do

- **Touch folders.** They stay put. Sorting folders is a decision, not a rule.
- **Touch dotfiles.** `.env`, `.gitignore`, `.DS_Store` are left exactly where they are.
- **Overwrite.** Name collisions become `name (2).ext`, checked against both the disk and the rest of the plan. Each destination name is then claimed exclusively right before the rename, so a file that lands on it mid-run is reported, never eaten. A rename onto a taken name destroys it silently, and a run that does that has no business printing a success count.
- **Move anything without `--apply`.** Dry run is the default, not a flag you remember.
- **Keep more than one undo step.** One journal, the last apply. A stack of undos is a lie about how much state it kept.
- **Touch a download that is still arriving.** `.crdownload`, `.part`, `.download`,
  `.opdownload`, `.aria2` files are left alone by default and named in one line of
  output, because moving one breaks the browser still writing to it. `--partials`
  overrides that.

## Tests

```sh
python3 -m unittest discover -s . -p 'test_*.py' -v
```

59 tests. Everything about collisions, dotfiles and "plan touches nothing" is covered there,
because those are the three ways this thing would quietly eat someone's files. One of them
puts a stranger's file at the destination after the plan, and checks it comes out the other
side with its bytes intact. The
`--suggest` output is tested too, including that it prints and moves nothing.