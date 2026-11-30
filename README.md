# cluttergoblin

Untangles a messy folder by rule, and shows you the mess before it touches anything.

Single file, standard library only, Python 3.11+.

## Run it

```sh
python3 goblin.py ~/Downloads            # dry run: prints the plan, moves nothing
python3 goblin.py ~/Downloads --apply    # does it
python3 goblin.py --root ~/Downloads     # --root works too, no folder means the one you're in
```

Output is one line per file:

```
IMG_0032.HEIC  ->  images/IMG_0032.HEIC
invoice.pdf    ->  documents/invoice.pdf
```

## Rules

Without a rules file everything is sorted by extension into `images`, `documents`,
`sheets`, `audio`, `video`, `archives`, `installers`, `code`, and `misc`.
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

15 tests. Everything about collisions, dotfiles and "plan touches nothing" is covered there,
because those are the three ways this thing would quietly eat someone's files.