"""Jarvis engine: the voice assistant without a window. The Electron app (jarvis-app/) starts it and talks to it
with JSON lines: events out on stdout, commands in on stdin.

Ears: always-on mic -> Silero VAD -> Whisper. Wake word "Jarvis"; follow-ups for a few seconds after a reply.
Brains: "claude" (one long-running `claude` CLI process: subscription, or API key via ANTHROPIC_API_KEY)
        "local"  (Ollama, same tools called in-process). If one fails, the other takes over.
Voice: XTTS-v2 (neural, GPU) or the Windows system voice (no GPU), sentence by sentence while the brain still writes.
Learning: every turn is logged; failures are flagged; corrections and "remember that ..." become lessons that are
          added to later prompts; export writes fine-tuning data (SFT + preference pairs) for the local model.

Modes:  python jarvis_engine.py [--config cfg.json] [--data dir]     run (stdin/stdout protocol)
        python jarvis_engine.py --detect                              hardware + install report (one JSON line)
        python jarvis_engine.py --prepare --config cfg.json           download what the config needs (progress events)
        python jarvis_engine.py --selftest [--quick] [--config cfg.json]  offline checks (--quick: no GPU/models)
Events  {"type": ...}: status{state,text} ready{brain,available} brain{brain,available} transcript{id,text}
                       reply{id,text} reply_end{id,outcome,flags} tool{name} level{v} muted{value}
                       confirm{id,action} confirm_end{id,value} learning{...} exported{...}
                       progress{step,text,pct} done{ok,error}
Commands {"cmd": ...}: text{text} interrupt hotkey brain{value} mute{value} confirm{id,value}
                       feedback{id,rating,correction} learning delete_lesson{id} add_lesson{text} export quit"""
import os
import sys

if __name__ == "__main__":
    # Keep the real stdout only for protocol JSON; libraries (and C code) that print would otherwise corrupt it
    _proto_fd = os.dup(1)
    os.dup2(2, 1)
    PROTO = os.fdopen(_proto_fd, "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr
else:  # imported by tests: events just go to stdout
    PROTO = sys.stdout

import json
from pathlib import Path

HERE = Path(__file__).parent


def _arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv[:-1] else default


# name -> (label, settings). Chosen by the installer from the detected hardware; every value can be changed later.
PRESETS = {
    "light": ("Light: CPU only, any PC", {
        "gpu_index": None, "stt_model": "base", "stt_device": "cpu", "tts_engine": "system", "tts_device": "cpu",
        "local_model": "qwen2.5:1.5b", "local_ctx": 2048, "local_gpu_layers": 0, "local_keep_alive_min": 5}),
    "balanced": ("Balanced: 4-6 GB GPU", {
        "gpu_index": 0, "stt_model": "small", "stt_device": "cuda", "tts_engine": "xtts", "tts_device": "cuda",
        "local_model": "qwen2.5:3b", "local_ctx": 4096, "local_gpu_layers": None, "local_keep_alive_min": 30}),
    "performance": ("Performance: 8 GB+ GPU", {
        "gpu_index": 0, "stt_model": "medium", "stt_device": "cuda", "tts_engine": "xtts", "tts_device": "cuda",
        "local_model": "qwen2.5:7b", "local_ctx": 8192, "local_gpu_layers": None, "local_keep_alive_min": 30}),
}
DEFAULTS = {
    "preset": "balanced", **PRESETS["balanced"][1],
    "brain": "claude", "claude_auth": "subscription", "claude_model": "sonnet", "local_enabled": True,
    "ollama_host": "http://localhost:11434",  # or another machine, e.g. a DGX Spark: http://spark.local:11434
    "api_provider": "", "api_base_url": "", "api_model": "",  # any OpenAI-compatible endpoint; key in JARVIS_API_KEY
    "voice": "Damien Black", "mic": "", "follow_up_seconds": 8,  # mic "": first microphone found
}
CONFIG_PATH = Path(_arg("--config", os.environ.get("JARVIS_CONFIG", HERE / "config.json")))
try:
    CFG = {**DEFAULTS, **json.loads(CONFIG_PATH.read_text(encoding="utf-8"))}
except (OSError, ValueError):
    CFG = dict(DEFAULTS)
DATA_DIR = Path(_arg("--data", os.environ.get("JARVIS_DATA", HERE / "data")))

# Hardware choices must be in the environment before torch / CUDA / server.py load (the MCP server inherits them too)
if CFG["gpu_index"] is not None:
    os.environ["CUDA_VISIBLE_DEVICES"] = str(CFG["gpu_index"])
if CFG["mic"]:
    os.environ["PC_MIC"] = CFG["mic"]
os.environ["PC_WHISPER_MODEL"] = CFG["stt_model"]
os.environ["PC_WHISPER_DEVICE"] = CFG["stt_device"]
if CFG["claude_auth"] != "api_key":
    os.environ.pop("ANTHROPIC_API_KEY", None)  # a stray key would silently switch the CLI to API billing

import asyncio
import collections
import glob
import importlib.util
import logging
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import winsound

import numpy as np
import psutil
import requests
import soundfile

sys.path.insert(0, str(HERE))
import server  # tools, mic, Whisper loader (with the CUDA DLL fix), status file

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(message)s", force=True)
log = logging.getLogger("jarvis")

SR, FRAME = 16000, 512  # Silero VAD works on 512-sample frames at 16 kHz (32 ms)
OLLAMA = CFG["ollama_host"].rstrip("/") if "://" in CFG["ollama_host"] else "http://" + CFG["ollama_host"].rstrip("/")
OLLAMA_IS_REMOTE = not re.search(r"//(localhost|127\.0\.0\.1|\[::1\])(:|/|$)", OLLAMA)
XTTS_GLOB = os.path.expanduser("~/.cache/huggingface/hub/models--tts-hub--XTTS-v2/snapshots/*/")
FOLLOW_UP_SECONDS = CFG["follow_up_seconds"]
SESSION_MINUTES = 10  # after this much quiet, start a fresh conversation (keeps context small, fast and cheap)
END_SILENCE_FRAMES = 25  # ~0.8 s of silence ends an utterance
WAKE = re.compile(r"^\W*(?:(?:hey|hi|ok|okay|yo)\W+)?(?:jarvis|jervis|jarvas|javis|jarvi|jarbis|jarves|travis)\b\W*", re.I)
STOP = re.compile(r"\b(stop|cancel|quiet|shut up|enough|never ?mind)\b", re.I)
WRONG = re.compile(r"^\W*(?:no\W+)?(?:that'?s|that is|that was|this is)\s+(?:wrong|not right|incorrect|not what i (?:asked|wanted))", re.I)
REMEMBER = re.compile(r"^\W*(?:please\s+)?remember(?:\s+that)?\s+(.{4,})", re.I)
REFUSAL = re.compile(r"\b(i can'?t|i cannot|i'?m (?:not able|unable)|i am (?:not able|unable)|i don'?t have (?:access|the ability)|"
                     r"couldn'?t (?:find|do|open|get))\b", re.I)
TOOL_FAIL = re.compile(r"^(Error|NOT DONE|Unknown tool|Not found|Failed|Timed out)", re.I)
SPOKEN_STYLE = ("Everything you write is spoken aloud by a text-to-speech voice, so answer in one to three short sentences "
                "of plain spoken English: no markdown, no lists, no code, no URLs. Write numbers the way they are said.")
CLAUDE_PROMPT = (
    "You are Jarvis, a calm, quick-witted voice assistant running on the user's Windows PC. You control the PC through "
    f"the pc-control tools. {SPOKEN_STYLE} Before a slow tool call, say a few words like 'On it.' Never call the speak "
    "or ask_user tools; just write your reply. Risky actions already ask the user for a yes or no inside the tool. "
    "To work inside apps use window (list, focus, minimize, maximize, close), press_keys, type_text, and click "
    "(take a screenshot first to see where). If a request is unclear, ask one short question. "
    "Follow any notes the user taught you earlier.")
LOCAL_PROMPT = (
    "You are Jarvis, a helpful voice assistant on the user's Windows PC. You can control the PC with the tools. "
    "Only call a tool when the request needs it; for chat or general knowledge, just answer. Use open_item to open apps, "
    "files and websites, system_info for battery, memory, disk and CPU, list_processes for running programs, window to "
    "list, focus, minimize, maximize or close windows, press_keys for keyboard shortcuts, type_text to type into an app, "
    f"and run_command (PowerShell) for anything else. {SPOKEN_STYLE}")
# The local model gets the same tools minus voice (the engine speaks) and the ones that need eyes (screenshot, click)
LOCAL_TOOLS = {t.name: t for t in asyncio.run(server.mcp.list_tools())
               if t.name not in ("speak", "ask_user", "screenshot", "click")}
CONFIRM_DIR = DATA_DIR / "confirm"  # risky-action questions from Claude's tool server: <id>.ask in, <id>.answer out
CONFIRM_SECONDS = 10  # how long to wait for a yes or no after asking

_emit_lock = threading.Lock()


def emit(kind: str, **fields):
    line = json.dumps({"type": kind, **fields}, ensure_ascii=False)
    with _emit_lock:
        try:
            PROTO.write(line + "\n")
            PROTO.flush()
        except (OSError, ValueError):
            os._exit(0)  # the app is gone; don't keep the mic and GPU busy


def write_mcp_config() -> Path:
    """MCP config for the claude CLI, written per machine so no paths are hard-coded."""
    path = DATA_DIR / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"pc-control": {
        "command": sys.executable, "args": [str(HERE / "server.py")],
        "env": {"JARVIS_CONFIRM_DIR": str(CONFIRM_DIR)}}}}), encoding="utf-8")
    return path


