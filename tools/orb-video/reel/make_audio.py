"""Makes the reel's sound and timing: two voices (Windows' own, as the app speaks), a synthesized score, and
src/reel-timeline.json (beats, and the voice level per frame so the orb swells with the real speech).

Windows only (SAPI). Run with any Python that has numpy and pywin32, e.g. Jarvis's own runtime:
  "%LOCALAPPDATA%\\Jarvis\\runtime\\python\\python.exe" reel/make_audio.py
Writes out/reel-audio.wav and src/reel-timeline.json.

Your own voice for the "you" lines: put recordings in out/ as you-1.mp3 and you-2.mp3 (any format ffmpeg reads:
.wav, .m4a...), one line each. Lines without a recording use the Windows voice. Needs ffmpeg on PATH."""
import glob
import json
import os
import subprocess
import wave

import numpy as np
import win32com.client

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "out")
SR, FPS = 48000, 30
ONECORE = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"
JARVIS_VOICE, USER_VOICE = "Ravi", "Heera"  # Windows voices, English (India); any installed voice name works
# Jarvis speaks with the app's neural voice (XTTS-v2, cached by the app's setup) when it's there, else JARVIS_VOICE.
# XTTS-v2 is under the Coqui Public Model License: non-commercial use of the model and its output only.
JARVIS_XTTS = "Damien Black"
XTTS_DIR = os.path.expanduser("~/.cache/huggingface/hub/models--tts-hub--XTTS-v2/snapshots/*/")
_xtts = []

LINES = [  # (who, words)
    ("you", "Jarvis, what's eating my RAM?"),
    ("jarvis", "Chrome is using the most memory. Want me to close it?"),
    ("you", "Yes, close it."),
    ("jarvis", "Done. Chrome is closed."),
]


