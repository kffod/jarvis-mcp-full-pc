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
        self.slow, self.file_path = {}, "voice/a b.oga"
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
            result = {"message_id": len(s.calls), "file_path": s.file_path}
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

    def make(self, paired=True, state={"buttons": phone.BUTTONS_VERSION}, **kw):
        if paired:
            self.file.write_text(json.dumps({"bot": "123456", "owner": OWNER, "offset": 0, **state}), encoding="utf-8")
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
        self.eng, self.asked, self.hold, self.says = eng, [], None, None

    available = staticmethod(lambda: True)
    warm = cancel = lambda self: None

    def ask(self, text, turn, lessons):
        self.asked.append((text, lessons))
        if self.hold:
            self.hold.wait(5)
        if self.says:
            for s in self.says:
                turn.say(s, last=s is self.says[-1])
        elif "risky" in text:
            turn.say("Deleted." if self.eng.confirm("delete notes.txt") else "Left alone.", last=True)
        else:
            turn.say("On it.")
            turn.say("Done.", last=True)
        return True


class QuickButtons(Case):
    def keyboards(self):
        return [c for c in self.tg.sent() if "keyboard" in c.get("reply_markup", {})]

    def test_a_connected_phone_gets_them_once_and_help_shows_them_again(self):
        p = self.make(state={})
        p.start()
        self.assertTrue(until(self.keyboards))
        self.assertTrue(self.keyboards()[0]["reply_markup"]["is_persistent"])
        self.assertTrue(until(lambda: p.buttons == phone.BUTTONS_VERSION))

        def saved():
            try:
                return json.loads(self.file.read_text(encoding="utf-8")).get("buttons") == phone.BUTTONS_VERSION
            except OSError:  # Windows: it is being replaced right now
                return False
        self.assertTrue(until(saved))
        again = phone.Phone(KEY, self.file, None, None, None, None)
        self.assertEqual(again.buttons, phone.BUTTONS_VERSION)
        self.tg.add(text="/help")
        self.assertTrue(until(lambda: len(self.keyboards()) == 2))

    def test_every_button_is_understood_without_a_brain(self):
        names = [b for row in phone.BUTTONS for b in row]
        for name, rule in zip(names, (engine.SCREEN, engine.DOWNLOADS, engine.PC_STATUS, engine.TASKS, engine.SUMMARY, engine.LOCK, engine.STOP_ONLY, engine.LEAVE), strict=True):
            self.assertTrue(rule.match(name), name)
        for text in ("open my downloads folder", "delete my downloads", "tell me when my downloads are done", "download the report", "clean my downloads"):
            self.assertFalse(engine.DOWNLOADS.match(text), text)
        for text in ("is my download finished?", "show my downloads", "what's my download status", "downloads progress"):
            self.assertTrue(engine.DOWNLOADS.match(text), text)

    def test_a_deleted_live_message_ends_the_updates_but_a_slow_network_does_not(self):
        p = self.make()
        self.tg.slow["editMessageText"] = True
        self.assertTrue(p.edit(5, "x"))
        self.tg.refuse = 400
        self.assertFalse(p.edit(5, "x"))


