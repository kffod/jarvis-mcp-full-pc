"""Tests for what the engine does with the phone: requests that need no model, the tools a small local model gets for a
phone request, the model staying loaded, tidy answers, replies that keep their context and the /brain menu."""
import time
import types
import unittest
from unittest import mock

from support import engine
import phone


class NoModelNeeded(unittest.TestCase):
    def test_media_on_every_system(self):
        for said, action in [("pause the music", "play_pause"), ("play", "play_pause"), ("resume", "play_pause"),
                             ("next song", "next"), ("play the previous track", "previous"), ("skip", "next"),
                             ("skip this song", "next"), ("mute the sound", "mute"), ("unmute my speakers", "unmute"),
                             ("volume up", "volume_up"), ("turn the volume down", "volume_down"), ("make it louder", "volume_up"),
                             ("quieter please", "volume_down")]:
            self.assertEqual(engine.quick_command(said), ("media", {"action": action}), said)

    def test_a_volume_level(self):
        self.assertEqual(engine.quick_command("set the volume to 30"), ("media", {"action": "volume", "level": 30}))

    def test_other_words_still_go_to_a_model(self):
        for said in ("play some jazz on Spotify", "stop", "next", "mute", "open Chrome and play the first video",
                     "pause the download", "what's next on my calendar"):
            self.assertIsNone(engine.quick_command(said), said)

    def test_from_the_phone_memory_and_finding_files(self):
        for said in ("what's eating my RAM?", "What is using all my memory", "which apps are using the most memory", "show the top processes"):
            self.assertEqual(engine.phone_command(said), ("list_processes", {"top": 400}), said)
        self.assertEqual(engine.phone_command("find my tax report pdf"), ("find_files", {"name": "tax report", "limit": 10}))
        self.assertEqual(engine.phone_command("find the file called budget 2026"), ("find_files", {"name": "budget 2026", "limit": 10}))
        self.assertEqual(engine.phone_command("where is invoice.pdf"), ("find_files", {"name": "invoice.pdf", "limit": 10}))
        for said in ("search for flights to Goa", "find a good pizza place", "what's on my screen"):
            self.assertIsNone(engine.phone_command(said), said)

    def test_each_app_is_added_up(self):
        table = "\n".join(["   1204     900 MB  chrome.exe", "   1300     700 MB  chrome.exe", "   1400     500 MB  chrome.exe",
                           "    220    1300 MB  Code.exe", "    400     850 MB  Teams.exe", "     12      40 MB  explorer.exe"])
        self.assertEqual(engine.hogs_words(table, 3), "Using the most memory: chrome 2.1 GB, Code 1.3 GB, Teams 850 MB.")  # 2,100 MB
        self.assertEqual(engine.hogs_words("Error: no access"), "Error: no access")


class PhoneTools(unittest.TestCase):
    names = staticmethod(lambda specs: [t["function"]["name"] for t in specs])

    def test_a_small_model_gets_the_tools_useful_from_afar(self):
        at_pc = self.names(engine.tools_for("hello", engine.MIN_CTX))
        on_phone = self.names(engine.tools_for("hello", engine.MIN_CTX, phone=True))
        self.assertIn("type_text", at_pc)
        self.assertNotIn("type_text", on_phone)
        for n in ("send_to_phone", "find_files", "media", "reminder"):
            self.assertIn(n, on_phone)

    def test_the_words_still_add_tools(self):
        for said, tool in (("type hello into notepad", "type_text"), ("press enter and type hello", "type_text"), ("press enter", "press_keys"),
                           ("minimize the window", "window"), ("what's on my clipboard", "get_clipboard")):
            self.assertIn(tool, self.names(engine.tools_for(said, engine.MIN_CTX, phone=True)), said)

    def test_a_big_context_gets_everything_either_way(self):
        big = 2 * engine.FULL_TOOLS_CTX
        self.assertEqual(self.names(engine.tools_for("hello", big)), self.names(engine.tools_for("hello", big, phone=True)))


