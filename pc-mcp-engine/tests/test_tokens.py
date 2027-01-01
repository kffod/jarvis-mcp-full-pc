"""Token usage: what every kind of model reports is counted once, also when it is interrupted, and never in the way of an answer.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import io
import json
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from support import engine


class Reply:
    """A server's answer, streamed."""
    def __init__(self, *lines, status=200, text=""):
        self.lines, self.status_code, self.text = lines, status, text

    def __enter__(self): return self
    def __exit__(self, *a): pass
    def close(self): pass
    def raise_for_status(self): pass
    def iter_lines(self, decode_unicode=False): return iter(self.lines)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # the stand-in for claude keeps its log open
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "tokens.json"
        p = mock.patch.object(engine, "DATA_DIR", Path(folder.name))
        p.start()
        self.addCleanup(p.stop)

    def today(self):
        return engine.tokens_used()[0][1]


class Store(Case):
    def test_periods(self):
        day = lambda ago: time.strftime("%Y-%m-%d", time.localtime(time.time() - ago * 86400))
        self.file.write_text(json.dumps({day(0): {"a": [1, 2, 3]}, day(3): {"a": [10, 0, 0], "b": [5, 0, 0]}, day(20): {"b": [100, 0, 0]}, day(60): {"b": [9, 9, 9]}}))
        engine.count_tokens("a", 1, 1, 1)
        self.assertEqual(engine.tokens_used(), [("Today", {"a": [2, 3, 4]}), ("Last 7 days", {"a": [12, 3, 4], "b": [5, 0, 0]}), ("Last 30 days", {"a": [12, 3, 4], "b": [105, 0, 0]})])
        self.assertIn(day(60), json.loads(self.file.read_text()))  # nothing is thrown away

    def test_helpers_count_at_the_same_time(self):
        threads = [threading.Thread(target=lambda: [engine.count_tokens("a", 1, 0, 0) for _ in range(20)]) for _ in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(self.today(), {"a": [80, 0, 0]})

    def test_a_file_that_cannot_be_written_stops_nothing(self):
        with mock.patch.object(engine.os, "replace", side_effect=PermissionError), self.assertLogs(engine.log):
            engine.count_tokens("a", 1, 0, 0)
        self.file.write_text("{damaged")
        self.assertEqual(self.today(), {})


class Asked(Case):
    def test_the_question(self):
        for text in ("How many tokens did you use today?", "how much tokens have you used so far", "token usage", "show me your token usage", "what's the token usage this week", "how many tokens have been used"):
            self.assertIn("Today I used 0 tokens.", engine.tokens_answer(text), text)
        for text in ("how many tokens does this file have", "what is a token", "reduce the token usage of my script", "show usage", "how many tokens did you use to write the report in Word", "what's my GitHub token"):
            self.assertEqual(engine.tokens_answer(text), "", text)

    def test_the_answer(self):
        engine.count_tokens("a", 4200, 1_250_000, 310)
        self.assertIn("Today I used 1.3 million tokens: 4 thousand new, 1.2 million reused and 310 written.", engine.tokens_answer("token usage"))


class Claude(Case):
    def ask(self, *events, brain=None):
        brain = brain or engine.ClaudeBrain()
        proc = types.SimpleNamespace(stdin=io.StringIO(), stdout=iter([json.dumps(e) for e in events]))
        with mock.patch.object(brain, "warm", lambda: proc):
            brain.ask("hi", types.SimpleNamespace(screen="", say=lambda *a, **k: None), [])
        return brain

    @staticmethod
    def message(new, stored, reused, written):
        return ({"type": "stream_event", "event": {"type": "message_start", "message": {"model": "m", "usage": {"input_tokens": new, "cache_creation_input_tokens": stored, "cache_read_input_tokens": reused, "output_tokens": 1}}}},
                {"type": "stream_event", "event": {"type": "message_delta", "delta": {}, "usage": {"output_tokens": written}}})

    @staticmethod
    def result(**models):
        keys = ("inputTokens", "cacheCreationInputTokens", "cacheReadInputTokens", "outputTokens")
        return {"type": "result", "session_id": "s", "modelUsage": {m: dict(zip(keys, n)) for m, n in models.items()}}

    def test_a_running_total_is_counted_once(self):
        brain = self.ask(*self.message(2, 10, 100, 5), self.result(m=(2, 10, 100, 5)))
        self.assertEqual(self.today(), {"m": [12, 100, 5]})
        self.ask(*self.message(2, 0, 110, 6), self.result(m=(4, 10, 210, 11), search=(300, 0, 0, 20)), brain=brain)
        self.assertEqual(self.today(), {"m": [14, 210, 11], "search": [300, 0, 20]})

    def test_interrupted(self):
        self.ask(*self.message(2, 10, 100, 5), self.message(1, 0, 110, 9)[0])  # its process was ended in the second message
        self.assertEqual(self.today(), {"m": [13, 210, 5]})

    def test_a_new_process_starts_from_zero(self):
        brain = engine.ClaudeBrain()
        brain.counted = {"m": [50, 0, 0]}
        with mock.patch.object(engine, "brain_allowed", lambda n: True), mock.patch.object(engine, "claude_cmd", lambda w: []), mock.patch.object(engine.subprocess, "Popen"):
            brain.warm()
        self.assertEqual(brain.counted, {})

    def test_notes_and_exams_count_too(self):
        said = json.dumps({**self.result(m=(3, 0, 0, 4)), "result": "Signed in\n"})
        with mock.patch.object(engine.subprocess, "run", return_value=types.SimpleNamespace(returncode=0, stdout=said)):
            self.assertEqual(engine.Engine._once(None, "claude", "x", "y"), "Signed in")
        self.assertEqual(self.today(), {"m": [3, 0, 4]})


class Servers(Case):
    HI = 'data: {"choices": [{"delta": {"content": "Hi"}}]}'
    USAGE = 'data: {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 60}}}'

    def api(self, *replies):
        """Ask an API server that gives these replies: (the options each request asked for, the brain)."""
        brain, sent = engine.ApiBrain(), []
        http = types.SimpleNamespace(post=lambda url, json, **k: sent.append("stream_options" in json) or replies[len(sent) - 1])
        with mock.patch.object(engine, "brain_http", lambda: http), mock.patch.object(engine, "brain_allowed", lambda n: True), mock.patch.dict(engine.CFG, {"api_model": "big", "api_base_url": "http://x"}):
            self.assertEqual(brain.chat([{"role": "user", "content": "hi"}], lambda piece: None)[0], "Hi")
        return sent, brain

    def test_api(self):
        self.api(Reply(self.HI, self.USAGE, "data: [DONE]"))
        self.assertEqual(self.today(), {"big": [40, 60, 7]})

    def test_a_total_in_every_piece_is_counted_once(self):
        self.api(Reply(self.USAGE, self.HI, self.USAGE, "data: [DONE]"))
        self.assertEqual(self.today(), {"big": [40, 60, 7]})

    def test_a_server_that_does_not_know_the_option_still_answers(self):
        for status, text in ((400, "Unknown parameter: stream_options"), (422, "extra fields not permitted")):
            sent, brain = self.api(Reply(status=status, text=text), Reply(self.HI, 'data: {"choices": [], "usage": null}'))
            self.assertEqual((sent, brain.counts), ([True, False], False))
        self.assertEqual(self.today(), {})

    def test_another_refusal_does_not_end_the_counting(self):
        no = Reply(status=400, text="tools are not supported")
        sent, brain = self.api(no, no, Reply(self.HI, self.USAGE))
        self.assertEqual((sent, brain.counts), ([True, False, True], True))

    def test_a_server_that_knows_neither_the_option_nor_tools(self):
        sent, brain = self.api(Reply(status=400, text="unknown: stream_options"), Reply(status=400, text="no tools"), Reply(self.HI))
        self.assertEqual((sent, brain.counts, brain.use_tools), ([True, False, False], False, False))

    def test_local(self):
        done = {"message": {"content": "Hi"}, "done": True, "prompt_eval_count": 50, "eval_count": 2}
        http = types.SimpleNamespace(post=lambda *a, **k: Reply(json.dumps(done).encode()))
        with mock.patch.object(engine, "brain_http", lambda: http), mock.patch.dict(engine.CFG, {"local_model": "small"}):
            engine.LocalBrain().chat([{"role": "user", "content": "hi"}], lambda piece: None)
        self.assertEqual(self.today(), {"small": [50, 0, 2]})


if __name__ == "__main__":
    unittest.main()
