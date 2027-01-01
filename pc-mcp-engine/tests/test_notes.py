"""Work notes: what Jarvis keeps of earlier work, who gets to read it, and that the full history is never touched.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from support import engine, server

HOUR = 3600


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        for p in (mock.patch.object(engine, "emit"), mock.patch.object(engine, "stays_home", lambda name: name == "local"), mock.patch.object(server, "focus_now", lambda: {})):
            p.start()
            self.addCleanup(p.stop)
        self.memory = engine.Memory(self.dir)
        self.notes = self.memory.notes
        self.n = 0

    def turn(self, prompt, reply="Done.", ago=HOUR, brain="claude", tools=("open_item",), **more):
        self.n += 1
        rec = {"id": f"t{self.n}", "ts": time.time() - ago, "brain": brain, "prompt": prompt, "reply": reply, "tools": [{"name": t, "args": {}, "result": "ok"} for t in tools],
               "outcome": "ok", "flags": [], "latency_s": 1, **more}
        self.memory.record(rec)
        return rec

    def note(self, text, brain="claude", ago=0, **more):
        self.n += 1
        self.notes.add([{"ts": time.time() - ago + self.n / 1000, "brain": brain, **more}], text)


class Store(Case):
    def test_the_history_is_never_touched(self):
        for i in range(5):
            self.turn(f"request {i}", ago=HOUR * (30 - i))
        self.turn("fix the invoice macro")
        before, turns = self.memory.log_path.read_bytes(), len(self.memory.turns)
        for g in self.notes.groups():
            self.notes.add(g, "Fixed the invoice macro")
        for i in range(400):
            self.note(f"note {i}\nmore")
        self.notes.forget()
        self.notes.forget(everything=True)
        self.assertEqual(self.memory.log_path.read_bytes(), before)
        self.assertEqual((len(self.memory.turns), len(engine.Memory(self.dir).turns)), (turns, turns))

    def test_it_stays_small(self):
        for i in range(400):
            self.note(f"note {i} " + "x" * 300 + "\nsecond line")
        self.assertEqual(len(self.notes.notes), 150)
        self.assertIn("second line", self.notes.notes[-1]["text"])
        self.assertLessEqual(len(self.notes.notes[0]["text"]), 120)
        self.assertLess(self.notes.path.stat().st_size, 60_000)

    def test_a_day_old_private_or_from_another_pc(self):
        self.turn("yesterday", ago=25 * HOUR)
        self.turn("read my mail", private=True)
        self.turn("from the laptop", far=True)
        self.turn("new tab", brain="direct")
        keep = self.turn("rename the photos")
        self.assertEqual(self.notes.open_turns(), [keep])

    def test_quiet_and_restart(self):
        self.assertFalse(self.notes.quiet())
        self.turn("rename the photos", ago=60)
        self.assertFalse(self.notes.quiet())
        self.turn("rename the videos", ago=30, brain="local")
        for t in self.memory.turns.values():
            t["ts"] -= HOUR
        self.assertTrue(self.notes.quiet())
        for g in self.notes.groups():
            self.notes.add(g, "- Renamed files\n\n* in Photos")
        self.assertFalse(self.notes.quiet())
        again = engine.Memory(self.dir)
        self.assertEqual([n["text"] for n in again.notes.notes], ["Renamed files\nin Photos"] * 2)

    def test_damaged_file(self):
        self.notes.path.write_text("[1, 2", encoding="utf-8")
        self.assertEqual(engine.Memory(self.dir).notes.notes, [])

    def test_secrets(self):
        for secret in ("1234567890:" + "Ab1_" * 9, "sk-" + "a1B2" * 6, "the password is hunter2!", "code " + "a1b2c3d4" * 5, "your verification code is 482913"):
            self.note(f"Set up the bot with {secret} today")
            self.assertIn("[removed]", self.notes.notes[-1]["text"], secret)
        self.note("Changed the password page in login.html and the token table")
        self.assertNotIn("[removed]", self.notes.notes[-1]["text"])


class Context(Case):
    def test_who_reads_what(self):
        self.note("Claude fixed the invoice macro")
        self.note("Local renamed the invoice macro", brain="local", home=True)
        claude, local = self.notes.context("invoice macro", "claude", True), self.notes.context("invoice macro", "local", True)
        self.assertIn("Claude fixed", claude)
        self.assertNotIn("Local renamed", claude)
        self.assertTrue("Claude fixed" in local and "Local renamed" in local)
        self.assertEqual(self.notes.context("invoice macro", "api", True), "")
        self.note("Read at home by the api model", brain="api", home=True)  # later another server is set: it never saw this
        self.assertEqual(self.notes.context("invoice macro", "api", True), "")

    def test_fresh_and_running_conversations(self):
        self.note("Fixed the invoice macro in Budget.xlsx", ago=HOUR)
        self.turn("rename the photos", "Renamed 12 photos.", ago=700)
        first = self.notes.context("good morning", "claude", True)
        self.assertTrue("rename the photos" in first and "Budget.xlsx" in first)
        self.assertEqual(self.notes.context("the invoice macro again", "claude", False), "", "Claude was told already")
        self.assertIn("Budget.xlsx", self.notes.context("good morning", "local", True))
        self.assertIn("Budget.xlsx", self.notes.context("and now?", "local", False), "the others get it each time")
        self.assertEqual(self.notes.context("what is the time", "api", False), "")

    def test_length_and_focus(self):
        for i in range(9):
            self.note(f"invoice macro {i} " + "y" * 380, app="VS Code" if i % 2 else "")
        self.assertLess(len(self.notes.context("invoice macro", "claude", True)), 1400)
        self.assertLess(len(self.notes.context("invoice macro", "local", True)), 800)
        self.assertNotIn("macro 8", self.notes.context("invoice macro", "claude", True, "VS Code"))


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.eng = object.__new__(engine.Engine)
        self.eng.memory, self.eng.noting, self.eng.note_brain, self.eng.note_after = self.memory, None, None, 0.0
        self.eng.worker = self.eng.speaker = None
        self.eng.brains = {n: types.SimpleNamespace(last_used=time.time(), available=lambda: True) for n in ("claude", "local", "api")}

    def test_done(self):
        for text in ("We're done with this", "I'm done with it, thanks.", "Jarvis, this work is done", "the task is finished", "done for today bye", "okay, all done with that", "done with this project"):
            self.eng.brains["claude"].last_used = time.time()
            with mock.patch.object(self.eng, "write_notes") as write:
                self.assertEqual(self.eng.notes_command(text), "Okay, noted", text)
            write.assert_called_once()
            self.assertEqual(self.eng.brains["claude"].last_used, 0)

    def test_other_requests_are_left_alone(self):
        for text in ("done", "I'm done", "is the download done", "tell me when the work is done", "what do you remember about the invoice macro", "forget it", "forget the last line and write it again",
                     "delete this", "clear that", "delete everything in Downloads", "clear everything", "delete everything", "erase all of it", "delete my notes"):
            self.assertEqual(self.eng.notes_command(text), "", text)
            self.assertIsNone(engine.FORGET.match(text), text)

    def test_recall_and_forget(self):
        self.assertIn("no notes", self.eng.notes_command("What do you remember?"))
        self.turn("rename the photos")
        self.assertIn("won't bring", self.eng.notes_command("forget that"))
        self.assertEqual(self.notes.open_turns(), [])
        self.note("Fixed the macro.\nBudget.xlsx")
        self.assertIn("Fixed the macro", self.eng.notes_command("what do you remember"))
        self.assertIn("won't bring", self.eng.notes_command("please forget that"))
        self.assertEqual(self.notes.notes, [])
        self.assertIn("nothing recent", self.eng.notes_command("forget what we just did"))
        self.assertTrue(engine.FORGET.match("forget everything")["all"] and engine.FORGET.match("delete all your work notes")["notes"])

    def test_writing(self):
        self.turn("open the shop project")
        self.turn("fix the cart test", ago=HOUR - 60)
        self.turn("rename the photos", brain="local", home=True)
        self.turn("what time is it", brain="api", tools=())
        asked = []
        with mock.patch.object(self.eng, "_note", side_effect=lambda who, group: asked.append((who, len(group))) or "Fixed the cart test"):
            self.eng._write_notes()
        self.assertEqual(sorted(asked), [("claude", 2), ("local", 1)])  # one question alone is no work
        self.assertEqual((len(self.notes.notes), self.notes.open_turns(), self.eng.note_after), (2, [], 0.0))

    def test_failing_nothing_and_no_reader(self):
        self.turn("fix the cart test")
        with mock.patch.object(self.eng, "_note", side_effect=OSError):
            self.eng._write_notes()
        self.assertEqual(len(self.notes.open_turns()), 1)
        self.assertGreater(self.eng.note_after, time.time() + 500)
        with mock.patch.object(self.eng, "_note", return_value="NOTHING"):
            self.eng._write_notes()
        self.assertEqual((self.notes.notes, self.notes.open_turns()), ([], []))
        self.turn("rename the photos", brain="local", home=True, ago=1)
        self.eng.brains["local"].available = lambda: False
        with mock.patch.object(self.eng, "_note") as note:
            self.eng._write_notes()
        note.assert_not_called()  # Claude never saw it, so Claude doesn't get it for the note either
        self.assertEqual(self.notes.notes, [])

    def test_forgotten_while_writing(self):
        self.turn("fix the cart test")
        with mock.patch.object(self.eng, "_note", side_effect=lambda *a: self.notes.forget() and "Fixed it"):
            self.eng._write_notes()
        self.assertEqual(self.notes.notes, [])

    def test_what_the_model_gets(self):
        group = [self.turn("the password is hunter2!, log in", "Signed in.")]
        with mock.patch.object(engine.subprocess, "run", return_value=types.SimpleNamespace(returncode=0, stdout='{"result": "Signed in\\n"}')) as run:
            self.assertEqual(self.eng._note("claude", group), "Signed in")
        cmd, told = run.call_args[0][0], run.call_args[1]["input"]
        self.assertIn("--no-session-persistence", cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertNotIn("hunter2", told)
        self.assertIn("open_item", told)

    def test_a_request_stops_a_local_note(self):
        class Fake:
            cancelled = False
            def choose_tools(self, text): self.tools = ["x"]
            def cancel(self): self.cancelled = True
            def chat(fake, messages, feed):
                self.assertEqual((fake.tools, self.eng.note_brain), ([], fake))
                fake.cancel()
                return "half a no", []
        self.eng.brains["local"] = Fake()
        self.assertEqual(self.eng._note("local", [self.turn("rename the photos")]), "")
        self.assertIsNone(self.eng.note_brain)


if __name__ == "__main__":
    unittest.main()