class ToolEvents(unittest.TestCase):
    def test_what_the_app_gets_and_private_tools_stay_private(self):
        eng = engine.Engine()
        eng.speaker, sent = types.SimpleNamespace(busy=False), []
        turn = engine.Turn(eng, "x")
        with mock.patch.object(engine, "emit", lambda kind, **f: sent.append((kind, f))):
            turn.tool("net_check", {"host": "github.com"})
            turn.result("net_check", "up")
            turn.tool("mcp__pc-control__mail", {"search": "secret plan"})
            turn.result("mcp__pc-control__mail", "From Bob: secret plan")
        tools, results = ([f for k, f in sent if k == kind] for kind in ("tool", "tool_result"))
        self.assertEqual([(t["id"], t["n"], t["args"]) for t in tools], [(turn.id, 0, '{"host": "github.com"}'), (turn.id, 1, "{}")])
        self.assertEqual([(r["n"], r["ok"], r["text"]) for r in results], [(0, True, "up"), (1, True, "(private, not kept)")])
        self.assertNotIn("secret plan", str(sent))
        self.assertIn(("status", "Using net check..."), [(k, f.get("text")) for k, f in sent])


class KeepLoaded(unittest.TestCase):
    def keep(self, minutes, seen):
        with mock.patch.dict(engine.CFG, {"local_keep_alive_min": minutes}), mock.patch.object(engine, "PHONE_SEEN", [seen]):
            return engine.LocalBrain.keep_alive.fget(None)

    def test_longer_while_the_phone_is_in_use(self):
        self.assertEqual(self.keep(5, 0.0), "5m")
        self.assertEqual(self.keep(5, time.time()), f"{engine.PHONE_KEEP_MIN}m")
        self.assertEqual(self.keep(60, time.time()), "60m")
        self.assertEqual(self.keep(-1, time.time()), "-1m")  # "always" stays always
        self.assertEqual(self.keep(5, time.time() - engine.PHONE_WARM_SECONDS - 5), "5m")


class Tidy(unittest.TestCase):
    def test_markdown_and_filler_go(self):
        said = "Sure! Here it is:\n\n## Disk\n* **C:** 45 GB free\n* `D:` 120 GB free\n\n\n\nLet me know if you need anything else."
        self.assertEqual(engine.phone_tidy(said), "Here it is:\n\nDisk\n- C: 45 GB free\n- D: 120 GB free")

    def test_short_answers_and_numbered_steps_stay(self):
        self.assertEqual(engine.phone_tidy("Okay."), "Okay.")
        self.assertEqual(engine.phone_tidy("1. Open it\n2. Save it"), "1. Open it\n2. Save it")

    def test_a_long_local_answer_is_cut_after_a_sentence(self):
        long = " ".join(f"Sentence number {i} is here." for i in range(200))
        cut = engine.phone_tidy(long, 300)
        self.assertLessEqual(len(cut), 302)
        self.assertTrue(cut.endswith(". …"), cut[-20:])

    def test_the_label_of_the_model_that_answered(self):
        with mock.patch.dict(engine.CFG, {"local_model": "qwen2.5:7b"}):
            self.assertEqual(engine.brain_label("local"), "Local · qwen2.5:7b")
        self.assertEqual(engine.brain_label("direct"), "no model needed")
        self.assertEqual(engine.brain_label("none"), "")


class ScreenForTextModels(unittest.TestCase):
    def test_which_questions_read_the_screen(self):
        for said in ("what's on my screen?", "What is on the screen right now", "read my screen", "what am I looking at"):
            self.assertTrue(engine.SCREEN_QUESTION.search(said), said)
        for said in ("send a screenshot", "take a screenshot", "is my screen locked"):
            self.assertFalse(engine.SCREEN_QUESTION.search(said), said)

    def test_nothing_when_the_screen_cant_be_read(self):
        with mock.patch.object(engine.server, "screenshot", side_effect=RuntimeError("locked")):
            self.assertEqual(engine.screen_words(), "")


