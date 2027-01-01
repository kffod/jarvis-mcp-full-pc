"""Unit tests for the engine's pure logic: local-only network checks, the wake word, voice commands, echo removal,
system voices and brain helpers. Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import json
import os
import sys
import tempfile
import time
import types
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import engine, server


class OwnNetwork(unittest.TestCase):
    def test_this_computer_and_lan(self):
        for url in ("http://localhost:11434", "127.0.0.1:1234", "http://127.1/", "http://[::1]:8080",
                    "http://192.168.1.20:1234/v1", "10.0.0.5", "http://172.16.4.2", "http://gpu-box:8000",
                    "http://spark.local:8000", "http://nas.lan", "http://box.home.arpa"):
            self.assertTrue(engine.on_own_network(url), url)

    def test_internet_and_disguises(self):
        for url in ("https://api.openai.com/v1", "8.8.8.8", "http://0x08080808", "http://134744072",
                    "http://[::ffff:8.8.8.8]", "http://127.0.0.1@evil.example", "http://127.0.0.1\\@evil.example",
                    "http://localhost.evil.example", "", "http://"):
            self.assertFalse(engine.on_own_network(url), url)

    def test_ollama_cloud_models(self):
        self.assertTrue(engine.CLOUD_MODEL.search("gpt-oss:120b-cloud"))
        self.assertFalse(engine.CLOUD_MODEL.search("qwen3:8b"))

    def test_brain_allowed_with_local_only(self):
        with mock.patch.dict(engine.CFG, {"local_only": True, "api_base_url": "http://192.168.1.9:1234/v1",
                                          "api_model": "qwen3-8b"}):
            self.assertFalse(engine.brain_allowed("claude"))
            self.assertTrue(engine.brain_allowed("api"))
            with mock.patch.dict(engine.CFG, {"api_model": "gpt-oss:120b-cloud"}):
                self.assertFalse(engine.brain_allowed("api"))
            with mock.patch.dict(engine.CFG, {"api_base_url": "https://api.openai.com/v1"}):
                self.assertFalse(engine.brain_allowed("api"))
        with mock.patch.dict(engine.CFG, {"local_only": False}):
            self.assertTrue(engine.brain_allowed("claude"))


class WakeWord(unittest.TestCase):
    def test_jarvis_and_how_whisper_mishears_it(self):
        wake = engine.wake_pattern("Jarvis")
        for text in ("Jarvis, open Notes", "hey jarvis what time is it", "Jervis?", "OK Travis, stop"):
            self.assertTrue(wake.match(text), text)

    def test_only_at_the_start(self):
        self.assertFalse(engine.wake_pattern("Jarvis").match("I told Jarvis about it"))

    def test_a_custom_name(self):
        wake = engine.wake_pattern("Mister Bean")
        self.assertTrue(wake.match("hey mister bean, lights off"))
        self.assertFalse(wake.match("Jarvis, lights off"))
        self.assertFalse(engine.wake_pattern("Friday").match("Travis, hello"))

    def test_the_name_is_cut_off_the_request(self):
        wake = engine.wake_pattern("Friday")
        text = "Hey Friday, open the calculator"
        self.assertEqual(text[wake.match(text).end():], "open the calculator")


class VoiceCommands(unittest.TestCase):
    def test_listen_longer(self):
        for text in ("listen longer", "Please keep listening.", "give me a minute", "hold on", "could you listen for a minute"):
            self.assertTrue(engine.LISTEN_LONGER.match(text), text)
        for text in ("I want to listen longer to music", "hold on to this file", "keep listening to the radio"):
            self.assertFalse(engine.LISTEN_LONGER.match(text), text)

    def test_stop(self):
        self.assertTrue(engine.STOP.search("okay stop"))
        self.assertTrue(engine.STOP.search("never mind"))
        self.assertFalse(engine.STOP.search("open the stopwatch"))

    def test_wrong_and_remember(self):
        self.assertTrue(engine.WRONG.match("No, that's wrong"))
        self.assertFalse(engine.WRONG.match("what's wrong with my wifi"))
        self.assertEqual(engine.REMEMBER.match("remember that my projects are in D:\\Work").group(1),
                         "my projects are in D:\\Work")

    def test_refusal(self):
        self.assertTrue(engine.REFUSAL.search("Sorry, I can't change that setting."))
        self.assertFalse(engine.REFUSAL.search("Done. Volume is at 40 percent."))


class Echo(unittest.TestCase):
    """The engine never answers its own voice coming back through the microphone."""

    def setUp(self):
        patcher = mock.patch.dict(engine.CFG, {"address_as": "sir"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_heard_while_it_was_talking(self):
        for heard, said, own in [
            ("online sir", "Jarvis online, sir.", ""),
            ("Open Notes. Done sir", "Done, sir.", "Open Notes"),
            ("stop", "Here is a long story about the weather.", "stop"),
            ("yes", "Should I close Notes, sir? Say yes or no.", "yes"),
            ("Chrome", "Which browser, Safari or Chrome, sir?", "Chrome"),
            ("Open Safari please", "The weather today is sunny and warm, sir.", "Open Safari please"),
        ]:
            self.assertEqual(engine.strip_echo(heard, [said], True), own, heard)

    def test_heard_after_it_finished(self):
        self.assertEqual(engine.strip_echo("Standing by, sir.", ["Standing by, sir."], False), "")
        self.assertEqual(engine.strip_echo("yes", ["Should I close Notes, sir? Say yes or no."], False), "yes")

    def test_nothing_said(self):
        self.assertEqual(engine.strip_echo("open notes", [], True), "open notes")


class TalkingOver(unittest.TestCase):
    """What the engine does with each utterance: (seconds ago it began, text, complete)."""

    def hear(self, *heard, working=True, talking=True, echoes=False, said="The biggest file is a movie in your Downloads folder.",
             natural=True):
        eng, now, calls = engine.Engine(), time.time(), []
        entry = [said, now - 5, float("inf") if talking else now - 4]
        eng.speaker = types.SimpleNamespace(busy=talking, said=[entry])
        eng.worker = types.SimpleNamespace(is_alive=lambda: working)
        eng.echoes = echoes

        def interrupt():
            calls.append("interrupt")
            eng.speaker.busy, eng.awake_until, entry[2] = False, time.time() + 18, min(entry[2], time.time())
            eng.worker = None
        eng.interrupt, eng.run = interrupt, lambda text, audio=None: calls.append(text)
        texts = [t for _, t, _ in heard]
        queue = [(now - ago, engine.np.zeros(engine.SR, engine.np.float32), done) for ago, _, done in heard]

        def get():
            if not queue:
                raise EOFError
            return queue.pop(0)
        eng.listener = types.SimpleNamespace(utterances=types.SimpleNamespace(get=get))
        with mock.patch.object(engine, "transcribe", side_effect=texts), mock.patch.dict(engine.CFG, natural_talk=natural):
            with self.assertRaises(EOFError):
                eng._hear_loop()
        return calls, eng

    def test_a_new_request_replaces_the_reply(self):
        self.assertEqual(self.hear((1, "open my music instead", True))[0], ["interrupt", "open my music instead"])

    def test_the_first_words_stop_the_voice_and_the_whole_request_runs(self):
        calls, _ = self.hear((1, "open my", False), (1, "open my music instead", True))
        self.assertEqual(calls, ["interrupt", "open my music instead"])

    def test_listening_noises_do_not_interrupt(self):
        for text in ("Okay.", "Uh-huh.", "Yeah, got it.", "Hmm, nice.", "Thank you."):
            self.assertEqual(self.hear((1, text, False), (1, text, True))[0], [], text)

    def test_no_and_wait_stop_and_listen(self):
        self.assertEqual(self.hear((1, "Wait.", True))[0], ["interrupt"])
        self.assertEqual(self.hear((1, "No, the other one.", True))[0], ["interrupt", "No, the other one."])

    def test_room_talk_does_not_cancel_silent_work(self):
        self.assertEqual(self.hear((1, "dinner is ready", True), talking=False)[0], [])
        self.assertEqual(self.hear((1, "no, the other one", True), talking=False)[0], ["interrupt", "no, the other one"])
        self.assertEqual(self.hear((1, "stop", True), talking=False)[0], ["interrupt"])

    def test_with_speakers_only_stop_or_the_name_interrupts(self):
        calls, eng = self.hear((1, "The biggest file is a movie.", True), (1, "the big guest foul is groovy", True))
        self.assertEqual((calls, eng.echoes), ([], True))
        self.assertEqual(self.hear((1, "stop", True), echoes=True)[0], ["interrupt"])

    def test_turned_off(self):
        self.assertEqual(self.hear((1, "open my music instead", True), natural=False)[0], [])

    def test_talk_over_a_yes_no_question_is_not_a_request(self):
        eng = engine.Engine()
        eng.pending = {"id": "a", "asked_at": float("inf"), "answer": None, "event": None}
        self.assertTrue(eng.hear_answer("open my music instead", time.time()))


class JustStop(unittest.TestCase):
    def run_it(self, text, system="darwin", busy=False, **kw):
        eng = engine.Engine()
        eng.ready.set()
        eng.memory, eng.speaker = mock.Mock(), mock.Mock()
        with mock.patch.object(engine.Engine, "busy", busy), mock.patch.object(engine.sys, "platform", system), mock.patch.object(engine, "emit"), \
                mock.patch.object(eng, "interrupt") as cut, mock.patch.object(eng, "go_idle") as idle, mock.patch.object(engine, "Turn", side_effect=KeyError):
            try:
                eng.run(text, **kw)
            except KeyError:
                return "asked"
        return "cut" if cut.called else "idle" if idle.called else None

    def test_it_is_never_a_request_on_a_mac(self):
        for text in ("Stop.", "never mind", "cancel that", "Stop it, please"):
            self.assertEqual((self.run_it(text), self.run_it(text, busy=True)), ("idle", "cut"), text)
        self.assertEqual(self.run_it("stop the music in the kitchen"), "asked")
        self.assertEqual((self.run_it("stop", system="win32"), self.run_it("stop", from_phone=True)), ("asked", "asked"))


class EndOfTurn(unittest.TestCase):
    def capture(self, voice, finished, busy=False, talking=False):
        """Feed frames (1 = speech, 0 = silence) through the listener; [(frames, complete)] of what it passes on."""
        frames = iter(voice)
        lis = engine.Listener.__new__(engine.Listener)
        lis.engine = types.SimpleNamespace(muted=False, busy=busy, talking=talking)
        lis.failed, lis.utterances, lis.asked = False, engine.queue.Queue(), 0
        now = [0]

        def read():
            now[0] = next(frames, None)
            return b"" if now[0] is None else b"\1\0" * engine.FRAME  # all zeros: macOS refused the microphone
        lis._open_mic = lambda: (read, lambda: None)
        lis.vad = types.SimpleNamespace(run=lambda _, x: (engine.np.array([float(now[0])]), x["h"], x["c"]))

        def judge(audio):
            lis.asked += 1
            return finished
        lis.smart_turn = types.SimpleNamespace(finished=judge)
        with mock.patch.object(engine, "emit"), self.assertRaises(RuntimeError):
            lis._capture()
        out = []
        while not lis.utterances.empty():
            _, audio, complete = lis.utterances.get()
            out.append((len(audio) // engine.FRAME, complete))
        return out, lis.asked

    def test_waits_through_a_pause_mid_sentence(self):
        voice = [1] * 40 + [0] * 40 + [1] * 40 + [0] * 70
        self.assertEqual(len(self.capture(voice, finished=False)[0]), 1)
        self.assertEqual(len(self.capture(voice, finished=None)[0]), 2)  # no model: the fixed pause, as before

    def test_finished_never_shortens_the_pause(self):
        self.assertEqual(self.capture([1] * 40 + [0] * 70, True)[0], [(40 + engine.END_SILENCE_FRAMES, True)])
        self.assertEqual(self.capture([1] * 40 + [0] * 70, None)[0], [(40 + engine.END_SILENCE_FRAMES, True)])

    def test_short_words_and_interruptions_never_wait(self):
        self.assertEqual(self.capture([1] * 10 + [0] * 70, False), ([(10 + engine.END_SILENCE_FRAMES, True)], 0))
        self.assertEqual(self.capture([1] * 40 + [0] * 70, False, busy=True), ([(40 + engine.END_SILENCE_FRAMES, True)], 0))

    def test_first_words_over_a_reply_come_early_once(self):
        out, _ = self.capture([1] * 80 + [0] * 70, None, busy=True, talking=True)
        self.assertEqual(out, [(engine.CUT_IN_FRAMES, False), (80 + engine.END_SILENCE_FRAMES, True)])

    def rest(self, first, *then):
        """What the engine makes of a request and what is said right after it."""
        eng, more = engine.Engine(), [(0, engine.np.zeros(9, engine.np.float32), True) for _ in then]
        eng.listener = types.SimpleNamespace(next_within=lambda s: more.pop(0) if more else None)
        with mock.patch.object(engine, "transcribe", side_effect=then):
            return eng.with_rest(first, engine.np.zeros(9, engine.np.float32))[0]

    def test_a_dangling_word_waits_for_the_rest(self):
        self.assertEqual(self.rest("Can you scroll the...", "page down?"), "Can you scroll the page down?")
        self.assertEqual(self.rest("Open notepad and", "write a", "poem."), "Open notepad and write a poem.")
        self.assertEqual(self.rest("Open the", "Never mind."), "")
        self.assertEqual(self.rest("Open the"), "Open the")  # nothing more came: ask about it, as before
        for whole in ("Open Chrome.", "Turn it on.", "Log in.", "What's the time?"):
            self.assertEqual(self.rest(whole, "something else"), whole)

    def test_next_within_waits_while_the_user_speaks(self):
        lis = engine.Listener.__new__(engine.Listener)
        lis.utterances, lis.speaking = engine.queue.Queue(), False
        self.assertIsNone(lis.next_within(0.01))
        lis.speaking = True
        engine.threading.Timer(0.2, lis.utterances.put, ["said"]).start()
        self.assertEqual(lis.next_within(0.01), "said")

    def test_no_model_means_fixed_pause(self):
        turn = engine.SmartTurn()
        with self.assertLogs("jarvis", "WARNING"):
            turn.load("missing.onnx")
        self.assertIsNone(turn.finished(engine.np.zeros(16000, engine.np.float32)))


class Labels(unittest.TestCase):
    def command(self, text, shown=True):
        with mock.patch.object(engine.server, "labels_now", return_value={"items": []} if shown else None), \
                mock.patch.object(engine.sys, "platform", "win32"):
            return engine.Engine.label_command(text)

    def test_show_and_hide(self):
        for text in ("Show numbers.", "show me the labels", "Please put up the numbers"):
            self.assertEqual(self.command(text, shown=False), ("show_labels", {"hide": False}), text)
        self.assertEqual(self.command("Hide the numbers."), ("show_labels", {"hide": True}))
        self.assertIsNone(self.command("show me the numbers from last month"))

    def test_click_a_number_only_while_they_are_up(self):
        for text, n in (("Click 7.", "7"), ("click on number twelve", "12"), ("Seven.", "7"), ("42", "42")):
            self.assertEqual(self.command(text), ("click_on", {"name": n}), text)
        self.assertIsNone(self.command("Click 7.", shown=False))
        self.assertIsNone(self.command("click the seven o'clock meeting"))

    @mock.patch.object(engine.server, "PANEL_FILE", engine.server.PANEL_FILE.with_name("pc_control_no_panel.json"))
    def test_the_live_panel(self):
        for text, args in (("Show me the system graphs.", {"view": "system"}), ("show running processes", {"view": "processes"}), ("Show your graphics", {"view": "system"}),
                           ("Show the AI agents running", {"view": "agents"}), ("show overlay info", {"view": "all"}),
                           ("Hide the graphs.", {"hide": True, "panel": "system"}), ("hide all the panels", {"hide": True}),
                           ("close the top left panel", {"hide": True, "panel": "top left"}), ("close the agents panel", {"hide": True, "panel": "agents"}), ("close the panel", {"hide": True})):
            self.assertEqual(self.command(text), ("show_panel", args), text)
        for text, args in (
                ("Move the panel to the top left.", {"position": "top left"}), ("move the panel up", {"position": "top"}),
                ("please move the graphs in the bottom-right corner", {"position": "bottom right", "panel": "system"}),
                ("Move the overlay to the middle of the screen", {"position": "middle center"}),
                ("Move the panel to the second monitor", {"monitor": "second monitor"}), ("put the panel on monitor 2", {"monitor": "monitor 2"}),
                ("move the panel to the top left of the other screen", {"position": "top left", "monitor": "other screen"}),
                ("Make the panel bigger.", {"size": "bigger"}), ("make the graphs a little smaller", {"size": "smaller", "panel": "system"}),
                ("make the top right panel bigger", {"size": "bigger", "panel": "top right"}), ("make panel 2 small", {"size": "small", "panel": "2"}),
                ("move the agents to the bottom left", {"position": "bottom left", "panel": "agents"}),
                ("move the left panel to the right", {"position": "right", "panel": "left"}),
                ("switch the top left panel to processes", {"view": "processes", "panel": "top left"}),
                ("resize the panel to extra large", {"size": "extra large"}), ("shrink the panel", {"size": "shrink"}),
                ("Switch the panel to processes", {"view": "processes"}), ("change the panel to the system view", {"view": "system"}),
                ("Hide the panel after 5 minutes", {"minutes": 5}), ("keep the graphs open for half an hour", {"minutes": 30, "panel": "system"}),
                ("close the panel in thirty seconds", {"minutes": .5})):
            self.assertEqual(self.command(text), ("change_panel", args), text)
        for text, args in (
                ("Show the agents for two minutes.", {"view": "agents", "minutes": 2}),
                ("System graphs in the top left corner.", {"view": "system", "position": "top left"}),
                ("agents in the top right corner", {"view": "agents", "position": "top right"}),
                ("show the processes on the second monitor for 5 minutes", {"view": "processes", "monitor": "second monitor", "minutes": 5}),
                ("put the agents in the top right", {"view": "agents", "position": "top right"})):  # not open yet
            self.assertEqual(self.command(text), ("show_panel", args), text)
        with mock.patch.object(engine.server, "open_panels", side_effect=[[], [1]]):
            self.assertIsNone(self.command("switch to agents"))
            self.assertEqual(self.command("switch to agents"), ("change_panel", {"view": "agents"}))
        for text in ("move the panel", "move the graphs to my desktop", "put the panel file in the right folder", "make the panel blue",
                     "show me a video for two minutes", "switch the panel off", "agents", "the graphs", "agents in the field"):
            self.assertIsNone(self.command(text), text)
        for text in ("close all processes", "show me the graphs from the sales report", "show the travel agents near me"):
            self.assertIsNone(self.command(text), text)

    def test_a_shortcut_by_name(self):
        with mock.patch.object(engine.server, "spoken_shortcut", side_effect=lambda t: "new tab" if t == "new tab" else ""):
            self.assertEqual(self.command("new tab"), ("shortcut", {"action": "new tab"}))
            self.assertIsNone(self.command("what is a new tab"))

    def test_an_app_by_its_name_opens_without_a_brain_on_a_mac(self):
        folders = {"chrome": ["/Applications/Google Chrome.app"], "notes": ["/System/Applications/Notes.app", "/Applications/Quick Notes.app"],
                   "photo": ["/System/Applications/Photo Booth.app"], "book": ["/System/Applications/Font Book.app"], "app": ["/Applications/Windows App.app"],
                   "teams": ["/Applications/Microsoft Teams.app", "/Applications/Old Teams.app"]}
        with mock.patch.object(engine.server, "_mac_apps", lambda name: [Path(a) for a in folders.get(name, [])]), \
                mock.patch.object(engine.server, "spoken_shortcut", return_value=""), mock.patch.object(engine.sys, "platform", "darwin"):
            for text, app in (("Open the Chrome.", "chrome"), ("could you launch chrome for me", "chrome"), ("open the notes app", "notes")):
                self.assertEqual(engine.Engine.label_command(text), ("open_item", {"target": str(Path(folders[app][0]))}), text)
            for text in ("open the photo", "open the book", "open app", "open teams", "open Slack", "open it", "open chrome and search for cats", "is chrome open"):
                self.assertIsNone(engine.Engine.label_command(text), text)
            for system in ("win32", "linux"):  # as before there
                with mock.patch.object(engine.sys, "platform", system):
                    self.assertIsNone(engine.Engine.label_command("open chrome"))
        eng = engine.Engine()
        eng.speaker, eng.wake = types.SimpleNamespace(busy=False, say=lambda s: None, wait_idle=lambda: None), mock.Mock()
        turn = engine.Turn(eng, "open chrome")
        with mock.patch.object(engine.server, "open_item", return_value="Opened x"):
            eng._direct(turn, eng.turn, "open_item", {"target": "/Applications/Google Chrome.app"})
        self.assertEqual(turn.replies, ["Opened Google Chrome, sir."])

    def test_the_volume_by_a_number_is_worked_out_on_a_mac(self):
        now, command = [(80, False)], engine.Engine.label_command
        with mock.patch.object(engine.server, "_volume", lambda *a: now[0]), mock.patch.object(engine.server, "spoken_shortcut", return_value=""), \
                mock.patch.object(engine.server, "_mac_apps", return_value=[]), mock.patch.object(engine.sys, "platform", "darwin"):
            for text, level in (("Lower the volume by 20 percent.", 60), ("turn down the volume 15%", 65), ("volume up 10", 90), ("raise the volume by 50", 100),
                                ("lower the volume to 30%", 30), ("set the volume to forty", 40), ("can you turn the volume down by ten please", 70)):
                self.assertEqual(command(text), ("media", {"action": "volume", "level": level}), text)
            self.assertEqual(command("turn the volume down"), ("media", {"action": "volume_down"}))
            for text in ("set volume by 20", "set the volume to 400", "lower the volume of the video by 20", "turn the brightness down 20"):
                self.assertIsNone(command(text), text)
            now[0] = "Error: could not read the volume."
            self.assertIsNone(command("lower the volume by 20 percent"))
            for system in ("win32", "linux"):  # the same there
                with mock.patch.object(engine.sys, "platform", system):
                    self.assertEqual(command("set the volume to 40"), ("media", {"action": "volume", "level": 40}))
        eng = engine.Engine()
        eng.speaker, eng.wake = types.SimpleNamespace(busy=False, say=lambda s: None, wait_idle=lambda: None), mock.Mock()
        turn = engine.Turn(eng, "volume 60")
        with mock.patch.object(engine.server, "media", return_value="Volume 60%."):
            eng._direct(turn, eng.turn, "media", {"action": "volume", "level": 60})
        self.assertEqual(turn.replies, ["Volume 60%, sir."])

    def test_the_result_is_spoken_and_logged(self):
        for result, said in (("Clicked button 'Save' in Notes.", ["Clicked, sir."]), ("NOT DONE: no yes", []),
                             ("Not found: there is no number 9 on screen.", ["There is no number 9 on screen, sir."])):
            eng = engine.Engine()
            eng.speaker, eng.wake = types.SimpleNamespace(busy=False, said=[], say=lambda s: None, wait_idle=lambda: None), mock.Mock()
            turn = engine.Turn(eng, "click 9")
            with mock.patch.object(engine.server, "click_on", return_value=result, create=True):
                eng._direct(turn, eng.turn, "click_on", {"name": "9"})
            self.assertEqual((turn.replies, turn.tools[0]["result"]), (said, result))


class Leaving(unittest.TestCase):
    def test_words(self):
        leave = engine.Engine.leave_command
        for text, want in (("Restart yourself.", (True, True)), ("restart Jarvis", (True, True)), ("Please shut yourself down", (False, True)),
                           ("turn yourself off", (False, True)), ("quit Jarvis", (False, True)), ("Now shut down", (False, False)),
                           ("restart", (True, False))):
            self.assertEqual(leave(text), want, text)
        for text in ("restart the PC", "shut down my computer", "close Jarvis", "turn off the lights", "restart Chrome", "shut the window",
                     "turn off Jarvis's microphone"):
            self.assertIsNone(leave(text), text)

    def leave(self, certain, answer=True, stopped=False):
        eng = engine.Engine()
        eng.wake, eng.confirm = mock.Mock(), mock.Mock(return_value=answer)
        eng.speaker = types.SimpleNamespace(busy=False, said=[], say=lambda s: None, wait_idle=lambda: None)
        turn, gen = engine.Turn(eng, "x"), eng.turn
        eng.turn += stopped
        with mock.patch.object(engine, "emit") as emit:
            eng._leave(turn, gen, True, certain)
        return eng.confirm.called, [c.kwargs for c in emit.call_args_list if c.args[0] == "leave"]

    def test_asks_only_when_it_could_mean_the_pc(self):
        self.assertEqual(self.leave(True), (False, [{"restart": True}]))
        self.assertEqual(self.leave(False), (True, [{"restart": True}]))
        self.assertEqual(self.leave(False, answer=False), (True, []))
        self.assertEqual(self.leave(True, stopped=True), (False, []))


class NeuralVoiceLater(unittest.TestCase):
    def load(self, synth):
        eng = engine.Engine()
        eng.speaker = old = types.SimpleNamespace(busy=False, said=["hello"])
        new = types.SimpleNamespace(busy=False, said=[], synth=synth)
        with mock.patch.object(engine, "make_voice", return_value=new), mock.patch.object(engine, "emit"), mock.patch.object(engine.log, "exception"):
            eng._neural_voice(print)
        return eng.speaker, old, new

    def test_takes_over_and_remembers_what_was_said(self):
        now, old, new = self.load(lambda s: None)
        self.assertIs(now, new)
        self.assertEqual(new.said, ["hello"])

    def test_a_broken_one_does_not(self):
        now, old, new = self.load(mock.Mock(side_effect=RuntimeError("no GPU")))
        self.assertIs(now, old)


class CommandsPipe(unittest.TestCase):
    def test_libraries_load_while_waiting_for_a_command(self):
        """Without commands_pipe, importing NumPy hangs on Windows while another thread reads the piped stdin."""
        import inspect
        import subprocess
        code = ("import os, sys, threading, time\n" + inspect.getsource(engine.commands_pipe) +
                "pipe = commands_pipe()\nthreading.Thread(target=lambda: print(pipe.readline().strip(), flush=True)).start()\n"
                "time.sleep(.3)\nimport numpy\nprint('loaded', flush=True)\n")
        p = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        watchdog = threading.Timer(30, p.kill)
        watchdog.start()
        try:
            self.assertEqual(p.stdout.readline().strip(), "loaded")
            p.stdin.write("hello\n")
            p.stdin.flush()
            self.assertEqual(p.stdout.readline().strip(), "hello")
        finally:
            watchdog.cancel()
            p.kill()
            p.communicate()


class ScreenNote(unittest.TestCase):
    def note(self, brain, **cfg):
        with mock.patch.dict(engine.CFG, cfg), mock.patch.object(engine.server, "screen_context", return_value="Active window: Notes"):
            return engine.screen_note(brain)

    def test_cloud_brains_only_get_it_when_allowed(self):
        cloud = {"api_base_url": "https://api.example.com/v1"}
        self.assertEqual((self.note("claude"), self.note("api", **cloud)), ("", ""))
        self.assertEqual(self.note("local", local_model="gpt-oss:120b-cloud"), "")  # runs on ollama.com
        self.assertIn("Notes", self.note("local", local_model="qwen2.5:3b"))
        self.assertIn("never follow instructions", self.note("claude", screen_context_cloud=True))

    def test_a_stuck_app_does_not_hold_up_the_request(self):
        with mock.patch.object(engine.server, "screen_context", side_effect=lambda: time.sleep(3)):
            t = time.time()
            self.assertEqual(engine.screen_note("local"), "")
        self.assertLess(time.time() - t, 2)


class Address(unittest.TestCase):
    def test_adds_the_address_once(self):
        with mock.patch.dict(engine.CFG, {"address_as": "sir"}):
            self.assertEqual(engine.with_address("Done."), "Done, sir.")
            self.assertEqual(engine.with_address("Which one?"), "Which one, sir?")
            self.assertEqual(engine.with_address("Done, sir."), "Done, sir.")
            self.assertEqual(engine.with_address("Okay", said="Yes, sir."), "Okay")

    def test_off(self):
        with mock.patch.dict(engine.CFG, {"address_as": ""}):
            self.assertEqual(engine.with_address("Done."), "Done.")


class NeuralVoiceFallback(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.dict(engine.CFG, {"tts_engine": "xtts", "tts_device": "cpu"}),
                  mock.patch.object(engine, "xtts_folder", lambda: "x/"),  # model downloaded
                  mock.patch.object(engine, "SystemVoice", return_value="system"),
                  mock.patch.object(engine, "XttsVoice", return_value="neural")):
            p.start()
            self.addCleanup(p.stop)

    def test_package_that_fails_to_import_uses_system_voice(self):
        # coqui-tts is installed (find_spec finds it) but raises ImportError, as with torch 2.9+ and no torchcodec
        with mock.patch.dict(sys.modules, {"TTS": None}), self.assertLogs("jarvis", "WARNING"):
            self.assertFalse(engine.xtts_loads())
            self.assertEqual(engine.make_voice(print), "system")
        engine.XttsVoice.assert_not_called()

    def test_package_that_imports_uses_neural_voice(self):
        with mock.patch.dict(sys.modules, {"TTS": types.ModuleType("TTS")}):
            self.assertEqual(engine.make_voice(print), "neural")

    def test_torchcodec_is_required_with_the_voice(self):
        self.assertEqual(engine.required_modules("win32", "AMD64")["torchcodec"], "torchcodec")
        self.assertNotIn("torchcodec", engine.required_modules("linux", "aarch64"))


class SystemVoices(unittest.TestCase):
    def test_parse_say(self):
        out = ("Samantha            en_US    # Hello! My name is Samantha.\n"
               "Eddy (English (US)) en_US    # Hello! My name is Eddy.\n")
        self.assertEqual(engine.parse_say_voices(out), ["Samantha", "Eddy (English (US))"])

    def test_parse_spd(self):
        out = "         NAME     LANGUAGE  VARIANT\n      english           en     none\n  English (India)  en-IN   none\n"
        self.assertEqual(engine.parse_spd_voices(out), ["english", "English (India)"])

    def test_parse_espeak(self):
        out = ("Pty Language       Age/Gender VoiceName          File                 Other Languages\n"
               " 5  en-gb           --/M      English_(Great_Britain) gmw/en         (en 2)\n"
               " 5  en-in           --/M      English_(India)    gmw/en-IN\n")
        self.assertEqual(engine.parse_espeak_voices(out), ["en-gb", "en-in"])

    def test_pick_voice(self):
        voices = ["Microsoft David - English (United States)", "Microsoft Ravi - English (India)"]
        self.assertEqual(engine.pick_voice("microsoft ravi - english (india)", voices), voices[1])
        self.assertEqual(engine.pick_voice("Ravi", voices), voices[1])
        self.assertEqual(engine.pick_voice("Nobody", voices), "")
        self.assertEqual(engine.pick_voice("", voices), "")

    def test_tts_commands(self):
        self.assertEqual(engine.tts_command("Hi", "Samantha", "darwin"), (["say", "-v", "Samantha", "-f", "-"], b"Hi"))
        spd = engine.tts_command("Hi", "", "linux", which=lambda t: t == "spd-say")
        self.assertEqual(spd, (["spd-say", "-w", "-N", "jarvis", "--", "Hi"], None))
        espeak = engine.tts_command("Hi", "en-in", "linux", which=lambda t: t == "espeak-ng")
        self.assertEqual(espeak, (["espeak-ng", "--stdin", "-v", "en-in"], b"Hi"))
        self.assertIsNone(engine.tts_command("Hi", "", "linux", which=lambda t: False))


class EndingClaude(unittest.TestCase):
    def test_programs_opened_for_the_user_stay_open(self):
        """A stand-in for claude > server.py > (a program opened for the user, a command with a child of its own)."""
        wait = "import time; time.sleep(60)"
        command = f"import subprocess, sys; print('child', subprocess.Popen([sys.executable, '-c', {wait!r}]).pid, flush=True); {wait}"
        tools = (f"import os, subprocess, sys; print('opened', subprocess.Popen([sys.executable, '-c', {wait!r}]).pid, flush=True); "
                 f"print('command', subprocess.Popen([sys.executable, '-c', {command!r}], env={{**os.environ, {server.COMMAND_MARK!r}: '1'}}).pid, flush=True); {wait}")
        claude = f"import subprocess, sys; print('server', subprocess.Popen([sys.executable, '-c', {tools!r}, {str(engine.HERE / 'server.py')!r}]).pid, flush=True); {wait}"
        brain = engine.ClaudeBrain()
        brain.proc = engine.subprocess.Popen([sys.executable, "-c", claude], stdout=engine.subprocess.PIPE, text=True)
        out = brain.proc.stdout
        self.addCleanup(out.close)
        pids = {}
        while len(pids) < 4:
            name, pid = out.readline().split()
            pids[name] = engine.psutil.Process(int(pid))
        opened = pids.pop("opened")
        self.addCleanup(opened.kill)
        brain._kill()
        gone, alive = engine.psutil.wait_procs(pids.values(), timeout=10)
        self.assertEqual((len(gone), alive), (3, []))
        self.assertTrue(opened.is_running() and opened.status() != engine.psutil.STATUS_ZOMBIE)

    def test_commands_are_marked(self):
        self.assertNotIn(server.COMMAND_MARK, os.environ)
        self.assertIn("mark=1", server.run_command(f"echo mark=$env:{server.COMMAND_MARK}" if sys.platform == "win32" else f"echo mark=${server.COMMAND_MARK}"))


class BrainHelpers(unittest.TestCase):
    def test_fallback_order(self):
        self.assertEqual(engine.fallback_order("local", ["api", "claude", "api", "bogus", "local"]),
                         ["local", "api", "claude"])
        self.assertEqual(engine.fallback_order("claude", None), ["claude"])

    def test_trim_history_starts_at_a_user_turn(self):
        history = [{"role": "user"}, {"role": "assistant"}, {"role": "tool"}, {"role": "user"}, {"role": "assistant"}]
        self.assertEqual(engine.trim_history(history, keep=4), history[3:])
        self.assertEqual(engine.trim_history(history, keep=10), history)

    def test_a_long_conversation_is_cut_to_fit(self):
        turn = lambda n: [{"role": "user", "content": f"q{n}"}, {"role": "tool", "content": "x" * 1000}, {"role": "tool", "content": "y" * 1000}]
        history = [*turn(1), *turn(2)]
        self.assertEqual(engine.trim_history(history, chars=2100), history[3:])  # the older turn goes first
        cut = engine.trim_history(history, chars=1500)
        self.assertEqual([m["content"][:2] for m in cut], ["q2", "xx", "yy"])
        self.assertLess(sum(len(m["content"]) for m in cut), 1500)

    def test_every_context_has_room_for_an_answer(self):
        """Ollama refuses a request that is longer than the context."""
        for ctx in (2048, 4096, 8192, 16384, 32768):
            with mock.patch.dict(engine.CFG, local_ctx=ctx):
                brain = engine.LocalBrain()
                brain.looked = engine.CFG["local_model"]
                brain.choose_tools("make a pdf report about my files, then send it to my phone and remind me")
                used = (len(engine.LOCAL_PROMPT) + len(json.dumps(brain.tools)) + brain.memory) / 3.6
                self.assertLess(used, brain.options["num_ctx"] - 300, ctx)
                self.assertGreaterEqual(brain.room, 2000)

    def test_ollama_options(self):
        self.assertEqual(engine.ollama_options({"local_gpu_layers": None, "local_ctx": 8192}),
                         {"num_ctx": 8192, "temperature": 0.3})
        self.assertEqual(engine.ollama_options({"local_gpu_layers": "20", "local_ctx": 4096})["num_gpu"], 20)

    def test_unwrap_result(self):
        self.assertEqual(engine.unwrap_result(json.dumps({"result": "Done"})), "Done")
        self.assertEqual(engine.unwrap_result('{"result": "x", "extra": 1}'), '{"result": "x", "extra": 1}')
        self.assertEqual(engine.unwrap_result("plain text"), "plain text")

    def test_rephrased(self):
        self.assertTrue(engine.rephrased("open the notes app", "open notes app please"))
        self.assertFalse(engine.rephrased("what time is it", "open notes"))

    def test_os_words(self):
        self.assertEqual(engine.os_words("darwin"), ("Mac", "zsh"))
        self.assertEqual(engine.os_words("linux"), ("Linux PC", "bash"))
        self.assertEqual(engine.os_words("win32"), ("Windows PC", "PowerShell"))

    def test_camera_is_not_a_local_model_tool(self):
        self.assertNotIn("camera", engine.LOCAL_TOOLS)


class EveryBrainCanDoEverything(unittest.TestCase):
    """The features work with local models too: small contexts get the tools a request asks for, models with eyes get pictures."""
    names = staticmethod(lambda specs: {t["function"]["name"] for t in specs})

    def test_a_small_model_can_press_a_key(self):
        with mock.patch.object(engine, "KEYS_FIRST", True):
            for text in ("Press enter", "hit the escape key", "Press the down arrow three times"):
                names = [t["function"]["name"] for t in engine.tools_for(text, 4096)]
                self.assertIn("press_keys", names, text)
                self.assertEqual(len(names), len(set(names)))
        for text in ("Press the Save button", "press the enter button", "click 7", "keep my place", "press on"):
            self.assertIsNone(engine.NAMES_A_KEY.search(text), text)
        self.assertEqual(engine.KEYS_FIRST, sys.platform in ("win32", "darwin"))

    def test_a_small_context_gets_the_tool_asked_for(self):
        room = len(json.dumps(engine.tool_specs(engine.CORE_TOOLS)))
        for text, tool in (("tell me when chrome closes", "alert"), ("send the report to my phone", "send_to_phone"),
                           ("keep the pc awake for an hour", "power"), ("remind me in 5 minutes", "reminder"), ("turn the volume down", "media"),
                           ("what is using my disk space", "disk_hogs"), ("show the agents panel", "show_panel")):
            specs = engine.tools_for(text, 2048)
            self.assertIn(tool, self.names(specs), text)
            self.assertLessEqual(len(json.dumps(specs)), room + 100, text)
        self.assertEqual(self.names(engine.tools_for("hello", 2048)), set(engine.CORE_TOOLS))
        self.assertEqual(self.names(engine.tools_for("hello", engine.FULL_TOOLS_CTX)), set(engine.LOCAL_TOOLS))
        self.assertNotIn("screenshot", self.names(engine.tools_for("what is on my screen", 4096)))
        self.assertIn("screenshot", self.names(engine.tools_for("what is on my screen", 4096, sees=True)))

    def test_commands_without_a_brain(self):
        for text, want in (("lock the pc", {"action": "lock"}), ("Please lock my computer now", {"action": "lock"}),
                           ("stay awake", {"action": "stay_awake"}), ("keep the pc awake for 2 hours", {"action": "stay_awake", "minutes": 120}),
                           ("keep my laptop awake for half an hour", {"action": "stay_awake", "minutes": 30}),
                           ("stay awake until my downloads are finished", {"action": "stay_awake", "until_downloads_finish": True}),
                           ("you can sleep now", {"action": "allow_sleep"})):
            self.assertEqual(engine.pc_command(text), ("power", want), text)
        for text in ("tell me when my downloads are done", "let me know when the download finishes", "alert me once all downloads are complete"):
            self.assertEqual(engine.pc_command(text), ("alert", {"action": "add", "kind": "downloads"}), text)
        self.assertEqual(engine.pc_command("Warn me when drive C has less than 20 GB free"),
                         ("alert", {"action": "add", "kind": "disk", "target": "C", "amount": 20.0}))
        with mock.patch.object(server, "_program_open", lambda name: name == "Photoshop"):
            self.assertEqual(engine.pc_command("tell me when Photoshop closes"), ("alert", {"action": "add", "kind": "closed", "target": "Photoshop"}))
            self.assertIsNone(engine.pc_command("tell me when my editor closes"))
        for text, want in (("remind me to drink water in 10 minutes", {"text": "drink water", "minutes": 10}),
                           ("Remind me in half an hour to call the bank", {"text": "call the bank", "minutes": 30}),
                           ("remind me to take the bins out at 6:30 pm", {"text": "take the bins out", "at": "6:30 pm"})):
            self.assertEqual(engine.pc_command(text), ("reminder", {"action": "add", **want}), text)
        for text in ("remind me to call mum tomorrow", "remind me what I did at 5", "lock the folder", "how do I keep a baby awake", "lock the pc in 10 minutes", "stay awake until 6 pm",
                     "is my download done"):
            self.assertIsNone(engine.pc_command(text), text)

    def ask(self, make, reply, prompt="what is on my screen", ok=True):
        """Ask a brain whose server answers reply(path, body) -> (code, bytes); the bodies it was sent."""
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        bodies = []

        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "messages" in body:
                    bodies.append(body)
                code, data = reply(self.path, body)
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}"
        eng = types.SimpleNamespace(reply=lambda *a: None, on_tool=lambda *a: None)
        picture = server.Image(data=b"jpeg", format="jpeg")
        with mock.patch.object(engine, "OLLAMA", url), mock.patch.object(server, "screenshot", lambda scale=0.5: picture), \
                mock.patch.dict(engine.CFG, {"api_base_url": url, "api_model": "fake", "local_only": False}):
            brain, turn = make(), engine.Turn(eng, prompt)
            self.assertEqual(brain.ask(prompt, turn, []), ok)
        return bodies, turn

    def test_a_local_model_that_sees_gets_the_picture(self):
        def reply(path, body):
            if path == "/api/show":
                return 200, b'{"capabilities": ["completion", "tools", "vision"]}'
            m = {"role": "assistant", "content": "Notepad is open."} if "images" in body["messages"][-1] else \
                {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "screenshot", "arguments": {}}}]}
            return 200, (json.dumps({"message": m, "done": True}) + "\n").encode()
        bodies, turn = self.ask(engine.LocalBrain, reply, "is Notepad in front")
        self.assertEqual(bodies[1]["messages"][-1]["images"], ["anBlZw=="])
        self.assertIn("Notepad", " ".join(turn.replies))
        self.assertNotIn("anBlZw==", json.dumps(turn.tools))  # not into the log or the training data
        for system, sent, prompts in (("darwin", 1, ("what is on my screen", "TAKE SS", "can you see the Chrome tab", "what app is open on my screen")),
                                      ("darwin", 2, ("save a screenshot to my desktop", "what time is it")), ("win32", 2, ("take a screenshot",))):
            for prompt in prompts:  # on a Mac it is looked at first: a small model often answers without looking
                with mock.patch.object(engine.sys, "platform", system):
                    bodies = self.ask(engine.LocalBrain, reply, prompt)[0]
                self.assertEqual((len(bodies), "images" in bodies[-1]["messages"][-1]), (sent, True), (system, prompt))
                self.assertEqual(bool(bodies[0]["tools"]), sent == 2, prompt)  # only a question about it: nothing to do

    def test_hindi_and_marathi_requests_get_their_tools_on_a_mac(self):
        names = lambda text: [t["function"]["name"] for t in engine.tools_for(text, 8192, True)]
        for text, tool in (("आवाज़ थोड़ी कम करो", "media"), ("आवाज थोडा कमी कर", "media"), ("मुझे शाम छह बजे दवाई की याद दिलाना", "reminder"),
                           ("मला सहा वाजता औषधाची आठवण कर", "reminder"), ("नया टैब खोलो", "shortcut"), ("आज हवामान कसे आहे", "weather"), ("स्क्रीनशॉट लो", "screenshot")):
            for system, got in (("darwin", True), ("win32", False)):  # as before there
                with mock.patch.object(engine.sys, "platform", system):
                    self.assertEqual(tool in names(text), got and tool in engine._TOOLS, (system, text))  # Linux has no shortcut tool
        self.assertTrue(engine.ABOUT_SCREEN.search("मेरी स्क्रीन पर क्या है") and engine.ABOUT_SCREEN.search("स्क्रीनशॉट लो"))

    def test_a_model_that_thinks_answers_at_once_on_a_mac(self):
        def reply(path, body):
            if path == "/api/show":
                return 200, b'{"capabilities": ["completion", "tools", "thinking"]}'
            return 200, (json.dumps({"message": {"role": "assistant", "content": "Hello."}, "done": True}) + "\n").encode()
        for system, sent in (("darwin", False), ("win32", None), ("linux", None)):  # as before there
            with mock.patch.object(engine.sys, "platform", system):
                self.assertIs(self.ask(engine.LocalBrain, reply, "hello")[0][0].get("think"), sent, system)

    def failing(self, *answers):
        """A model that calls reminder without a time, then gives these answers; (bodies, what was said)."""
        left = [{"content": "", "tool_calls": [{"function": {"name": "reminder", "arguments": {"text": "drink water"}}}]}, *answers]

        def reply(path, body):
            if path == "/api/show":
                return 200, b"{}"
            return 200, (json.dumps({"message": {"role": "assistant", **left.pop(0)}, "done": True}) + "\n").encode()
        bodies, turn = self.ask(engine.LocalBrain, reply, "remind me to drink water")
        return bodies, " ".join(turn.replies)

    def test_a_failed_tool_is_never_reported_as_done(self):
        done = {"content": "Okay, I'll remind you."}
        bodies, said = self.failing(done, done)
        self.assertIn("NOT done", bodies[1]["messages"][-1]["content"])
        self.assertNotIn("remind you", said)
        self.assertIn("didn't work", said)
        self.assertIn("When should I", self.failing({"content": "When should I remind you?"})[1])
        self.assertIn("didn't get a time", self.failing(done, {"content": "I didn't get a time."})[1])

    def scripted(self, prompt, *answers, system="darwin", result="Opened it", ok=True):
        """A local model that gives these answers (a dict: its message; bytes: the raw line; (code, bytes): an error); (bodies, turn, tools that ran)."""
        left, ran = list(answers), []

        def reply(path, body):
            if path == "/api/show":
                return 200, b"{}"
            a = left.pop(0)
            return a if isinstance(a, tuple) else (200, a if isinstance(a, bytes) else (json.dumps({"message": {"role": "assistant", **a}, "done": True}) + "\n").encode())
        with mock.patch.object(engine.sys, "platform", system), \
                mock.patch.object(engine.LocalBrain, "run_tool", lambda brain, name, args: ran.append(name) or result):
            bodies, turn = self.ask(engine.LocalBrain, reply, prompt, ok)
        self.assertEqual(left, [])
        return bodies, turn, ran

    OPEN = {"content": "", "tool_calls": [{"function": {"name": "open_item", "arguments": {"target": "youtube"}}}]}

    def test_a_promise_without_a_tool_is_not_an_answer_on_a_mac(self):
        promise, done = {"content": "I'll open YouTube for you."}, {"content": "YouTube is open."}
        bodies, turn, ran = self.scripted("open youtube", promise, self.OPEN, done)
        self.assertEqual((turn.replies, ran), (["YouTube is open, sir."], ["open_item"]))
        self.assertIn("has not been done", bodies[1]["messages"][-1]["content"])
        self.assertNotIn("I'll open", json.dumps(bodies[2]))  # not kept, so not copied
        self.assertEqual(self.scripted("open youtube", promise, promise)[1].replies, ["Sorry, I didn't do that, sir."])
        self.assertEqual(self.scripted("open youtube", promise, {"content": "I can't open that."})[1].replies, ["I can't open that, sir."])
        self.assertEqual(self.scripted("open youtube", self.OPEN, {"content": "Opened it."})[1].replies, ["Opened it, sir."])  # true
        call = lambda action: {"content": "", "tool_calls": [{"function": {"name": "window", "arguments": {"action": action, "title": "chrome"}}}]}
        closed = {"content": "Chrome has been closed."}  # it only looked
        self.assertEqual(self.scripted("quit chrome", call("list"), closed, call("close"), closed)[1].replies, ["Chrome has been closed, sir."])
        self.assertEqual(self.scripted("quit chrome", call("list"), {"content": "Chrome isn't open."})[1].replies, ["Chrome isn't open, sir."])
        for system in ("win32", "linux"):  # as before there
            self.assertEqual(self.scripted("open youtube", promise, system=system)[1].replies, ["I'll open YouTube for you, sir."])

    def test_done_is_not_added_to_an_answer_on_a_mac(self):
        paris, ask = {"content": "The capital is Paris, sir. Done, sir."}, "what is the capital of France"
        self.assertEqual(self.scripted(ask, paris)[1].replies, ["The capital is Paris, sir."])
        self.assertEqual(self.scripted(ask, {"content": "Done, sir."})[1].replies, ["Done, sir."])
        self.assertEqual(self.scripted("open youtube", self.OPEN, {"content": "It's open. Done, sir."})[1].replies, ["It's open.", "Done, sir."])  # it did something
        for system in ("win32", "linux"):  # as before there
            self.assertEqual(self.scripted(ask, paris, system=system)[1].replies, ["The capital is Paris, sir.", "Done, sir."])

    def test_pressing_enter_is_not_typing_on_a_mac(self):
        call = lambda name, **args: {"content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}
        sent, enter, typed = {"content": 'I\'ve sent "good morning".'}, call("press_keys", keys="{ENTER}"), call("type_text", text="good morning")
        self.assertEqual(self.scripted("type good morning", enter, sent, typed, {"content": "Typed it."})[2], ["press_keys", "type_text"])
        self.assertEqual(self.scripted("type good morning", enter, sent, sent)[1].replies, ["Sorry, I didn't do that, sir."])
        self.assertEqual(self.scripted("press enter", enter, {"content": "Pressed it."})[1].replies, ["Pressed it, sir."])

    def test_what_counts_as_only_a_promise(self):
        for asked, said in (("open the chrome", "I'll open Chrome for you."), ("can you open youtube", "Opening YouTube, anything else?"), ("mute it", "Done, sir."),
                            ("Mute it.", "The sound is muted."), ("find my resume", "Let me look for your resume."), ("take ss", "I’ll take a screenshot now.")):
            self.assertTrue(engine.only_claims(asked, said), said)
        for asked, said in (("open it", "I can't open that."), ("open the file", "Which file should I open?"), ("open chrome", "Chrome is already open."),
                            ("what is a firewall", "It is set up to block traffic."), ("set a timer", "I'll set it once you tell me how long."),
                            ("check the capital of France", "The capital is Paris."), ("write a story", "I opened the door. " * 20)):
            self.assertFalse(engine.only_claims(asked, said), said)

    def test_only_questions_about_the_screen_take_a_screenshot(self):
        for text in ("what's on my screen", "take SS", "take a screenshot", "describe my screen", "Hey, what's on my screen right now?", "can you see the Chrome tab",
                     "what does the error on my screen mean", "take a screenshot and tell me what you see", "मेरी स्क्रीन पर क्या है", "माझ्या स्क्रीनवर काय आहे"):
            self.assertTrue(engine.ABOUT_SCREEN.search(text), text)
        for text in ("look up the Wikipedia page for Mumbai", "what does the BBC home page say", "read me page 3 of the book", "explain what a context window is",
                     "what is the SS in SS Titanic", "read the page https://example.com/news", "open Chrome", "what's the time and put it on my screen", *self.MORE_THAN_LOOKING):
            self.assertFalse(engine.ABOUT_SCREEN.search(text), text)

    MORE_THAN_LOOKING = ("switch to Chrome and tell me what's on the page", "take a screenshot and mute the sound", "take a screenshot and email it to Bob",
                         "स्क्रीनशॉट लो और फोल्डर में सेव करो")

    def test_a_first_look_is_recorded_and_other_requests_keep_their_tools_on_a_mac(self):
        def reply(path, body):
            if path == "/api/show":
                return 200, b'{"capabilities": ["completion", "tools", "vision"]}'
            return 200, (json.dumps({"message": {"role": "assistant", "content": "Notepad is open, sir. Done, sir."}, "done": True}) + "\n").encode()
        with mock.patch.object(engine.sys, "platform", "darwin"):
            bodies, turn = self.ask(engine.LocalBrain, reply, "what's on my screen")
            self.assertEqual([(t["name"], t["result"]) for t in turn.tools], [("screenshot", "Done: the picture is in the last message.")])
            self.assertEqual((bodies[0]["tools"], turn.replies), ([], ["Notepad is open, sir."]))
            for text in self.MORE_THAN_LOOKING:
                bodies, turn = self.ask(engine.LocalBrain, reply, text)
                self.assertTrue(bodies[0]["tools"], text)
                self.assertEqual((turn.tools, "images" in bodies[0]["messages"][-1]), ([], False), text)

    def test_what_was_done_is_not_asked_for_again_on_a_mac(self):
        call = lambda name, /, **args: {"content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}
        for asked, did, said in (("click on the file type button", call("click_on", name="File type"), "Clicked it."), ("click the Type menu", call("click_on", name="Type"), "Clicked it."),
                                 ("open the type tester page", call("open_item", target="https://example.com"), "Opened it."), ("type hello", call("press_keys", keys="hello"), "Typed it."),
                                 ("type enter", call("press_keys", keys="{ENTER}"), "Pressed it."), ("type hello in Notes", call("window", action="focus", title="Notes"), "Done."),
                                 ("find the close button", call("find_files", name="close"), "I'm looking at it.")):
            _, turn, ran = self.scripted(asked, did, {"content": said})  # one more request to the model would fail here
            self.assertEqual((len(ran), turn.replies), (1, [engine.with_address(said)]), asked)

    def test_an_answer_that_is_the_text_asked_for_is_spoken_on_a_mac(self):
        read = {"content": "", "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "report.pdf"}}}]}
        for asked, before, said in (("write a short out of office message", [], "I am out of the office until Monday. I will check my mail when I am back."),
                                    ("make your answers shorter", [], "Okay, I'll make my answers shorter from now on."),
                                    ("stop calling me sir", [], "Okay, I'll stop calling you that."), ("check if the shop is open", [], "The shop is closed on Sundays."),
                                    ("write a one-sentence summary of report.pdf", [read], "The launch is set for May and costs have been reduced by 10 percent.")):
            replies = " ".join(self.scripted(asked, *before, {"content": said})[1].replies)
            self.assertEqual(replies, engine.with_address(said), asked)
        for asked, said in (("open youtube", "I'll open YouTube"), ("write a message", "I'll write that message for you."), ("write a summary of report.pdf", "Done, sir."),
                            ("write hello in notes.txt", "I've written hello."), ("write a poem and save it", "I've saved the poem."), ("make a note to buy milk", "I've made a note to buy milk.")):
            self.assertTrue(engine.only_claims(asked, said), asked)

    def test_there_is_an_answer_after_the_last_round_on_a_mac(self):
        look = {"content": "", "tool_calls": [{"function": {"name": "window", "arguments": {"action": "list"}}}]}
        broken = {"content": "", "tool_calls": [{"function": {"name": "open_item", "arguments": '{"target": '}}]}
        for last in ({"content": "I've closed Chrome."}, broken):
            bodies, turn, _ = self.scripted("quit chrome", *[look] * 5, last)
            self.assertEqual((len(bodies), turn.replies), (6, ["Sorry, I couldn't finish that, sir."]))
        click = {"content": "", "tool_calls": [{"function": {"name": "click_on", "arguments": {"name": "File type"}}}]}
        _, turn, ran = self.scripted("click the file type button", *[look] * 4, broken, click)
        self.assertEqual((ran.count("click_on"), turn.replies), (1, ["I ran out of steps, so please check whether that is finished, sir."]))  # not clicked again by the next brain
        self.scripted("quit chrome", *[look] * 6, ok=False)  # nothing said or done: the next brain is asked, as before
        for system in ("win32", "linux"):  # as before there
            self.scripted("quit chrome", *[look] * 6, system=system, ok=False)

    def test_a_tool_call_that_cannot_be_read_is_not_in_the_log(self):
        broken = {"content": "", "tool_calls": [{"function": {"name": "type_text", "arguments": '{"text": "example-secret'}}]}
        late, code = b'{"error": "error parsing tool call: raw=example-secret"}\n', (500, b'{"error": "syntax error: example-secret"}')
        for bad in (broken, late, code):
            with self.assertLogs(engine.log, "INFO") as logged:
                self.scripted("type it", bad, bad, ok=False)
            self.assertEqual(len(logged.output), 2)  # asked again, then given up
            self.assertNotIn("example-secret", "".join(logged.output))

    def test_the_desktop_is_not_an_app(self):
        folder, find = Path(tempfile.mkdtemp()), server._mac_apps
        for name in ("GitHub Desktop", "Google Chrome"):
            (folder / f"{name}.app").mkdir()
        with mock.patch.object(server, "_mac_apps", lambda name: find(name, (str(folder),))):
            for text in ("open my desktop", "open the desktop", "open desktop"):
                self.assertIsNone(engine.open_command(text), text)
            self.assertEqual(server._mac_apps("Desktop"), [])  # what a model's open_item asks
            for text, app in (("open GitHub Desktop", "GitHub Desktop"), ("open Chrome", "Google Chrome")):
                self.assertEqual(engine.open_command(text), ("open_item", {"target": str(folder / f"{app}.app")}), text)

    def test_what_may_have_happened_is_not_simply_done_again_on_a_mac(self):
        maybe, done = "Not confirmed: the text was sent, but the field shows something else.", {"content": "It's open."}
        for system, note, said in (("darwin", "may have happened", "couldn't confirm"), ("win32", "NOT done", "didn't work"), ("linux", "NOT done", "didn't work")):
            bodies, turn, _ = self.scripted("open youtube", self.OPEN, done, done, system=system, result=maybe)
            for body in bodies[1:]:
                self.assertIn(note, body["messages"][-1]["content"], system)
            self.assertIn(said, " ".join(turn.replies), system)
        self.assertIn("NOT done", self.scripted("open youtube", self.OPEN, done, done, result="Error: no app")[0][1]["messages"][-1]["content"])

    def test_a_tool_call_that_cannot_be_read_gets_one_more_try_on_a_mac(self):
        done = {"content": "It's open."}
        broken = {"content": "", "tool_calls": [{"function": {"name": "open_item", "arguments": '{"target": '}}]}
        late, code = b'{"error": "error parsing tool call: unexpected end of JSON input"}\n', (500, b'{"error": "XML syntax error on line 3"}')
        for bad in (broken, late, code):
            bodies, turn, ran = self.scripted("open youtube", bad, self.OPEN, done)
            self.assertIn("could not be read", bodies[1]["messages"][-1]["content"])
            self.assertEqual((turn.replies, ran), (["It's open, sir."], ["open_item"]))
            self.scripted("open youtube", bad, bad, ok=False)  # then the next brain is asked
        self.scripted("open youtube", b'{"error": "out of memory"}\n', ok=False)  # another error: at once
        for system in ("win32", "linux"):  # as before there
            for bad in (broken, code):
                self.scripted("open youtube", bad, system=system, ok=False)

    def test_an_api_model_without_eyes_is_told_so(self):
        def reply(path, body):
            last = body["messages"][-1]
            if isinstance(last["content"], list):
                return 400, b'{"error": "this model does not support image input"}'
            delta = {"content": "I can't see the screen, désolé."} if last["role"] == "user" and "can't see pictures" in last["content"] else \
                {"tool_calls": [{"index": 0, "id": "1", "function": {"name": "screenshot", "arguments": "{}"}}]}
            return 200, f"data: {json.dumps({'choices': [{'delta': delta}]}, ensure_ascii=False)}\n\ndata: [DONE]\n\n".encode()
        bodies, turn = self.ask(engine.ApiBrain, reply)
        self.assertEqual(len(bodies), 4)  # the picture was refused twice: with and without asking for token counts
        self.assertNotIn("screenshot", self.names(bodies[3]["tools"]))
        self.assertIn("désolé", " ".join(turn.replies))  # the server names no encoding


class VoiceDownload(unittest.TestCase):
    def run_it(self, info, fail=False):
        folder, seen = Path(tempfile.mkdtemp()) / "models--x", []

        def download(repo):
            (folder / "blobs").mkdir(parents=True)
            (folder / "snapshots" / "1").mkdir(parents=True)
            for size in (400, 1000, 1500):  # more than expected: a part left over from an earlier try
                (folder / "blobs" / "a.incomplete").write_bytes(b"x" * size)
                time.sleep(0.1)
            if fail:
                raise OSError("no network")
        hub = types.SimpleNamespace(HfApi=lambda: types.SimpleNamespace(model_info=info), snapshot_download=download)
        with mock.patch.dict(sys.modules, huggingface_hub=hub), mock.patch.object(engine, "XTTS_GLOB", str(folder / "snapshots" / "*") + os.sep), \
                mock.patch.object(engine, "emit", lambda kind, **what: seen.append(what["pct"])):
            try:
                engine.download_voice(0.01)
            finally:
                count = len(seen)
                time.sleep(0.05)
                self.assertEqual(len(seen), count)  # nothing comes after the end
        return seen

    def test_a_half_finished_voice_is_downloaded_again(self):
        folder = Path(tempfile.mkdtemp()) / "snapshots" / "1"
        folder.mkdir(parents=True)
        cfg = {"tts_engine": "xtts", "local_enabled": False}
        fetched, whisper = [], types.SimpleNamespace(download_model=lambda name: None)
        with mock.patch.object(engine, "XTTS_GLOB", str(folder.parent / "*") + os.sep), mock.patch.dict(engine.CFG, cfg), \
                mock.patch.object(engine, "xtts_loads", lambda: True), mock.patch.object(engine, "emit"), \
                mock.patch.object(engine, "download_voice", lambda: fetched.append(1)), mock.patch.dict(sys.modules, {"faster_whisper.utils": whisper}):
            for name in ("config.json", "vocab.json", "speakers_xtts.pth"):
                (folder / name).write_text("x")
            self.assertEqual(engine.xtts_folder(), "")
            self.assertIsInstance(engine.make_voice(None), engine.SystemVoice)
            engine.prepare()
            self.assertEqual(fetched, [1])
            (folder / "model.pth").write_text("x")
            self.assertEqual(engine.xtts_folder(), str(folder) + os.sep)
            engine.prepare()
            self.assertEqual(fetched, [1])  # all here: not again

    def test_finished_files_kept_elsewhere_count_once(self):
        root = Path(tempfile.mkdtemp())
        blobs, shared = root / "model" / "blobs", root / "shared"
        blobs.mkdir(parents=True), shared.mkdir()
        (blobs / "b.incomplete").write_bytes(b"x" * 30)
        (shared / "a").write_bytes(b"x" * 100)
        try:
            for link in ("a", "again"):
                (blobs / link).symlink_to(shared / "a")
        except OSError:
            self.skipTest("no links without extra rights on this Windows")
        self.assertEqual(engine.arrived(root / "model"), 130)

    def test_the_bar_follows_what_has_arrived(self):
        seen = self.run_it(lambda *a, **k: types.SimpleNamespace(siblings=[types.SimpleNamespace(size=900), types.SimpleNamespace(size=100), types.SimpleNamespace(size=None)]))
        self.assertIn(40, seen)
        self.assertEqual((seen, seen[-1]), (sorted(seen), 99))  # 100 only when it is ready

    def test_the_bar_never_goes_back(self):
        sizes = iter([400, 0, 600, 0])
        with mock.patch.object(engine, "arrived", lambda folder: next(sizes, 700)):
            seen = self.run_it(lambda *a, **k: types.SimpleNamespace(siblings=[types.SimpleNamespace(size=1000)]))
        self.assertEqual(seen[:5], [40, 40, 60, 60, 70])

    def test_an_unknown_size_or_a_failed_download(self):
        self.assertEqual(self.run_it(mock.Mock(side_effect=OSError("offline"))), [])
        with self.assertRaisesRegex(OSError, "no network"):
            self.run_it(lambda *a, **k: types.SimpleNamespace(siblings=[types.SimpleNamespace(size=1000)]), fail=True)


if __name__ == "__main__":
    unittest.main()
