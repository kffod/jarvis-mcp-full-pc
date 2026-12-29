"""Tests for the Telegram bot (phone.py) and how the engine answers it, against a small fake Telegram on this computer."""
import io
import json
import logging
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import numpy as np

from support import TMP, engine, server
import phone

KEY = "123456:not-a-real-key"
OWNER, STRANGER = 7, 8


class FakeTelegram(ThreadingHTTPServer):
    def __init__(self):
        self.updates, self.calls, self.voice, self.refuse = [], [], b"", None
        self.slow = {}
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def add(self, sender=OWNER, age=0, chat="private", **message):
        self.updates.append({"update_id": len(self.updates) + 1, "message": {
            "from": {"id": sender}, "chat": {"id": sender, "type": chat}, "date": time.time() - age, **message}})

    def press(self, data, sender=OWNER):
        self.updates.append({"update_id": len(self.updates) + 1, "callback_query": {
            "id": "1", "from": {"id": sender}, "data": data, "message": {"chat": {"id": sender, "type": "private"}}}})

    def react(self, message, *emoji, sender=OWNER):
        self.updates.append({"update_id": len(self.updates) + 1, "message_reaction": {
            "chat": {"id": sender, "type": "private"}, "user": {"id": sender}, "message_id": message,
            "new_reaction": [{"type": "emoji", "emoji": e} for e in emoji]}})

    def sent(self, method="sendMessage"):
        return [c for m, c in list(self.calls) if m == method]

    def texts(self):
        return [c["text"] for c in self.sent()]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, body, code=200):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.answer(self.server.voice)

    def do_POST(self):
        s, method = self.server, self.path.rpartition("/")[2]
        if s.slow.pop(method, None):  # hangs up without an answer, once
            self.rfile.read(int(self.headers["Content-Length"]))
            return self.connection.close()
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        fields = json.loads(raw) if self.headers["Content-Type"] == "application/json" else {"raw": raw}
        if s.refuse:
            return self.answer(json.dumps({"ok": False, "error_code": s.refuse, "description": "Unauthorized"}).encode(), s.refuse)
        if method == "getUpdates":
            result = [u for u in s.updates if u["update_id"] >= fields["offset"]]
            if not result:
                time.sleep(0.05)
        else:
            s.calls.append((method, fields))
            result = {"message_id": len(s.calls), "file_path": "voice/a b.oga"}
        self.answer(json.dumps({"ok": True, "result": result}).encode())


def until(check, seconds=5):
    end = time.time() + seconds
    while not check() and time.time() < end:
        time.sleep(0.02)
    return check()


class Case(unittest.TestCase):
    def setUp(self):
        self.tg = FakeTelegram()
        self.addCleanup(self.tg.server_close)
        self.addCleanup(self.tg.shutdown)
        patch = mock.patch.object(phone, "API", f"http://127.0.0.1:{self.tg.server_port}")
        patch.start()
        self.addCleanup(patch.stop)
        self.file = TMP / f"phone-{self.id()}.json"
        self.heard, self.notes = [], []

    def make(self, paired=True, **kw):
        if paired:
            self.file.write_text(json.dumps({"bot": "123456", "owner": OWNER, "offset": 0}), encoding="utf-8")
        args = {"on_text": lambda text, spoken: self.heard.append(text), "on_answer": lambda yes, qid: True, "transcribe": lambda a: "open notes",
                "note": self.notes.append, **kw}
        p = phone.Phone(KEY, self.file, **args)

        def over(*a, **k):
            raise SystemExit  # ends its thread: it would answer the next test's messages too
        self.addCleanup(setattr, p, "_call", over)
        return p

    def feed(self, p):
        for u in self.tg.updates:
            p.handle(u)


