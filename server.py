"""PC Control MCP server: gives Claude Desktop access to files, shell, apps, windows, keyboard, mouse, screen,
clipboard and processes."""
import ctypes
import io
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import psutil
from mcp.server.fastmcp import FastMCP, Image
from PIL import ImageGrab

mcp = FastMCP("pc-control")
MAX_READ = 200_000  # chars; keeps huge files from flooding the context
try:  # real pixels everywhere, so click() lands where screenshot() shows things on 125% / 150% scaled displays
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except (AttributeError, OSError):
    pass


_YES = {"yes", "yeah", "yep", "yup", "sure", "okay", "ok", "confirm", "confirmed", "go", "proceed", "haan"}
_NO = {"no", "nope", "don't", "dont", "stop", "cancel", "not", "nahi", "mat"}
# shortcut: keyword match only, a disguised destructive command slips through; upgrade to an allowlist if that matters
# (?<![-\w]) / (?![-\w]): whole command words only, so parameters like -Format or cmdlets like Format-Table don't match
_RISKY = re.compile(r"(?<![-\w])(remove-item|rm|rmdir|del|erase|rd|format|format-volume|clear-disk|initialize-disk|"
                    r"remove-partition|stop-process|kill|taskkill|shutdown|restart-computer|stop-computer|uninstall|"
                    r"uninstall-\w+|remove-appxpackage|clear-content|set-itemproperty|new-itemproperty|"
                    r"remove-itemproperty|reg\s+(?:add|delete|import)|diskpart)(?![-\w])", re.I)


# Who asks "Should I ...?": when the Jarvis engine runs these tools it asks itself, with its own voice and always-on
# ears plus Yes/No buttons in the app (one microphone, no second speech model to load). Otherwise this process asks.
confirm_hook = None  # set by the engine for tools it runs in-process (local and API brains): callable(action) -> bool
CONFIRM_DIR = os.environ.get("JARVIS_CONFIRM_DIR")  # set by the engine when Claude runs this server as its own process


def parse_yes_no(text: str):
    """True for a clear yes, False for a clear no (a no word wins), None if neither was said."""
    words = set(re.findall(r"[a-z']+", text.lower()))
    if words & _NO:
        return False
    return True if words & _YES else None


def _voice_confirm(action: str) -> bool:
    """Ask the user and return True only on a clear yes. Silence or anything unclear counts as no."""
    if confirm_hook:
        return bool(confirm_hook(action))
    if CONFIRM_DIR:
        return _ask_engine(action)
    _say(f"Should I {action}? Say yes or no.")
    try:
        ok = parse_yes_no(_listen(5)) is True
    except Exception:
        return False
    _say("Okay, doing it." if ok else "Cancelled.")
    return ok


def _ask_engine(action: str, timeout: float = 90) -> bool:
    """Hand the question to the Jarvis engine through two small files: <id>.ask from here, <id>.answer back."""
    folder, rid = Path(CONFIRM_DIR), uuid.uuid4().hex
    tmp, ask, answer = folder / f"{rid}.tmp", folder / f"{rid}.ask", folder / f"{rid}.answer"
    try:
        tmp.write_text(action, encoding="utf-8")
        os.replace(tmp, ask)  # the engine never sees a half-written question
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if answer.exists():
                return answer.read_text(encoding="utf-8").strip() == "yes"
            time.sleep(0.1)
        return False
    except OSError:
        return False
    finally:
        for f in (tmp, ask, answer):
            f.unlink(missing_ok=True)


def _declined(action: str) -> str:
    return f"NOT DONE: the user did not confirm {action} (no clear yes). Do not retry unless they ask again."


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


# ---------------- windows, keyboard and mouse: acting inside apps ----------------

_JARVIS_TITLES = {"jarvis", "jarvis setup"}


def _proc_name(h) -> str:
    import win32process
    try:
        return psutil.Process(win32process.GetWindowThreadProcessId(h)[1]).name()
    except (psutil.Error, OSError):
        return "?"


def _windows() -> list:
    """Visible app windows with a title, front to back (skips hidden UWP shells, tool windows and the desktop)."""
    import win32con
    import win32gui
    found = []

    def add(h, _):
        if not win32gui.IsWindowVisible(h) or not win32gui.GetWindowText(h).strip():
            return
        if win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
            return  # e.g. Jarvis's click-through overlay
        cloaked = ctypes.c_int(0)  # suspended Store apps are "visible" but cloaked (not on screen)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if not cloaked.value and win32gui.GetClassName(h) != "Progman":
            found.append(h)

    win32gui.EnumWindows(add, None)
    return found


def _is_jarvis(h) -> bool:
    import win32gui
    return win32gui.GetWindowText(h).strip().lower() in _JARVIS_TITLES and _proc_name(h).lower() in ("electron.exe", "jarvis.exe")


def _find_window(title: str):
    """Window whose title or app name contains `title`. Empty: the window the user is working in, skipping Jarvis's own
    window (people often type to Jarvis and then mean the app behind it)."""
    import win32gui
    wins = _windows()
    if title.strip():
        t = title.strip().lower()
        return next((h for h in wins if t in win32gui.GetWindowText(h).lower()), None) or \
            next((h for h in wins if t in _proc_name(h).lower()), None)
    fg = win32gui.GetForegroundWindow()
    if fg and fg in wins and not _is_jarvis(fg):
        return fg
    return next((h for h in wins if not _is_jarvis(h)), None)