def fake_engine(**more):
    sent = []
    e = types.SimpleNamespace(**{"pending": None, "memory": types.SimpleNamespace(turns={"turn-a": {"prompt": "what's eating my RAM?"}}),
                                 "phone_text": lambda text, spoken=False: sent.append(text), **more})
    return e, sent


class RepliesKeepContext(unittest.TestCase):
    quoted = ("you", "Chrome uses 2.1 GB, Code 1.3 GB, Teams 0.9 GB.")

    def test_the_request_carries_the_message_and_what_it_answered(self):
        e, sent = fake_engine()
        engine.Engine.phone_reply(e, "close the second one", False, self.quoted, "turn-a")
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0].startswith("close the second one" + phone.REPLY_NOTE))
        self.assertIn("Chrome uses 2.1 GB", sent[0])
        self.assertIn("what's eating my RAM?", sent[0])
        self.assertEqual(phone.words(sent[0]), "close the second one")

    def test_stop_and_the_quick_words_stay_plain(self):
        for said in ("stop", "screenshot", "tasks"):
            e, sent = fake_engine()
            engine.Engine.phone_reply(e, said, False, self.quoted, "turn-a")
            self.assertEqual(sent, [said])

    def test_a_yes_while_a_question_waits_is_the_answer(self):
        e, sent = fake_engine(pending={"id": "q"})
        engine.Engine.phone_reply(e, "yes", False, self.quoted, "turn-a")
        self.assertEqual(sent, ["yes"])

    def test_an_old_answer_without_its_request(self):
        e, sent = fake_engine()
        engine.Engine.phone_reply(e, "do that again", False, self.quoted, "gone")
        self.assertIn("Chrome uses 2.1 GB", sent[0])
        self.assertNotIn("in answer to their request", sent[0])


class BrainFromThePhone(unittest.TestCase):
    def make(self, brain="claude", available=None):
        switched = []
        e = types.SimpleNamespace(brain=brain, brains={"claude": 1, "local": 1, "api": 1},
                                  available=available or {"claude": True, "local": True, "api": False},
                                  set_brain=lambda name, saved=False: switched.append((name, saved)))
        return e, switched

    def test_the_menu_names_each_model_and_a_tap_switches(self):
        e, switched = self.make()
        with mock.patch.dict(engine.CFG, {"local_model": "qwen2.5:7b", "claude_model": "sonnet", "api_model": "", "local_only": False}), \
                mock.patch.object(engine, "brain_allowed", lambda b: True):
            text, rows, said = engine.Engine.phone_brain(e, None)
            self.assertIn("Claude · sonnet", text)
            labels = [r[0]["text"] for r in rows]
            self.assertEqual(labels, ["✅ Claude · sonnet", "Local · qwen2.5:7b", "⛔ API"])
            _, _, said = engine.Engine.phone_brain(e, "local")
            self.assertEqual((said, switched), ("Switched.", [("local", True)]))
            _, _, said = engine.Engine.phone_brain(e, "api")
            self.assertIn("isn't ready", said)
            self.assertEqual(len(switched), 1)

    def test_local_only_hides_claude(self):
        e, _ = self.make(brain="local")
        with mock.patch.dict(engine.CFG, {"local_only": True}), mock.patch.object(engine, "brain_allowed", lambda b: b != "claude"):
            _, rows, _ = engine.Engine.phone_brain(e, None)
        self.assertEqual([r[0]["callback_data"] for r in rows], ["brain:local", "brain:api"])


class LocalOnlyPhone(unittest.TestCase):
    def test_off_by_default(self):
        self.assertIs(engine.DEFAULTS["phone_with_local_only"], False)


if __name__ == "__main__":
    unittest.main()