class WhoIsObeyed(Case):
    def test_only_the_code_pairs_and_it_is_remembered(self):
        p = self.make(paired=False)
        self.tg.add(STRANGER, text="shut down the PC")
        self.tg.add(STRANGER, text="00000000" if p.code != "00000000" else "1")
        self.feed(p)
        self.assertIsNone(p.owner)
        self.tg.updates.clear()
        self.tg.add(OWNER, text=p.code)
        self.feed(p)
        self.assertEqual((p.owner, self.heard), (OWNER, []))
        self.assertEqual(phone.Phone(KEY, self.file, None, None, None, None).owner, OWNER)
        self.assertIsNone(phone.Phone("999:other-bot", self.file, None, None, None, None).owner)

    def test_strangers_groups_and_forwards_do_nothing(self):
        answers = []
        p = self.make(on_answer=lambda *a: answers.append(a))
        self.tg.add(STRANGER, text="hi")
        self.tg.add(STRANGER, text=p.code)
        self.tg.press("yes:q", STRANGER)
        self.tg.add(OWNER, chat="group", text="hi")
        self.feed(p)
        self.assertEqual((self.heard, answers, self.tg.calls, p.owner), ([], [], [], OWNER))
        self.tg.updates.clear()
        self.tg.add(OWNER, text="delete everything", forward_origin={"type": "user"})
        self.feed(p)
        self.assertEqual(self.heard, [])
        self.assertIn("forwarded", self.tg.texts()[0])

    def test_late_messages_are_reported_not_done(self):
        p = self.make()
        self.tg.add(text="shut down the PC", age=3600)
        self.tg.add(text="hello", age=5)
        self.feed(p)
        self.assertEqual(self.heard, ["hello"])
        self.assertIn("shut down the PC", self.tg.texts()[0])


    def test_spaces_in_a_copied_key(self):
        self.assertEqual(phone.Phone(" 123456:not-a- \u00a0real-\nkey\u200b", self.file, None, None, None, None).key, KEY)


class Polling(Case):
    def test_each_message_once_even_after_a_restart(self):
        self.make().start()
        self.tg.add(text="restart yourself")
        self.assertTrue(until(lambda: self.heard))
        self.assertEqual(json.loads(self.file.read_text())["offset"], 2)
        again = phone.Phone(KEY, self.file, self.heard.append, None, None, self.notes.append)
        again.start()
        time.sleep(0.3)
        self.assertEqual(self.heard, ["restart yourself"])

    def test_a_refused_key_ends_with_a_note(self):
        self.tg.refuse = 401
        p = self.make()
        p.start()
        p.join(5)
        self.assertFalse(p.is_alive())
        self.assertIn("doesn't accept the bot key", self.notes[-1])

    def test_the_key_never_reaches_the_log(self):
        p, out = self.make(), io.StringIO()
        handler = logging.StreamHandler(out)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        fail = lambda url, **kw: (_ for _ in ()).throw(phone.requests.ConnectionError(f"can't reach {url}"))  # as requests words it
        with mock.patch.object(phone.requests, "post", fail), mock.patch.object(phone.time, "sleep"):
            p.send("hi")
            p._heard({"file_id": "x", "duration": 1})
        self.assertIn("voice note failed", out.getvalue())
        self.assertNotIn("not-a-real-key", out.getvalue())


class Messages(Case):
    def test_a_slow_connection_does_not_hold_up_the_request(self):
        p, release = self.make(), threading.Event()
        self.addCleanup(release.set)
        with mock.patch.object(p, "_send", lambda *a, **kw: release.wait(5)):
            t = time.time()
            p.working()
            self.assertLess(time.time() - t, 1)

    def test_voice_notes(self):
        import soundfile
        buf = io.BytesIO()
        soundfile.write(buf, np.sin(np.arange(48000) * 2 * np.pi * 440 / 48000) * .3, 48000, format="OGG", subtype="OPUS")
        self.tg.voice, got = buf.getvalue(), []
        p = self.make(transcribe=lambda audio: got.append(audio) or "open notes")
        self.tg.add(voice={"file_id": "x", "duration": 1})
        self.tg.add(voice={"file_id": "x", "duration": 9999})
        self.feed(p)
        self.assertEqual(self.heard, ["open notes"])
        self.assertAlmostEqual(len(got[0]) / phone.SR, 1, delta=.05)
        spectrum = np.abs(np.fft.rfft(got[0][:phone.SR]))
        self.assertAlmostEqual(int(spectrum.argmax()) * phone.SR / min(len(got[0]), phone.SR), 440, delta=5)  # same pitch: right speed
        self.assertIn("open notes", self.tg.texts()[0])
        self.assertIn("too long", self.tg.texts()[1])

    def test_one_bad_moment_on_the_network_loses_nothing(self):
        import soundfile
        buf = io.BytesIO()
        soundfile.write(buf, np.zeros(16000), 16000, format="OGG", subtype="OPUS")
        self.tg.voice = buf.getvalue()
        self.tg.slow = {"getFile": True, "sendMessage": True}
        p = self.make()
        self.tg.add(voice={"file_id": "x", "duration": 1})
        self.feed(p)
        self.assertEqual(self.heard, ["open notes"])
        self.assertIn("open notes", self.tg.texts()[0])

    def test_voice_messages_play_back_as_they_were(self):
        for rate, seconds in ((24000, 90), (22050, 2)):
            tone = np.sin(np.arange(rate * seconds) * 2 * np.pi * 440 / rate).astype(np.float32) * .3
            back = phone.decode_voice(phone.encode_voice(tone, rate))
            self.assertAlmostEqual(len(back) / phone.SR, seconds, delta=.1)
            self.assertAlmostEqual(int(np.abs(np.fft.rfft(back[:phone.SR])).argmax()), 440, delta=2)

    def test_long_replies_are_split_and_pictures_uploaded(self):
        p = self.make()
        p.send("x" * 5000)
        self.assertEqual([len(t) for t in self.tg.texts()], [4096, 904])
        with self.assertLogs("jarvis", "INFO") as logged:
            self.assertTrue(p.photo(b"\xff\xd8jpeg"))
        self.assertIn("sendPhoto delivered", logged.output[0])
        self.assertIn(b"\xff\xd8jpeg", self.tg.sent("sendPhoto")[0]["raw"])


