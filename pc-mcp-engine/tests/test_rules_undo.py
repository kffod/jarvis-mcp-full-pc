"""Tests for per-tool permissions (rules.py) and undo (undo.py). Both need only the standard library."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rules  # noqa: E402
import undo  # noqa: E402


class Permissions(unittest.TestCase):
    def test_without_rules_every_tool_keeps_its_own_checks(self):
        r = rules.Rules()
        self.assertEqual(r.check("delete_path", {"path": "x"}), "auto")
        self.assertEqual(r.check("run_command", {"command": "git push"}), "auto")

    def test_ask_and_never_and_nothing_else(self):
        r = rules.Rules({"camera": "never", "run_command": "ask", "mail": "auto", "web_fetch": "sometimes"})
        self.assertEqual(r.check("camera"), "never")
        self.assertEqual(r.check("run_command", {"command": "dir"}), "ask")
        self.assertEqual(r.check("mail"), "auto")
        self.assertEqual(r.check("web_fetch"), "auto")  # an unknown choice changes nothing
        self.assertEqual(r.tools, {"camera": "never", "run_command": "ask"})

    def test_there_is_no_file_a_command_could_change(self):
        r = rules.Rules({"camera": "never"})
        self.assertFalse(hasattr(r, "path"))
        self.assertFalse(hasattr(r, "save"))
        self.assertEqual(r.check("camera"), "never")

    def test_the_rules_travel_in_the_environment(self):
        r = rules.Rules({"camera": "never"}, ["git push"])
        again = rules.Rules.from_env(r.to_env())
        self.assertEqual(again.check("camera"), "never")
        self.assertEqual(again.check("run_command", {"command": "git push"}), "ask")
        for broken in ("", "{not json", '["camera"]', '{"tools": ["camera"], "shell_ask": "git push"}'):
            self.assertEqual(rules.Rules.from_env(broken).check("camera"), "auto", broken)

    def test_words_are_matched_by_the_commands_words(self):
        r = rules.Rules({}, ["git push", " NPM publish ", "", "docker"])
        for command in ("git push", "git  push", "git\tpush origin", "git -C . push", "git.exe push", '"C:\\Program Files\\Git\\bin\\git.exe" push',
                        "cd app; GIT PUSH origin main", "npm run build && npm publish --tag next", "npm.cmd publish", "echo $(git push)",
                        "docker ps", "/usr/bin/docker.exe run x", "& 'git' push"):
            self.assertEqual(r.check("run_command", {"command": command}), "ask", command)
        for command in ("git status", "git pull && echo pushed", "npm test", "echo publish npm", "dockerfile-lint x"):
            self.assertEqual(r.check("run_command", {"command": command}), "auto", command)
        self.assertEqual(r.check("write_file", {"command": "git push"}), "auto")  # only for commands

    def test_the_words_must_be_in_one_command_in_order(self):
        r = rules.Rules({}, ["git push"])
        self.assertEqual(r.check("run_command", {"command": "push-it; git status"}), "auto")
        self.assertEqual(r.check("run_command", {"command": "git status | push"}), "auto")

    def test_never_beats_the_words(self):
        r = rules.Rules({"run_command": "never"}, ["git push"])
        self.assertEqual(r.check("run_command", {"command": "git push"}), "never")

    def test_set_replaces_the_rules(self):
        r = rules.Rules({"camera": "never"})
        r.set({"mail": "ask"}, [])
        self.assertEqual((r.check("camera"), r.check("mail")), ("auto", "ask"))

    def test_the_question_names_the_main_argument(self):
        self.assertEqual(rules.summary({"command": "git   push\norigin"}), "git push origin")
        self.assertEqual(rules.summary({"timeout": 5, "path": "C:/a.txt"}), "C:/a.txt")
        self.assertEqual(rules.summary({"level": 3}), "")
        self.assertTrue(rules.summary({"text": "x" * 500}, 20).endswith("…"))


class Undo(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="pc-mcp-undo-"))
        self.files = self.dir / "files"
        self.files.mkdir()
        self.trashed = []
        self.j = undo.Journal(self.dir / "undo", trash=lambda p: self.trashed.append(p) or p.unlink() or f"Moved to Trash: {p}")

    def write(self, path: Path, text: str):
        noted = self.j.before_write(path)
        path.write_text(text, encoding="utf-8")
        self.j.after_write(noted)

    def copies(self):
        folder = self.dir / "undo" / "copies"
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def test_nothing_to_undo(self):
        self.assertIsNone(self.j.last())
        self.assertEqual(self.j.recent(), [])

    def test_an_overwrite_is_put_back(self):
        f = self.files / "report.txt"
        f.write_text("old", encoding="utf-8")
        self.write(f, "new")
        entry = self.j.last()
        self.assertEqual(self.j.describe(entry), "put back report.txt as it was before I wrote it")
        self.assertEqual(self.j.problem(entry), "")
        self.assertEqual(self.j.undo(entry), "Put back the old report.txt.")
        self.assertEqual(f.read_text(encoding="utf-8"), "old")
        self.assertIsNone(self.j.last())
        self.assertEqual(self.copies(), [])  # the copy is gone too

    def test_a_new_file_is_removed_to_the_bin(self):
        f = self.files / "made.txt"
        self.write(f, "hello")
        entry = self.j.last()
        self.assertEqual(self.j.describe(entry), "remove made.txt, which I made")
        self.assertIn("Removed made.txt", self.j.undo(entry))
        self.assertFalse(f.exists())
        self.assertEqual(self.trashed, [f.absolute()])

    def test_a_file_changed_since_is_left_alone_and_set_aside(self):
        f = self.files / "notes.txt"
        f.write_text("old", encoding="utf-8")
        self.write(f, "mine")
        f.write_text("the user's own edit", encoding="utf-8")
        entry = self.j.last()
        self.assertTrue(self.j.problem(entry).startswith("Error:"))
        said = self.j.undo(entry)
        self.assertTrue(said.startswith("Error:"), said)
        self.assertEqual(f.read_text(encoding="utf-8"), "the user's own edit")
        self.assertIsNone(self.j.last())  # set aside: it doesn't block what came before

    def test_a_refused_change_doesnt_block_the_older_ones(self):
        a, b = self.files / "a.txt", self.files / "b.txt"
        a.write_text("a old", encoding="utf-8")
        b.write_text("b old", encoding="utf-8")
        self.write(a, "a new")
        self.write(b, "b new")
        b.write_text("edited by the user", encoding="utf-8")
        first = self.j.undo(self.j.last())
        self.assertIn("has changed since", first)
        self.assertIn("one step further back", first)
        self.assertEqual(self.j.undo(self.j.last()), "Put back the old a.txt.")
        self.assertEqual(a.read_text(encoding="utf-8"), "a old")
        self.assertEqual(b.read_text(encoding="utf-8"), "edited by the user")
        self.assertEqual(self.copies(), [])

    def test_two_writes_to_one_file_never_reach_past_the_users_edit(self):
        f = self.files / "plan.txt"
        f.write_text("v0", encoding="utf-8")
        self.write(f, "v1")
        self.write(f, "v2")
        f.write_text("user", encoding="utf-8")
        self.assertTrue(self.j.undo(self.j.last()).startswith("Error:"))
        self.assertTrue(self.j.undo(self.j.last()).startswith("Error:"))  # v1's check fails too: the file isn't v1
        self.assertEqual(f.read_text(encoding="utf-8"), "user")

    def test_a_big_file_has_no_copy(self):
        f = self.files / "big.bin"
        f.write_bytes(b"x" * 10)
        old, undo.MAX_COPY = undo.MAX_COPY, 5
        try:
            self.write(f, "small now")
        finally:
            undo.MAX_COPY = old
        said = self.j.undo(self.j.last())
        self.assertIn("too big", said)
        self.assertEqual(f.read_text(encoding="utf-8"), "small now")

    def test_a_failed_write_leaves_no_copy(self):
        f = self.files / "keep.txt"
        f.write_text("old", encoding="utf-8")
        noted = self.j.before_write(f)
        self.assertEqual(len(self.copies()), 1)
        self.j.discard(noted)
        self.assertEqual(self.copies(), [])
        self.assertIsNone(self.j.last())

    def test_forgotten_copies_are_swept(self):
        (self.dir / "undo" / "copies").mkdir(parents=True)
        (self.dir / "undo" / "copies" / "left-over.txt").write_text("x", encoding="utf-8")
        f = self.files / "n.txt"
        f.write_text("old", encoding="utf-8")
        self.write(f, "new")
        self.assertEqual([c.name for c in self.copies()], [self.j.last()["copy"]])

    def test_a_move_and_a_rename_go_back(self):
        a, folder = self.files / "plan.docx", self.files / "Work"
        a.write_text("p", encoding="utf-8")
        folder.mkdir()
        (folder / "plan.docx").write_text("p", encoding="utf-8")
        a.unlink()
        self.j.moved(a, folder / "plan.docx")
        entry = self.j.last()
        self.assertEqual(self.j.describe(entry), f"move plan.docx back to {self.files.absolute()}")
        self.assertIn("Moved plan.docx back", self.j.undo(entry))
        self.assertTrue(a.exists())
        self.assertFalse((folder / "plan.docx").exists())
        b = self.files / "final.docx"
        os.replace(a, b)
        self.j.moved(a, b)
        self.assertEqual(self.j.describe(self.j.last()), "rename final.docx back to plan.docx")

    def test_a_move_back_never_overwrites(self):
        a, b = self.files / "a.txt", self.files / "b.txt"
        b.write_text("moved", encoding="utf-8")
        a.write_text("something new", encoding="utf-8")
        self.j.moved(a, b)
        said = self.j.undo(self.j.last())
        self.assertTrue(said.startswith("Error:"), said)
        self.assertEqual(a.read_text(encoding="utf-8"), "something new")
        self.assertTrue(b.exists())

    def test_deleted_files_are_in_the_bin(self):
        self.j.deleted([self.files / "a.txt", self.files / "b.txt"])
        entry = self.j.last()
        self.assertIn("2 deleted items", self.j.describe(entry))
        said = self.j.undo(entry)
        self.assertIn("a.txt, b.txt are in the", said)
        self.assertIsNone(self.j.last())  # said once; the next undo goes further back

    def test_the_newest_come_first_and_only_the_last_ones_stay(self):
        old = undo.KEEP
        undo.KEEP = 3
        try:
            for i in range(5):
                f = self.files / f"f{i}.txt"
                f.write_text("old", encoding="utf-8")
                self.write(f, "new")
        finally:
            undo.KEEP = old
        recent = self.j.recent(10)
        self.assertEqual([Path(e["path"]).name for e in recent], ["f4.txt", "f3.txt", "f2.txt"])
        self.assertEqual(len(self.copies()), 3)

    def test_a_broken_journal_is_empty(self):
        (self.dir / "undo").mkdir(exist_ok=True)
        (self.dir / "undo" / "journal.json").write_text("{oops", encoding="utf-8")
        self.assertIsNone(self.j.last())
        self.j.deleted([self.files / "x"])
        self.assertEqual(len(self.j.recent()), 1)


if __name__ == "__main__":
    unittest.main()