def claude_cmd():
    cmd = ["claude", "-p", "--model", CFG["claude_model"], "--effort", "low", "--input-format", "stream-json",
           "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--tools", "", "--strict-mcp-config", "--mcp-config", str(write_mcp_config()), "--setting-sources", "",
           "--disable-slash-commands", "--no-chrome", "--allowedTools", "mcp__pc-control",
           "--disallowedTools", "mcp__pc-control__speak", "mcp__pc-control__ask_user", "--system-prompt", CLAUDE_PROMPT]
    if CFG["claude_auth"] == "api_key":
        cmd.insert(2, "--bare")  # API-key mode can skip hooks/plugins/CLAUDE.md entirely: faster start
    return cmd


class SentenceStream:
    """Collects streamed text and hands out whole sentences, so speech can start before the reply is finished."""

    def __init__(self, out):
        self.out, self.buf, self.any = out, "", False

    def feed(self, text: str):
        self.buf += text
        while (m := re.search(r"(?<=[.!?])\s+|\n+", self.buf)) or len(self.buf) > 220:
            cut = m.end() if m else (self.buf.rfind(" ", 0, 220) + 1 or 220)
            sentence, self.buf = self.buf[:cut].strip(), self.buf[cut:]
            if sentence:
                self.out(sentence)
                self.any = True

    def flush(self):
        if self.buf.strip():
            self.out(self.buf.strip())
            self.any = True
        self.buf = ""


# ---------------- learning ----------------

def _words(text: str) -> set:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