def tts(text, voice):
    """The voice's speech as float32 at SR, silence trimmed."""
    tokens = []
    for cat_id in (ONECORE, r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices"):
        cat = win32com.client.Dispatch("SAPI.SpObjectTokenCategory")
        cat.SetId(cat_id, False)
        tokens += [t for t in cat.EnumerateTokens() if voice in t.GetDescription()]
    if not tokens:
        raise SystemExit(f"No Windows voice named {voice}: install it in Settings > Time & language > Speech")
    path = os.path.join(OUT, "_tts.wav")
    v = win32com.client.Dispatch("SAPI.SpVoice")
    v.Voice = tokens[0]
    v.Rate = 1  # a touch quicker than default: reels move fast
    fs = win32com.client.Dispatch("SAPI.SpFileStream")
    fmt = win32com.client.Dispatch("SAPI.SpAudioFormat")
    fmt.Type = 39  # SAFT48kHz16BitMono
    fs.Format = fmt
    fs.Open(path, 3)
    v.AudioOutputStream = fs
    v.Speak(text)
    fs.Close()
    with wave.open(path) as w:
        rate, data = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    os.remove(path)
    return trim(resample(data, rate))


def resample(data, rate):
    from scipy.signal import resample_poly
    return data if rate == SR else resample_poly(data, SR, rate).astype(np.float32)


def xtts(text):
    """Jarvis's line in the app's neural voice, or None if XTTS-v2 isn't set up here."""
    import importlib.machinery
    import importlib.util
    import sys
    import types
    if importlib.util.find_spec("torchcodec") is None:
        # shortcut: coqui-tts refuses to import without torchcodec on torch 2.9+, though it needs it only to read
        # audio files and this script reads none. Install torchcodec instead if a reference clip is ever used.
        stub = types.ModuleType("torchcodec")
        stub.__spec__ = importlib.machinery.ModuleSpec("torchcodec", None)
        sys.modules["torchcodec"] = stub
    try:
        import torch
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts
        d = glob.glob(XTTS_DIR)[0]
    except (ImportError, IndexError):
        return None
    if not _xtts:
        cfg = XttsConfig()
        cfg.load_json(d + "config.json")
        model = Xtts.init_from_config(cfg)
        model.load_checkpoint(cfg, checkpoint_dir=d, use_deepspeed=False)
        model.to("cuda" if torch.cuda.is_available() else "cpu").eval()
        _xtts.extend([model, *model.speaker_manager.speakers[JARVIS_XTTS].values()])
    model, latents, embedding = _xtts
    torch.manual_seed(7)  # the same take every run
    wav = model.inference(text, "en", latents, embedding, temperature=0.6)["wav"]
    return trim(resample(np.asarray(wav, np.float32), 24000))


def recorded(path):
    """A recording as float32 at SR, with rumble and steady background noise filtered out."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-af", "highpass=f=80,afftdn=nf=-30", "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    data = np.frombuffer(raw, np.float32)
    return trim(data / max(np.abs(data).max(), 1e-6) * 0.5, 0.04)  # a room is never silent: gate at -22 dB under the peak


def trim(data, quiet=0.01):
    """Silence cut from both ends, and every pause kept to at most 0.3 s."""
    loud = np.flatnonzero(np.abs(data) > quiet)
    data = data[max(0, loud[0] - SR // 50): loud[-1] + SR // 20]
    # SAPI pauses about a second at every comma and full stop
    win, keep = SR // 100, int(0.3 * SR) // (SR // 100)
    gaps = [np.abs(data[i:i + win]).max() < quiet for i in range(0, len(data), win)]
    out, run = [], 0
    for k, q in enumerate(gaps):
        run = run + 1 if q else 0
        if run <= keep:
            out.append(data[k * win:(k + 1) * win])
    return np.concatenate(out)


def tone(freq, dur, amp, decay):
    t = np.arange(int(dur * SR)) / SR
    return amp * np.sin(2 * np.pi * freq * t) * np.exp(-t * decay) * np.minimum(1, t * 400)


def add(track, at, sound):
    i = int(at * SR)
    track[i: i + len(sound)] += sound[: max(0, len(track) - i)]


def main():
    os.makedirs(OUT, exist_ok=True)
    voices, mine = [], 0
    for who, text in LINES:
        own = sorted(glob.glob(os.path.join(OUT, f"you-{mine + 1}.*"))) if who == "you" else []
        mine += who == "you"
        neural = xtts(text) if who == "jarvis" else None
        audio = recorded(own[0]) if own else neural if neural is not None else tts(text, USER_VOICE if who == "you" else JARVIS_VOICE)
        audio = np.clip(audio * 0.12 / np.sqrt(np.mean(audio[np.abs(audio) > 0.02] ** 2)), -1, 1)  # every line equally loud
        print(f"  {who}: {os.path.basename(own[0]) if own else f'XTTS-v2 {JARVIS_XTTS}' if neural is not None else 'Windows voice'} ({len(audio) / SR:.1f} s)")
        voices.append((who, text, audio))

    # The timeline, in seconds: each voice line, with the app's states around it.
    beats, clips, t = [], [], 0.0
    beats.append(("idle", 0.0, 'Say "Jarvis"', None))
    t = 1.8
    plan = {  # what happens after each line: (state, text, seconds)
        0: [("thinking", "Heard \"What's eating my RAM?\"", 0.8), ("thinking", "Using list processes...", 0.9)],
        1: [("awake", "Listening for a follow-up", 0.5)],
        2: [("thinking", "Using kill process...", 1.1)],
        3: [("awake", "Anything else?", 1.2)],
    }
    for i, (who, text, audio) in enumerate(voices):
        dur = len(audio) / SR
        beats.append(("awake" if who == "you" else "speaking", t, text, {"who": who, "end": t + dur}))
        clips.append((t, audio))
        t += dur + 0.25
        for state, label, secs in plan[i]:
            beats.append((state, t, label, None))
            t += secs
    card = t
    total = card + 5.0
    beats.append(("idle", card, "", None))

    n = int(total * SR)
    voice = np.zeros(n, np.float32)
    for at, audio in clips:
        add(voice, at, audio)

    # The score: a quiet pad that ducks under speech, a chime when it wakes, soft ticks while it works,
    # and a rise into the end card.
    tt = np.arange(n) / SR
    pad = sum(np.sin(2 * np.pi * f * tt + p) * a for f, p, a in [(110, 0, .5), (164.81, 1, .35), (220, 2, .25), (329.63, 3, .12)])
    pad *= 0.75 + 0.25 * np.sin(2 * np.pi * 0.11 * tt)
    speech = np.convolve((np.abs(voice) > 0.02).astype(np.float32), np.ones(SR // 5) / (SR // 5), "same")
    pad *= 0.055 * (1 - 0.55 * np.clip(speech * 3, 0, 1))
    pad *= np.clip(tt / 1.5, 0, 1) * np.clip((total - tt) / 1.2, 0, 1)
    fx = np.zeros(n, np.float32)
    prev = None
    for state, at, _, meta in beats:
        if state == "awake" and prev != "awake" and (meta or {}).get("who") == "you":
            add(fx, at - 0.12, tone(880, 0.5, 0.16, 9) + np.pad(tone(1318.5, 0.45, 0.13, 9), (int(0.07 * SR), 0))[: int(0.5 * SR)])
        if state == "thinking" and prev != "thinking":
            end = next(b[1] for b in beats if b[1] > at and b[0] != "thinking")
            for k, tick in enumerate(np.arange(at + 0.05, end - 0.05, 0.16)):
                add(fx, tick, tone(1760 if k % 2 else 2093, 0.06, 0.05, 60))
        prev = state
    rise = np.random.default_rng(7).standard_normal(int(0.9 * SR)).astype(np.float32)
    rise = np.convolve(rise, np.ones(24) / 24, "same") * np.linspace(0, 1, len(rise)) ** 2 * 0.12
    add(fx, card - 0.9, rise)
    add(fx, card, tone(55, 2.2, 0.55, 2.2) + tone(110, 2.2, 0.2, 3))
    add(fx, card + 0.05, tone(1318.5, 1.6, 0.08, 2.5) + tone(1975.5, 1.6, 0.05, 2.5))

    left = voice + pad * 1.0 + fx
    right = voice + pad * 0.85 + np.roll(pad, SR // 90) * 0.15 + fx
    mix = np.stack([left, right], 1)
    mix *= 0.89 / np.abs(mix).max()
    with wave.open(os.path.join(OUT, "reel-audio.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())

    # The voice level per video frame (RMS, 0..1), smoothed over three frames as the app smooths it.
    frames = int(round(total * FPS))
    hop = SR // FPS
    rms = np.array([np.sqrt(np.mean(voice[i * hop:(i + 1) * hop] ** 2)) if i * hop < n else 0 for i in range(frames)])
    rms = np.clip(rms / np.percentile(rms[rms > 0.005], 90), 0, 1)
    rms = np.convolve(rms, np.ones(3) / 3, "same")
    timeline = {
        "fps": FPS,
        "duration": frames,
        "card": round(card * FPS),
        "beats": [{"state": s, "from": round(at * FPS), "text": text, **({"who": m["who"], "end": round(m["end"] * FPS)} if m else {})}
                  for s, at, text, m in beats],
        "level": [round(float(x), 3) for x in rms],
    }
    with open(os.path.join(ROOT, "src", "reel-timeline.json"), "w") as f:
        json.dump(timeline, f)
    print(f"{total:.1f} s, {frames} frames, end card at {card:.1f} s")
    for b in timeline["beats"]:
        print(f"  {b['from'] / FPS:5.2f}  {b['state']:<9} {b['text']}")


if __name__ == "__main__":
    main()
