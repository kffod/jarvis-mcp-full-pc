"""The training data: what it teaches must be what the engine offers and what the tools say."""
import json
import random
import re
import sys
import unittest
from pathlib import Path

from support import engine, server

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "training"))
import make_data  # noqa: E402
import tasks  # noqa: E402


class TrainingData(unittest.TestCase):
    def rows(self, osn, split, n):
        rnd = random.Random(1)
        return [r for c in tasks.cases(osn, split, n, 1) if (r := make_data.example(osn, c, rnd, plain=True))]

    def test_every_call_is_offered_and_fits_the_tool(self):
        before = dict(engine._TOOLS)
        for osn in tasks.HOME:
            for r in self.rows(osn, 0, 250):
                offered = {t["function"]["name"]: t["function"]["parameters"] for t in r["tools"]}
                for call in (c["function"] for m in r["messages"] for c in m.get("tool_calls", [])):
                    known = offered[call["name"]]
                    self.assertLessEqual(set(call["arguments"]), set(known["properties"]), call)
                    self.assertLessEqual(set(known.get("required", [])), set(call["arguments"]), call)
                self.assertFalse("shortcut" in offered and osn == "linux")
            self.assertEqual("check_up" in make_data.tool_table(osn), osn == "darwin")
        self.assertEqual(engine._TOOLS, before)  # the engine's own list is as it was

    def test_the_check_is_not_in_the_training(self):
        plain = lambda c: re.sub(r"\W+", " ", c["ask"].lower()).strip()
        for osn in tasks.HOME:
            known = {plain(c) for c in tasks.cases(osn, 0, 700, 7)}
            self.assertFalse(known & {plain(c) for c in tasks.cases(osn, 1, 80, 7)})

    def test_the_prompt_is_the_engines(self):
        row = self.rows(sys.platform if sys.platform in tasks.HOME else "linux", 0, 1)[0]
        self.assertTrue(row["messages"][0]["content"].startswith(engine.LOCAL_PROMPT + " Now: "))

    def test_only_commands_that_ask_are_marked_risky(self):
        for osn, risky in (("win32", server._RISKY_WIN), ("darwin", server._RISKY_UNIX), ("linux", server._RISKY_UNIX)):
            for c in tasks.cases(osn, 0, 700, 7):
                for tool, args, _ in c["steps"]:
                    if tool == "run_command":
                        self.assertEqual(bool(risky.search(args["command"])), bool(c.get("risky")), (osn, args["command"]))

    def test_windows_named_in_the_examples_are_found_by_the_tools(self):
        for osn, apps in tasks.APPS.items():
            known = [{"title": title, "app": exe, "front": False} for _, title, exe in apps.values()]
            for c in tasks.cases(osn, 0, 700, 7):
                for tool, args, result in c["steps"]:
                    name = args.get("title") if tool == "window" else args.get("window_title") if tool == "type_text" else ""
                    if name and not result.startswith("Not found"):
                        self.assertTrue(server._pick_window(known, name), (osn, name))

    def test_private_words_are_seen_on_every_line(self):
        def why(result):
            msgs = [{"role": "user", "content": "Read a.txt"}, {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "a.txt"}}}]},
                    {"role": "tool", "content": result}, {"role": "assistant", "content": "Done."}]
            return make_data.why_not(msgs, {"read_file"}, re.compile(r"\b(?:jane)", re.I))
        self.assertEqual(why("x\ny 2048 a.txt\n 4120   820 MB  chrome.exe"), "")
        self.assertEqual(why("x\nJane called"), "names or email addresses")
        for text in ("x\npin 1234", "code\n492817", "x\tsaved passwords: a", "card 4111 1111 1111 1111"):
            self.assertEqual(why(text), "logins or codes", text)
        self.assertEqual(make_data.scrub("C:\\Users\\Jane Doe\\Desktop\\a.txt"), "~\\Desktop\\a.txt")

    def test_a_request_that_leans_on_an_earlier_one_is_left_out(self):
        def why(asked, tool, args, reply="Done."):
            msgs = [{"role": "user", "content": asked}, {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": tool, "arguments": args}}]},
                    {"role": "tool", "content": "ok"}, {"role": "assistant", "content": reply}]
            return make_data.why_not(json.loads(json.dumps(msgs)), {"delete_path", "window", "open_item"}, re.compile(r"(?!)"))
        self.assertTrue(why("Yeah, gold.", "delete_path", {"path": "~/Desktop/Reels"}))
        self.assertTrue(why("Open that repo", "open_item", {"target": "https://github.com/a/repo"}))
        self.assertEqual(why("Close the notepad", "window", {"action": "close", "title": "notepad"}), "")
        self.assertEqual(why("Delete the reels folder", "delete_path", {"path": "~/Desktop/Reels"}), "")


if __name__ == "__main__":
    unittest.main()
