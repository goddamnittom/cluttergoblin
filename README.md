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

## What it deliberately will not do

- **Touch folders.** They stay put. Sorting folders is a decision, not a rule.
- **Touch dotfiles.** `.env`, `.gitignore`, `.DS_Store` are left exactly where they are.
- **Overwrite.** Name collisions become `name (2).ext`, checked against both the disk and the rest of the plan.
- **Move anything without `--apply`.** Dry run is the default, not a flag you remember.

## Tests

```sh
python3 -m unittest discover -s . -p 'test_*.py' -v
```

18 tests. Everything about collisions, dotfiles and "plan touches nothing" is covered there,
because those are the three ways this thing would quietly eat someone's files.