class Brain:
    """Answers like a brain; "risky" asks first."""
    def __init__(self, eng):
        self.eng, self.asked, self.hold = eng, [], None

    available = staticmethod(lambda: True)
    warm = cancel = lambda self: None

    def ask(self, text, turn, lessons):
        self.asked.append((text, lessons))
        if self.hold:
            self.hold.wait(5)
        if "risky" in text:
            turn.say("Deleted." if self.eng.confirm("delete notes.txt") else "Left alone.", last=True)
        else:
            turn.say("On it.")
            turn.say("Done.", last=True)
        return True


class ThroughTheEngine(Case):
    def setUp(self):
        super().setUp()
        self.eng = eng = engine.Engine()
        self.said = []
        eng.speaker = types.SimpleNamespace(busy=False, said=[], say=self.said.append, wait_idle=lambda: None, interrupt=lambda: None,
                                            synth=lambda text: np.zeros(2400, np.float32))
        self.brain = Brain(eng)
        eng.brains, eng.brain = {"claude": self.brain}, "claude"
        eng.ready.set()
        eng.phone = self.make(on_text=eng.phone_text, on_answer=eng.answer_confirm, on_feedback=eng.phone_feedback)
        eng.phone.start()
        threading.Thread(target=eng._phone_loop, daemon=True).start()
        emit = mock.patch.object(engine, "emit")
        emit.start()
        self.addCleanup(emit.stop)

    def question(self):
        self.assertTrue(until(lambda: any("reply_markup" in c for c in self.tg.sent())))
        return next(c for c in self.tg.sent() if "reply_markup" in c)["reply_markup"]["inline_keyboard"][0]

    def answered(self, text):
        """Send a request; (its turn's id, the answer's message number)."""
        self.tg.calls.clear()
        self.tg.add(text=text)
        self.assertTrue(until(lambda: self.eng.phone.answers and not self.eng.busy and self.tg.texts()))
        message, turn = list(self.eng.phone.answers.items())[-1]
        return turn, int(message)

    def rating(self, turn):
        return self.eng.memory.turns[turn].get("rating")

    def test_thumbs_and_corrections_reach_the_training_data(self):
        turn, _ = self.answered("how much disk space is left")
        self.tg.press(self.question()[0]["callback_data"])
        self.assertTrue(until(lambda: self.rating(turn) == 1))
        self.eng.memory.export()
        rows = [json.loads(l) for l in (engine.DATA_DIR / "training" / "sft.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(r["verified"] and r["messages"][1]["content"] == "how much disk space is left" for r in rows))
        self.tg.press(f"down:{turn}", STRANGER)
        self.tg.press("down:unknown-turn")
        self.assertTrue(until(lambda: any("any more" in c["text"] for c in self.tg.sent("answerCallbackQuery"))))
        self.assertEqual(self.rating(turn), 1)
        self.tg.press(f"down:{turn}")
        self.assertTrue(until(lambda: self.eng.phone.asked))
        self.assertEqual(self.rating(turn), -1)
        self.brain.asked.clear()
        self.tg.add(text="Say it in gigabytes", reply_to_message={"message_id": int(next(iter(self.eng.phone.asked)))})
        self.assertTrue(until(lambda: self.eng.memory.turns[turn].get("correction") == "Say it in gigabytes"))
        self.assertEqual(self.brain.asked, [])  # a correction, not a new request

    def test_reactions(self):
        turn, message = self.answered("what time is it")
        for emoji, want in ((["\u2764\ufe0f"], 1), ([], 0), (["\U0001f44e"], -1)):
            self.tg.react(message, *emoji)
            self.assertTrue(until(lambda: self.rating(turn) == want), emoji)
        self.tg.react(message, "\U0001f44d", sender=STRANGER)
        self.tg.react(message, "\U0001f914")  # a thinking face says nothing clear
        time.sleep(.3)
        self.assertEqual(self.rating(turn), -1)
        again = phone.Phone(KEY, self.file, None, None, None, None)  # still known after a restart
        self.assertEqual(again.answers[str(message)], turn)

    def test_answered_in_the_chat_in_one_message_and_not_out_loud(self):
        self.tg.add(text="Jarvis, how much disk space is left")
        self.assertTrue(until(self.tg.texts))
        self.assertEqual(self.tg.texts(), ["On it. Done, sir."])
        self.assertEqual(self.brain.asked[0][0], "how much disk space is left")
        self.assertIn(engine.PHONE_HINT, self.brain.asked[0][1])
        self.assertNotIn(engine.PHONE_SCREEN_HINT, self.brain.asked[0][1])  # it once claimed to have sent a picture
        self.assertTrue(until(lambda: not self.eng.busy))
        self.assertEqual((self.said, self.eng.awake_until), ([], 0))  # and the mic doesn't open for a follow-up

    def test_yes_button(self):
        self.tg.add(text="something risky")
        yes, no = self.question()
        self.assertTrue(self.eng.hear_answer("yes", time.time()))  # someone in the room, or the TV
        self.assertIsNone(self.eng.pending["answer"])
        self.tg.press("yes:other-question")
        time.sleep(.2)
        self.assertIsNone(self.eng.pending["answer"])
        self.tg.press(yes["callback_data"])
        self.assertTrue(until(lambda: "Deleted, sir." in self.tg.texts()))
        self.assertIn("Yes", self.tg.sent("editMessageText")[0]["text"])
        self.assertEqual(self.said, [])

    def test_no_button_typed_no_and_silence(self):
        self.tg.add(text="something risky")
        self.tg.press(self.question()[1]["callback_data"])
        self.assertTrue(until(lambda: self.tg.texts().count("Left alone, sir.") == 1))
        self.tg.calls.clear()
        self.tg.add(text="something risky")
        self.question()
        self.tg.add(text="no")
        self.assertTrue(until(lambda: self.tg.texts().count("Left alone, sir.") == 1))
        self.tg.calls.clear()
        with mock.patch.object(engine, "PHONE_CONFIRM_SECONDS", .2):
            self.tg.add(text="something risky")
            self.assertTrue(until(lambda: self.tg.texts().count("Left alone, sir.") == 1))
        self.assertIn("No answer", self.tg.sent("editMessageText")[0]["text"])

    def test_requests_wait_their_turn_and_stop_clears_them(self):
        self.brain.hold = threading.Event()
        for text in ("first", "second", "third"):
            self.tg.add(text=text)
        self.assertTrue(until(lambda: self.brain.asked and len(self.eng.phone_queue) == 2))
        self.assertFalse(self.eng.cuts_in("no, wait", False))  # talk in the room
        self.assertTrue(self.eng.cuts_in("Jarvis, stop", False))
        self.tg.add(text="stop")
        self.assertTrue(until(self.tg.texts))
        self.brain.hold.set()
        time.sleep(.4)
        self.assertEqual(([a[0] for a in self.brain.asked], self.tg.texts()), (["first"], ["Stopped."]))

    def test_the_phone_hears_when_the_pc_stops_its_task(self):
        self.brain.hold = threading.Event()
        self.tg.add(text="first")
        self.assertTrue(until(lambda: self.brain.asked))
        self.eng.interrupt()
        self.assertTrue(until(self.tg.texts))
        self.assertEqual(self.tg.texts(), ["Stopped at the PC."])
        self.assertGreater(self.eng.awake_until, time.time())  # whoever stopped it is at the mic
        self.brain.hold.set()

    def test_screenshot_and_a_locked_screen(self):
        with mock.patch.object(server, "screenshot", return_value=types.SimpleNamespace(data=b"JPEG")):
            self.tg.add(text="show me my screen")
            self.assertTrue(until(lambda: self.tg.sent("sendPhoto")))
        with mock.patch.object(server, "screenshot", side_effect=OSError("screen grab failed")):
            self.tg.add(text="screenshot")
            self.assertTrue(until(self.tg.texts))
        self.assertIn("locked", self.tg.texts()[0])
        self.assertEqual(self.brain.asked, [])

    def test_a_voice_note_is_answered_with_one(self):
        self.eng.phone_text("how much disk space is left", spoken=True)
        self.assertTrue(until(lambda: self.tg.sent("sendVoice")))
        self.assertIn(b"OggS", self.tg.sent("sendVoice")[0]["raw"])
        self.assertEqual(self.tg.texts(), ["On it. Done, sir."])
        self.assertIn(engine.PHONE_VOICE_HINT, self.brain.asked[0][1])
        self.tg.calls.clear()
        self.tg.add(text="how much memory is left")  # written: written back
        self.assertTrue(until(self.tg.texts))
        self.assertTrue(until(lambda: not self.eng.busy))
        self.assertEqual(self.tg.sent("sendVoice"), [])
        self.tg.add(text="tell me the time in a voice message")
        self.assertTrue(until(lambda: self.tg.sent("sendVoice")))

    def test_a_screenshot_after_the_rest_of_the_request(self):
        with mock.patch.object(server, "screenshot", return_value=types.SimpleNamespace(data=b"JPEG")):
            self.tg.add(text="open notepad and send me a screenshot")
            self.assertTrue(until(lambda: self.tg.sent("sendPhoto")))
        self.assertIn(engine.PHONE_SCREEN_HINT, self.brain.asked[0][1])

    def test_no_voice_available_says_so(self):
        self.eng.speaker.synth = mock.Mock(side_effect=OSError("no voice"))
        self.eng.phone_text("hello", spoken=True)
        self.assertTrue(until(lambda: len(self.tg.texts()) == 2))
        self.assertIn("voice message", self.tg.texts()[1])

    def test_closing_itself_asks_first(self):
        self.tg.add(text="shut yourself down")
        self.tg.press(self.question()[1]["callback_data"])
        self.assertTrue(until(lambda: "Okay, I left it." in self.tg.texts()))

    def test_the_key_is_not_passed_on(self):
        self.assertNotIn("JARVIS_TELEGRAM_KEY", engine.os.environ)
        with mock.patch.object(engine, "DATA_DIR", TMP), mock.patch.object(engine, "TELEGRAM_KEY", ""):
            (TMP / "phone.json").write_text("{}")
            engine.Engine()._start_phone()
            self.assertFalse((TMP / "phone.json").exists())
        with mock.patch.object(engine, "TELEGRAM_KEY", KEY), mock.patch.dict(engine.CFG, {"local_only": True}):
            eng = engine.Engine()
            eng._start_phone()
            self.assertIsNone(eng.phone)


class SystemVoiceToFile(unittest.TestCase):
    def test_commands(self):
        self.assertIn("--data-format=LEI16@24000", engine.tts_file_command("Samantha", "a.wav", "darwin"))
        self.assertEqual(engine.tts_file_command("", "a.wav", "linux", lambda n: n)[-2:], ["-w", "a.wav"])
        self.assertIsNone(engine.tts_file_command("", "a.wav", "linux", lambda n: None))

    @unittest.skipUnless(engine.sys.platform == "win32" and engine._sapi_voices(), "Windows voices")
    def test_windows_voice(self):
        audio = engine.SystemVoice.synth(None, "Your disk has forty gigabytes left.")
        self.assertGreater(len(audio) / engine.VOICE_RATE, 1)
        self.assertGreater(float(np.abs(audio).max()), .05)


class Words(unittest.TestCase):
    def test_screen_and_stop(self):
        for text in ("Show me my screen", "screenshot", "take a screenshot please", "send me a screenshot of my PC", "show my screen now",
                     "Can share the screenshot of current window", "send ss", "can you send me the SS please", "share my screen"):
            self.assertTrue(engine.SCREEN.match(text), text)
        for text in ("turn off the screen", "take a screenshot and save it to my desktop", "what is on my screen", "show screen brightness",
                     "open notepad and send me a screenshot"):
            self.assertFalse(engine.SCREEN.match(text), text)
        for text in ("stop", "Stop it.", "cancel that please", "never mind"):
            self.assertTrue(engine.STOP_ONLY.match(text), text)
        for text in ("stop the music", "cancel my reminder"):
            self.assertFalse(engine.STOP_ONLY.match(text), text)