class Memory:
    """Turn log + lessons + training export. Append-only JSONL so nothing is lost if the app is killed."""

    def __init__(self, data_dir: Path):
        self.dir = data_dir
        (self.dir / "training").mkdir(parents=True, exist_ok=True)
        self.log_path = self.dir / "interactions.jsonl"
        self.lessons_path = self.dir / "lessons.json"
        self.lock = threading.Lock()
        self.turns = {}
        if self.log_path.exists():
            for line in self.log_path.read_text(encoding="utf-8").splitlines():
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("event") == "turn":
                    self.turns[ev["id"]] = ev
                elif ev.get("event") == "feedback" and ev.get("id") in self.turns:
                    self.turns[ev["id"]].update({k: v for k, v in ev.items() if k in ("rating", "correction")})
        try:
            self.lessons = json.loads(self.lessons_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.lessons = []

    def _append(self, ev: dict):
        with self.lock, self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")

    def _save_lessons(self):
        with self.lock:
            self.lessons_path.write_text(json.dumps(self.lessons, indent=1, ensure_ascii=False), encoding="utf-8")

    def record(self, rec: dict):
        self.turns[rec["id"]] = rec
        self._append({"event": "turn", **rec})

    def feedback(self, tid: str, rating=None, correction=None):
        t = self.turns.get(tid)
        if not t:
            return
        ev = {"event": "feedback", "id": tid, "ts": time.time()}
        if rating is not None:
            t["rating"] = ev["rating"] = int(rating)
        if correction:
            t["correction"] = ev["correction"] = correction
            self.add_lesson(correction, prompt=t["prompt"])
        self._append(ev)

    def add_lesson(self, text: str, prompt: str = ""):
        self.lessons.append({"id": uuid.uuid4().hex[:10], "text": text.strip(), "prompt": prompt, "ts": time.time()})
        self._save_lessons()

    def delete_lesson(self, lid: str):
        self.lessons = [l for l in self.lessons if l["id"] != lid]
        self._save_lessons()

    def lessons_for(self, prompt: str, k: int = 4) -> list:
        """General memories ("remember that ...") always; corrections only for similar requests."""
        general = [l["text"] for l in self.lessons if not l["prompt"]][-8:]
        words = _words(prompt)
        scored = sorted(((len(words & _words(l["prompt"])), l["text"]) for l in self.lessons if l["prompt"]), reverse=True)
        return general + [text for score, text in scored[:k] if score >= 2]

    @staticmethod
    def failed(t: dict) -> bool:
        return t["outcome"] != "ok" or t.get("rating", 0) < 0 or bool(t.get("flags"))

    def summary(self) -> dict:
        turns = list(self.turns.values())
        fails = [t for t in turns if self.failed(t)]
        return {
            "stats": {"turns": len(turns), "failed": len(fails), "downvoted": sum(t.get("rating", 0) < 0 for t in turns),
                      "lessons": len(self.lessons), "by_brain": dict(collections.Counter(t["brain"] for t in turns))},
            "failures": [{k: t.get(k) for k in ("id", "ts", "brain", "prompt", "reply", "outcome", "flags", "rating",
                                                "correction")} for t in fails[-40:]][::-1],
            "lessons": self.lessons[::-1],
            "dir": str(self.dir),
        }

    def export(self) -> dict:
        """training/sft.jsonl: good turns as chat transcripts with tool calls (format used by Ollama, TRL, Unsloth).
        training/preferences.jsonl: prompt + chosen + rejected, from fallbacks (the other brain fixed it).
        training/failures.jsonl: everything that went wrong, to review. (Downvote corrections become lessons.)"""
        sft, prefs, fails = [], [], []
        for t in self.turns.values():
            msgs = [{"role": "system", "content": LOCAL_PROMPT}, {"role": "user", "content": t["prompt"]}]
            for tool in t.get("tools", []):
                msgs.append({"role": "assistant", "content": "",
                             "tool_calls": [{"function": {"name": tool["name"], "arguments": tool.get("args") or {}}}]})
                msgs.append({"role": "tool", "tool_name": tool["name"], "content": tool.get("result", "")})
            msgs.append({"role": "assistant", "content": t["reply"]})
            if self.failed(t):
                fails.append(t)
            if t["outcome"] in ("ok", "fallback") and t.get("rating", 0) >= 0 and not t.get("flags") and t["reply"]:
                sft.append({"messages": msgs, "source": t["brain"], "verified": t.get("rating", 0) > 0})
                if t.get("rejected_reply") is not None:
                    prefs.append({"prompt": t["prompt"], "chosen": t["reply"], "rejected": t["rejected_reply"],
                                  "source": f"{t.get('fallback_from')} failed, {t['brain']} answered"})
        out = self.dir / "training"
        for name, rows in (("sft", sft), ("preferences", prefs), ("failures", fails)):
            with (out / f"{name}.jsonl").open("w", encoding="utf-8") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        return {"sft": len(sft), "preferences": len(prefs), "failures": len(fails), "dir": str(out)}


def unwrap_result(content) -> str:
    """MCP tool results arrive as '{"result": "..."}'; keep just the text, the way the local model sees tool results."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return str(content)
    return str(data["result"]) if isinstance(data, dict) and set(data) == {"result"} else str(content)


class Turn:
    """One request: collects what was said and which tools ran, for the log and for training data."""

    def __init__(self, engine, prompt: str):
        self.engine, self.prompt = engine, prompt
        self.id = uuid.uuid4().hex[:12]
        self.replies, self.tools, self.t0 = [], [], time.time()
        self.attempts = []  # (brain, reply, tools) of brains that failed before the one that answered

    def say(self, sentence: str):
        self.replies.append(sentence)
        self.engine.reply(sentence, self.id)

    def tool(self, name: str, args=None, call_id=None):
        self.tools.append({"name": name, "args": args or {}, "call_id": call_id})
        self.engine.on_tool(name)

    def result(self, name: str, text: str, call_id=None):
        """Attach a tool's result to its call: by id when the brain gives one (Claude can run several calls of the
        same tool at once, and their results can come back in any order), else the oldest open call of that name."""
        open_calls = [t for t in self.tools if "result" not in t]
        t = next((t for t in open_calls if call_id and t.get("call_id") == call_id), None) or \
            next((t for t in open_calls if t["name"] == name and not (call_id and t.get("call_id"))), None)
        if t:
            t["result"] = str(text)[:1500]

    def failed_attempt(self, brain: str):
        self.attempts.append((brain, " ".join(self.replies), self.tools))
        self.replies, self.tools = [], []

    def record(self, brain: str, outcome: str) -> dict:
        reply = " ".join(self.replies)
        flags = []
        if any(TOOL_FAIL.match(t.get("result", "")) for t in self.tools):
            flags.append("tool_error")
        if REFUSAL.search(reply):
            flags.append("refusal")
        tools = [{k: v for k, v in t.items() if k != "call_id"} for t in self.tools]
        rec = {"id": self.id, "ts": self.t0, "brain": brain, "prompt": self.prompt, "reply": reply, "tools": tools,
               "outcome": outcome, "flags": flags, "latency_s": round(time.time() - self.t0, 2)}
        if self.attempts and outcome == "fallback":
            rec["fallback_from"], rec["rejected_reply"], rec["rejected_tools"] = self.attempts[0]
        self.engine.memory.record(rec)
        return rec


# ---------------- ears ----------------

def transcribe(audio: np.ndarray) -> str:
    segments, _ = server._get_whisper().transcribe(audio, language="en", beam_size=1, hotwords="Jarvis",
                                                   condition_on_previous_text=False)
    # drop Whisper's noise hallucinations ("Thank you.", "Bye.") by their confidence
    return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0).strip()


class Listener(threading.Thread):
    """Reads the mic continuously; puts each complete utterance on self.utterances as (start time, float32 audio)."""

    def __init__(self, engine):
        super().__init__(daemon=True)
        self.engine = engine
        self.utterances = queue.Queue()
        from faster_whisper.vad import get_vad_model
        self.vad = get_vad_model().session
        self.failed = False

    def run(self):
        while True:
            if self.engine.muted:
                time.sleep(0.2)
                continue
            try:
                self._capture()
            except Exception:
                log.exception("mic capture failed")
                self.failed = True
                self.engine.status("error", f"Microphone problem ({server.MIC}). Retrying...")
                time.sleep(3)

    def _capture(self):
        ff = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "dshow", "-audio_buffer_size", "50",
             "-i", f"audio={server.MIC}", "-ar", str(SR), "-ac", "1", "-f", "s16le", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            h = c = np.zeros((1, 1, 128), dtype=np.float32)
            context = np.zeros(64, dtype=np.float32)
            preroll = collections.deque(maxlen=10)  # ~0.3 s kept before speech starts so the first syllable isn't cut
            speech, silence, voiced, n = [], 0, 0, 0
            while not self.engine.muted:
                raw = ff.stdout.read(FRAME * 2)
                if len(raw) < FRAME * 2:
                    raise RuntimeError("ffmpeg mic stream ended")
                if self.failed:
                    self.failed = False
                    self.engine.go_idle()
                frame = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
                n += 1
                if n % 3 == 0:  # ~10 level updates a second for the app's orb
                    emit("level", v=round(min(1.0, float(np.sqrt(np.mean(frame ** 2))) * 12), 3))
                out, h, c = self.vad.run(None, {"input": np.concatenate([context, frame])[None], "h": h, "c": c})
                context = frame[-64:]
                is_speech = float(np.asarray(out).ravel()[0]) > 0.5
                if speech:
                    speech.append(frame)
                    voiced += is_speech
                    silence = 0 if is_speech else silence + 1
                    if silence >= END_SILENCE_FRAMES or len(speech) > 30 * SR // FRAME:
                        if voiced >= 8:  # at least ~0.25 s of actual speech
                            started = time.time() - len(speech) * FRAME / SR
                            self.utterances.put((started, np.concatenate(speech)))
                        speech, silence, voiced = [], 0, 0
                elif is_speech:
                    speech, voiced = [*preroll, frame], 1
                else:
                    preroll.append(frame)
            emit("level", v=0)
        finally:
            ff.kill()


# ---------------- voice ----------------

class _Voice:
    """Sentence queue with interrupt: a generation counter drops everything queued before the interrupt."""

    def __init__(self, on_play):
        self.on_play = on_play
        self.gen = 0
        self.pending = 0
        self.lock = threading.Lock()
        self.text_q = queue.Queue()

    @property
    def busy(self):
        return self.pending > 0

    def say(self, text: str):
        text = re.sub(r"[*_`#>|\[\]]", "", text).strip()
        if not re.search(r"\w", text):
            return
        with self.lock:
            self.pending += 1
            self.text_q.put((self.gen, text))

    def interrupt(self):
        with self.lock:
            self.gen += 1

    def wait_idle(self):
        while self.busy:
            time.sleep(0.05)

    def _done(self):
        with self.lock:
            self.pending -= 1


class XttsVoice(_Voice):
    """Neural voice. One thread synthesizes the next sentence while another plays the current one."""

    def __init__(self, on_play, device: str):
        super().__init__(on_play)
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts
        d = glob.glob(XTTS_GLOB)[0]
        cfg = XttsConfig()
        cfg.load_json(d + "config.json")
        self.model = Xtts.init_from_config(cfg)
        self.model.load_checkpoint(cfg, checkpoint_dir=d, use_deepspeed=False)
        self.model.to(device).eval()
        speakers = self.model.speaker_manager.speakers
        self.latents, self.embedding = speakers.get(CFG["voice"], speakers["Damien Black"]).values()
        self.play_q = queue.Queue()
        threading.Thread(target=self._synth_loop, daemon=True).start()
        threading.Thread(target=self._play_loop, daemon=True).start()

    def interrupt(self):
        super().interrupt()
        winsound.PlaySound(None, 0)

    def synth(self, text: str) -> np.ndarray:
        return np.asarray(self.model.inference(text, "en", self.latents, self.embedding)["wav"])

    def _synth_loop(self):
        while True:
            gen, text = self.text_q.get()
            if gen != self.gen:
                self._done()
                continue
            try:
                wav = self.synth(text)
                path = Path(tempfile.gettempdir()) / f"jarvis_{time.time_ns()}.wav"
                soundfile.write(str(path), wav, 24000)
                self.play_q.put((gen, text, path, len(wav) / 24000))
            except Exception:
                log.exception("tts failed for %r", text)
                self._done()

    def _play_loop(self):
        while True:
            gen, text, path, seconds = self.play_q.get()
            if gen == self.gen:
                self.on_play(text)
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
                end = time.time() + seconds + 0.05
                while time.time() < end and gen == self.gen:
                    time.sleep(0.03)
            path.unlink(missing_ok=True)
            self._done()


class SystemVoice(_Voice):
    """Windows SAPI voice: no GPU, starts instantly, sounds robotic."""

    def __init__(self, on_play):
        super().__init__(on_play)
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        for v in voice.GetVoices():
            if CFG["voice"].lower() in v.GetDescription().lower():
                voice.Voice = v
        while True:
            gen, text = self.text_q.get()
            if gen == self.gen:
                self.on_play(text)
                voice.Speak(text, 1)  # async, so an interrupt can cut it off
                while not voice.WaitUntilDone(50):
                    if gen != self.gen:
                        voice.Speak("", 3)  # async + purge
                        break
            self._done()


# ---------------- brains ----------------

class ClaudeBrain:
    """One long-running `claude` process fed turn by turn: no 2 s CLI + MCP server start-up per request."""

    def __init__(self):
        self.proc = None
        self.session_id = None
        self.last_used = 0.0
        self.lock = threading.Lock()

    @staticmethod
    def available() -> bool:
        if shutil.which("claude") is None:
            return False
        return CFG["claude_auth"] != "api_key" or bool(os.environ.get("ANTHROPIC_API_KEY"))

    def warm(self):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                cmd = claude_cmd() + (["--resume", self.session_id] if self.session_id else [])
                self.proc = subprocess.Popen(cmd, cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=open(DATA_DIR / "claude_stderr.log", "ab"), text=True,
                                             encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW)
            return self.proc

    def _kill(self):
        with self.lock:
            proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            try:
                for child in psutil.Process(proc.pid).children(recursive=True):
                    child.kill()
            except psutil.Error:
                pass
            proc.kill()

    def ask(self, text: str, turn: Turn, lessons: list) -> bool:
        if self.session_id and time.time() - self.last_used > SESSION_MINUTES * 60:
            self._kill()  # stale conversation: start fresh
            self.session_id = None
        if lessons:
            text = "(Notes the user taught you: " + " | ".join(lessons) + ")\n\n" + text
        msg = json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}})
        proc = self.warm()
        try:
            proc.stdin.write(msg + "\n")
            proc.stdin.flush()
        except OSError:  # the process died since the last turn
            self._kill()
            proc = self.warm()
            proc.stdin.write(msg + "\n")
            proc.stdin.flush()
        stream, ok, names = SentenceStream(turn.say), False, {}
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = ev.get("type")
            if kind == "stream_event":
                e = ev["event"]
                if e.get("type") == "content_block_delta" and e["delta"].get("type") == "text_delta":
                    stream.feed(e["delta"]["text"])
            elif kind == "assistant":
                for block in ev["message"]["content"]:
                    if block.get("type") == "tool_use":
                        stream.flush()  # say "On it." before the tool runs
                        names[block["id"]] = block["name"].split("__")[-1]
                        turn.tool(names[block["id"]], block.get("input"), block["id"])
            elif kind == "user":
                for block in ev["message"].get("content", []):
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        content = block.get("content")
                        if isinstance(content, list):
                            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
                        call_id = block.get("tool_use_id")
                        turn.result(names.get(call_id, "?"), unwrap_result(content), call_id)
            elif kind == "result":
                self.session_id = ev.get("session_id") or self.session_id
                ok = not ev.get("is_error")
                if not ok:
                    log.error("claude turn failed: %s", str(ev)[:500])
                break
        stream.flush()
        self.last_used = time.time()
        return ok

    def cancel(self):
        self._kill()
        threading.Thread(target=self.warm, daemon=True).start()  # be ready again for the next request


def local_system_prompt(lessons: list) -> str:
    system = f"{LOCAL_PROMPT} Now: {time.strftime('%A %d %B %Y, %I:%M %p')}."
    if lessons:
        system += " The user taught you these; follow them: " + " | ".join(lessons)
    return system


def trim_history(history: list, keep: int = 24) -> list:
    """Last messages, starting at a user turn so no tool result is left without the call that asked for it."""
    h = history[-keep:]
    while h and h[0]["role"] != "user":
        h = h[1:]
    return h


class LocalBrain:
    """Ollama chat with tool calling (on this PC or another machine); tools run in this process."""

    def __init__(self):
        self.history = []
        self.last_used = 0.0
        self.resp = None
        self.cancelled = False
        self.tools = [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                                        "parameters": t.inputSchema}} for t in LOCAL_TOOLS.values()]
        gpu = {} if CFG["local_gpu_layers"] is None else {"num_gpu": int(CFG["local_gpu_layers"])}
        self.options = {"num_ctx": int(CFG["local_ctx"]), "temperature": 0.3, **gpu}
        self.keep_alive = f"{int(CFG['local_keep_alive_min'])}m"

    @staticmethod
    def available() -> bool:
        if not CFG["local_enabled"]:
            return False
        try:
            names = {m["name"] for m in requests.get(f"{OLLAMA}/api/tags", timeout=1).json().get("models", [])}
        except (requests.RequestException, ValueError):
            return False
        return CFG["local_model"] in names or f"{CFG['local_model']}:latest" in names

    def warm(self):
        try:  # loads the model into memory so the first answer is quick
            requests.post(f"{OLLAMA}/api/generate", json={"model": CFG["local_model"], "keep_alive": self.keep_alive,
                                                          "options": self.options}, timeout=120)
        except requests.RequestException:
            pass

    @staticmethod
    def run_tool(name: str, args: dict) -> str:
        if name not in LOCAL_TOOLS:
            return f"Unknown tool: {name}"
        try:
            return str(getattr(server, name)(**args))
        except Exception as e:  # tell the model what went wrong instead of crashing the turn
            return f"Error: {e}"

    def ask(self, text: str, turn: Turn, lessons: list) -> bool:
        if time.time() - self.last_used > SESSION_MINUTES * 60:
            self.history = []
        self.cancelled = False
        self.history.append({"role": "user", "content": text})
        stream = SentenceStream(turn.say)
        system = local_system_prompt(lessons)
        try:
            for _ in range(6):  # at most 6 tool rounds per request
                body = {"model": CFG["local_model"], "messages": [{"role": "system", "content": system}] + trim_history(self.history),
                        "tools": self.tools, "stream": True, "keep_alive": self.keep_alive, "options": self.options}
                content, calls = "", []
                with requests.post(f"{OLLAMA}/api/chat", json=body, stream=True, timeout=(3, 180)) as r:
                    self.resp = r
                    r.raise_for_status()
                    for line in r.iter_lines():
                        if self.cancelled:
                            return True
                        if not line:
                            continue
                        d = json.loads(line)
                        m = d.get("message") or {}
                        if m.get("content"):
                            content += m["content"]
                            stream.feed(m["content"])
                        calls += m.get("tool_calls") or []
                        if d.get("done"):
                            break
                stream.flush()
                self.history.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})})
                if not calls:
                    break
                for call in calls:
                    fn = call["function"]
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        args = json.loads(args or "{}")
                    turn.tool(fn["name"], args)
                    result = self.run_tool(fn["name"], args)
                    turn.result(fn["name"], result)
                    self.history.append({"role": "tool", "tool_name": fn["name"], "content": result[:4000]})
        except (requests.RequestException, ValueError) as e:
            if self.cancelled:
                return True
            log.error("local model failed: %s", e)
            return False
        self.last_used = time.time()
        return bool(turn.replies)

    def cancel(self):
        self.cancelled = True
        if self.resp is not None:
            try:
                self.resp.close()
            except Exception:
                pass


class ApiBrain:
    """Any OpenAI-compatible chat API with tool calling: OpenAI, Google Gemini, OpenRouter, Groq, Mistral, DeepSeek,
    xAI, Together, or a self-hosted server (vLLM, NVIDIA NIM, SGLang, llama.cpp, LM Studio, Ollama /v1),
    for example on a DGX Spark. Tools run in this process, like the local brain."""

    def __init__(self):
        self.history = []
        self.last_used = 0.0
        self.resp = None
        self.cancelled = False
        self.use_tools = True
        self.tools = [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                                        "parameters": t.inputSchema}} for t in LOCAL_TOOLS.values()]

    @staticmethod
    def available() -> bool:
        return bool(CFG["api_base_url"] and CFG["api_model"])

    def warm(self):
        pass  # remote APIs have nothing to load

    def _post(self, messages):
        body = {"model": CFG["api_model"], "messages": messages, "stream": True}
        if self.use_tools:
            body["tools"] = self.tools
        headers = {"Content-Type": "application/json"}
        if key := os.environ.get("JARVIS_API_KEY"):
            headers["Authorization"] = f"Bearer {key}"
        return requests.post(CFG["api_base_url"].rstrip("/") + "/chat/completions", json=body, headers=headers,
                             stream=True, timeout=(5, 180))

    def ask(self, text: str, turn: Turn, lessons: list) -> bool:
        if time.time() - self.last_used > SESSION_MINUTES * 60:
            self.history = []
        self.cancelled = False
        self.history.append({"role": "user", "content": text})
        stream = SentenceStream(turn.say)
        system = local_system_prompt(lessons)
        try:
            for _ in range(6):  # at most 6 tool rounds per request
                messages = [{"role": "system", "content": system}] + trim_history(self.history)
                r = self._post(messages)
                if r.status_code == 400 and self.use_tools and "tool" in r.text.lower():
                    r.close()
                    self.use_tools = False  # this model/server can't call tools: chat only from now on
                    r = self._post(messages)
                with r:
                    self.resp = r
                    if r.status_code >= 400:
                        log.error("api error %s: %s", r.status_code, r.text[:400])
                        return False
                    content, calls = "", {}
                    for line in r.iter_lines(decode_unicode=True):
                        if self.cancelled:
                            return True
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        for choice in json.loads(data).get("choices") or []:
                            delta = choice.get("delta") or {}
                            if delta.get("content"):
                                content += delta["content"]
                                stream.feed(delta["content"])
                            for tc in delta.get("tool_calls") or []:  # streamed in pieces, keyed by index
                                c = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                                fn = tc.get("function") or {}
                                c["id"] = tc.get("id") or c["id"]
                                c["name"] = c["name"] or fn.get("name") or ""
                                c["args"] += fn.get("arguments") or ""
                stream.flush()
                ordered = [calls[i] for i in sorted(calls)]
                msg = {"role": "assistant", "content": content}
                if ordered:
                    msg["tool_calls"] = [{"id": c["id"] or f"call_{i}", "type": "function",
                                          "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
                                         for i, c in enumerate(ordered)]
                self.history.append(msg)
                if not ordered:
                    break
                for call in msg["tool_calls"]:
                    try:
                        args = json.loads(call["function"]["arguments"])
                    except ValueError:
                        args = {}
                    name = call["function"]["name"]
                    turn.tool(name, args)
                    result = LocalBrain.run_tool(name, args)
                    turn.result(name, result)
                    self.history.append({"role": "tool", "tool_call_id": call["id"], "content": result[:4000]})
        except (requests.RequestException, ValueError) as e:
            if self.cancelled:
                return True
            log.error("api model failed: %s", e)
            return False
        self.last_used = time.time()
        return bool(turn.replies)

    def cancel(self):
        self.cancelled = True
        if self.resp is not None:
            try:
                self.resp.close()
            except Exception:
                pass


# ---------------- engine ----------------

def brain_name(name: str) -> str:
    return {"claude": "Claude", "local": "the local model", "api": CFG["api_provider"] or "the API model"}[name]


class Engine:
    def __init__(self):
        self.brains = {"claude": ClaudeBrain(), "local": LocalBrain(), "api": ApiBrain()}
        self.brain = CFG["brain"] if CFG["brain"] in self.brains else "claude"
        self.memory = Memory(DATA_DIR)
        self.active = None
        self.speaker = self.listener = None
        self.ready = threading.Event()
        self.muted = False
        self.awake_until = 0.0
        self.turn = 0  # bumped by interrupt; a finishing older turn then knows it was cancelled
        self.worker = None
        self.last_turn_id = None
        self.correction_for = None  # after "that's wrong", the next sentence is taken as the correction
        self.available = {}
        self.pending = None  # the yes/no question a risky tool is waiting on: {id, asked_at, answer, event}
        self.confirm_lock = threading.Lock()  # one question at a time

    # -- state --
    @property
    def busy(self):
        return (self.worker is not None and self.worker.is_alive()) or (self.speaker is not None and self.speaker.busy)

    def status(self, state, text=""):
        emit("status", state=state, text=text)

    def go_idle(self):
        self.awake_until = 0
        self.correction_for = None
        if self.muted:
            self.status("muted", "Microphone off")
        else:
            self.status("idle", 'Say "Jarvis"')

    def wake(self, hint="Listening..."):
        self.awake_until = time.time() + FOLLOW_UP_SECONDS
        self.status("awake", hint)
        turn = self.turn
        threading.Timer(FOLLOW_UP_SECONDS + 0.2, lambda: (turn == self.turn and not self.busy
                                                          and time.time() >= self.awake_until and self.go_idle())).start()

    # -- start-up --
    def boot(self):
        try:
            self.status("loading", "Loading speech recognition...")
            server._get_whisper()
            self.status("loading", "Loading voice...")
            on_play = lambda text: self.status("speaking", text)
            if CFG["tts_engine"] == "xtts" and glob.glob(XTTS_GLOB):
                self.speaker = XttsVoice(on_play, "cuda" if CFG["tts_device"] == "cuda" else "cpu")
            else:
                self.speaker = SystemVoice(on_play)
            self.listener = Listener(self)
            self.listener.start()
            server.confirm_hook = self.confirm  # tools run in-process (local / API brains) ask through Jarvis too
            CONFIRM_DIR.mkdir(parents=True, exist_ok=True)
            for f in CONFIRM_DIR.iterdir():  # questions left over from a previous run
                f.unlink(missing_ok=True)
            self.available = {name: b.available() for name, b in self.brains.items()}
            if not self.available[self.brain] and any(self.available.values()):
                self.brain = next(n for n, ok in self.available.items() if ok)
            emit("ready", brain=self.brain, available=self.available)
            threading.Thread(target=self.brains[self.brain].warm, daemon=True).start()
            threading.Thread(target=self._watch, daemon=True).start()
            self.ready.set()
            self.speaker.say("Jarvis online.")
            self.go_idle()
            self._hear_loop()
        except Exception as e:
            log.exception("boot failed")
            self.status("error", f"Jarvis failed to start: {e}")

    def _watch(self):
        """Brain availability (e.g. Ollama installed later) and voice prompts from the separate MCP server process."""
        last_av, last_mtime, n, seen = None, 0.0, 0, set()
        while True:
            time.sleep(0.25)
            try:
                for ask in CONFIRM_DIR.glob("*.ask"):
                    if ask.name not in seen:
                        seen.add(ask.name)
                        threading.Thread(target=self._answer_file, args=(ask,), daemon=True).start()
            except OSError:
                pass
            try:
                mtime = server.STATUS_FILE.stat().st_mtime
                if mtime != last_mtime:
                    if last_mtime:
                        kind, _, text = server.STATUS_FILE.read_text(encoding="utf-8").partition("\t")
                        self.tool_voice_status(kind, text)
                    last_mtime = mtime
            except OSError:
                pass
            n += 1
            if n % 60 == 1:  # every ~15 s
                av = {name: b.available() for name, b in self.brains.items()}
                if av != last_av:
                    self.available, last_av = av, av
                    emit("brain", brain=self.brain, available=av)

    def _answer_file(self, ask: Path):
        try:
            action = ask.read_text(encoding="utf-8").strip()
        except OSError:
            return
        ok = self.confirm(action)
        if ask.exists():  # the tool may have given up waiting
            tmp = ask.with_suffix(".tmp2")
            tmp.write_text("yes" if ok else "no", encoding="utf-8")
            os.replace(tmp, ask.with_suffix(".answer"))

    # -- yes/no questions from risky tools --
    def confirm(self, action: str) -> bool:
        """Ask "Should I ...?" out loud and in the app; the next thing said after the question (or a click on Yes / No,
        or typed yes / no) is the answer. Silence, an unclear answer or an interrupt counts as no."""
        with self.confirm_lock:
            gen = self.turn
            q = {"id": uuid.uuid4().hex[:8], "asked_at": float("inf"), "answer": None, "event": threading.Event()}
            self.pending = q
            emit("confirm", id=q["id"], action=action)
            try:
                if self.speaker:
                    self.speaker.say(f"Should I {action}? Say yes or no.")
                    self.speaker.wait_idle()
                q["asked_at"] = time.time()  # only speech that starts after this counts (not the echo of the question)
                self.status("awake", "Say yes or no")
                q["event"].wait(CONFIRM_SECONDS)
            finally:
                self.pending = None
            ok = q["answer"] is True and gen == self.turn
            emit("confirm_end", id=q["id"], value=ok)
            if gen == self.turn:
                if self.speaker:
                    self.speaker.say("Okay." if ok else "Okay, I won't." if q["answer"] is False else "I didn't hear a yes, so I left it.")
                self.status("thinking", "Working...")
            return ok

    def answer_confirm(self, value, qid=None) -> bool:
        """Settle the open question (True / False); returns False if there is none (or it is a different one)."""
        q = self.pending
        if not q or value is None or (qid and qid != q["id"]):
            return False
        q["answer"] = bool(value)
        q["event"].set()
        return True

    def tool_voice_status(self, kind, text):
        """Spoken yes/no checks inside risky tools: show them in the app like Jarvis's own states."""
        if kind == "speaking":
            self.status("speaking", text)
        elif kind == "listening":
            self.status("awake", "Say yes or no")
        elif kind == "heard":
            self.status("thinking", f'Heard "{text}"')

    # -- hearing --
    def _hear_loop(self):
        while True:
            started, audio = self.listener.utterances.get()
            text = transcribe(audio)
            log.info("heard: %r (busy=%s)", text, self.busy)
            if not text or self.muted:
                continue
            if self.hear_answer(text, started):
                continue
            wake = WAKE.match(text)
            if self.busy:
                if STOP.search(text) or wake:
                    self.interrupt()
                continue
            if wake:
                command = text[wake.end():].strip()
            elif time.time() < self.awake_until:
                command = text
            else:
                continue  # background talk without the wake word
            if not re.search(r"\w{2,}", command):  # just "Jarvis"
                winsound.Beep(880, 70)
                self.speaker.say("Yes?")
                self.wake()
                continue
            self.run(command)

    def hear_answer(self, text: str, started: float) -> bool:
        """While a risky tool waits for a yes or no, speech is its answer, not a new request. Returns True if consumed."""
        q = self.pending
        if not q:
            return False
        if started < q["asked_at"] and not STOP.search(text):
            return True  # said while the question was still being asked: the speakers' echo, or talking over it
        m = WAKE.match(text)
        answer = server.parse_yes_no(text[m.end():] if m else text)
        if answer is None and STOP.search(text):
            answer = False
        if answer is not None:
            self.answer_confirm(answer, q["id"])  # the app shows it on the question's card
        return True

    # -- doing --
    def run(self, text: str):
        if not self.ready.is_set():
            self.status("loading", "Still starting up, one moment...")
            return
        if self.pending:  # typed while a risky tool waits for a yes or no
            answer = server.parse_yes_no(text)
            if answer is not None:
                self.answer_confirm(answer)
                return
        if self.busy:
            self.interrupt()
        self.awake_until = 0
        if self.correction_for:  # answer to "What should I have done?"
            tid, self.correction_for = self.correction_for, None
            self.memory.feedback(tid, rating=-1, correction=text)
            emit("transcript", id=uuid.uuid4().hex[:12], text=text)
            self.speaker.say("Thanks, I'll remember that.")
            emit("learning", **self.memory.summary())
            return self.wake("Anything else?")
        if WRONG.match(text) and self.last_turn_id:
            self.memory.feedback(self.last_turn_id, rating=-1)
            emit("feedback_saved", id=self.last_turn_id, rating=-1)
            self.correction_for = self.last_turn_id
            self.speaker.say("Sorry about that. What should I have done?")
            return self.wake("Tell me what I should have done")
        if m := REMEMBER.match(text):
            self.memory.add_lesson(m.group(1).rstrip(". "))
            emit("transcript", id=uuid.uuid4().hex[:12], text=text)
            self.speaker.say("Got it, I'll remember that.")
            emit("learning", **self.memory.summary())
            return self.wake("Anything else?")
        turn = Turn(self, text)
        self.last_turn_id = turn.id
        emit("transcript", id=turn.id, text=text)
        self.worker = threading.Thread(target=self._ask, args=(turn, self.turn), daemon=True)
        self.worker.start()

    def reply(self, sentence: str, tid: str):
        emit("reply", id=tid, text=sentence)
        self.speaker.say(sentence)

    def on_tool(self, name: str):
        emit("tool", name=name)
        if not self.speaker.busy:
            self.status("thinking", f"Using {name.replace('_', ' ')}...")

    def _ask(self, turn: Turn, gen: int):
        self.status("thinking", "Thinking...")
        lessons = self.memory.lessons_for(turn.prompt)
        order = [self.brain] + [n for n in self.brains if n != self.brain]
        ok, used, prev = False, self.brain, None
        for i, name in enumerate(order):
            if gen != self.turn:
                break
            if i and not self.brains[name].available():
                continue  # not set up: try the next one
            if prev:  # the previous brain failed: keep its attempt as a "rejected" example, then try this one
                turn.failed_attempt(prev)
                first = brain_name(prev)
                turn.say(f"{first[0].upper() + first[1:]} couldn't do that, so I'm asking {brain_name(name)}.")
            prev = name
            self.active, used = name, name
            try:
                ok = self.brains[name].ask(turn.prompt, turn, lessons)
            except Exception:
                log.exception("%s brain failed", name)
                ok = False
            if ok:
                break
        self.active = None
        if gen != self.turn:
            turn.record(used, "interrupted")
            return
        if not ok:
            turn.say("Sorry, I couldn't get an answer.")
        rec = turn.record(used, "ok" if ok and not turn.attempts else "fallback" if ok else "failed")
        emit("reply_end", id=turn.id, outcome=rec["outcome"], flags=rec["flags"])
        self.speaker.wait_idle()
        if gen == self.turn:
            self.wake("Anything else?")

    def interrupt(self):
        self.turn += 1
        self.answer_confirm(False)  # a tool waiting for a yes or no gets a no
        if self.speaker:
            self.speaker.interrupt()
        if self.active:
            self.brains[self.active].cancel()
        emit("reply_end", id=self.last_turn_id, outcome="interrupted", flags=[])
        self.wake("Stopped. Go ahead.")

    def hotkey(self):
        if self.busy:
            self.interrupt()
        elif self.ready.is_set() and not self.muted:
            winsound.Beep(880, 70)
            self.wake()

    def set_brain(self, name: str):
        if name in self.brains:
            self.brain = name
            emit("brain", brain=name, available=self.available)
            threading.Thread(target=self.brains[name].warm, daemon=True).start()

    def set_mute(self, value: bool):
        self.muted = value
        emit("muted", value=value)
        if value and self.busy:
            self.interrupt()
        self.go_idle()


