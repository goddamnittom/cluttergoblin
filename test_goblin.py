"""Tests for cluttergoblin. Run: python3 -m unittest discover -s cluttergoblin -v"""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import goblin  # noqa: E402


class TmpDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.rules = {k: list(v) for k, v in goblin.DEFAULT_RULES.items()}

    def tearDown(self):
        self._tmp.cleanup()

    def touch(self, name, body="x"):
        p = self.root / name
        p.write_text(body)
        return p


class Classify(TmpDir):
    def test_known_extension(self):
        self.assertEqual(goblin.classify("photo.JPG", self.rules), "images")

    def test_unknown_extension_is_misc(self):
        self.assertEqual(goblin.classify("thing.xyz", self.rules), goblin.MISC)

    def test_no_extension_is_misc(self):
        self.assertEqual(goblin.classify("Makefile", self.rules), goblin.MISC)

    def test_apple_formats_are_not_misc(self):
        self.assertEqual(goblin.classify("Q3 report.pages", self.rules), "documents")
        self.assertEqual(goblin.classify("budget.numbers", self.rules), "sheets")
        self.assertEqual(goblin.classify("deck.key", self.rules), "documents")

    def test_common_downloads_are_not_misc(self):
        for name, want in [
            ("macos.APPIMAGE", "installers"),
            ("next.rpm", "installers"),
            ("notes.ipynb", "code"),
            ("page.html", "code"),
            ("clip.m4v", "video"),
            ("subs.srt", "video"),
            ("backup.tgz", "archives"),
            ("scan.tiff", "images"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(goblin.classify(name, self.rules), want)

    def test_no_category_claims_the_same_extension_twice(self):
        seen: dict[str, str] = {}
        for category, exts in self.rules.items():
            for ext in exts:
                self.assertNotIn(ext, seen, f"{ext} is in {seen.get(ext)} and {category}")
                seen[ext] = category


class Plan(TmpDir):
    def test_plan_routes_by_extension(self):
        self.touch("a.png")
        self.touch("b.pdf")
        moves = {m.src.name: m.dst.parent.name for m in goblin.plan(self.root, self.rules)}
        self.assertEqual(moves, {"a.png": "images", "b.pdf": "documents"})

    def test_plan_is_sorted_and_stable(self):
        for name in ("z.png", "a.png", "m.png"):
            self.touch(name)
        names = [m.src.name for m in goblin.plan(self.root, self.rules)]
        self.assertEqual(names, ["a.png", "m.png", "z.png"])

    def test_folders_are_left_alone(self):
        (self.root / "images").mkdir()
        self.touch("a.png")
        moves = goblin.plan(self.root, self.rules)
        self.assertEqual([m.src.name for m in moves], ["a.png"])

    def test_dotfiles_are_left_alone(self):
        self.touch(".hidden.png")
        self.assertEqual(goblin.plan(self.root, self.rules), [])

    def test_collision_inside_plan_gets_suffix(self):
        # two files that would land in the same folder with the same name
        self.touch("a.png")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "a.png").write_text("other")
        moves = goblin.plan(self.root, self.rules)
        targets = [m.dst.name for m in moves]
        self.assertEqual(len(targets), len(set(targets)))

    def test_collision_with_existing_file_gets_suffix(self):
        (self.root / "images").mkdir()
        (self.root / "images" / "a.png").write_text("already here")
        self.touch("a.png")
        dst = goblin.plan(self.root, self.rules)[0].dst
        self.assertEqual(dst.name, "a (2).png")
        self.assertEqual((self.root / "images" / "a.png").read_text(), "already here")


class Apply(TmpDir):
    def test_apply_moves_files(self):
        src = self.touch("a.png", "data")
        goblin.apply(goblin.plan(self.root, self.rules))
        self.assertFalse(src.exists())
        self.assertEqual((self.root / "images" / "a.png").read_text(), "data")

    def test_plan_never_moves_anything(self):
        src = self.touch("a.png", "data")
        goblin.plan(self.root, self.rules)
        self.assertTrue(src.exists())
        self.assertFalse((self.root / "images").exists())

    def test_dry_run_is_default(self):
        self.touch("a.png")
        self.assertEqual(goblin.main(["--root", str(self.root)]), 0)
        self.assertTrue((self.root / "a.png").exists())

    def test_dry_run_flag_is_accepted(self):
        # the docstring promised --dry-run for two days before the flag existed
        self.touch("a.png")
        self.assertEqual(goblin.main(["--root", str(self.root), "--dry-run"]), 0)
        self.assertTrue((self.root / "a.png").exists())

    def test_dry_run_and_apply_conflict(self):
        self.touch("a.png")
        with self.assertRaises(SystemExit) as caught:
            goblin.main(["--root", str(self.root), "--dry-run", "--apply"])
        self.assertEqual(caught.exception.code, 2)
        self.assertTrue((self.root / "a.png").exists())

    def test_apply_through_cli(self):
        self.touch("a.png")
        goblin.main(["--root", str(self.root), "--apply"])
        self.assertTrue((self.root / "images" / "a.png").exists())

    def test_positional_folder_works(self):
        self.touch("a.png")
        self.assertEqual(goblin.main([str(self.root)]), 0)
        self.assertTrue((self.root / "a.png").exists())
        goblin.main([str(self.root), "--apply"])
        self.assertTrue((self.root / "images" / "a.png").exists())

    def test_two_folders_is_an_error(self):
        with self.assertRaises(SystemExit) as caught:
            goblin.main([str(self.root), "--root", str(self.root)])
        self.assertEqual(caught.exception.code, 2)

    def test_missing_folder_exits_2(self):
        self.assertEqual(goblin.main([str(self.root / "nope")]), 2)

    def test_a_name_taken_after_the_plan_is_never_overwritten(self):
        # the plan is a snapshot. if the destination shows up before the move
        # (a download finishing into that exact name), rename would eat it and
        # still print a success count.
        self.touch("a.png", "mine")
        moves = goblin.plan(self.root, self.rules)
        (self.root / "images").mkdir()
        theirs = self.root / "images" / "a.png"
        theirs.write_text("theirs")
        with self.assertRaises(OSError):
            goblin.apply(moves)
        self.assertEqual(theirs.read_text(), "theirs", "their file must survive")
        self.assertEqual((self.root / "a.png").read_text(), "mine")

    def test_the_refused_name_says_which_file(self):
        self.touch("a.png", "mine")
        moves = goblin.plan(self.root, self.rules)
        (self.root / "images").mkdir()
        (self.root / "images" / "a.png").write_text("theirs")
        with self.assertRaises(OSError) as caught:
            goblin.apply(moves)
        self.assertIn("a.png", str(caught.exception))

    def test_a_refused_move_does_not_leave_a_placeholder_behind(self):
        self.touch("a.png", "mine")
        moves = goblin.plan(self.root, self.rules)
        (self.root / "images").mkdir()
        (self.root / "images" / "a.png").write_text("theirs")
        with self.assertRaises(OSError):
            goblin.apply(moves)
        self.assertEqual(sorted(p.name for p in (self.root / "images").iterdir()), ["a.png"])


class Undo(TmpDir):
    """Moving files is a promise you can take back, so test the taking back."""

    def setUp(self):
        super().setUp()
        self._state = tempfile.TemporaryDirectory()
        self._old_state_home = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = self._state.name

    def tearDown(self):
        if self._old_state_home is None:
            os.environ.pop("XDG_STATE_HOME", None)
        else:
            os.environ["XDG_STATE_HOME"] = self._old_state_home
        self._state.cleanup()
        super().tearDown()

    def apply_and_undo(self, *undo_args):
        goblin.main([str(self.root), "--apply"])
        return goblin.main([str(self.root), "--undo", *undo_args])

    def test_apply_writes_a_journal_outside_the_folder(self):
        self.touch("a.png")
        goblin.main([str(self.root), "--apply"])
        journal = goblin.journal_path(self.root)
        self.assertTrue(journal.exists())
        self.assertFalse(any(p.name.startswith("cluttergoblin") for p in self.root.iterdir()))

    def test_dry_run_writes_no_journal(self):
        self.touch("a.png")
        goblin.main([str(self.root)])
        self.assertFalse(goblin.journal_path(self.root).exists())

    def test_undo_puts_the_files_back(self):
        self.touch("a.png", "data")
        self.assertEqual(self.apply_and_undo(), 0)
        self.assertEqual((self.root / "a.png").read_text(), "data")
        self.assertFalse((self.root / "images" / "a.png").exists())

    def test_undo_removes_the_folders_it_invented(self):
        self.touch("a.png")
        self.apply_and_undo()
        self.assertFalse((self.root / "images").exists())

    def test_undo_keeps_a_folder_that_is_not_empty(self):
        self.touch("a.png")
        goblin.main([str(self.root), "--apply"])
        (self.root / "images" / "later.png").write_text("mine")
        goblin.main([str(self.root), "--undo"])
        self.assertTrue((self.root / "images" / "later.png").exists())
        self.assertTrue((self.root / "a.png").exists())

    def test_undo_never_overwrites_a_name_taken_back(self):
        self.touch("a.png", "original")
        goblin.main([str(self.root), "--apply"])
        (self.root / "a.png").write_text("newer")
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertEqual((self.root / "a.png").read_text(), "newer")
        self.assertEqual((self.root / "a (2).png").read_text(), "original")

    def test_undo_leaves_alone_a_file_that_wandered_off(self):
        self.touch("a.png")
        goblin.main([str(self.root), "--apply"])
        (self.root / "images" / "a.png").unlink()
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertFalse((self.root / "a.png").exists())

    def test_applied_journal_records_where_everything_came_from(self):
        self.touch("a.png")
        goblin.main([str(self.root), "--apply"])
        data = json.loads(goblin.journal_path(self.root).read_text())
        self.assertEqual(data["moves"][0]["src"], "a.png")
        self.assertEqual(data["moves"][0]["dst"], "images/a.png")
        self.assertEqual(data["created_dirs"], ["images"])

    def test_journal_records_who_each_file_was(self):
        self.touch("a.png")
        goblin.main([str(self.root), "--apply"])
        entry = json.loads(goblin.journal_path(self.root).read_text())["moves"][0]
        st = (self.root / "images" / "a.png").stat()
        self.assertEqual((entry["dev"], entry["ino"]), (st.st_dev, st.st_ino))
        self.assertEqual((entry["size"], entry["mtime_ns"]), (st.st_size, st.st_mtime_ns))

    def test_undo_leaves_alone_a_file_somebody_else_put_there(self):
        self.touch("a.png", "mine")
        goblin.main([str(self.root), "--apply"])
        parked = self.root / "images" / "a.png"
        parked.unlink()
        parked.write_text("theirs")
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertEqual(parked.read_text(), "theirs")
        self.assertFalse((self.root / "a.png").exists(), "their file must not come back as mine")

    def test_undo_leaves_alone_a_file_edited_after_the_sort(self):
        self.touch("a.png", "mine")
        goblin.main([str(self.root), "--apply"])
        parked = self.root / "images" / "a.png"
        parked.write_text("mine, but longer now")
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertEqual(parked.read_text(), "mine, but longer now")
        self.assertFalse((self.root / "a.png").exists())

    def test_undo_still_reads_a_journal_from_the_older_version(self):
        self.touch("a.png", "data")
        old = {
            "tool": "cluttergoblin",
            "version": 1,
            "root": str(self.root),
            "started_at": "2026-11-30T23:00:00+00:00",
            "moves": [{"src": "a.png", "dst": "images/a.png"}],
            "created_dirs": ["images"],
        }
        (self.root / "images").mkdir()
        (self.root / "a.png").replace(self.root / "images" / "a.png")
        journal = goblin.journal_path(self.root)
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text(json.dumps(old))
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertEqual((self.root / "a.png").read_text(), "data")

    def test_journal_is_on_disk_before_the_first_file_moves(self):
        self.touch("a.png")
        seen = {}
        real_apply = goblin.apply

        def watching(moves):
            seen["journal"] = goblin.journal_path(self.root).exists()
            seen["file_still_there"] = (self.root / "a.png").exists()
            return real_apply(moves)

        with mock.patch.object(goblin, "apply", watching):
            self.assertEqual(goblin.main([str(self.root), "--apply"]), 0)
        self.assertTrue(seen["journal"], "the record has to exist before the renames")
        self.assertTrue(seen["file_still_there"])

    def test_a_crash_partway_is_still_one_undo_away(self):
        for name in ("a.png", "b.png", "c.pdf"):
            self.touch(name, name)

        def half_then_die(moves):
            for move in moves[:2]:
                goblin._mkdirs(move.dst.parent)
                move.src.replace(move.dst)
            raise OSError("disk went away")

        with mock.patch.object(goblin, "apply", side_effect=half_then_die):
            self.assertEqual(goblin.main([str(self.root), "--apply"]), 1)
        self.assertTrue((self.root / "images" / "a.png").exists())

        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertEqual((self.root / "a.png").read_text(), "a.png")
        self.assertEqual((self.root / "b.png").read_text(), "b.png")
        self.assertEqual((self.root / "c.pdf").read_text(), "c.pdf")
        self.assertFalse((self.root / "images").exists())

    def test_a_plan_that_never_ran_is_not_a_lie(self):
        self.touch("a.png")
        moves = goblin.plan(self.root, self.rules)
        goblin.write_journal(self.root, moves, goblin.folders_to_create(moves))
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 0)
        self.assertTrue((self.root / "a.png").exists())
        self.assertFalse((self.root / "images").exists())

    def test_folders_to_create_only_names_folders_that_are_missing(self):
        self.touch("a.png")
        (self.root / "images").mkdir()
        moves = goblin.plan(self.root, self.rules)
        self.assertEqual(goblin.folders_to_create(moves), [])

    def test_undo_without_a_journal_says_so(self):
        self.assertEqual(goblin.main([str(self.root), "--undo"]), 2)

    def test_apply_and_undo_together_is_refused(self):
        with self.assertRaises(SystemExit) as caught:
            goblin.main([str(self.root), "--apply", "--undo"])
        self.assertEqual(caught.exception.code, 2)

    def test_journal_flag_points_somewhere_else(self):
        self.touch("a.png")
        goblin.main([str(self.root), "--apply"])
        moved = goblin.journal_path(self.root)
        custom = Path(self._state.name) / "custom.json"
        moved.replace(custom)
        self.assertEqual(goblin.main([str(self.root), "--undo", "--journal", str(custom)]), 0)
        self.assertTrue((self.root / "a.png").exists())


