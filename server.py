"""PC Control MCP server: gives Claude Desktop access to files, shell, apps, screen, clipboard and processes."""
import io
import os
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import psutil
from mcp.server.fastmcp import FastMCP, Image
from PIL import ImageGrab

mcp = FastMCP("pc-control")
MAX_READ = 200_000  # chars; keeps huge files from flooding the context


_YES = {"yes", "yeah", "yep", "yup", "sure", "okay", "ok", "confirm", "confirmed", "go", "proceed", "haan"}
_NO = {"no", "nope", "don't", "dont", "stop", "cancel", "not", "nahi", "mat"}
# shortcut: keyword match only, a disguised destructive command slips through; upgrade to an allowlist if that matters
# (?<![-\w]) / (?![-\w]): whole command words only, so parameters like -Format or cmdlets like Format-Table don't match
_RISKY = re.compile(r"(?<![-\w])(remove-item|rm|rmdir|del|erase|rd|format|format-volume|clear-disk|initialize-disk|"
                    r"remove-partition|stop-process|kill|taskkill|shutdown|restart-computer|stop-computer|uninstall|"
                    r"uninstall-\w+|remove-appxpackage|clear-content|set-itemproperty|new-itemproperty|"
                    r"remove-itemproperty|reg\s+(?:add|delete|import)|diskpart)(?![-\w])", re.I)


def _voice_confirm(action: str) -> bool:
    """Ask out loud and return True only on a clear spoken yes. Silence or anything unclear counts as no."""
    _say(f"Should I {action}? Say yes or no.")
    try:
        words = set(re.findall(r"[a-z']+", _listen(5).lower()))
    except Exception:
        return False
    ok = bool(words & _YES) and not words & _NO
    _say("Okay, doing it." if ok else "Cancelled.")
    return ok


def _declined(action: str) -> str:
    return f"NOT DONE: the user did not say yes by voice to {action}. Do not retry unless they ask again."


@mcp.tool()
def run_command(command: str, cwd: str = "", timeout: int = 60) -> str:
    """Run a PowerShell command and return stdout/stderr. Commands that delete, kill, uninstall or shut down
    are confirmed with the user by voice automatically."""
    if _RISKY.search(command) and not _voice_confirm(f"run this command: {command[:150]}"):
        return _declined(f"running: {command}")
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=cwd or None, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return f"Timed out after {timeout}s"
    return f"exit={r.returncode}\n{r.stdout}{r.stderr}"[-MAX_READ:]


@mcp.tool()
def list_dir(path: str = "~") -> str:
    """List files and folders in a directory (size in bytes, D = directory)."""
    p = Path(path).expanduser()
    lines = []
    for e in sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
        try:
            lines.append(f"{'D' if e.is_dir() else ' '} {e.stat().st_size if e.is_file() else '':>12} {e.name}")
        except OSError:
            lines.append(f"? {'':>12} {e.name}")
    return f"{p.resolve()}\n" + "\n".join(lines)


@mcp.tool()
def read_file(path: str) -> str:
    """Read a text file."""
    text = Path(path).expanduser().read_text(encoding="utf-8", errors="replace")
    return text if len(text) <= MAX_READ else text[:MAX_READ] + f"\n...[truncated, {len(text)} chars total]"


@mcp.tool()
def write_file(path: str, content: str, append: bool = False) -> str:
    """Write text to a file. Overwriting an existing file is confirmed with the user by voice automatically."""
    p = Path(path).expanduser()
    if p.exists() and not append and not _voice_confirm(f"overwrite {p.name}"):
        return _declined(f"overwriting {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a" if append else "w", encoding="utf-8") as f:
        f.write(content)
    return f"Wrote {len(content)} chars to {p}"


@mcp.tool()
def delete_path(path: str) -> str:
    """Send a file or folder to the Recycle Bin. Confirmed with the user by voice automatically."""
    p = Path(path).expanduser().resolve()
    if not p.exists():
        return f"Not found: {p}"
    if not _voice_confirm(f"delete {p.name}"):
        return _declined(f"deleting {p}")
    # Recycle Bin instead of permanent delete, so mistakes are recoverable
    kind = "DeleteDirectory" if p.is_dir() else "DeleteFile"
    ps = (f"Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::{kind}("
          f"'{str(p).replace(chr(39), chr(39) * 2)}','OnlyErrorDialogs','SendToRecycleBin')")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    return f"Moved to Recycle Bin: {p}" if r.returncode == 0 else f"Failed: {r.stderr}"


