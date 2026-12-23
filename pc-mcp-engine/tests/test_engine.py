"""Unit tests for the engine's pure logic: local-only network checks, the wake word, voice commands, echo removal,
system voices and brain helpers. Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import json
import sys
import types
import unittest
from unittest import mock

from support import engine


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
                  mock.patch.object(engine.glob, "glob", return_value=["xtts/"]),  # model downloaded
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


class BrainHelpers(unittest.TestCase):
    def test_fallback_order(self):
        self.assertEqual(engine.fallback_order("local", ["api", "claude", "api", "bogus", "local"]),
                         ["local", "api", "claude"])
        self.assertEqual(engine.fallback_order("claude", None), ["claude"])

    def test_trim_history_starts_at_a_user_turn(self):
        history = [{"role": "user"}, {"role": "assistant"}, {"role": "tool"}, {"role": "user"}, {"role": "assistant"}]
        self.assertEqual(engine.trim_history(history, keep=4), history[3:])
        self.assertEqual(engine.trim_history(history, keep=10), history)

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


if __name__ == "__main__":
    unittest.main()
