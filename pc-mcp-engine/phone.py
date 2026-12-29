"""The user's phone, through their own Telegram bot: text and voice notes in; answers, Yes / No buttons, screenshots and voice messages out.

The PC asks Telegram for messages (long polling), so nothing on this computer is reachable from the internet. Only one
Telegram account is obeyed: the one that sent the pairing code shown in the app. Everyone else gets no answer."""
import email.utils
import hmac
import io
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse

import numpy as np
import requests

API = "https://api.telegram.org"
FRESH_SECONDS = 120  # Telegram keeps messages for a day: "shut down" sent while the PC was off must not run hours later
MAX_VOICE_SECONDS = 300
MAX_TEXT = 4096  # Telegram's limit for one message
SR = 16000
HELP = ("Write or send a voice note with what you want done on your PC, for example \"is my download finished?\".\n\n"
        "\"Send a screenshot\" shows you the screen. A voice note is answered with one; or ask for a voice message. "
        "\"Stop\" stops what I'm doing. Before anything risky I ask you with Yes / No buttons.")

log = logging.getLogger("jarvis")
logging.getLogger("urllib3").setLevel(logging.WARNING)  # its debug lines have the address, and the address has the key


class PhoneError(Exception):
    """A call to Telegram failed. Never holds the address: the bot's key is part of it."""

    def __init__(self, text, code=None, wait=0):
        super().__init__(text)
        self.code, self.wait = code, wait