@mcp.tool()
def move_path(src: str, dst: str) -> str:
    """Move or rename a file or folder. Refuses to overwrite an existing destination."""
    s, d = Path(src).expanduser(), Path(dst).expanduser()
    if d.exists() and not d.is_dir():
        return f"Destination exists: {d}"
    return f"Moved to {shutil.move(str(s), str(d))}"


@mcp.tool()
def open_item(target: str) -> str:
    """Open a file, folder, URL or app (e.g. 'notepad', 'C:/x.pdf', 'https://...') with its default handler."""
    try:
        os.startfile(target)
    except OSError:
        subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-Process", target])
    return f"Opened {target}"


@mcp.tool()
def screenshot(scale: float = 0.5) -> Image:
    """Take a screenshot of all monitors. scale shrinks it (0.5 = half size) to save tokens."""
    img = ImageGrab.grab(all_screens=True)
    if scale != 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=70)
    return Image(data=buf.getvalue(), format="jpeg")


@mcp.tool()
def get_clipboard() -> str:
    """Get the clipboard text."""
    return subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                          capture_output=True, text=True).stdout


@mcp.tool()
def set_clipboard(text: str) -> str:
    """Put text on the clipboard."""
    subprocess.run(["powershell", "-NoProfile", "-Command", "$input | Set-Clipboard"], input=text, text=True)
    return "Clipboard set"


@mcp.tool()
def list_processes(name_filter: str = "", top: int = 30) -> str:
    """List running processes sorted by memory use, optionally filtered by name."""
    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        if name_filter.lower() in (p.info["name"] or "").lower() and p.info["memory_info"]:
            procs.append((p.info["memory_info"].rss, p.info["pid"], p.info["name"]))
    procs.sort(reverse=True)
    return "\n".join(f"{pid:>7} {rss // 2**20:>7} MB  {name}" for rss, pid, name in procs[:top])


@mcp.tool()
def kill_process(pid: int) -> str:
    """Terminate a process by PID. Confirmed with the user by voice automatically."""
    p = psutil.Process(pid)
    if not _voice_confirm(f"close {p.name().removesuffix('.exe')}"):
        return _declined(f"killing {p.name()} (pid {pid})")
    p.terminate()
    return f"Terminated {p.name()} (pid {pid})"


