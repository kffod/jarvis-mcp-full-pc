"""Helpers: tasks done in the background by a model of their own, without the user's screen or their yes.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from support import ENGINE_DIR, engine, server


class FakeBrain:
    """Works until it is let go, then reports."""
    last_used = 0

    def __init__(self):
        self.go, self.asked = threading.Event(), None

    def available(self): return True

    def ask(self, text, turn, lessons):
        self.asked = (text, lessons, turn)
        self.go.wait(10)
        if self.stopped:
            return False
        turn.say(f"Report on {text}.")
        return "fail" not in text

    stopped = False

    def cancel(self):
        self.stopped = True
        self.go.set()

    _kill = cancel


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.emit = mock.MagicMock()
        for p in (mock.patch.object(engine, "emit", self.emit), mock.patch.object(engine, "stays_home", lambda name: name == "local"), mock.patch.object(server, "focus_now", lambda: {}),
                  mock.patch.object(server, "helper_hook", None)):
            p.start()
            self.addCleanup(p.stop)
        self.eng = object.__new__(engine.Engine)
        e = self.eng
        e.helpers, e.helper_lock, e.home_turn, e.far, e.active, e.brain, e.phone, e.speaker = [], threading.Lock(), threading.Lock(), None, None, "claude", None, mock.MagicMock()
        e.brains = {n: FakeBrain() for n in ("claude", "local", "api")}
        e.memory = engine.Memory(Path(folder.name))
        self.addCleanup(lambda: [(h.brain.go.set(), h.thread.join(10)) for h in e.helpers])

    def finish(self, *helpers):
        for h in helpers or self.eng.helpers:
            h.brain.go.set()
            h.thread.join(10)


class Running(Case):
    def test_at_the_same_time_and_the_reports(self):
        e = self.eng
        for task in ("a", "b", "c"):
            self.assertIn("Started", e.helper("start", task, "Research"))
        self.assertEqual([h.name for h in e.helpers], ["Research", "Research 2", "Research 3"])
        self.assertIn("already working", e.helper("start", "d"))
        self.assertEqual(engine.helper_news(e.helpers, "claude"), "")
        self.finish()
        self.assertEqual([h.state for h in e.helpers], ["done"] * 3)
        self.assertIn("Report on a", e.helper("list"))
        self.assertIn("Report on b", engine.helper_news(e.helpers, "claude"))
        self.assertEqual(engine.helper_news(e.helpers, "claude"), "", "told once")
        self.assertEqual(engine.helper_news(e.helpers, "api"), "", "another company's model")
        self.assertIn("is done", e.speaker.say.call_args[0][0])
        kept = [t for t in e.memory.turns.values() if t.get("helper")]
        self.assertEqual(sorted((t["prompt"], t["outcome"]) for t in kept), [("a", "ok"), ("b", "ok"), ("c", "ok")])
        for i in range(12):
            e.helper("start", "more")
            self.finish()
        self.assertLessEqual(len(e.helpers), 11)

    def test_a_local_model_does_one_at_a_time(self):
        e = self.eng
        e.brain = "local"
        e.helper("start", "a")
        e.helper("start", "b")
        time.sleep(0.2)
        self.assertEqual([bool(h.brain.asked) for h in e.helpers], [True, False])
        self.finish()
        self.assertEqual([h.state for h in e.helpers], ["done", "done"])
        self.assertEqual(engine.helper_news(e.helpers, "claude"), "", "stays at home")

    def test_stop_and_failure(self):
        e = self.eng
        e.helper("start", "a", "One")
        e.helper("start", "fail", "Two")
        self.assertIn("no helper by that name", e.helper("stop", name="Three"))
        self.assertEqual(e.helper("stop", name="one"), "Stopped: One.")
        self.finish()
        self.assertEqual([h.state for h in e.helpers], ["stopped", "failed"])
        self.assertIn("didn't finish", e.speaker.say.call_args[0][0])
        self.assertEqual(e.helper("stop"), "No helper is working.")

    def test_refusals(self):
        e = self.eng
        self.assertIn("empty", e.helper("start", " "))
        self.assertIn("action", e.helper("dance", "a"))
        e.far = object()
        self.assertIn("another computer", e.helper("start", "a"))
        self.assertIn("only inside", server.helper("start", "a"))

    def test_asked_by_claude(self):
        """Its tool server is a process of its own: the request goes through the shared folder."""
        with mock.patch.object(server, "CONFIRM_DIR", "x"), mock.patch.object(server, "_ask_app", return_value="Started") as ask:
            self.assertEqual(server.helper("start", "compare", "Compare"), "Started")
        wish = ask.call_args[0][0]
        self.assertEqual(wish, {"do": "helper", "args": {"action": "start", "task": "compare", "name": "Compare"}})
        self.assertIn(wish["do"], server.IN_ENGINE)

    def test_words(self):
        for text in ("stop the helpers", "Jarvis, cancel all subagents", "please stop your helper now", "stop the background work"):
            self.assertTrue(engine.HELPERS_STOP.match(text), text)
        for text in ("stop", "stop the music", "close the helper window in VS Code", "how do I stop helpers"):
            self.assertFalse(engine.HELPERS_STOP.match(text), text)


class Limits(Case):
    def test_no_yes_for_a_helper(self):
        got = []
        class Asks(FakeBrain):
            def ask(brain, text, turn, lessons):
                got.append(self.eng.confirm("delete the photos"))
                turn.say("Left it.")
                return True
        self.eng.brains["claude"] = Asks()
        self.eng.helper("start", "tidy up")
        self.finish()
        self.assertEqual(got, [False])
        code = "import sys; sys.path.insert(0, sys.argv[1]); import os, server; print(server._voice_confirm('delete it'), os.environ.get('JARVIS_HELPER'))"
        out = subprocess.run([sys.executable, "-c", code, str(ENGINE_DIR)], env={**os.environ, "JARVIS_HELPER": "1", "JARVIS_CONFIRM_DIR": "nowhere"}, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.split(), ["False", "None"], out.stderr[-500:])

    def test_tools(self):
        self.assertLessEqual(set(engine.HELPER_WITHOUT) & set(engine._TOOLS), set(engine._TOOLS))
        self.assertFalse({"run_command", "read_file", "write_file", "web_fetch", "make_pdf", "find_files"} & set(engine.HELPER_WITHOUT))
        engine.DATA_DIR.mkdir(parents=True, exist_ok=True)
        cmd = engine.claude_cmd(engine.HELPER_WITHOUT)
        for name in ("helper", "mouse_click", "mail", "open_item"):
            self.assertIn(f"mcp__pc-control__{name}", cmd)
        self.assertEqual(json.loads(Path(cmd[cmd.index("--mcp-config") + 1]).read_text(encoding="utf-8"))["mcpServers"]["pc-control"]["env"]["JARVIS_HELPER"], "1")
        cmd = engine.claude_cmd()
        self.assertNotIn("mcp__pc-control__mouse_click", cmd)
        self.assertNotIn("JARVIS_HELPER", Path(cmd[cmd.index("--mcp-config") + 1]).read_text(encoding="utf-8"))

    def test_a_model_with_its_own_tool_loop(self):
        brain, seen = engine.ApiBrain(), []
        brain.without, brain.rounds = engine.HELPER_WITHOUT, 9
        def chat(messages, feed):
            seen.append({t["function"]["name"] for t in brain.tools})
            return "", [{"id": "1", "name": "mouse_click", "args": {}, "arguments": "{}"}]
        turn = engine.Helper(types.SimpleNamespace(brains=self.eng.brains), "api", "x", "click it")
        with mock.patch.object(brain, "chat", chat), mock.patch.object(server, "mouse_click", create=True) as click:
            brain.ask("click it", turn, [])
        click.assert_not_called()
        self.assertGreaterEqual(len(seen), 3)
        self.assertFalse(seen[0] & set(engine.HELPER_WITHOUT))
        self.assertIn("Unknown tool", turn.tools[0]["result"])


if __name__ == "__main__":
    unittest.main()
