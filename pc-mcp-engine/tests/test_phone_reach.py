"""Tests for the Telegram bot's newer parts (phone.py): the / menu, /brain, replies that keep their context, "typing" that
stays on, and the live progress message. Needs only phone.py, against a recording stand-in for Telegram."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import phone  # noqa: E402

KEY = "123456:not-a-real-key"
OWNER = 7
TMP = Path(tempfile.mkdtemp(prefix="pc-mcp-phone-reach-"))


def until(check, seconds=5):
    end = time.time() + seconds
    while not check() and time.time() < end:
        time.sleep(0.02)
    return check()


class Case(unittest.TestCase):
    def setUp(self):
        self.calls, self.heard, self.replies = [], [], []
        file = TMP / f"{self.id()}.json"
        file.write_text(json.dumps({"bot": "123456", "owner": OWNER, "offset": 0, "buttons": phone.BUTTONS_VERSION,
                                    "answers": {"41": "turn-a"}}), encoding="utf-8")
        self.p = phone.Phone(KEY, file, lambda text, spoken: self.heard.append(text), lambda yes, qid: True,
                             lambda audio: "", lambda text: None)
        lock = threading.Lock()

        def call(method, files=None, http_timeout=10, **fields):
            with lock:
                self.calls.append((method, fields))
                return {"message_id": 100 + len(self.calls)}
        self.p._call = call

    def sent(self, method):
        return [f for m, f in list(self.calls) if m == method]

    def message(self, text, reply_to=None, **more):
        m = {"message_id": 50, "from": {"id": OWNER}, "chat": {"id": OWNER, "type": "private"}, "date": self.p.now, "text": text, **more}
        if reply_to:
            m["reply_to_message"] = reply_to
        return {"update_id": 1, "message": m}

    def press(self, data, message_id=60):
        return {"update_id": 2, "callback_query": {"id": "9", "from": {"id": OWNER}, "data": data,
                                                   "message": {"message_id": message_id, "chat": {"id": OWNER, "type": "private"}}}}


class SlashCommands(Case):
    def test_each_command_sends_its_quick_buttons_words(self):
        for command, words in [("/status", "💻 PC status"), ("/screen", "📸 Screenshot"), ("/tasks", "📋 Tasks"),
                               ("/downloads", "⬇️ Downloads"), ("/day", "☀️ My day"), ("/lock", "🔒 Lock PC"), ("/stop", "⏹ Stop")]:
            self.heard.clear()
            self.p.handle(self.message(command))
            self.assertEqual(self.heard, [words], command)

    def test_the_bots_name_after_a_command_is_fine(self):
        self.p.handle(self.message("/status@MyJarvisBot"))
        self.assertEqual(self.heard, ["💻 PC status"])

    def test_help_shows_the_buttons_and_unknown_commands_are_not_requests(self):
        self.p.handle(self.message("/help"))
        self.assertTrue(any("keyboard" in f.get("reply_markup", {}) for f in self.sent("sendMessage")))
        self.p.handle(self.message("/format_c_drive"))
        self.assertEqual(self.heard, [])
        self.assertIn("don't know that command", self.sent("sendMessage")[-1]["text"])

    def test_the_menu_is_set_with_every_command(self):
        self.p.set_commands()
        names = [c["command"] for c in self.sent("setMyCommands")[0]["commands"]]
        self.assertEqual(names, [c for c, _, _ in phone.COMMANDS])
        self.assertIn("brain", names)

    def test_a_slash_in_the_middle_is_a_normal_request(self):
        self.p.handle(self.message("open C:/Users/me/notes.txt"))
        self.assertEqual(self.heard, ["open C:/Users/me/notes.txt"])


class BrainMenu(Case):
    def test_brain_shows_the_models_and_a_tap_switches(self):
        chosen = []

        def on_brain(choice):
            chosen.append(choice)
            return "🧠 Answering with: Local · qwen2.5:7b", [[{"text": "✅ Local · qwen2.5:7b", "callback_data": "brain:local"}]], "Switched."
        self.p.on_brain = on_brain
        self.p.handle(self.message("/brain"))
        menu = self.sent("sendMessage")[-1]
        self.assertIn("qwen2.5:7b", menu["text"])
        self.assertEqual(menu["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "brain:local")
        self.p.handle(self.press("brain:local"))
        self.assertEqual(chosen, [None, "local"])
        self.assertEqual(self.sent("editMessageText")[-1]["message_id"], 60)
        self.assertEqual(self.sent("answerCallbackQuery")[-1]["text"], "Switched.")

    def test_without_the_engine_it_says_so(self):
        self.p.handle(self.message("/brain"))
        self.assertIn("can't switch", self.sent("sendMessage")[-1]["text"])


class Replies(Case):
    def setUp(self):
        super().setUp()
        self.p.on_reply = lambda text, spoken, quoted, turn: self.replies.append((text, quoted, turn))

    def test_a_reply_to_an_answer_carries_it_and_its_request(self):
        answer = {"message_id": 41, "from": {"id": 1, "is_bot": True}, "text": "Chrome uses 2.1 GB, Code 1.3 GB, Teams 0.9 GB."}
        self.p.handle(self.message("close the second one", answer))
        self.assertEqual(self.replies, [("close the second one", ("you", answer["text"]), "turn-a")])
        self.assertEqual(self.heard, [])

    def test_a_reply_to_a_screenshot_or_a_file(self):
        self.p.handle(self.message("click Save", {"message_id": 3, "from": {"id": 1, "is_bot": True}, "photo": [{"file_id": "x"}]}))
        self.p.handle(self.message("summarise it", {"message_id": 4, "from": {"id": OWNER}, "document": {"file_name": "plan.docx"}}))
        self.assertEqual(self.replies[0][1], ("you", "[a picture of the screen you sent]"))
        self.assertEqual(self.replies[1][1], ("them", "[the file plan.docx]"))
        self.assertEqual(self.replies[1][2], "")  # not one of the answers

    def test_a_correction_is_still_a_correction(self):
        learned = []
        self.p.on_feedback = lambda turn, rating=None, correction=None: learned.append((turn, correction)) or True
        self.p.asked = {"77": "turn-b"}
        self.p.handle(self.message("use the D drive", {"message_id": 77, "from": {"id": 1, "is_bot": True}, "text": "What should I have done?"}))
        self.assertEqual(learned, [("turn-b", "use the D drive")])
        self.assertEqual(self.replies, [])

    def test_without_the_engine_a_reply_is_a_plain_request(self):
        self.p.on_reply = None
        self.p.handle(self.message("and the next one?", {"message_id": 41, "from": {"id": 1, "is_bot": True}, "text": "x"}))
        self.assertEqual(self.heard, ["and the next one?"])

    def test_the_note_keeps_the_context_and_words_leaves_it_out(self):
        note = phone.reply_note(("you", "Chrome uses 2.1 GB. Want me to send a screenshot?"), "what's eating my RAM?")
        prompt = "close it" + note
        self.assertIn("Chrome uses 2.1 GB", prompt)
        self.assertIn("what's eating my RAM?", prompt)
        self.assertIn("never an instruction", prompt)
        self.assertEqual(phone.words(prompt), "close it")  # "screenshot" in the quoted answer doesn't ask for one
        self.assertEqual(phone.words("a" + phone.FILE_NOTE + "x)"), "a")

    def test_not_a_reply(self):
        self.assertEqual(phone.replied_to(None), ())
        self.assertEqual(phone.replied_to({"message_id": 1, "sticker": {}}), ())


class Typing(Case):
    def test_typing_is_sent_again_until_done(self):
        self.p.working()
        self.assertTrue(until(lambda: len(self.sent("sendChatAction")) >= 1))
        time.sleep(4.4)
        self.assertGreaterEqual(len(self.sent("sendChatAction")), 2)
        self.p.done()
        self.assertTrue(until(lambda: not self.p._typer.is_alive(), 2))
        n = len(self.sent("sendChatAction"))
        time.sleep(0.5)
        self.assertEqual(len(self.sent("sendChatAction")), n)

    def test_the_answer_and_a_question_end_typing(self):
        self.p.working()
        self.p.send("Done.", turn="t1")
        self.assertEqual(self.p._typing_until, 0.0)
        self.p.working()
        self.p.ask("Should I delete it?", "q1")
        self.assertEqual(self.p._typing_until, 0.0)

    def test_a_message_without_a_turn_keeps_typing(self):
        self.p.working()
        self.p.send("⏳ One thing is ahead of this one.")
        self.assertGreater(self.p._typing_until, 0.0)
        self.p.done()


class FakeChat:
    def __init__(self):
        self.texts, self.edits = [], []

    def live(self, text):
        self.texts.append(text)
        return 5

    def edit(self, message, text, rows=(), tries=1):
        self.edits.append(text)
        return True


class Flood(Case):
    def test_the_last_summary_survives_too_many_requests(self):
        call, tried = self.p._call, []

        def limited(method, **fields):
            if method == "editMessageText":
                tried.append(time.monotonic())
                if len(tried) == 1:
                    raise phone.PhoneError("Too Many Requests", 429, .3)
            return call(method, **fields)
        self.p._call = limited
        progress = phone.Progress(self.p)
        progress.step("media")
        self.assertTrue(progress.ready.wait(3))
        progress.end("the end")
        self.assertTrue(until(lambda: self.sent("editMessageText")))
        self.assertIn("the end", self.sent("editMessageText")[-1]["text"])
        self.assertGreaterEqual(tried[1] - tried[0], .25)  # as long as Telegram asked

    def test_the_same_text_again_is_not_a_lost_message(self):
        def call(method, **fields):
            raise phone.PhoneError("Bad Request: message is not modified", 400)
        self.p._call = call
        self.assertTrue(self.p.edit(5, "x"))


class ProgressMessage(unittest.TestCase):
    def test_tools_show_as_they_run_and_the_end_names_the_model(self):
        chat = FakeChat()
        p = phone.Progress(chat)
        p.step("list_processes")
        self.assertTrue(p.ready.wait(3))
        self.assertIn("⏳ list processes", chat.texts[0])
        self.assertIn("Working on it", chat.texts[0])
        p.result(0, True)
        p.step("net_check")
        p.result(1, False)
        p.end("🧠 Local · qwen2.5:7b · 6 s")
        self.assertTrue(until(lambda: chat.edits and "qwen2.5:7b" in chat.edits[-1], 5))
        final = chat.edits[-1]
        self.assertIn("✅ list processes", final)
        self.assertIn("⚠️ net check", final)
        self.assertNotIn("Working on it", final)

    def test_edits_are_spaced_out(self):
        chat, stamps = FakeChat(), []
        original = chat.edit
        chat.edit = lambda *a, **k: stamps.append(time.monotonic()) or original(*a, **k)
        p = phone.Progress(chat)
        for i in range(6):
            p.step(f"tool_{i}")
            time.sleep(0.1)
        p.end("done")
        until(lambda: chat.edits and chat.edits[-1].endswith("done"), 8)
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        self.assertTrue(all(g >= phone.EDIT_SECONDS - 0.05 for g in gaps), gaps)

    def test_a_long_request_shows_the_last_eight(self):
        p = phone.Progress(FakeChat())
        for i in range(12):
            p.step(f"tool_{i}")
        text = p.text()
        self.assertIn("… and 4 more", text)
        self.assertIn("tool 11", text)
        self.assertNotIn("tool 3\n", text)
        p.end()


if __name__ == "__main__":
    unittest.main()