def decode_voice(data: bytes) -> np.ndarray:
    """A voice note (Ogg Opus) as the 16 kHz mono sound Whisper wants."""
    import soundfile
    audio, rate = soundfile.read(io.BytesIO(data), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if rate > SR and rate % SR == 0:  # averaging also removes what 16 kHz can't hold
        n = rate // SR
        return audio[:len(audio) // n * n].reshape(-1, n).mean(axis=1)
    return np.interp(np.arange(0, len(audio), rate / SR), np.arange(len(audio)), audio).astype(np.float32)


def encode_voice(audio: np.ndarray, rate: int) -> bytes:
    """Speech as the Ogg Opus file Telegram plays as a voice message. Opus takes 24 kHz, not every rate."""
    import soundfile
    if rate != 24000:
        audio = np.interp(np.arange(0, len(audio), rate / 24000), np.arange(len(audio)), audio)
    out = io.BytesIO()
    with soundfile.SoundFile(out, "w", 24000, 1, format="OGG", subtype="OPUS") as f:
        for i in range(0, len(audio), 24000):  # in pieces: libsndfile can crash on a long one
            f.write(audio[i:i + 24000].astype(np.float32))
    return out.getvalue()


class Phone(threading.Thread):
    """on_text(text, spoken): a request, written or from a voice note. on_answer(yes, question id) -> False if that question is over. note(text): shown in the app."""

    def __init__(self, key: str, file, on_text, on_answer, transcribe, note):
        super().__init__(daemon=True)
        self.key, self.file = re.sub(r"[\s\u200b]", "", key), file  # copied out of a message or mail it can hold a space
        self.on_text, self.on_answer, self.transcribe, self.note = on_text, on_answer, transcribe, note
        self.bot = self.key.partition(":")[0]  # the bot's public number
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if saved.get("bot") != self.bot:  # another bot: pair again
            saved = {}
        self.owner, self.offset = saved.get("owner"), saved.get("offset", 0)
        self.code = f"{secrets.randbelow(10 ** 8):08d}"
        self.now = time.time()  # Telegram's clock, so a wrong PC clock doesn't make every message look old

    def _save(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"bot": self.bot, "owner": self.owner, "offset": self.offset}), encoding="utf-8")
        os.replace(tmp, self.file)

    # -- Telegram --
    def _call(self, method: str, files=None, http_timeout: float = 10, **fields):
        body = {"data": fields, "files": files} if files else {"json": fields}
        try:
            r = requests.post(f"{API}/bot{self.key}/{method}", timeout=http_timeout, allow_redirects=False, **body)
            answer = r.json()
        except (requests.RequestException, ValueError) as e:
            raise PhoneError(type(e).__name__) from None  # the error's own text has the address in it
        if sent := email.utils.parsedate_tz(r.headers.get("Date", "")):
            self.now = email.utils.mktime_tz(sent)
        if not answer.get("ok"):
            raise PhoneError(answer.get("description", "refused"), answer.get("error_code"),
                             (answer.get("parameters") or {}).get("retry_after", 0))
        return answer["result"]

    @staticmethod
    def _again(what, tries: int = 4):
        """what(), a few times: one slow moment on the network must not lose a message."""
        for n in range(tries):
            try:
                return what()
            except PhoneError as e:
                if (e.code and not e.wait) or n == tries - 1:  # refused: the same again won't help
                    raise
                log.warning("phone: trying again after %s", e)
                time.sleep(min(e.wait or 1, 30))

    def _send(self, method: str, tries: int = 4, **fields):
        """To the owner. The result, or None if it couldn't be sent."""
        if not self.owner:
            return None
        started = time.time()
        try:
            result = self._again(lambda: self._call(method, chat_id=self.owner, **fields), tries)
            if fields.get("files"):  # a screenshot or voice message: "did it arrive?" is answered here
                log.info("phone: %s delivered in %.1f s", method, time.time() - started)
            return result
        except PhoneError as e:
            log.warning("phone: %s failed: %s", method, e)
            return None

    def send(self, text: str):
        for i in range(0, len(text), MAX_TEXT):
            self._send("sendMessage", text=text[i:i + MAX_TEXT])

    def tell(self, text: str):
        """send, without holding up the caller."""
        threading.Thread(target=self.send, args=(text,), daemon=True).start()

    def working(self):
        """Show "typing". In the background: on a slow connection the request must not wait for it."""
        threading.Thread(target=self._send, args=("sendChatAction", 1), kwargs={"action": "typing"}, daemon=True).start()

    def ask(self, text: str, qid: str):
        """A question with Yes / No buttons; the message's number, or None if it couldn't be sent."""
        buttons = [[{"text": "Yes", "callback_data": f"yes:{qid}"}, {"text": "No", "callback_data": f"no:{qid}"}]]
        sent = self._send("sendMessage", text=text[:MAX_TEXT], reply_markup={"inline_keyboard": buttons})
        return sent and sent["message_id"]

    def close(self, message: int, text: str):
        """Replace a question by its outcome; its buttons go."""
        self._send("editMessageText", message_id=message, text=text[:MAX_TEXT])

    def photo(self, jpeg: bytes) -> bool:
        return bool(self._send("sendPhoto", files={"photo": ("screen.jpg", jpeg, "image/jpeg")}, http_timeout=20))

    def voice(self, audio: np.ndarray, rate: int) -> bool:
        return bool(self._send("sendVoice", files={"voice": ("reply.ogg", encode_voice(audio, rate), "audio/ogg")}, http_timeout=20))

    # -- messages in --
    def run(self):
        if not self.owner:
            self.note(f"To connect your phone, open your bot in Telegram and send it this code: {self.code}")
        wait = 5
        while True:
            try:
                updates = self._call("getUpdates", http_timeout=65, offset=self.offset, timeout=50,
                                     allowed_updates=["message", "callback_query"])
                wait = 5
            except PhoneError as e:
                if e.code in (401, 404):
                    self.note("Telegram doesn't accept the bot key, so your phone isn't connected. Check it in Settings.")
                    return
                log.warning("phone: no messages: %s", e)
                time.sleep(e.wait or wait)
                wait = min(wait * 2, 60)
                continue
            for update in updates:
                try:
                    self.offset = update["update_id"] + 1
                    self._save()  # before acting: "restart yourself" must not come back after the restart
                    self.handle(update)
                except Exception:
                    log.exception("phone: a message failed")

    def handle(self, update: dict):
        pressed = update.get("callback_query")
        message = (pressed or update).get("message") or {}
        if (message.get("chat") or {}).get("type") != "private":
            return
        sender = (pressed or message).get("from", {}).get("id")
        if not self.owner:
            return None if pressed else self._pair(message, sender)
        if sender != self.owner:
            return
        if pressed:
            value, _, qid = pressed.get("data", "").partition(":")
            open_ = self.on_answer(value == "yes", qid)
            self._call("answerCallbackQuery", callback_query_id=pressed["id"], text="" if open_ else "That question is over.")
            return
        if self.now - message["date"] > FRESH_SECONDS:
            return self.send("I couldn't be reached when you sent this, so I left it: "
                             f"\"{message.get('text') or 'voice note'}\"\nSend it again if you still want it.")
        if message.get("forward_origin"):  # someone else's words
            return self.send("I don't act on forwarded messages. Tell me yourself what you want.")
        voice = message.get("voice")
        if voice:
            text = self._heard(voice)
        else:
            text = message.get("text", "").strip()
            if not text:
                self.send("I can read text and voice notes only.")
        if text in ("/start", "/help"):
            self.send(HELP)
        elif text:
            self.on_text(text, bool(voice))

    def _pair(self, message: dict, sender: int):
        if not hmac.compare_digest(message.get("text", "").strip().encode(), self.code.encode()):
            self._call("sendMessage", chat_id=message["chat"]["id"], text="Send me the code shown in the app on your PC.")
            return
        self.owner = sender
        self._save()
        self.note("Your phone is connected. Only this Telegram account can use it.")
        self.send(f"Connected.\n\n{HELP}")

    def _download(self, path: str) -> bytes:
        try:
            r = requests.get(f"{API}/file/bot{self.key}/{urllib.parse.quote(path)}", timeout=20, allow_redirects=False)
        except requests.RequestException as e:
            raise PhoneError(type(e).__name__) from None
        if r.status_code != 200:
            raise PhoneError(f"voice note: {r.status_code}", r.status_code)
        return r.content

    def _heard(self, voice: dict) -> str:
        """A voice note as text, shown to the user: what was misheard would otherwise be done unseen."""
        if voice.get("duration", 0) > MAX_VOICE_SECONDS:
            self.send("That voice note is too long. Five minutes is the most I take.")
            return ""
        self.working()
        try:
            path = self._again(lambda: self._call("getFile", file_id=voice["file_id"]))["file_path"]
            text = self.transcribe(decode_voice(self._again(lambda: self._download(path))))
        except Exception:
            log.exception("phone: voice note failed")
            self.send("I couldn't open that voice note. Try again, or write it.")
            return ""
        self.send(f"Heard: \"{text}\"" if text else "I couldn't hear any words in that.")
        return text
