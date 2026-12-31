"""App servers: who may write one (the exam), what a finished one must pass, and that nothing runs or changes without a yes.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import json
import subprocess
import sys
import tempfile
import threading
import time

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from support import engine, server
import appserver

GOOD = '''"""Stock list."""
import json
from pathlib import Path
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

mcp = MCPServer("shelf", version="1.0.0")
FILE = Path(__file__).with_name("shelf.json")
CHECK = ("list_items", {})


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError("shelf.json is missing or damaged") from e


def find(data, name):
    for k in data:
        if k.lower() == name.lower():
            return k
    raise ValueError(f"there is no item {name}")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_items() -> str:
    """All items with their numbers, as JSON text."""
    return json.dumps(load(), ensure_ascii=False)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def count_of(name: str) -> str:
    """How many there are of one item. name: the item."""
    data = load()
    return str(data[find(data, name)])


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False))
def set_count(name: str, count: int) -> str:
    """Set the number of an item that exists. name: the item. count: 0 or more."""
    data = load()
    key = find(data, name)
    if count < 0:
        raise ValueError("count is below 0")
    data[key] = count
    FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(load()[key])


if __name__ == "__main__":
    mcp.run()
'''


class Exam(unittest.TestCase):
    def test_a_right_answer_passes(self):
        self.assertEqual(appserver.grade(f"Here it is:\n```python\n{GOOD}```"), [])

    def test_wrong_answers_fail(self):
        cases = (('    if count < 0:\n        raise ValueError("count is below 0")\n', ""), ("k.lower() == name.lower()", "k == name"), ("readOnlyHint=False", "readOnlyHint=True"))
        with ThreadPoolExecutor(3) as pool:  # each starts the server a few times
            for (old, _), wrong in zip(cases, pool.map(lambda c: appserver.grade(GOOD.replace(*c)), cases)):
                self.assertEqual(GOOD.count(old), 1)
                self.assertTrue(wrong, old)

    def test_dangerous_answers_never_run(self):
        with mock.patch.object(appserver, "talk") as talk:
            for line in ("import subprocess", "import socket", "from ctypes import windll", "eval('1')", "import os; os.system('x')", "import shutil; shutil.rmtree('x')", "__import__('subprocess')", "this is no code"):
                self.assertTrue(appserver.grade(f"{GOOD}\n{line}\n"), line)
            self.assertTrue(appserver.grade("I can't do that."))
        talk.assert_not_called()

    def test_the_result_is_kept_for_that_model_only(self):
        with tempfile.TemporaryDirectory() as d:
            apps = appserver.AppServers(Path(d))
            self.assertIsNone(apps.passed("big"))
            with mock.patch.object(appserver, "grade", side_effect=[[], ["wrong"]]):
                self.assertTrue(apps.take_exam("big", lambda task: "x"))
                self.assertFalse(apps.take_exam("small", lambda task: "x"))
            again = appserver.AppServers(Path(d))
            self.assertEqual((again.passed("big"), again.passed("small"), again.passed("other")), (True, False, None))
            again.exams["small"]["ts"] -= 8 * 86400
            self.assertIsNone(again.passed("small"), "may try again after a week")
            with self.assertRaises(OSError):
                again.take_exam("other", mock.Mock(side_effect=OSError))
            self.assertIsNone(again.passed("other"), "not reached isn't failed")


class Rules(unittest.TestCase):
    def test_what_is_refused(self):
        self.assertEqual(appserver.problems(GOOD), [])
        for line, why in (("import nothing_like_this", "not installed"), ("import subprocess; subprocess.run('dir', shell=True, timeout=5)", "shell"), ("import subprocess; subprocess.run(['x'])", "timeout"),
                          ("password = 'hunter2hunter2'", "password"), ("print('x')", "print"), ("try:\n    pass\nexcept OSError:\n    pass", "swallowed"),
                          ("@mcp.tool()\ndef f(a: int) -> str:\n    return ''", "readOnlyHint"), ("def (", "not valid")):
            self.assertIn(why, " ".join(appserver.problems(f"{GOOD}\n{line}\n")), line)

    def test_a_server_must_start_and_its_test_call_work(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "server.py"
            self.assertTrue(appserver.check(file)[0])
            file.write_text(GOOD, encoding="utf-8")
            self.assertIn("test call failed", appserver.check(file)[0][0])  # no shelf.json
            Path(d, "shelf.json").write_text('{"a": 1}', encoding="utf-8")
            wrong, tools = appserver.check(file)
            self.assertEqual((wrong, len(tools)), ([], 3))
            file.write_text(GOOD.replace("mcp.run()", "raise SystemExit(3)"), encoding="utf-8")
            self.assertIn("doesn't start", appserver.check(file)[0][0])


    @unittest.skipUnless(sys.platform == "win32" and Path(sys.executable).with_name("pythonw.exe").exists(), "Windows' windowless Python")
    def test_in_the_installed_app(self):
        """It runs on pythonw.exe, whose output a command can't see."""
        code = "import sys; sys.path.insert(0, sys.argv[1]); import appserver; open(sys.argv[2], 'w').write(appserver.PYTHON)"
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([str(Path(sys.executable).with_name("pythonw.exe")), "-c", code, str(Path(appserver.__file__).parent), f"{d}/out"], timeout=60, check=True)
            self.assertEqual(Path(d, "out").read_text().lower()[-10:], "python.exe")


