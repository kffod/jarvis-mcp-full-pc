"""Tests for the helper that answers the phone while Jarvis is off (standby.py), against the fake Telegram of test_phone.py."""
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from support import TMP
import phone
import standby
from test_phone import KEY, OWNER, STRANGER, Case, until


class Off(Case):
    def setUp(self):
        super().setUp()
        self.data = TMP / f"standby-{self.id()}"
        self.data.mkdir()
        self.file = self.data / "phone.json"
        self.up = False
        for name, value in {"running": lambda data: self.up, "DOWN_SECONDS": 0.3}.items():
            p = mock.patch.object(standby, name, value)
            p.start()
            self.addCleanup(p.stop)

    def helper(self, paired=True, **kw):
        if paired:
            self.file.write_text(json.dumps({"bot": "123456", "owner": OWNER, "offset": 0, "buttons": 1, "answers": {"5": "t"}}), encoding="utf-8")
        h = standby.Standby(KEY, self.data, "Friday", ["jarvis", "--from-phone"], **kw)

        def over():
            raise SystemExit
        self.addCleanup(setattr, h, "step", over)
        return h

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def test_says_once_and_quietly_that_jarvis_is_off(self):
        h = self.helper()
        threading.Thread(target=h.run, daemon=True).start()
        self.assertTrue(until(self.tg.sent))
        time.sleep(0.5)
        self.assertEqual(len(self.tg.sent()), 1)
        self.assertTrue(self.tg.sent()[0]["disable_notification"])
        self.assertIn("Friday is off", self.tg.texts()[0])
        self.assertTrue(self.saved()["away"])
        self.assertEqual(self.saved()["answers"], {"5": "t"})  # what the engine keeps there stays

    def test_a_request_gets_one_answer_and_the_button_starts_jarvis_once(self):
        h = self.helper()
        self.tg.add(text="delete my downloads")
        self.tg.add(text="and lock the PC")
        h.step()
        self.assertEqual(len(self.tg.sent()), 1)
        self.assertIn("didn't do that", self.tg.texts()[0])
        self.tg.press(self.tg.sent()[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"])
        self.tg.add(text="start jarvis")
        with mock.patch.object(standby.subprocess, "Popen") as popen:
            h.step()
        self.assertEqual([c.args[0] for c in popen.call_args_list], [["jarvis", "--from-phone"]])
        self.assertIn("Starting Friday", self.tg.texts()[1])
        self.assertEqual(self.saved()["offset"], 5)

    def test_strangers_forwards_old_messages_and_old_taps_start_nothing(self):
        h = self.helper()
        self.tg.add(STRANGER, text="start")
        self.tg.press("start", STRANGER)
        self.tg.add(chat="group", text="start")
        with mock.patch.object(standby.subprocess, "Popen") as popen:
            h.step()
            self.assertEqual(self.tg.calls, [])
            self.tg.add(age=600, text="start")
            self.tg.add(text="start", forward_origin={"type": "user"})
            h.step()
            real = h._call

            def refused(method, **kw):
                if method == "answerCallbackQuery":
                    raise phone.PhoneError("query is too old", 400)
                return real(method, **kw)
            self.tg.press("start")
            with mock.patch.object(h, "_call", refused):
                h.step()
        popen.assert_not_called()
        self.assertEqual(len(self.tg.sent()), 2)

    def test_messages_that_come_while_jarvis_starts_are_left_for_it(self):
        h = self.helper()
        self.tg.add(text="hello")
        for looks in ([False, True], [False, False, True, True]):  # before the first, and before the second of two
            left = iter(looks)
            with mock.patch.object(standby, "running", lambda data: next(left)):
                h.step()
        self.assertEqual((self.tg.calls, self.saved()["offset"]), ([], 0))

    def test_a_reaction_is_kept_for_jarvis(self):
        h = self.helper()
        self.tg.react(5, "👎")
        h.step()
        self.assertEqual(self.tg.sent(), [])
        rated = []
        p = phone.Phone(KEY, self.file, None, None, None, None, on_feedback=lambda turn, **kw: rated.append((turn, kw)) or True)
        p.buttons = phone.BUTTONS_VERSION

        def over(*a, **k):
            raise SystemExit
        self.addCleanup(setattr, p, "_call", over)
        p.start()
        self.assertTrue(until(lambda: rated))
        self.assertTrue(until(lambda: self.saved()["missed"] == []))
        self.assertEqual(rated, [("t", {"rating": -1})])

    def test_a_start_that_fails_is_reported(self):
        h = self.helper(starting=True)
        self.tg.add(text="hello")
        h.step()
        self.assertIn("still starting", self.tg.texts()[0])
        self.assertTrue(self.saved()["away"])  # so Jarvis says when it is on
        h.starting = time.time() - 1
        h.step()
        self.assertIn("didn't start", self.tg.texts()[1])
        h.launch = [str(self.data / "gone.exe")]
        h.start_jarvis()
        self.assertIn("couldn't start", self.tg.texts()[2])

    def test_it_ends_when_the_app_is_removed_but_not_during_an_update(self):
        h = self.helper()
        h.launch = [str(self.data / "gone.exe")]
        h.step()
        h.seen -= standby.GONE_SECONDS + 1
        self.assertRaises(SystemExit, h.step)

    def test_status_from_the_command_menu(self):
        h = self.helper()
        h._load()
        h.status = lambda: "CPU 5%"
        h.handle({"message": {"from": {"id": OWNER}, "chat": {"id": OWNER, "type": "private"}, "date": h.now, "text": "/status"}})
        self.assertEqual((self.tg.texts(), h.left), (["CPU 5%"], False))

    def test_nobody_is_answered_before_a_phone_is_paired(self):
        h = self.helper(paired=False)
        self.tg.add(text="start")
        with mock.patch.object(standby.time, "sleep"):
            h.step()
        self.assertEqual(self.tg.calls, [])

    def test_what_starts_it(self):
        h = self.helper()
        for text in ("/start", "start", "Start Jarvis", "please start friday", "turn on jarvis", "wake up", "restart yourself", "open jarvis now", "▶️ Start Friday"):
            self.assertTrue(h.start_words.match(text), text)
        for text in ("start chrome", "open my downloads", "restart the pc", "run the report", "don't start", ""):
            self.assertFalse(h.start_words.match(text), text)


class Programs(unittest.TestCase):
    """Real processes: the lock and the id file are between programs."""

    def run_py(self, *args, **kw):
        p = subprocess.Popen([sys.executable, *args], cwd=Path(standby.__file__).parent, **kw)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_the_lock_ends_with_the_engine_even_when_it_is_killed(self):
        data = TMP / "lock"
        data.mkdir(exist_ok=True)
        self.assertFalse(standby.running(data))
        code = "import sys, time, pathlib, standby; standby.hold(pathlib.Path(sys.argv[1])); time.sleep(60)"
        p = self.run_py("-c", code, str(data))
        self.assertTrue(until(lambda: standby.running(data), 30))
        p.kill()
        p.wait()
        self.assertTrue(until(lambda: not standby.running(data)))

    def test_a_newer_helper_or_a_removed_id_ends_it(self):
        data = TMP / "ids"
        data.mkdir(exist_ok=True)
        (data / "phone.json").write_text("{}")  # not paired: it asks Telegram nothing
        for end in (lambda f: f.write_text("two"), lambda f: f.unlink()):
            (data / "standby.id").write_text("one")
            p = self.run_py("standby.py", "--data", str(data), "--id", "one", "--name", "Jarvis", "--", "x", env={**os.environ, "JARVIS_TELEGRAM_KEY": KEY})
            time.sleep(3)
            self.assertIsNone(p.poll())
            end(data / "standby.id")
            self.assertEqual(p.wait(15), 0)

    def test_status(self):
        self.assertIn("CPU", standby.Standby.status())


if __name__ == "__main__":
    unittest.main()