def read_commands(engine: Engine):
    sys.stdin.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        try:
            c = json.loads(line)
        except json.JSONDecodeError:
            continue
        cmd = c.get("cmd")
        try:
            if cmd == "text" and str(c.get("text", "")).strip():
                engine.run(c["text"].strip())
            elif cmd == "interrupt":
                engine.interrupt()
            elif cmd == "hotkey":
                engine.hotkey()
            elif cmd == "confirm":
                engine.answer_confirm(bool(c.get("value")), c.get("id"))
            elif cmd == "brain":
                engine.set_brain(c.get("value"))
            elif cmd == "mute":
                engine.set_mute(bool(c.get("value")))
            elif cmd == "feedback":
                engine.memory.feedback(c["id"], c.get("rating"), (c.get("correction") or "").strip() or None)
                emit("feedback_saved", id=c["id"], rating=c.get("rating"))
                emit("learning", **engine.memory.summary())
            elif cmd == "learning":
                emit("learning", **engine.memory.summary())
            elif cmd == "add_lesson" and str(c.get("text", "")).strip():
                engine.memory.add_lesson(c["text"])
                emit("learning", **engine.memory.summary())
            elif cmd == "delete_lesson":
                engine.memory.delete_lesson(c.get("id"))
                emit("learning", **engine.memory.summary())
            elif cmd == "export":
                emit("exported", **engine.memory.export())
            elif cmd == "quit":
                break
        except Exception:
            log.exception("command failed: %r", c)
    os._exit(0)  # stdin closed: the app quit or crashed