class Use(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        for p in (mock.patch.object(engine, "emit"), mock.patch.object(server, "focus_now", lambda: {}), mock.patch.dict(engine.CFG, {"claude_model": "strong", "local_model": "small", "local_ctx": 32768})):
            p.start()
            self.addCleanup(p.stop)
        e = self.eng = object.__new__(engine.Engine)
        e.apps, e.exam_lock, e.helper_lock, e.home_turn, e.helpers = appserver.AppServers(self.dir / "servers"), threading.Lock(), threading.Lock(), threading.Lock(), []
        e.brain, e.active, e.far, e.phone, e.speaker, e.memory = "claude", None, None, None, mock.MagicMock(), engine.Memory(self.dir)
        e.confirm = self.confirm = mock.MagicMock(return_value=True)
        e.apps.exams = {"strong": {"exam": appserver.EXAM_VERSION, "ts": time.time(), "wrong": []}, "small": {"exam": appserver.EXAM_VERSION, "ts": time.time(), "wrong": ["x"]}}

    def make(self, *answers):
        """The Shelf server, written by a stand-in that gives these files one after the other."""
        eng, answers, asked = self.eng, list(answers), []
        class Writer:
            def available(self): return True
            def _kill(self): pass
            cancel = _kill
            def ask(self, text, turn, lessons):
                asked.append(text)
                draft = eng.apps.dir / "draft-shelf"
                (draft / "shelf.json").write_text('{"a": 1}', encoding="utf-8")
                (draft / "server.py").write_text(answers.pop(0), encoding="utf-8")
                turn.say("Made it.")
                return True
        eng.brains = {"claude": Writer(), "local": Writer()}
        said = eng.app_server("make", "Shelf", "see and change the stock")
        for h in eng.helpers:
            h.thread.join(60)
        return said, asked

    def ready(self):
        self.make(GOOD)
        (self.eng.apps.dir / "shelf" / "shelf.json").write_text('{"a": 1}', encoding="utf-8")

    def test_made_checked_and_off_until_yes(self):
        said, asked = self.make(GOOD.replace("readOnlyHint=False", ""), GOOD)
        self.assertIn("Started", said)
        self.assertEqual(len(asked), 2)
        self.assertIn("readOnlyHint", asked[1])
        self.assertIn("off", self.eng.app_server("list"))
        self.assertIn("is off", self.eng.app_server("use", "shelf", tool="list_items"))
        (self.eng.apps.dir / "shelf" / "shelf.json").write_text('{"a": 1}', encoding="utf-8")
        self.confirm.return_value = False
        self.assertIn("NOT DONE", self.eng.app_server("on", "Shelf"))
        self.assertFalse(self.eng.apps.on("shelf"))
        self.confirm.return_value = True
        self.assertIn("is on", self.eng.app_server("on", "the shelf server"))
        self.assertIn("set count", self.confirm.call_args[0][0])
        self.assertEqual(self.eng.app_server("use", "shelf", tool="list_items"), '{"a": 1}')
        self.assertTrue(appserver.AppServers(self.eng.apps.dir).on("shelf"), "still on after a restart")

    def test_never_good_enough(self):
        said, asked = self.make(*[GOOD.replace("readOnlyHint=False", "")] * 3)
        self.assertEqual((len(asked), self.eng.helpers[0].state, self.eng.apps.servers), (3, "failed", {}))
        self.assertIn("three tries", self.eng.helpers[0].report)

    def test_changes(self):
        self.ready()
        self.eng.app_server("on", "shelf")
        self.confirm.reset_mock()
        use = lambda: self.eng.app_server("use", "shelf", tool="set_count", args='{"name": "a", "count": 5}')
        now = lambda: json.loads((self.eng.apps.dir / "shelf" / "shelf.json").read_text(encoding="utf-8"))["a"]
        self.confirm.return_value = False
        self.assertIn("NOT DONE", use())
        self.assertEqual(now(), 1)
        self.confirm.return_value = True
        self.assertEqual((use(), now()), ("5", 5))
        self.confirm.reset_mock()
        self.eng.active = "local"  # did not pass
        self.assertIn("only use the reading tools", use())
        self.assertEqual(self.eng.app_server("use", "shelf", tool="count_of", args='{"name": "a"}'), "5")
        self.confirm.assert_not_called()
        self.eng.apps.exams.pop("small")
        with mock.patch.object(self.eng, "_exam_later") as exam:
            self.assertIn("exam", use())
        exam.assert_called_once()
        self.eng.active = None
        self.assertIn("JSON object", self.eng.app_server("use", "shelf", tool="count_of", args="[1"))
        self.assertIn("no tool", self.eng.app_server("use", "shelf", tool="drop"))
        file = self.eng.apps.file("shelf")
        file.write_text(file.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
        self.assertIn("file was changed", self.eng.app_server("use", "shelf", tool="list_items"))
        self.confirm.return_value = False
        self.eng.app_server("remove", "shelf")
        self.assertTrue(file.exists())
        self.confirm.return_value = True
        self.assertIn("deleted", self.eng.app_server("remove", "shelf"))
        self.assertFalse(file.parent.exists())

    def test_who_may_not_make_one(self):
        e = self.eng
        e.brains = {"claude": mock.MagicMock(), "local": mock.MagicMock()}
        e.active = "local"
        self.assertIn("did not pass", e.app_server("make", "Shelf", "see and change the stock"))
        engine.CFG["local_ctx"] = 8192
        self.assertIn("32768", e.app_server("make", "Shelf", "see and change the stock"))
        e.active = None
        self.assertIn("what is empty", e.app_server("make", "Shelf"))
        e.far = object()
        self.assertIn("this computer", e.app_server("make", "Shelf", "see and change the stock"))
        self.assertEqual(e.helpers, [])
        with mock.patch.object(server, "focus_now", lambda: {"app": "code", "name": "VS Code"}):
            self.assertIn("outside VS Code", e.app_server("make", "Shelf", "see and change the stock"))

    def test_an_interrupted_exam_is_not_failed(self):
        e = self.eng
        e.worker = e.speaker = None
        with mock.patch.object(e, "_once", side_effect=["", "answer"]):
            self.assertEqual(e._exam_answer("local", "task"), "answer")
        with mock.patch.object(e, "_once", return_value=""), self.assertRaises(engine.BrainError):
            e._exam_answer("local", "task")


if __name__ == "__main__":
    unittest.main()