def _focus(h):
    """Bring a window to the front. Windows only lets the foreground app do that, so borrow its input queue briefly."""
    import win32api
    import win32con
    import win32gui
    import win32process
    user32 = ctypes.windll.user32
    if win32gui.IsIconic(h):
        win32gui.ShowWindow(h, win32con.SW_RESTORE)
    fg = win32gui.GetForegroundWindow()
    if fg == h:
        return
    me, other = win32api.GetCurrentThreadId(), (win32process.GetWindowThreadProcessId(fg)[0] if fg else 0)
    attached = bool(other and other != me and user32.AttachThreadInput(me, other, True))
    try:
        user32.BringWindowToTop(h)
        user32.SetForegroundWindow(h)
    finally:
        if attached:
            user32.AttachThreadInput(me, other, False)
    time.sleep(0.25)  # let it take focus before keys arrive


def _target(window_title: str):
    """(handle, label) of the window to act on, focused; (None, error text) if there is none."""
    import win32gui
    h = _find_window(window_title)
    if not h:
        return None, f"Not found: no open window matches '{window_title}'. Use window('list') to see them."
    _focus(h)
    return h, win32gui.GetWindowText(h) or _proc_name(h)


def _send_keys(keys: str):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()  # tools run on worker threads; COM must be initialised per thread
    win32com.client.Dispatch("WScript.Shell").SendKeys(keys)


_WINDOW_ACTIONS = {"focus": "Focused", "minimize": "Minimized", "maximize": "Maximized", "restore": "Restored",
                   "close": "Asked to close"}


@mcp.tool()
def window(action: str = "list", title: str = "") -> str:
    """See and control open windows. action: list, focus, minimize, maximize, restore or close.
    title: part of the window title or app name, e.g. 'notepad', 'chrome', 'camera', 'jarvis'. Empty means the window
    the user is working in (Jarvis's own window is skipped; pass 'jarvis' for it). close works like clicking X, so the
    app may ask to save."""
    import win32con
    import win32gui
    action = action.strip().lower()
    if action == "list":
        fg = win32gui.GetForegroundWindow()
        rows = [f"{'*' if h == fg else ' '} {win32gui.GetWindowText(h)}  ({_proc_name(h)})" for h in _windows()[:40]]
        return "Open windows, front to back (* = active):\n" + "\n".join(rows)
    if action not in _WINDOW_ACTIONS:
        return f"Unknown action '{action}'. Use list, focus, minimize, maximize, restore or close."
    h = _find_window(title)
    if not h:
        return f"Not found: no open window matches '{title}'. Use window('list') to see them."
    name = win32gui.GetWindowText(h) or _proc_name(h)
    if action == "focus":
        _focus(h)
    elif action == "close":
        win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
    else:
        win32gui.ShowWindow(h, {"minimize": win32con.SW_MINIMIZE, "maximize": win32con.SW_MAXIMIZE,
                                "restore": win32con.SW_RESTORE}[action])
    return f"{_WINDOW_ACTIONS[action]}: {name}"


@mcp.tool()
def press_keys(keys: str, window_title: str = "") -> str:
    """Press keys or a keyboard shortcut in a window (focused first). window_title: part of its title or app name;
    empty = the window the user is working in. Keys use SendKeys syntax: ^ = Ctrl, % = Alt, + = Shift, {ENTER} {TAB}
    {ESC} {BACKSPACE} {DEL} {UP} {DOWN} {LEFT} {RIGHT} {HOME} {END} {PGUP} {PGDN} {F1}..{F12}, {DOWN 3} repeats.
    Examples: '^s' save, '^t' new tab, '^l' address bar, '{PGDN}' scroll down a page, ' ' (space) takes the photo
    in the Windows Camera app."""
    h, name = _target(window_title)
    if not h:
        return name
    _send_keys(keys)
    return f"Pressed {keys!r} in {name}"


_SENDKEYS_SPECIAL = re.compile(r"([+^%~(){}\[\]])")


def _literal_keys(text: str) -> str:
    """Plain text -> SendKeys keys that type it literally (+ ^ % ~ ( ) { } [ ] are commands otherwise)."""
    return _SENDKEYS_SPECIAL.sub(r"{\1}", text).replace("\r\n", "\n").replace("\n", "{ENTER}").replace("\t", "{TAB}")


@mcp.tool()
def type_text(text: str, window_title: str = "") -> str:
    """Type text as if on the keyboard into a window (focused first). window_title: part of its title or app name;
    empty = the window the user is working in. New lines press Enter."""
    h, name = _target(window_title)
    if not h:
        return name
    _send_keys(_literal_keys(text))
    return f"Typed {len(text)} characters into {name}"


@mcp.tool()
def click(x: int, y: int, scale: float = 0.5, button: str = "left", double: bool = False) -> str:
    """Click a point on the screen. Take a screenshot first and pass the pixel position you see in it, with the scale
    you took it at (screenshot's default is 0.5). button: left or right."""
    import win32api
    import win32con
    if not 0 < scale <= 4:
        return "Error: scale must be the screenshot's scale, e.g. 0.5"
    flags = {"left": (win32con.MOUSEEVENTF_LEFTDOWN, win32con.MOUSEEVENTF_LEFTUP),
             "right": (win32con.MOUSEEVENTF_RIGHTDOWN, win32con.MOUSEEVENTF_RIGHTUP)}.get(button.lower())
    if not flags:
        return "Error: button must be left or right"
    # screenshot() covers all monitors; its top-left is the virtual screen's origin (negative if a monitor is left of the main one)
    sx = win32api.GetSystemMetrics(win32con.SM_XVIRTUALSCREEN) + round(x / scale)
    sy = win32api.GetSystemMetrics(win32con.SM_YVIRTUALSCREEN) + round(y / scale)
    win32api.SetCursorPos((sx, sy))
    for _ in range(2 if double else 1):
        win32api.mouse_event(flags[0], 0, 0)
        win32api.mouse_event(flags[1], 0, 0)
    return f"{'Double-clicked' if double else 'Clicked'} {button} at screen ({sx}, {sy})"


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
