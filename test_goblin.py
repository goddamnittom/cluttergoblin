"""Tests for cluttergoblin. Run: python3 -m unittest discover -s cluttergoblin -v"""

import sys
import tempfile
import unittest
from pathlib import Path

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


class Rules(TmpDir):
    def test_rules_file_adds_category(self):
        rules_file = self.root / "rules.toml"
        rules_file.write_text('[rules]\nmodels = ["stl", ".obj"]\n')
        rules = goblin.load_rules(rules_file)
        self.assertEqual(rules["models"], [".stl", ".obj"])
        self.assertEqual(goblin.classify("thing.STL", rules), "models")

    def test_missing_rules_file_falls_back(self):
        self.assertEqual(goblin.load_rules(self.root / "nope.toml"), self.rules)


if __name__ == "__main__":
    unittest.main()