def _first_mic() -> str:
    """First DirectShow audio input, used when PC_MIC is not set."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                             capture_output=True, encoding="utf-8", errors="replace", timeout=10).stderr
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return next(iter(re.findall(r'"([^"]+)" \(audio\)', out)), "")


# Names from: ffmpeg -list_devices true -f dshow -i dummy
MIC = os.environ.get("PC_MIC") or _first_mic()
WHISPER_MODEL = os.environ.get("PC_WHISPER_MODEL", "small")  # tiny / base / small / medium / large-v3; downloaded on first use
_whisper = None


def _whisper_model(device: str):
    from faster_whisper import WhisperModel
    kind = "float16" if device == "cuda" else "int8"
    try:
        return WhisperModel(WHISPER_MODEL, device=device, compute_type=kind, local_files_only=True)
    except Exception:  # not downloaded yet: fetch it once (if the GPU itself failed, this raises again -> caller uses CPU)
        return WhisperModel(WHISPER_MODEL, device=device, compute_type=kind)


def _get_whisper(cpu: bool = False):
    global _whisper
    if cpu or os.environ.get("PC_WHISPER_DEVICE") == "cpu":
        if cpu or _whisper is None:
            _whisper = _whisper_model("cpu")
        return _whisper
    if _whisper is None:
        # CUDA runtime DLLs (cublas/cudnn) come bundled with the installed torch; ctranslate2 needs them on the path
        import importlib.util
        if (spec := importlib.util.find_spec("torch")) and (lib := Path(spec.origin).parent / "lib").exists():
            os.add_dll_directory(str(lib))
            os.environ["PATH"] = f"{lib}{os.pathsep}{os.environ['PATH']}"
        try:  # lazy: loading takes seconds, only pay it on first listen
            _whisper = _whisper_model("cuda")
        except Exception:
            _whisper = _whisper_model("cpu")
    return _whisper


STATUS_FILE = Path(tempfile.gettempdir()) / "pc_control_status.txt"  # read by the Jarvis engine for voice prompts


def _status(kind: str, text: str = ""):
    """Tell the overlay what is happening: speaking / listening / heard / idle."""
    try:
        STATUS_FILE.write_text(f"{kind}\t{text}", encoding="utf-8")
    except OSError:
        pass  # overlay is optional; never fail a tool because of it


STOP_FILE = Path(tempfile.gettempdir()) / "pc_control_stop_speaking"  # created by the hotkey to interrupt Claude


def _say(text: str):
    """Speak with the in-process Windows SAPI voice (no PowerShell start-up delay); the hotkey can cut it off."""
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()  # tools run on worker threads; COM must be initialised per thread
    STOP_FILE.unlink(missing_ok=True)
    _status("speaking", text)
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    voice.Speak(text, 1)  # 1 = async, so we can poll for a stop request
    while not voice.WaitUntilDone(100):
        if STOP_FILE.exists():
            voice.Speak("", 3)  # async + purge: stops the current sentence immediately
            STOP_FILE.unlink(missing_ok=True)
            break
    _status("idle")


def _listen(seconds: int) -> str:
    _status("listening", f"Listening for {seconds}s...")
    try:
        heard = _record_and_transcribe(seconds)
    except Exception:
        _status("idle")
        raise
    _status("heard", heard or "(nothing heard)")
    return heard


def _record_and_transcribe(seconds: int) -> str:
    wav = Path(tempfile.gettempdir()) / "pc_control_mic.wav"
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "dshow", "-i", f"audio={MIC}",
                        "-t", str(seconds), "-ar", "16000", "-ac", "1", str(wav)],
                       capture_output=True, text=True, timeout=seconds + 30)
    if r.returncode != 0:
        raise RuntimeError(f"Mic recording failed ({MIC}): {r.stderr.strip()}")
    return transcribe(wav)


def transcribe(wav: Path) -> str:
    """Whisper speech-to-text for a 16 kHz mono WAV."""
    import soundfile  # decode ourselves: installed PyAV is too new for faster-whisper's own decoder
    audio, _ = soundfile.read(str(wav), dtype="float32")
    try:  # VAD drops silence/noise hallucinations
        return " ".join(s.text.strip() for s in _get_whisper().transcribe(audio, vad_filter=True)[0]).strip()
    except RuntimeError:  # GPU libs failed at runtime: switch to CPU for this and later calls
        return " ".join(s.text.strip() for s in _get_whisper(cpu=True).transcribe(audio, vad_filter=True)[0]).strip()


@mcp.tool()
def speak(text: str) -> str:
    """Say text out loud through the PC speakers. Use it to talk to the user by voice."""
    _say(text)
    return "Spoken"


@mcp.tool()
def ask_user(question: str, listen_seconds: int = 8) -> str:
    """Ask the user a question out loud, then listen on the microphone and return what they said.
    Use it when you need a decision or missing details, or to confirm a risky action by voice."""
    _say(question)
    answer = _listen(listen_seconds)
    return f"User said: {answer}" if answer else "No answer heard (silence or mic problem). Ask again or continue in text."


@mcp.tool()
def system_info() -> str:
    """CPU, memory, disk and battery status."""
    vm = psutil.virtual_memory()
    lines = [f"{platform.node()} | {platform.platform()}",
             f"CPU {psutil.cpu_percent(interval=0.5)}% of {psutil.cpu_count()} cores",
             f"RAM {vm.used // 2**30}/{vm.total // 2**30} GB ({vm.percent}%)"]
    for d in psutil.disk_partitions():
        try:
            u = psutil.disk_usage(d.mountpoint)
            lines.append(f"Disk {d.mountpoint} {u.used // 2**30}/{u.total // 2**30} GB ({u.percent}%)")
        except OSError:
            pass
    if (b := psutil.sensors_battery()):
        lines.append(f"Battery {b.percent}% {'charging' if b.power_plugged else 'on battery'}")
    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
