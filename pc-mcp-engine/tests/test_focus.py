"""Focus: Jarvis works in one app, and only the user can end that.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import ENGINE_DIR, engine, server

CODE = {"app": "code", "name": "VS Code", "id": 0}
CHROME = {"app": "chrome", "name": "Google Chrome", "id": 0}
ROWS = [{"title": "Jarvis", "app": "jarvis", "front": True}, {"title": "Inbox - Mail - Google Chrome", "app": "chrome", "front": False},
        {"title": "main.py - shop - Visual Studio Code", "app": "code", "front": False}, {"title": "Notes about chrome", "app": "gedit", "front": False}]


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in (mock.patch.object(server, "REMINDER_DIR", Path(folder.name) / "reminders"), mock.patch.object(server, "open_apps", lambda: [CHROME, CODE]),
                  mock.patch.object(engine, "emit"), mock.patch.object(server, "hide_labels")):
            p.start()
            self.addCleanup(p.stop)


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.eng = object.__new__(engine.Engine)
        self.eng.focus_asked = False

    def say(self, text, asked=False):
        self.eng.focus_asked = asked
        return self.eng.focus_command(text), server.focus_now().get("name")

    def test_on_and_off(self):
        for text in ("Only focus on VS Code.", "focus on vs code", "Jarvis, I want you to focus only on VS Code", "please work only in Visual Studio Code from now on", "just stay in the VS Code window",
                     "focus on vscode only"):
            server.set_focus({})
            answer, name = self.say(text)
            self.assertEqual(name, "VS Code", text)
            self.assertIn("only in VS Code", answer)
        self.assertIn("VS Code", self.say("What are you focused on?")[0])
        for text in ("Stop focusing.", "stop focusing on VS Code", "turn off focus mode", "unfocus", "go back to general mode", "focus on everything", "work on everything again"):
            server.set_focus(CODE)
            answer, name = self.say(text)
            self.assertTrue(answer and name is None, text)

    def test_other_requests_are_left_alone(self):
        for text in ("focus on the second paragraph", "work on my report", "stop the music", "work in the garden tomorrow", "stay in touch with mum", "open VS Code",
                     "what are you working on tomorrow", "how do I focus better", "VS Code", "everything"):
            self.assertEqual(self.say(text), ("", None), text)

    def test_an_app_that_is_not_open(self):
        answer, name = self.say("only focus on Photoshop")
        self.assertIn("don't see Photoshop open", answer)
        self.assertIsNone(name)

    def test_the_question_at_start(self):
        self.assertEqual(self.say("Chrome.", asked=True)[1], "Google Chrome")
        for text in ("Everything.", "Just help with everything", "general", "No."):
            answer, name = self.say(text, asked=True)
            self.assertTrue(answer and name is None, text)
        self.assertEqual(self.say("what's the time in London", asked=True), ("", None))
        self.assertFalse(self.eng.focus_asked, "asked once")
        self.assertLess(server.focus_age(), 60)

    def test_this_window(self):
        self.assertEqual(self.say("focus on this window")[1], "Google Chrome")


class Kept(Case):
    def test_windows_of_other_apps_are_refused(self):
        server.set_focus(CODE)
        pick = lambda title: server._pick_window(ROWS, title)
        self.assertEqual([pick(t)["app"] for t in ("", "vs code", "main.py", "jarvis")], ["code", "code", "code", "jarvis"])
        self.assertIsNone(pick("spotify"))
        for title in ("chrome", "inbox", "gedit"):
            with self.assertRaisesRegex(server._Unavailable, "only app to work in"):
                pick(title)
        server.set_focus({})
        self.assertEqual(pick("")["app"], "chrome")

    def test_what_can_be_opened(self):
        with tempfile.TemporaryDirectory() as folder:
            for focus, yes, no in ((CODE, ("vs code", "code", "Visual Studio Code"), ("chrome", "https://example.com", "notepad", folder, "")),
                                   (CHROME, ("https://example.com", "chrome"), ("code", "notepad", folder)),
                                   ({"app": "explorer.exe", "name": "Windows Explorer", "id": 0}, (folder,), ("chrome", "https://example.com"))):
                server.set_focus(focus)
                self.assertEqual([t for t in yes if server._outside_open(t)], [], focus["name"])
                self.assertEqual([t for t in no if not server._outside_open(t)], [], focus["name"])
        server.set_focus({})
        self.assertEqual(server._outside_open("chrome"), "")

    def test_a_model_can_not_use_unrelated_tools(self):
        server.set_focus(CODE)
        brain = object.__new__(engine.LocalBrain)
        with mock.patch.object(server, "weather", side_effect=AssertionError("ran")):
            self.assertIn("only app to work in", brain.run_tool("weather", {}))
        self.assertIn("only app to work in", str(asyncio.run(server.mcp.call_tool("weather", {}))))
        self.assertEqual([t for t in ("run_command", "read_file", "web_search", "click_on", "screenshot") if server.outside_focus(t)], [])
        self.assertTrue(server.outside_focus("media"))
        server.set_focus(CHROME)
        self.assertEqual(server.outside_focus("media"), "")  # a video in the browser

    def test_no_tool_changes_the_focus(self):
        self.assertEqual([n for n in engine._TOOLS if "focus" in n], [])

    def test_the_model_is_told(self):
        seen = []
        eng = mock.MagicMock(brain="claude", turn=1, links=None)
        eng.memory.lessons_for.return_value = []
        eng.memory.notes.context.return_value = ""
        eng.brains["claude"].last_used = 0
        eng.brains["claude"].ask.side_effect = lambda text, turn, lessons: seen.append(" ".join(lessons)) or True
        turn = mock.MagicMock(prompt="format it", mood="", far=None, phone=False)
        for focus in (CODE, {}):
            server.set_focus(focus)
            with mock.patch.object(engine, "fallback_order", return_value=["claude"]), mock.patch.object(engine, "brain_allowed", return_value=True), \
                    mock.patch.object(engine, "screen_note", return_value=""):
                eng.brains = {"claude": eng.brains["claude"]}
                engine.Engine._ask(eng, turn, 1)
        self.assertIn("work only in VS Code", seen[0])
        self.assertNotIn("work only", seen[1])

    @unittest.skipUnless(sys.platform == "win32", "Windows' own window calls")
    def test_windows_on_windows(self):
        import win32gui
        titles, apps = {1: "Inbox - Google Chrome", 2: "main.py - Visual Studio Code", 3: "Save As", 4: "other.py - Visual Studio Code"}, {1: "chrome.exe", 2: "Code.exe", 3: "Code.exe", 4: "Code.exe"}
        with mock.patch.object(server, "_windows", lambda: [1, 2, 3, 4]), mock.patch.object(server, "_proc_name", apps.get), mock.patch.object(win32gui, "GetWindowText", titles.get), \
                mock.patch.object(win32gui, "GetForegroundWindow", lambda: 1), mock.patch.object(win32gui, "GetAncestor", lambda h, kind: 2 if h == 3 and kind == 3 else h), \
                mock.patch.object(win32gui, "WindowFromPoint", lambda at: at[0]):
            server.set_focus({"app": "Code.exe", "name": "VS Code", "id": 0})
            self.assertEqual((server._find_window(""), server._find_window("other.py"), server._find_window("vs code")), (2, 4, 2))
            with self.assertRaises(server._Unavailable):
                server._find_window("chrome")
            self.assertEqual([bool(server._outside_point(h, 0)) for h in (1, 2, 3, 4)], [True, False, False, False])
            server.set_focus({"app": "Code.exe", "name": "VS Code", "id": 2})  # one window: its own dialog too, not the other one
            self.assertEqual([bool(server._outside_point(h, 0)) for h in (1, 2, 3, 4)], [True, False, False, True])

    def test_apps_opened_from_here_do_not_get_the_engines_settings(self):
        env = {**os.environ, "JARVIS_CONFIRM_DIR": "x", "JARVIS_REMINDER_DIR": "y/reminders"}
        out = subprocess.run([sys.executable, "-c", "import os, server; print(server.CONFIRM_DIR, server.ENGINE_FIRES, [k for k in os.environ if k in ('JARVIS_CONFIRM_DIR', 'JARVIS_REMINDER_DIR')])"],
                             cwd=ENGINE_DIR, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.split(), ["x", "True", "[]"], out.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