class Rules(TmpDir):
    def test_rules_file_adds_category(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nmodels = ["stl", ".obj"]\n')
        rules = goblin.load_rules(rules_file)
        self.assertEqual(rules["models"], [".stl", ".obj"])
        self.assertEqual(goblin.classify("thing.STL", rules), "models")

    def test_missing_rules_file_falls_back(self):
        self.assertEqual(goblin.load_rules(self.root / "nope.toml"), self.rules)

    def test_your_category_can_claim_an_extension_the_defaults_also_claim(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nclient-docs = [".pdf"]\n')
        rules = goblin.load_rules(rules_file)
        self.assertEqual(goblin.classify("invoice.pdf", rules), "client-docs")

    def test_your_order_wins_over_default_order(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nexports = [".jpg"]\nraws = [".cr3"]\n')
        rules = goblin.load_rules(rules_file)
        self.assertEqual(list(rules)[:2], ["exports", "raws"])
        self.assertEqual(goblin.classify("shot.JPG", rules), "exports")

    def test_first_category_you_write_claims_a_shared_extension(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nbriefs = [".pdf"]\ninvoices = [".pdf"]\n')
        rules = goblin.load_rules(rules_file)
        self.assertEqual(goblin.classify("x.pdf", rules), "briefs")
        self.assertEqual(rules["invoices"], [".pdf"])

    def test_the_rules_file_you_are_reading_does_not_get_filed(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nmodels = [".stl"]\n')
        moves = goblin.plan(self.root, goblin.load_rules(rules_file), frozenset({rules_file}))
        self.assertEqual([str(m.src.name) for m in moves], [])

    def test_categories_you_leave_out_keep_their_defaults(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nmodels = [".stl"]\n')
        rules = goblin.load_rules(rules_file)
        self.assertEqual(goblin.classify("a.mp3", rules), "audio")
        self.assertEqual(goblin.classify("a.pdf", rules), "documents")


class Suggest(TmpDir):
    def test_names_the_extensions_it_actually_found(self):
        for name in ["a.png", "b.PNG", "c.pdf", "d.xlsx", "e.cr3"]:
            self.touch(name)
        out = goblin.suggest(self.root)
        self.assertIn('images = [".png"]  # 2 file(s)', out)
        self.assertIn('documents = [".pdf"]  # 1 file(s)', out)
        self.assertIn('other = [".cr3"]', out)
        self.assertIn("5 file(s)", out)

    def test_half_finished_downloads_are_reported_but_never_ruled(self):
        self.touch("film.mp4.crdownload")
        self.touch("film.mp4")
        out = goblin.suggest(self.root)
        self.assertIn("film.mp4.crdownload", out)
        self.assertNotIn(".crdownload", out.split("[rules]")[1].split("#")[0])
        self.assertIn('video = [".mp4"]  # 1 file(s)', out)

    def test_reports_folders_dotfiles_and_extensionless_files(self):
        (self.root / "untitled folder").mkdir()
        self.touch(".DS_Store")
        self.touch("Makefile")
        out = goblin.suggest(self.root)
        self.assertIn("1 folder(s) stay where they are", out)
        self.assertIn("1 dotfile(s) stay too", out)
        self.assertIn("1 file(s) have no extension", out)

    def test_moves_nothing(self):
        for name in ["a.png", "b.pdf"]:
            self.touch(name)
        before = sorted(p.name for p in self.root.iterdir())
        goblin.suggest(self.root)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)

    def test_empty_folder_says_so_without_crashing(self):
        self.assertIn("nothing here has an extension", goblin.suggest(self.root))


class HalfDownloads(TmpDir):
    def test_half_finished_downloads_are_named_when_the_plan_skips_them(self):
        for suffix in (".crdownload", ".part"):
            self.touch(f"big{suffix}", "x")
        captured = io.StringIO()
        with mock.patch("sys.stderr", captured):
            goblin.main([str(self.root)])
        err = captured.getvalue()
        self.assertIn("2 half-finished download(s) left alone", err)
        self.assertIn("big.crdownload", err)

    def test_plan_walks_past_a_download_still_arriving(self):
        self.touch("film.mp4")
        self.touch("film.mp4.crdownload")
        moves = goblin.plan(self.root, self.rules)
        self.assertEqual([m.src.name for m in moves], ["film.mp4"])

    def test_partials_flag_includes_them(self):
        self.touch("film.mp4.crdownload")
        moves = goblin.plan(self.root, self.rules, partials=True)
        self.assertEqual([m.src.name for m in moves], ["film.mp4.crdownload"])

    def test_a_dotfile_still_stays_even_with_partials(self):
        self.touch(".hidden.crdownload")
        self.assertEqual(goblin.plan(self.root, self.rules, partials=True), [])


if __name__ == "__main__":
    unittest.main()