"""How the tools use the permissions and undo: the rules can't be switched off by a command, "Ask every time" asks once,
Jarvis's own settings are off limits, a failed write leaves no copy, and plain "undo" stays the app's Ctrl+Z."""
import json
import types
import unittest
from unittest import mock

from support import TMP, engine, server
import rules


class ToolCase(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.answer = True
        hook = mock.patch.object(server, "confirm_hook", lambda action: self.asked.append(action) or self.answer)
        hook.start()
        self.addCleanup(hook.stop)
        self.dir = TMP / f"tools-{self.id().rsplit('.', 1)[-1]}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def rules(self, tools=None, words=None):
        patch = mock.patch.object(server, "RULES", rules.Rules(tools, words))
        patch.start()
        self.addCleanup(patch.stop)


class Permissions(ToolCase):
    def test_never_is_refused_inside_the_tool(self):
        self.rules({"system_info": "never"})
        self.assertTrue(server.system_info().startswith(server.TURNED_OFF))

    def test_the_rules_are_not_in_a_file(self):
        self.assertFalse(hasattr(server.RULES, "save"))
        self.assertFalse((server.REMINDER_DIR.parent / "rules.json").exists())

    def test_claudes_server_gets_the_rules_and_the_protected_paths_when_it_starts(self):
        self.rules({"camera": "never"}, ["git push"])
        engine.DATA_DIR.mkdir(parents=True, exist_ok=True)
        env = json.loads(engine.write_mcp_config().read_text(encoding="utf-8"))["mcpServers"]["pc-control"]["env"]
        self.assertEqual(rules.Rules.from_env(env["JARVIS_RULES"]).check("camera"), "never")
        self.assertIn(str(engine.CONFIG_PATH), env["JARVIS_PROTECTED"])

    def test_ask_every_time_asks_once_when_overwriting(self):
        self.rules({"write_file": "ask"})
        f = self.dir / "report.txt"
        f.write_text("old", encoding="utf-8")
        self.assertTrue(server.write_file(str(f), "new").startswith("Wrote"))
        self.assertEqual(len(self.asked), 1, self.asked)
        self.assertIn("overwrite", self.asked[0])
        self.assertEqual(f.read_text(encoding="utf-8"), "new")
        self.asked.clear()
        server.write_file(str(f), "newer")  # the next call asks again
        self.assertEqual(len(self.asked), 1)

    def test_a_no_stops_it(self):
        self.rules({"write_file": "ask"})
        self.answer = False
        f = self.dir / "never.txt"
        self.assertTrue(server.write_file(str(f), "x").startswith("NOT DONE"))
        self.assertFalse(f.exists())

    def test_words_ask_before_the_command_runs(self):
        self.rules({}, ["git push"])
        self.answer = False
        self.assertTrue(server.run_command("git  -C .  push").startswith("NOT DONE"))
        self.assertTrue(any("use run command" in a for a in self.asked), self.asked)


class OwnSettings(ToolCase):
    def setUp(self):
        super().setUp()
        self.cfg = self.dir / "Jarvis"
        self.cfg.mkdir(exist_ok=True)
        (self.cfg / "config.json").write_text("{}", encoding="utf-8")
        (self.cfg / "telegram.key").write_text("k", encoding="utf-8")
        patch = mock.patch.object(server, "PROTECTED", [str(self.cfg / "config.json"), str(self.cfg / "*.key")])
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_file_tools_leave_them_alone(self):
        self.assertEqual(server.write_file(str(self.cfg / "config.json"), '{"tool_rules": {}}'), server._OWN_SETTINGS)
        self.assertEqual(server.delete_path(str(self.cfg / "telegram.key")), server._OWN_SETTINGS)
        self.assertEqual(server.move_path(str(self.cfg / "config.json"), str(self.dir / "moved.json")), server._OWN_SETTINGS)
        other = self.dir / "other.key"
        other.write_text("x", encoding="utf-8")
        self.assertEqual(server.move_path(str(other), str(self.cfg)), server._OWN_SETTINGS)
        self.assertEqual((self.cfg / "config.json").read_text(encoding="utf-8"), "{}")
        self.assertTrue((self.cfg / "telegram.key").exists())
        self.assertEqual(self.asked, [])  # refused without a question

    def test_other_files_there_are_fine(self):
        self.assertTrue(server.write_file(str(self.cfg / "notes.txt"), "hi").startswith("Wrote"))

    def test_the_folder_that_holds_them_stays(self):
        for folder in (self.cfg, self.dir):
            self.assertEqual(server.move_path(str(folder), str(TMP / "gone")), server._OWN_SETTINGS)
            self.assertEqual(server.delete_path(str(folder)), server._OWN_SETTINGS)
        self.assertTrue((self.cfg / "config.json").exists())
        self.assertEqual(self.asked, [])

    def test_moving_a_file_next_to_the_settings_folder_is_fine(self):
        (self.dir / "sub").mkdir(exist_ok=True)
        f = self.dir / "sub" / "a.txt"
        f.write_text("a", encoding="utf-8")
        self.assertTrue(server.move_path(str(f), str(self.dir)).startswith("Moved"))  # self.dir holds the settings folder

    def test_a_command_run_in_their_folder_asks(self):
        self.answer = False
        for cwd in (self.cfg, self.cfg / ".." / "Jarvis"):
            self.asked.clear()
            said = server.run_command("echo x > config.json", cwd=str(cwd))
            self.assertTrue(said.startswith("NOT DONE"), said)
            self.assertIn("Jarvis's own settings", self.asked[0])
        self.assertEqual((self.cfg / "config.json").read_text(encoding="utf-8"), "{}")
        self.asked.clear()
        server.run_command("echo hi", cwd=str(self.dir))  # the folder above: no question
        self.assertEqual(self.asked, [])

    def test_a_command_that_names_them_asks(self):
        self.answer = False
        said = server.run_command(f'Set-Content "{self.cfg / "config.json"}" ""')
        self.assertTrue(said.startswith("NOT DONE"), said)
        self.assertIn("Jarvis's own settings", self.asked[0])
        self.assertEqual((self.cfg / "config.json").read_text(encoding="utf-8"), "{}")
        self.asked.clear()
        server.run_command('echo %APPDATA%\\Jarvis\\config.json')
        self.assertTrue(self.asked)


class UndoWithTheTools(ToolCase):
    def copies(self):
        folder = server.UNDO.dir() / "copies"
        return set(folder.iterdir()) if folder.is_dir() else set()

    def test_write_then_undo_that(self):
        f = self.dir / "plan.txt"
        f.write_text("before", encoding="utf-8")
        server.write_file(str(f), "after")
        self.assertIn("Put back", server.undo())
        self.assertEqual(f.read_text(encoding="utf-8"), "before")

    def test_a_failed_write_leaves_no_copy(self):
        f = self.dir / "keep.txt"
        f.write_text("old", encoding="utf-8")
        before = self.copies()
        with mock.patch.object(server, "_write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                server.write_file(str(f), "new")
        self.assertEqual(self.copies(), before)
        self.assertEqual(f.read_text(encoding="utf-8"), "old")

    def test_a_change_the_user_edited_is_set_aside_without_asking(self):
        a, b = self.dir / "a.txt", self.dir / "b.txt"
        a.write_text("a old", encoding="utf-8")
        b.write_text("b old", encoding="utf-8")
        server.write_file(str(a), "a new")
        server.write_file(str(b), "b new")
        b.write_text("mine", encoding="utf-8")
        self.asked.clear()
        self.assertIn("has changed since", server.undo())
        self.assertEqual(self.asked, [])
        self.assertIn("Put back the old a.txt", server.undo())
        self.assertEqual(b.read_text(encoding="utf-8"), "mine")


class Words(unittest.TestCase):
    def test_plain_undo_stays_the_apps_own(self):
        for said in ("undo", "undo please", "undo this", "undo it"):
            self.assertIsNone(engine.quick_command(said), said)
            self.assertNotEqual((engine.Engine.label_command(said) or (None,))[0], "undo", said)

    def test_undo_that_is_jarvis_last_change(self):
        for said in ("undo that", "Jarvis, undo that", "undo what you just did", "undo your last change", "put it back", "revert that please"):
            self.assertEqual(engine.quick_command(said), ("undo", {"action": "last"}), said)


class PhoneScreen(unittest.TestCase):
    def test_turned_off_screenshots_are_said_as_such(self):
        sent = []
        chat = types.SimpleNamespace(send=lambda text, *a: sent.append(text), photo=lambda *a: True)
        with mock.patch.object(server, "RULES", rules.Rules({"screenshot": "never"})):
            engine.Engine._phone_screen(types.SimpleNamespace(phone=chat), "", chat)
        self.assertEqual(len(sent), 1)
        self.assertIn("turned off", sent[0])
        self.assertNotIn("locked", sent[0])


if __name__ == "__main__":
    unittest.main()