# ---------------- install helpers ----------------

REQUIRED_MODULES = {"mcp": "mcp", "psutil": "psutil", "PIL": "pillow", "win32com": "pywin32", "numpy": "numpy",
                    "soundfile": "soundfile", "requests": "requests", "faster_whisper": "faster-whisper",
                    "TTS": "coqui-tts", "torch": "torch"}


def detect() -> dict:
    """What this PC has, so the installer can pick a preset and show sensible choices."""
    gpus = []
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=index,name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        for line in out.strip().splitlines():
            i, name, total, free = [x.strip() for x in line.split(",")]
            gpus.append({"index": int(i), "name": name, "vram_mb": int(total), "free_mb": int(free)})
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    mics = re.findall(r'"([^"]+)" \(audio\)', subprocess.run(
        ["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
        capture_output=True, encoding="utf-8", errors="replace").stderr) if shutil.which("ffmpeg") else []
    hub = Path(os.path.expanduser("~/.cache/huggingface/hub"))
    ollama_exe = shutil.which("ollama") or next(iter(glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"))), None)
    try:
        ollama_models = [m["name"] for m in requests.get(f"{OLLAMA}/api/tags", timeout=2).json().get("models", [])]
        ollama_running = True
    except (requests.RequestException, ValueError):
        ollama_models, ollama_running = [], False
    system_voices = []
    try:
        import win32com.client
        system_voices = [v.GetDescription() for v in win32com.client.Dispatch("SAPI.SpVoice").GetVoices()]
    except Exception:
        pass
    vram = max((g["vram_mb"] for g in gpus), default=0)
    recommended = "light" if vram < 3500 else "balanced" if vram < 7500 else "performance"
    return {
        "gpus": gpus, "ram_gb": round(psutil.virtual_memory().total / 2 ** 30, 1), "cpu_cores": psutil.cpu_count(),
        "mics": mics, "ffmpeg": bool(shutil.which("ffmpeg")),
        "whisper_cached": sorted(p.name.rsplit("-", 1)[-1] for p in hub.glob("models--Systran--faster-whisper-*")),
        "xtts_cached": bool(glob.glob(XTTS_GLOB)),
        "xtts_voices": ["Damien Black", "Viktor Menelaos", "Torcull Diarmuid", "Royston Min", "Craig Gutsy",
                        "Andrew Chipper", "Claribel Dervla", "Ana Florence", "Sofia Hellen", "Gracie Wise"],
        "system_voices": system_voices,
        "ollama": {"installed": bool(ollama_exe) or OLLAMA_IS_REMOTE, "running": ollama_running, "models": ollama_models,
                   "host": OLLAMA, "remote": OLLAMA_IS_REMOTE},
        "claude_cli": bool(shutil.which("claude")),
        "python_missing": [pkg for mod, pkg in REQUIRED_MODULES.items() if importlib.util.find_spec(mod) is None],
        "presets": {k: {"label": label, **values} for k, (label, values) in PRESETS.items()},
        "recommended": recommended, "defaults": DEFAULTS, "config": CFG, "config_path": str(CONFIG_PATH),
    }


def prepare():
    """Download whatever the saved config needs, reporting progress for the installer screen."""
    try:
        emit("progress", step="stt", text=f"Speech recognition ({CFG['stt_model']})...", pct=None)
        from faster_whisper.utils import download_model
        download_model(CFG["stt_model"])
        emit("progress", step="stt", text="Speech recognition ready", pct=100)
        if CFG["tts_engine"] == "xtts" and not glob.glob(XTTS_GLOB):
            emit("progress", step="tts", text="Neural voice (XTTS-v2, about 1.8 GB)...", pct=None)
            from huggingface_hub import snapshot_download
            snapshot_download("tts-hub/XTTS-v2")
        emit("progress", step="tts", text="Voice ready", pct=100)
        if not CFG["local_enabled"]:
            emit("progress", step="local", text="Local model turned off", pct=100)
        elif LocalBrain.available():
            emit("progress", step="local", text=f"Local model {CFG['local_model']} ready", pct=100)
        else:
            emit("progress", step="local", text=f"Downloading local model {CFG['local_model']}...", pct=0)
            with requests.post(f"{OLLAMA}/api/pull", json={"model": CFG["local_model"]}, stream=True, timeout=(5, 600)) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    d = json.loads(line)
                    if d.get("error"):
                        raise RuntimeError(d["error"])
                    pct = round(100 * d["completed"] / d["total"]) if d.get("total") and d.get("completed") else None
                    emit("progress", step="local", text=d.get("status", ""), pct=pct)
            emit("progress", step="local", text=f"Local model {CFG['local_model']} ready", pct=100)
        emit("done", ok=True)
    except requests.RequestException:
        emit("done", ok=False, error=f"Can't reach Ollama at {OLLAMA}. "
             + ("Check the other machine is on and Ollama listens on the network (OLLAMA_HOST=0.0.0.0)." if OLLAMA_IS_REMOTE
                else "Install or start Ollama, then try again."))
    except Exception as e:
        log.exception("prepare failed")
        emit("done", ok=False, error=str(e))


def selftest(quick=False):
    """quick: skip the parts that need a GPU, downloaded models or Ollama (used by CI)."""
    if not quick:
        print("ears: Whisper + wake word on a synthetic command", file=sys.stderr)
        server._get_whisper()
    if not quick and CFG["tts_engine"] == "xtts" and glob.glob(XTTS_GLOB):
        sp = XttsVoice(lambda t: None, "cuda" if CFG["tts_device"] == "cuda" else "cpu")
        wav = sp.synth("Jarvis, what is my battery level?")
        audio16 = np.interp(np.arange(0, len(wav), 24000 / SR), np.arange(len(wav)), wav).astype(np.float32)
        text = transcribe(audio16)
        m = WAKE.match(text)
        print(f"  heard {text!r} -> command {text[m.end():] if m else None!r}", file=sys.stderr)
        assert m and "battery" in text.lower()
    for s, w in [("Hey Jarvis, open notepad", True), ("Jarvis.", True), ("I told Jarvis about it", False)]:
        assert bool(WAKE.match(s)) == w, s
    assert WRONG.match("That's wrong") and WRONG.match("no that is not what I asked") and not WRONG.match("what's wrong with my pc")
    assert REMEMBER.match("remember that my projects are in D drive").group(1) == "my projects are in D drive"
    said = []
    st = SentenceStream(said.append)
    for chunk in ["Your CPU is at 16.7 per", "cent. Memory is fine", "! Anything else"]:
        st.feed(chunk)
    st.flush()
    assert said == ["Your CPU is at 16.7 percent.", "Memory is fine!", "Anything else"], said
    for cmd, risky in [("Remove-Item C:/x", True), ("rm -r foo", True), ("Stop-Process -Name notepad", True),
                       ("shutdown /s", True), ("reg delete HKCU\\x", True), ("Get-Date -Format yyyy", False),
                       ("Get-Process | Format-Table", False), ("Get-ChildItem ~/Documents", False),
                       ("Format-Volume -DriveLetter E", True), ("Uninstall-Package Zoom", True),
                       ("Get-AppxPackage *zune* | Remove-AppxPackage", True), ("reg add HKCU\\x /v y /d 1", True),
                       ("New-ItemProperty -Path HKCU:\\x -Name y -Value 1", True), ("Clear-Disk -Number 1", True)]:
        assert bool(server._RISKY.search(cmd)) == risky, cmd
    print("  wake / wrong / remember / sentence splitting / risky-command check ok", file=sys.stderr)

    print("learning: log, lessons, export", file=sys.stderr)
    mem = Memory(Path(tempfile.mkdtemp()))
    mem.record({"id": "a", "ts": 0, "brain": "claude", "prompt": "open my projects folder", "reply": "Opened it.",
                "tools": [{"name": "open_item", "args": {"target": "D:/Work"}, "result": "Opened D:/Work"}],
                "outcome": "ok", "flags": []})
    mem.record({"id": "b", "ts": 0, "brain": "claude", "prompt": "open the projects folder please", "reply": "Done.",
                "tools": [], "outcome": "fallback", "flags": [], "fallback_from": "local",
                "rejected_reply": "I can't find it."})
    mem.record({"id": "c", "ts": 0, "brain": "local", "prompt": "delete temp files", "reply": "I can't do that.",
                "tools": [], "outcome": "ok", "flags": ["refusal"]})
    mem.feedback("a", rating=-1, correction="My projects are in D:/Work, not Documents")
    mem.add_lesson("I prefer short answers")
    assert mem.lessons_for("open my projects folder now") == ["I prefer short answers", "My projects are in D:/Work, not Documents"]
    assert mem.lessons_for("what's the weather") == ["I prefer short answers"]
    reloaded = Memory(mem.dir)
    assert reloaded.turns["a"]["rating"] == -1 and len(reloaded.lessons) == 2
    ex = mem.export()
    assert (ex["sft"], ex["preferences"], ex["failures"]) == (1, 1, 3), ex
    print(f"  {ex}", file=sys.stderr)

    class FakeEngine:
        memory = mem
        reply = on_tool = staticmethod(lambda *a: None)

    print("brain: OpenAI-compatible API (fake server streaming a split tool call)", file=sys.stderr)
    import http.server
    seen = []

    class FakeApi(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.headers.get("Authorization"), body["messages"][-1]["role"]))
            if body["messages"][-1]["role"] == "tool":
                chunks = [{"delta": {"content": "Memory use is "}}, {"delta": {"content": "fine. Anything else?"}}]
            else:
                chunks = [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "system_info", "arguments": "{"}}]}},
                          {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "}"}}]}}]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for ch in chunks:
                self.wfile.write(f"data: {json.dumps({'choices': [ch]})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    saved = {k: CFG[k] for k in ("api_base_url", "api_model")}
    CFG.update(api_base_url=f"http://127.0.0.1:{srv.server_port}/v1", api_model="fake")
    os.environ["JARVIS_API_KEY"] = "test-key"
    turn = Turn(FakeEngine(), "How much memory is in use?")
    assert ApiBrain().ask(turn.prompt, turn, ["I prefer short answers"])
    srv.shutdown()
    CFG.update(saved)
    os.environ.pop("JARVIS_API_KEY")
    assert [t["name"] for t in turn.tools] == ["system_info"] and "RAM" in turn.tools[0]["result"], turn.tools
    assert turn.replies == ["Memory use is fine.", "Anything else?"], turn.replies
    assert seen == [("Bearer test-key", "user"), ("Bearer test-key", "tool")], seen
    print("  tool call reassembled, tool ran, answer streamed", file=sys.stderr)

    print("tool results: matched to their call even when Claude runs the same tool twice at once", file=sys.stderr)
    turn = Turn(FakeEngine(), "Close the browser")
    turn.tool("list_processes", {"name_filter": "chrome"}, "c1")
    turn.tool("list_processes", {"name_filter": "msedge"}, "c2")
    turn.result("list_processes", unwrap_result('{"result": "  27428  213 MB  msedge.exe"}'), "c2")  # answered out of order
    turn.result("list_processes", unwrap_result('{"result": "  13504  193 MB  chrome.exe"}'), "c1")
    assert [t["result"].split()[-1] for t in turn.tools] == ["chrome.exe", "msedge.exe"], turn.tools
    turn = Turn(FakeEngine(), "two steps")  # local / API brains: no ids, results come in call order
    turn.tool("window", {"action": "list"})
    turn.result("window", "first")
    turn.tool("window", {"action": "focus"})
    turn.result("window", "second")
    assert [t["result"] for t in turn.tools] == ["first", "second"] and unwrap_result("plain") == "plain"
    assert "call_id" not in json.dumps(turn.record("claude", "ok")["tools"])

    print("app control: window list, key escaping, click checks, local tools", file=sys.stderr)
    assert server.window("list").startswith("Open windows")
    assert server.window("explode") .startswith("Unknown action")
    assert server._literal_keys("a+b {x} 50%\nok") == "a{+}b {{}x{}} 50{%}{ENTER}ok"
    assert server.click(10, 10, scale=0).startswith("Error") and server.click(10, 10, button="middle").startswith("Error")
    assert {"window", "press_keys", "type_text"} <= set(LOCAL_TOOLS) and "click" not in LOCAL_TOOLS

    print("confirmations: risky tools ask through Jarvis; answer by voice, typing or the app's buttons", file=sys.stderr)
    assert server.parse_yes_no("Yes, go ahead") is True and server.parse_yes_no("no, don't") is False
    assert server.parse_yes_no("yes... actually no") is False and server.parse_yes_no("what was that?") is None
    eng = Engine()
    eng.ready.set()
    saved_wait = CONFIRM_SECONDS
    globals()["CONFIRM_SECONDS"] = 1.5

    def in_thread(fn, *a):
        box = {}
        th = threading.Thread(target=lambda: box.setdefault("v", fn(*a)), daemon=True)
        th.start()
        return th, box

    def asked():
        for _ in range(200):
            q = eng.pending
            if q and q["asked_at"] != float("inf"):
                return q
            time.sleep(0.02)
        raise AssertionError("the question was never asked")

    th, box = in_thread(eng.confirm, "close Camera")
    q = asked()
    assert eng.hear_answer("Should I close Camera? Say yes or no.", q["asked_at"] - 1) and eng.pending is q  # its own echo
    assert eng.hear_answer("Jarvis, yes", time.time())
    th.join(3)
    assert box["v"] is True
    th, box = in_thread(eng.confirm, "delete notes.txt")
    asked()
    eng.run("no")  # typed in the app
    th.join(3)
    assert box["v"] is False
    th, box = in_thread(eng.confirm, "close Edge")
    q = asked()
    eng.answer_confirm(True, "some-other-question")  # a stale button click must not answer this one
    assert eng.pending is q
    eng.answer_confirm(True, q["id"])  # the app's Yes button
    th.join(3)
    assert box["v"] is True
    th, box = in_thread(eng.confirm, "shut down")  # nobody answers
    th.join(5)
    assert box["v"] is False and eng.pending is None
    th, box = in_thread(eng.confirm, "format the disk")
    asked()
    eng.interrupt()  # Ctrl+Alt+V or "stop"
    th.join(3)
    assert box["v"] is False

    cdir, saved_dir = Path(tempfile.mkdtemp()), server.CONFIRM_DIR
    server.CONFIRM_DIR = str(cdir)  # Claude's tool server is a separate process: it asks through files
    th, box = in_thread(server._voice_confirm, "close Notepad")
    for _ in range(200):
        asks = list(cdir.glob("*.ask"))
        if asks:
            break
        time.sleep(0.02)
    threading.Thread(target=eng._answer_file, args=(asks[0],), daemon=True).start()
    q = asked()
    eng.hear_answer("yeah", time.time())
    th.join(5)
    assert box["v"] is True and not list(cdir.iterdir()), list(cdir.iterdir())
    server.CONFIRM_DIR, server.confirm_hook = saved_dir, eng.confirm  # tools the local / API brains run in-process
    th, box = in_thread(server._voice_confirm, "kill chrome")
    asked()
    eng.hear_answer("nope", time.time())
    th.join(3)
    assert box["v"] is False
    server.confirm_hook = None
    globals()["CONFIRM_SECONDS"] = saved_wait
    print("  echo ignored; spoken, typed and clicked answers; silence and interrupts count as no; file and in-process paths",
          file=sys.stderr)

    print("fallback: a brain that isn't set up is skipped, not the end of the chain", file=sys.stderr)
    import types

    class StubBrain:
        def __init__(self, avail, answer):
            self.avail, self.answer, self.asked = avail, answer, 0

        def available(self):
            return self.avail

        def ask(self, prompt, turn, lessons):
            self.asked += 1
            if self.answer:
                turn.say(self.answer)
            return bool(self.answer)

        def cancel(self):
            pass

    for avail, expect in [((True, False, True), "api"), ((True, False, False), None)]:
        brains = {"claude": StubBrain(avail[0], ""), "local": StubBrain(avail[1], "local"), "api": StubBrain(avail[2], "api")}
        fake = types.SimpleNamespace(brain="claude", brains=brains, turn=0, active=None, status=lambda *a: None,
                                     memory=types.SimpleNamespace(lessons_for=lambda p: []), reply=lambda *a: None,
                                     on_tool=lambda n: None, speaker=types.SimpleNamespace(wait_idle=lambda: None),
                                     wake=lambda *a: None, last_turn_id=None)
        turn = Turn(fake, "hello")
        turn.record = lambda brain, outcome: {"outcome": outcome, "flags": [], "brain": brain}
        Engine._ask(fake, turn, 0)
        assert brains["local"].asked == 0, "unavailable brain was asked"
        if expect:  # claude's failed try is kept as a rejected example, then api answers
            assert [a[0] for a in turn.attempts] == ["claude"], turn.attempts
            assert brains["api"].asked == 1 and turn.replies[-1] == "api", turn.replies
        else:
            assert brains["api"].asked == 0 and turn.replies[-1] == "Sorry, I couldn't get an answer.", turn.replies
    print("  claude failed, local not set up, api answered", file=sys.stderr)

    if not quick and LocalBrain.available():
        print(f"brain: local model {CFG['local_model']} with a tool call", file=sys.stderr)
        turn, t = Turn(FakeEngine(), "How much RAM is in use right now?"), time.time()
        assert LocalBrain().ask(turn.prompt, turn, [])
        print(f"  {time.time() - t:.1f}s tools={[x['name'] for x in turn.tools]} reply={' '.join(turn.replies)!r}",
              file=sys.stderr)
        assert any(x["name"] == "system_info" for x in turn.tools)
    else:
        print(f"brain: local model {CFG['local_model']} not installed yet, skipped", file=sys.stderr)
    print("SELFTEST OK", file=sys.stderr)


if __name__ == "__main__":
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if "--detect" in sys.argv:
        emit("detect", **detect())
    elif "--prepare" in sys.argv:
        prepare()
    elif "--selftest" in sys.argv:
        selftest(quick="--quick" in sys.argv)
    else:
        eng = Engine()
        threading.Thread(target=eng.boot, daemon=True).start()
        read_commands(eng)
