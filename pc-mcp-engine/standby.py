"""Answers the user's phone while Jarvis is off, and starts Jarvis from there. A small program of its own that the app starts:
it outlives the app, and it reads Telegram only while no engine does (two readers would take each other's messages).

python standby.py --data DIR --id ID --name NAME [--starting 1] -- PROGRAM [ARGS...]    (the bot's key in JARVIS_TELEGRAM_KEY)"""
import logging
import logging.handlers
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import phone

DOWN_SECONDS = 60  # off for this long is worth a message; a restart takes less
START_SECONDS = 180
GONE_SECONDS = 600  # an update replaces the app faster than this
POLL_SECONDS = 50
log = logging.getLogger("jarvis")
_held = []


def _lock(f):
    """Take the lock on an open file, or raise OSError. The system frees it when its program ends, however it ends."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def hold(data: Path):
    """The engine: "I read the phone now", until this program ends. Waits for an engine that is still closing, and for a look by running()."""
    data.mkdir(parents=True, exist_ok=True)
    f = open(data / "engine.lock", "ab")
    while True:
        try:
            _lock(f)
            return _held.append(f)
        except OSError:
            time.sleep(0.1)


def running(data: Path) -> bool:
    with open(data / "engine.lock", "ab") as f:
        try:
            _lock(f)
        except OSError:
            return True
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        return False


class Standby(phone.Phone):
    def __init__(self, key: str, data: Path, name: str, launch: list, starting: bool = False):
        super().__init__(key, data / "phone.json", None, None, None, log.info)
        self.data, self.name_, self.launch = data, name, launch
        self.start_words = re.compile(rf"^\W*(?:/start|(?:(?:please|can you|could you|hey)\W+)*(?:re)?(?:start|open|launch|run|boot|wake|turn on)"
                                      rf"(?:\W+(?:up|on|again|yourself|jarvis|{re.escape(name)}))*(?:\W+(?:now|please))*)\W*$", re.I)
        self.down = 0  # since when no engine runs
        self.told = False
        self.starting = time.time() + START_SECONDS if starting else 0  # until when a start may take
        self.left = False  # something was sent that only Jarvis can do
        self.seen = time.time()  # when the app was last there

    def run(self):
        wait = 5
        while True:
            try:
                self.step()
                wait = 5
            except phone.PhoneError as e:
                if e.code in (401, 404):
                    return log.warning("standby: the bot key is not accepted")
                log.info("standby: no messages: %s", e)
                time.sleep(e.wait or wait)
                wait = min(wait * 2, 60)
            except Exception:
                log.exception("standby")
                time.sleep(10)

    def step(self):
        now = time.time()
        if not os.path.isabs(self.launch[0]) or os.path.exists(self.launch[0]):
            self.seen = now
        elif now - self.seen > GONE_SECONDS:
            log.info("standby: the app was removed")
            raise SystemExit  # on a Mac and Linux no uninstaller ends this helper
        if running(self.data):
            self.down, self.told, self.starting = 0, False, 0
            return time.sleep(2)
        self._load()  # the engine may have changed it
        if not self.owner:
            return time.sleep(5)
        self.down = self.down or now
        if self.starting and now > self.starting:
            self.starting, self.told = 0, True
            self.off(f"🔴 {self.name_} didn't start. It may need you at the PC. You can try again:")
        elif not self.told and not self.starting and now - self.down > DOWN_SECONDS:
            self.told = True
            self.off(f"🔴 {self.name_} is off, but your PC is on.", quiet=True)
        due = self.starting or (now + POLL_SECONDS if self.told else self.down + DOWN_SECONDS)
        poll = int(max(1, min(POLL_SECONDS, due - now + 1)))
        updates = self._call("getUpdates", http_timeout=poll + 15, offset=self.offset, timeout=poll,
                             allowed_updates=["message", "callback_query", "message_reaction"])
        if running(self.data):  # started meanwhile: these are for it
            return
        for update in updates:
            if running(self.data):  # one of them can take a while
                return
            self.offset = update["update_id"] + 1
            if update.get("message_reaction"):
                self.missed = [*self.missed, update][-50:]
            self._save()  # before acting, as in phone.py
            try:
                self.handle(update)
            except Exception:
                log.exception("standby: a message failed")
        if self.left and not running(self.data):
            self.left = False
            if self.starting:
                self.away = True
                self._save()
                return self.send(f"{self.name_} is still starting. Send that again when I say it's on.")
            self.told = True
            self.off(f"🔴 {self.name_} is off, so I didn't do that. Your PC is on.\nStart {self.name_}, then send it again.")

    def off(self, text: str, quiet: bool = False):
        self.away = True  # Jarvis says when it is back
        self._save()
        self._send("sendMessage", text=text, disable_notification=quiet, reply_markup={"inline_keyboard": [
            [{"text": f"▶️ Start {self.name_}", "callback_data": "start"}, {"text": "💻 PC status", "callback_data": "status"}]]})

    def handle(self, update: dict):
        pressed = update.get("callback_query")
        message = (pressed or update).get("message") or {}
        sender = (pressed or message).get("from", {}).get("id")
        if (message.get("chat") or {}).get("type") != "private" or not self.owner or sender != self.owner:
            return
        want = ""
        if pressed:
            want = pressed.get("data", "")
            try:
                self._call("answerCallbackQuery", callback_query_id=pressed["id"], text="" if want in ("start", "status") else f"{self.name_} is off.")
            except phone.PhoneError as e:
                if e.code:  # Telegram refuses an answer to an old tap: it was made while the PC was off
                    want = ""
        elif phone.FRESH_SECONDS >= self.now - message["date"] and not message.get("forward_origin"):
            text = message.get("text", "")
            if m := phone.SLASH.match(text):  # from the "/" menu: the words of its quick button
                text = next((w for c, _, w in phone.COMMANDS if c == m[1].lower() and w), text)
            want = "start" if self.start_words.match(text) else "status" if phone.PC_STATUS.match(text) else ""
        if want == "start":
            self.start_jarvis()
        elif want == "status":
            self.send(self.status())
        else:
            self.left = True

    def start_jarvis(self):
        if self.starting:
            return self.send("It's starting. Give it a minute.")
        try:
            how = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
            subprocess.Popen(self.launch, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=self.data, **how)
        except OSError as e:
            log.warning("standby: start failed: %s", e)
            return self.off(f"🔴 I couldn't start {self.name_}. Was it moved or removed?")
        self.starting, self.away = time.time() + START_SECONDS, True
        self._save()
        self.send(f"⏳ Starting {self.name_}. I'll tell you when it's ready.")

    @staticmethod
    def status() -> str:
        """In a program of its own: what it needs would otherwise stay in memory all day."""
        python = re.sub(r"pythonw(?=\.exe$)", "python", sys.executable, flags=re.I)  # the one that can print
        try:
            r = subprocess.run([python, "-c", "import server; print(server.pc_status())"], cwd=Path(__file__).parent, capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=60, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            return r.stdout.strip() or "I couldn't read the PC's status."
        except (OSError, subprocess.SubprocessError):
            return "I couldn't read the PC's status."


def until_replaced(file: Path, own: str):
    """The app writes a new id when it starts a newer helper, and removes the file to end this one."""
    while True:
        try:
            if file.read_text(encoding="utf-8") != own:
                break
        except FileNotFoundError:
            break
        except OSError:
            pass
        time.sleep(1)
    os._exit(0)


def main(argv: list):
    options, launch = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    given = dict(zip(options[::2], options[1::2]))
    data = Path(given["--data"])
    key = os.environ.pop("JARVIS_TELEGRAM_KEY", "")  # taken out: Jarvis and the status program don't get it from here
    handler = logging.handlers.RotatingFileHandler(data / "standby.log", maxBytes=200_000, backupCount=1, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    threading.Thread(target=until_replaced, args=(data / "standby.id", given["--id"]), daemon=True).start()
    if key:
        Standby(key, data, given["--name"], launch, given.get("--starting") == "1").run()


if __name__ == "__main__":
    main(sys.argv[1:])