class FilesFromThePhone(Case):
    def setUp(self):
        super().setUp()
        self.inbox = TMP / f"inbox-{self.id()}"
        self.p = self.make(inbox=self.inbox)
        self.tg.voice, self.tg.file_path = b"content", "photos/file_1.jpg"

    def saved(self, **message):
        self.tg.updates.clear()
        self.tg.calls.clear()
        self.tg.add(**message)
        self.feed(self.p)
        self.assertTrue(until(self.tg.texts))
        return self.tg.texts()[-1]

    def names(self):
        return sorted(f.name for f in self.inbox.iterdir()) if self.inbox.exists() else []

    def test_saved_never_over_another_and_marked_as_from_the_internet(self):
        doc = {"file_id": "f", "file_name": "notes.txt"}
        self.assertIn("notes.txt", self.saved(document=doc))
        self.assertIn("notes (2).txt", self.saved(document=doc))
        self.assertEqual(self.names(), ["notes (2).txt", "notes.txt"])
        self.assertEqual((self.inbox / "notes.txt").read_bytes(), b"content")
        self.assertEqual(self.heard, [])  # no caption: only saved
        if engine.sys.platform == "win32":
            self.assertIn("ZoneId=3", open(f"{self.inbox / 'notes.txt'}:Zone.Identifier").read())

    def test_names_cannot_leave_the_folder(self):
        for name in ("../../evil.txt", "C:\\Windows\\evil.txt", "a\u202etxt.exe", "CON.txt", "...", "x:y.txt", "n" * 300 + ".pdf"):
            self.saved(document={"file_id": "f", "file_name": name})
        names = self.names()
        self.assertEqual(len(names), 7)
        self.assertIn("evil.txt", names)
        self.assertIn("atxt.exe", names)
        self.assertIn("_CON.txt", names)
        self.assertIn("file", names)

    def test_a_caption_is_the_request_and_a_photo_gets_a_name(self):
        self.saved(photo=[{"file_id": "small"}, {"file_id": "large"}], caption="make this my wallpaper")
        self.assertTrue(until(lambda: self.heard))
        self.assertEqual(self.tg.sent("getFile")[0]["file_id"], "large")
        self.assertRegex(self.heard[0], r"^make this my wallpaper\n.*saved at: .*photo .*\.jpg\)$")
        self.assertEqual(phone.words(self.heard[0]), "make this my wallpaper")

    def test_late_or_forwarded_is_saved_but_its_words_are_ignored(self):
        doc = {"file_id": "f", "file_name": "a.txt"}
        self.assertIn("forwarded", self.saved(document=doc, caption="delete everything", forward_origin={"type": "user"}))
        self.assertIn("old", self.saved(document=doc, caption="shut down", age=600))
        self.assertEqual((len(self.names()), self.heard), (2, []))

    def test_too_big_and_strangers(self):
        self.assertIn("too big", self.saved(document={"file_id": "f", "file_name": "a.iso", "file_size": 21 * 1024 ** 2}))
        self.tg.updates.clear()
        self.tg.calls.clear()
        self.tg.add(STRANGER, document={"file_id": "f", "file_name": "a.txt"})
        self.feed(self.p)
        time.sleep(.2)
        self.assertEqual((self.names(), self.tg.calls), ([], []))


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
        eng.phone = self.make(on_text=eng.phone_text, on_answer=eng.answer_confirm, on_feedback=eng.phone_feedback, on_go_ahead=eng.phone_go_ahead,
                              on_task=eng.phone_task)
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

    def test_send_to_phone(self):
        over, seen = threading.Event(), set()

        def requests():
            while not over.wait(.05):
                self.eng._tool_requests(seen)
        threading.Thread(target=requests, daemon=True).start()
        self.addCleanup(over.set)
        f = TMP / "report.pdf"
        f.write_bytes(b"pages")
        self.assertEqual(server.send_to_phone(str(f)), "Sent report.pdf to the phone.")
        raw = self.tg.sent("sendDocument")[0]["raw"]
        self.assertIn(b'filename="report.pdf"', raw)
        self.assertIn(b"pages", raw)
        asked = []
        key = TMP / "id_rsa"
        key.write_bytes(b"x")
        with mock.patch.object(server, "confirm_hook", lambda action: asked.append(action)):
            self.assertTrue(server.send_to_phone(str(key)).startswith("NOT DONE"))
        self.assertIn("id_rsa", asked[0])
        self.assertEqual(len(self.tg.sent("sendDocument")), 1)
        self.assertTrue(server.send_to_phone(str(TMP)).startswith("Error: that is a folder"))
        self.assertTrue(server.send_to_phone(str(TMP / "none")).startswith("Not found"))
        self.eng.phone = None
        self.assertIn("no phone is connected", server.send_to_phone(str(f)))

    def test_live_downloads_message(self):
        folder = TMP / "dl"
        folder.mkdir()
        parts = [folder / f"{n}.crdownload" for n in "ab"]
        for p in parts:
            p.write_bytes(b"x")
        with mock.patch.object(server, "downloads_folder", lambda: folder), mock.patch.object(engine, "PROGRESS_EVERY", .3), \
                mock.patch.dict(server.os.environ, {"APPDATA": str(TMP / "none")}):
            self.tg.add(text="⬇️ Downloads")
            self.assertTrue(until(self.tg.texts))
            self.assertIn("2 downloads left", self.tg.texts()[0])
            parts[0].unlink()
            self.assertTrue(until(lambda: any("1 download left, 1 done" in c["text"] for c in self.tg.sent("editMessageText"))))
            parts[1].unlink()
            self.assertTrue(until(lambda: "✅ All 2 downloads are done." in self.tg.texts()))
            self.assertIn("All 2", self.tg.sent("editMessageText")[-1]["text"])
            self.assertTrue(until(lambda: not self.eng.watching))
            parts[0].write_bytes(b"x")
            self.tg.add(text="how are my downloads going?")
            self.assertTrue(until(lambda: self.eng.watching))
            self.tg.add(text="⏹ Stop")
            self.assertTrue(until(lambda: "Stopped." in self.tg.texts()))
            self.assertFalse(self.eng.watching)
            time.sleep(.5)
            edits = len(self.tg.sent("editMessageText"))
            time.sleep(.5)
            self.assertEqual(len(self.tg.sent("editMessageText")), edits)
            parts[0].unlink()
            self.tg.add(text="downloads")
            self.assertTrue(until(lambda: "No browser or IDM download is running." in self.tg.texts()))
        self.assertEqual(self.brain.asked, [])

    def test_pc_status_button(self):
        self.tg.add(text="💻 PC status")
        self.assertTrue(until(self.tg.texts))
        self.assertRegex(self.tg.texts()[0], r"CPU \d+% · Memory \d+%\n.*GB free")
        self.assertEqual(self.brain.asked, [])

    def test_go_ahead_buttons(self):
        self.brain.says = ["On it.", "The folder has 3 old installers.", "Want me to delete them?"]
        turn, _ = self.answered("clean up my downloads")
        asked = self.tg.sent()[-1]
        self.assertEqual([b["callback_data"] for b in asked["reply_markup"]["inline_keyboard"][0]], [f"go:{turn}", f"leave:{turn}"])
        self.assertTrue(asked["text"].startswith("The folder has"))
        self.brain.says = None
        self.tg.press(f"go:{turn}", STRANGER)
        time.sleep(.2)
        self.assertEqual(len(self.brain.asked), 1)
        self.tg.press(f"go:{turn}")
        self.assertTrue(until(lambda: len(self.brain.asked) == 2))
        self.assertIn("Yes, go ahead", self.brain.asked[1][0])
        self.assertIn("delete them", self.brain.asked[1][0])
        self.assertTrue(until(lambda: not self.eng.busy))
        self.tg.press(f"go:{turn}")  # tapped again later: must not start anything
        self.assertTrue(until(lambda: any("is over" in c["text"] for c in self.tg.sent("answerCallbackQuery"))))
        self.assertEqual(len(self.brain.asked), 2)

    def test_lock_needs_no_brain(self):
        with mock.patch.object(server, "power", lambda action: "Locked."):
            self.tg.add(text="lock my pc")
            self.assertTrue(until(lambda: "Locked, sir." in self.tg.texts()), self.tg.texts())
        self.assertEqual(self.brain.asked, [])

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
        self.assertEqual(self.tg.texts(), ["Done, sir."])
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

    def test_yes_to_all_covers_only_this_kind_in_this_request(self):
        got = []

        def ask(text, turn, lessons):
            got.append([self.eng.confirm(a) for a in ("delete a.txt", "delete b.txt", "run this command: rm c", "delete d.txt")])
            turn.say("Done.", last=True)
            return True
        self.brain.ask = ask
        questions = lambda: [c for c in self.tg.sent() if c["text"].startswith("Should I")]
        self.tg.add(text="delete my old files")
        self.assertTrue(until(questions))
        rows = questions()[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual(rows[1][0]["text"], "Yes to all in this request")
        self.tg.press(rows[1][0]["callback_data"])
        self.assertTrue(until(lambda: len(questions()) == 2))
        self.assertIn("rm c", questions()[1]["text"])  # another kind is still asked about
        self.assertEqual(len(questions()[1]["reply_markup"]["inline_keyboard"]), 1)  # and can't be answered for all
        self.tg.add(text="no")
        self.assertTrue(until(lambda: got))
        self.assertEqual(got, [[True, True, False, True]])
        self.assertTrue(until(lambda: not self.eng.busy))
        self.tg.add(text="and the rest")  # the next request asks again
        self.assertTrue(until(lambda: len(questions()) == 3))
        self.eng.interrupt()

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
        self.assertTrue(until(lambda: len(self.tg.texts()) == 2))  # each one that waits is told its place
        self.tg.add(text="stop")
        self.assertTrue(until(lambda: "Stopped." in self.tg.texts()))
        self.brain.hold.set()
        time.sleep(.4)
        self.assertEqual([a[0] for a in self.brain.asked], ["first"])
        said = self.tg.texts()
        self.assertEqual((len(said), said[-1]), (3, "Stopped."))
        self.assertTrue(all("ahead of this one" in t for t in said[:2]), said)

    def test_typing_lasts_until_each_answer(self):
        typing = lambda: self.eng.phone._typing_until > 0
        self.tg.add(text="remember that my projects are in D:\\Work")  # answered without a turn
        self.assertTrue(until(lambda: self.tg.texts() and not typing()))
        self.brain.hold = threading.Event()
        self.tg.add(text="first")
        self.tg.add(text="second")
        self.assertTrue(until(lambda: self.brain.asked and self.eng.phone_queue))
        first, self.brain.hold = self.brain.hold, threading.Event()
        first.set()
        self.assertTrue(until(lambda: len(self.brain.asked) == 2))
        self.assertTrue(typing())  # the first answer didn't end it for the second
        self.brain.hold.set()
        self.assertTrue(until(lambda: not self.eng.busy and not typing()))

    def test_typing_goes_on_after_a_yes(self):
        self.tg.add(text="something risky")
        button = self.question()[0]["callback_data"]
        self.assertTrue(until(lambda: self.eng.phone._typing_until == 0))
        with mock.patch.object(self.eng.phone, "working") as working:
            self.tg.press(button)
            self.assertTrue(until(lambda: working.called))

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
        self.assertEqual(self.tg.texts(), ["Done, sir."])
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

    def test_tasks_are_listed_and_cancelled_from_the_phone(self):
        folder = TMP / f"tasks-{self.id()}"
        with mock.patch.object(server, "REMINDER_DIR", folder / "reminders"):
            server._write_json(folder / "reminders" / "abc123.json", {"text": "call mum", "due": time.time() + 3600})
            server._write_json(folder / "alerts" / "def456.json", {"kind": "closed", "target": "Photoshop", "amount": 0})
            server._write_json(folder / "routines" / "aa11bb22.json", {"name": "work mode", "steps": ["plan my day"], "at": "", "days": []})
            self.eng.pending = {"id": "q"}  # holds the queue
            self.eng.phone_queue.append(("find my report", False))
            self.tg.add(text="📋 Tasks")
            self.assertTrue(until(lambda: any("call mum" in t for t in self.tg.texts())))
            sent = self.tg.sent()[-1]
            for words in ("Next: find my report", "Photoshop closes", "work mode"):
                self.assertIn(words, sent["text"])
            buttons = [row[0]["callback_data"] for row in sent["reply_markup"]["inline_keyboard"]]
            self.assertTrue(all(len(b.encode()) <= 64 for b in buttons))
            for b in buttons[:3]:
                self.tg.press(b)
            self.assertTrue(until(lambda: len(self.tg.sent("editMessageText")) == 3))
            self.assertEqual((server._reminders(), server._alerts(), len(self.eng.phone_queue), len(server._routines())), ([], [], 0, 1))
            self.assertNotIn("call mum", self.tg.sent("editMessageText")[-1]["text"])
            self.assertEqual(self.eng.phone_task(1, "reminders", "../routines/aa11bb22"), "That one is already over.")
            self.assertEqual(len(server._routines()), 1)
            self.eng.pending = None
            self.tg.press(buttons[3])
            self.assertTrue(until(lambda: self.brain.asked and "plan my day" in str(self.brain.asked)))

    def test_an_old_tap_does_not_run_a_routine(self):
        done = []
        p = self.make(on_task=lambda *a: done.append(a) or "Okay.")
        real, refuse = p._call, [True]

        def call(method, **kw):
            if method == "answerCallbackQuery" and refuse[0]:
                raise phone.PhoneError("query is too old", 400)
            return real(method, **kw)
        press = {"callback_query": {"id": "1", "from": {"id": OWNER}, "data": "do:routines:aa11", "message": {"message_id": 4, "chat": {"id": OWNER, "type": "private"}}}}
        with mock.patch.object(p, "_call", call):
            p.handle(press)
            self.assertEqual(done, [])
            self.assertIn("too late", self.tg.texts()[-1])
            refuse[0] = False
            p.handle(press)
        self.assertEqual(done, [(4, "routines", "aa11")])

    def test_a_restart_from_the_phone_is_followed_by_a_word_when_it_is_back(self):
        self.tg.add(text="🔄 Restart yourself")
        self.assertTrue(until(lambda: json.loads(self.file.read_text(encoding="utf-8")).get("away")))
        self.eng.phone.greet()
        self.assertTrue(self.tg.texts()[-1].startswith("🟢"))
        self.assertFalse(json.loads(self.file.read_text(encoding="utf-8"))["away"])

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


class ChatText(unittest.TestCase):
    def test_short_and_plain(self):
        for replies, want in (
                (["On it.", "Done, sir."], "Done, sir."),
                (["Okay."], "Okay."),
                (["Let me check.", "C: has 45 GB free."], "C: has 45 GB free."),
                (["**Busiest apps:**", "- `chrome` 2 GB", "- Code 1 GB"], "Busiest apps:\n• chrome 2 GB\n• Code 1 GB"),
                (["Two downloads are left:", "1. film.mkv", "2. game.zip", "Both are running."],
                 "Two downloads are left:\n• film.mkv\n• game.zip\nBoth are running."),
                (["A long sentence that was cut in the middle because it had no end for more than two hundred", "characters goes on here."],
                 "A long sentence that was cut in the middle because it had no end for more than two hundred characters goes on here."),
                ([], "")):
            self.assertEqual(engine.chat_text(replies), want)

    def test_go_ahead(self):
        for text in ("I found 3 files. Should I delete them?", "Want me to install it, sir?", "Shall I go on?", "It needs a restart.\nIs that okay?"):
            self.assertTrue(engine.go_ahead(text), text)
        for text in ("Done.", "Which file do you want me to send?", "Should I send it now or later?", "Should I? I did it.", "Anything else?"):
            self.assertFalse(engine.go_ahead(text), text)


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
