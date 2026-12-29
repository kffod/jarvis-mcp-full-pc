"""Two or more of the user's own computers, each with Full PC MCP, working together over their own network.

One computer shows a code, the user types it on the other, and from then on they find each other by themselves:
- every few seconds a computer that misses one of its partners sends "I'm here" (a random id and a port, nothing else) to the network;
- whoever hears it connects, so it is enough if one of the two gets through the other's firewall;
- the connection is TLS. The code proves both ends to each other the first time (an HMAC over the certificate's fingerprint, so nobody in
  between can pass it on), later the certificate must be the same one and a key made from the code opens it.
Nothing listens until the user links a computer, and only addresses on the user's own network are answered.
"""
import base64
import datetime
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import ssl
import struct
import sys
import threading
import time
from pathlib import Path

PORT = 47615  # TCP and UDP; when it is taken any free TCP port is used, the UDP message names it
HELLO_EVERY = 3
SILENCE = 30  # seconds: a computer that was unplugged or fell asleep never says goodbye
CODE_MINUTES = 10
_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no I, O, 0, 1
CODE = re.compile(rf"(?<![A-Z0-9-])([{_LETTERS}]{{4}})[- ]([{_LETTERS}]{{4}})[- ]([{_LETTERS}]{{4}})(?![A-Z0-9-])", re.I)
CHUNK = 256 * 1024
MOST = 2 * 1024 ** 3  # bytes of one file
_FRAME = 1024 * 1024

# macOS blocks the hellos and calls without an error anyone sees until the user allows them
MAC_HINT = ". On this Mac, also check that Jarvis is allowed in System Settings > Privacy & Security > Local Network" if sys.platform == "darwin" else ""

log = logging.getLogger("jarvis")


class LinkError(Exception):
    """Its message is what the user is told."""


def new_code() -> str:
    c = "".join(secrets.choice(_LETTERS) for _ in range(12))
    return f"{c[:4]}-{c[4:8]}-{c[8:]}"


def _stretch(code: str) -> bytes:
    """The code as a key. Slow on purpose: 60 bits, and each guess costs 16 MB and tens of milliseconds."""
    return hashlib.scrypt("".join(CODE.search(code).groups()).upper().encode(), salt=b"full-pc-mcp link", n=2 ** 14, r=8, p=1, dklen=32)


def _proof(key: bytes, *parts) -> str:
    return hmac.new(key, json.dumps(parts).encode(), hashlib.sha256).hexdigest()


def _same(a, b) -> bool:
    return hmac.compare_digest(str(a).encode(), str(b).encode())


def _clean(name, most: int = 40) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in str(name)).split())[:most] or "PC"


def _certificate(folder: Path) -> tuple:
    """This computer's own certificate, made once. Only its fingerprint matters: no authority signs it."""
    cert, key = folder / "link.crt", folder / "link.key"
    if not (cert.exists() and key.exists()):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        folder.mkdir(parents=True, exist_ok=True)
        k = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Full PC MCP")])
        now = datetime.datetime.now(datetime.timezone.utc)
        c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(now - datetime.timedelta(days=2)).not_valid_after(now + datetime.timedelta(days=36500)).sign(k, hashes.SHA256()))
        _private(key, k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        _private(cert, c.public_bytes(serialization.Encoding.PEM))
    return cert, key


def _private(path: Path, data: bytes):
    """Write a file only this user can read (on Windows the profile folder sees to that)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    os.replace(tmp, path)


class Wire:
    """JSON messages over one TLS connection, each with its length in front. One thread reads while others write, which an ssl socket
    can't take on every Python version; so the encryption is done here, in memory and under a lock."""

    def __init__(self, sock, tls: ssl.SSLContext, server: bool):
        self.sock, self.lock, self.sending = sock, threading.Lock(), threading.Lock()
        self.into, self.out = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = tls.wrap_bio(self.into, self.out, server_side=server)
        self._step(self.tls.do_handshake)

    def _step(self, do):
        """Do it, fetching from the network whatever it still needs."""
        while True:
            try:
                with self.lock:
                    done = do()
                self._flush()
                return done
            except ssl.SSLWantReadError:
                self._flush()
            except ssl.SSLZeroReturnError:
                raise ConnectionError("closed") from None
            data = self.sock.recv(65536)
            if not data:
                raise ConnectionError("closed")
            with self.lock:
                self.into.write(data)

    def _flush(self):
        if self.out.pending:
            with self.sending:  # taken out and sent in one go: the order matters
                with self.lock:
                    data = self.out.read()
                self.sock.sendall(data)

    def send(self, message: dict):
        data = json.dumps(message).encode()
        with self.lock:
            self.tls.write(struct.pack(">I", len(data)) + data)
        self._flush()

    def _exactly(self, n: int) -> bytes:
        got = bytearray()
        while len(got) < n:
            part = self._step(lambda: self.tls.read(n - len(got)))
            if not part:
                raise ConnectionError("closed")
            got += part
        return bytes(got)

    def read(self, most: int = _FRAME) -> dict:
        n, = struct.unpack(">I", self._exactly(4))
        if n > most:
            raise ConnectionError("message too long")
        message = json.loads(self._exactly(n))
        if not isinstance(message, dict):
            raise ConnectionError("not a message")
        return message

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class Partner:
    """A connected computer. Either side can ask: {"id", "op", ...}; everything about that request comes back with "re"."""

    def __init__(self, links, pid: str, wire: Wire):
        self.links, self.id, self.wire = links, pid, wire
        self.waiting = {}  # request id -> its Call
        self.serving = {}  # request id -> the Served one
        self.heard = time.monotonic()

    @property
    def name(self):
        return self.links.partners.get(self.id, {}).get("name", "the other PC")

    def run(self):
        try:
            self.wire.sock.settimeout(SILENCE)
            threading.Thread(target=self._beat, daemon=True).start()
            while True:
                m = self.wire.read()
                self.heard = time.monotonic()
                if "re" in m:
                    if call := self.waiting.get(m["re"]):
                        call.take(m)
                elif m.get("op") == "answer":
                    if s := self.serving.get(m.get("to")):
                        s.answered(m)
                elif m.get("op") == "stop":
                    if s := self.serving.get(m.get("to")):
                        s.stop()
                elif "id" in m:
                    served = self.serving[m["id"]] = Served(self, m)
                    threading.Thread(target=self._serve, args=(served,), daemon=True).start()
        except (OSError, ValueError, ConnectionError, struct.error):
            pass
        finally:
            self.wire.close()
            for call in list(self.waiting.values()):
                call.take({"end": True, "error": f"the connection to {self.name} was lost"})
            for s in list(self.serving.values()):
                s.stop()
            self.links.gone(self)

    def _beat(self):
        while self.links.online.get(self.id) is self:
            time.sleep(SILENCE / 6)
            try:
                self.wire.send({"op": "beat"})
            except OSError:
                return self.wire.close()

    def _serve(self, served):
        try:
            self.links.serve(served)
            served.reply(end=True)
        except LinkError as e:
            served.reply(end=True, error=str(e))
        except Exception as e:
            log.exception("link: a request from another PC failed")
            served.reply(end=True, error=f"it failed there ({type(e).__name__})")
        finally:
            self.serving.pop(served.id, None)


class Call:
    """A request to the other computer, and what comes back for it."""

    def __init__(self, partner: Partner, **what):
        self.partner, self.id = partner, secrets.token_hex(8)
        self.got, self.more = [], threading.Condition()
        partner.waiting[self.id] = self
        self.send(id=self.id, **what)

    def send(self, **message):
        try:
            self.partner.wire.send(message)
        except OSError:
            self.close()
            raise LinkError(f"the connection to {self.partner.name} was lost") from None

    def take(self, message: dict):
        with self.more:
            while len(self.got) > 64 and "end" not in message:  # a file faster than the disk
                if not self.more.wait(60):
                    break
            self.got.append(message)
            self.more.notify_all()

    def messages(self, seconds: float, stopped=lambda: False):
        """Every message until the last one. seconds: the longest silence."""
        end = time.monotonic() + seconds
        try:
            while True:
                with self.more:
                    if not self.got:
                        self.more.wait(0.2)
                    m = self.got.pop(0) if self.got else None
                    self.more.notify_all()
                if m is None:
                    if stopped() or time.monotonic() > end:
                        self.send(op="stop", to=self.id)
                        raise LinkError("stopped" if stopped() else f"{self.partner.name} did not answer in time")
                    continue
                if m.get("error"):
                    raise LinkError(_clean(m["error"], 300))
                if m.get("end"):
                    return
                yield m
                end = time.monotonic() + seconds
        finally:
            self.close()

    def close(self):
        self.partner.waiting.pop(self.id, None)


class Served:
    """A request from the other computer, while this one works on it."""

    def __init__(self, partner: Partner, message: dict):
        self.partner, self.id, self.message = partner, message["id"], message
        self.stopped, self.on_stop = False, None
        self.questions = {}  # number -> [event, answer]

    def reply(self, **what):
        try:
            self.partner.wire.send({"re": self.id, **what})
        except OSError:
            self.stopped = True

    def ask(self, question: str, seconds: float) -> bool:
        """A yes or no from the user, who is at the other computer."""
        n = secrets.token_hex(4)
        q = self.questions[n] = [threading.Event(), False]
        self.reply(ask=question[:600], n=n)
        q[0].wait(seconds)
        del self.questions[n]
        return q[1]

    def answered(self, m: dict):
        if q := self.questions.get(m.get("n")):
            q[1] = m.get("yes") is True
            q[0].set()

    def stop(self):
        self.stopped = True
        for q in list(self.questions.values()):
            q[0].set()
        if self.on_stop:
            self.on_stop()

    def send_file(self, path: Path):
        size = path.stat().st_size
        if size > MOST:
            raise LinkError(f"{path.name} is over 2 GB")
        self.reply(file=path.name, size=size)
        with open(path, "rb") as f:
            while part := f.read(CHUNK):
                if self.stopped:
                    raise LinkError("stopped")
                self.reply(part=base64.b64encode(part).decode())


def receive(call: Call, folder: Path, save, seconds: float = 60, stopped=lambda: False, on_question=lambda question: False) -> tuple:
    """What a Call brings: (its texts, the path of its file or None). The file is saved with save(folder, name, temporary file)."""
    f, tmp, texts, left = None, None, [], 0
    try:
        for m in call.messages(seconds, stopped):
            if "ask" in m:
                call.send(op="answer", to=call.id, n=m.get("n"), yes=on_question(str(m["ask"])))
            elif "text" in m:
                texts.append(str(m["text"])[:20000])
            elif "file" in m and not f:
                name, left = str(m["file"]), int(m["size"])
                folder.mkdir(parents=True, exist_ok=True)
                tmp = folder / f".{secrets.token_hex(8)}.part"  # under its own name only when all of it is here
                f = open(tmp, "xb")
            elif "part" in m and f:
                data = base64.b64decode(m["part"], validate=True)
                left -= len(data)
                if left < 0:
                    raise LinkError("more arrived than the file's size")
                f.write(data)
        if left:
            raise LinkError("the file did not arrive completely")
        if not f:
            return texts, None
        f.close()
        return texts, save(folder, name, tmp)
    finally:
        if f:
            f.close()
            tmp.unlink(missing_ok=True)


class Links:
    """serve(Served): do what another computer asks. note(text): tell the user."""

    def __init__(self, folder: Path, serve, note, name: str = "", port: int = PORT, allowed=None):
        self.folder, self.serve, self.note, self.port = Path(folder), serve, note, port
        self.name = _clean(name or socket.gethostname().split(".")[0])
        self.allowed = allowed or (lambda ip: ipaddress.ip_address(ip).is_private)
        self.file = self.folder / "link.json"
        try:
            saved = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.id = saved.get("id") or secrets.token_hex(8)
        self.partners = saved.get("partners", {})  # id -> {"name", "key", "print"}
        self.online = {}  # id -> Partner
        self.code, self.key, self.code_until, self.used = None, b"", 0.0, ""
        self.offers = {}  # token -> a file the other computer may fetch now
        self.lock = threading.RLock()
        self.dialing, self.running, self.udp, self.tcp = set(), False, None, None
        if self.partners:
            self.start()

    def _save(self):
        _private(self.file, json.dumps({"id": self.id, "partners": self.partners}).encode())

    # -- what the user does --
    def show_code(self) -> str:
        """A new code to type on the other computer."""
        self._pairing(new_code())
        return self.code

    def join(self, code: str, seconds: float = 25) -> str:
        """The code the other computer shows; returns that computer's name."""
        before = {i: p["key"] for i, p in self.partners.items()}
        self._pairing(code)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.1)
            if new := [p["name"] for i, p in list(self.partners.items()) if before.get(i) != p["key"]]:
                return new[0]
        self.code = None
        raise LinkError("no computer with that code was found. Check the code, that both are on the same network, and that the firewall "
                        "question on either one was answered with Allow" + MAC_HINT)

    def rename(self, pid: str, name: str) -> str:
        with self.lock:
            self.partners[pid]["name"] = self._free_name(name, pid)
            self._save()
        return self.partners[pid]["name"]

    def _free_name(self, name: str, pid: str) -> str:
        name, taken = _clean(name), {p["name"].lower() for i, p in self.partners.items() if i != pid}
        return next(n for n in (name, *(f"{name} {i}" for i in range(2, 99))) if n.lower() not in taken)

    def forget(self, pid: str):
        with self.lock:
            self.partners.pop(pid, None)
            self._save()
        if p := self.online.pop(pid, None):
            p.wire.close()

    def which(self, name: str = "") -> str:
        """The id of the computer the user means; the only one if they named none."""
        if not self.partners:
            raise LinkError("no other computer is linked yet. Say 'link another PC' on one, then type the code it shows on the other")
        name = re.sub(r"^\W*(?:(?:the|my)\W+)?(?:other\W*(?:pc|computer|one)?\W*$)?", "", name, flags=re.I)
        said = re.sub(r"\W|_", "", name).lower()
        plain = {i: re.sub(r"\W|_", "", p["name"]).lower() for i, p in self.partners.items()}
        hits = [i for i in plain if plain[i] == said] or [i for i in plain if said in plain[i]]
        names = ", ".join(p["name"] for p in self.partners.values())
        if len(hits) != 1:
            raise LinkError(f"which computer? Linked are: {names}" if hits or not said else f"no linked computer is called {_clean(name)}. Linked are: {names}")
        return hits[0]

    def find(self, name: str = "") -> Partner:
        pid = self.which(name)
        if not (p := self.online.get(pid)):
            raise LinkError(f"{self.partners[pid]['name']} can't be reached now. It must be on, on the same network, with Full PC MCP running{MAC_HINT}")
        return p

    # -- finding each other --
    def _pairing(self, code: str):
        key = _stretch(code)
        with self.lock:
            self.code, self.key, self.code_until, self.used = code, key, time.monotonic() + CODE_MINUTES * 60, ""
        self.start()

    @property
    def pairing(self) -> bool:
        if self.code and time.monotonic() > self.code_until:
            self.code = None
        return bool(self.code)

    def start(self):
        with self.lock:
            if self.running:
                return
            self.cert, key = _certificate(self.folder)
            self.print = hashlib.sha256(ssl.PEM_cert_to_DER_cert(self.cert.read_text())).hexdigest()
            self.server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.server_tls.minimum_version = ssl.TLSVersion.TLSv1_3
            self.server_tls.load_cert_chain(self.cert, key)
            self.client_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            self.client_tls.minimum_version = ssl.TLSVersion.TLSv1_3
            self.client_tls.check_hostname, self.client_tls.verify_mode = False, ssl.CERT_NONE  # the fingerprint is checked instead (_greet)
            self.tcp = socket.socket()
            if os.name != "nt":
                self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                self.tcp.bind(("", self.port))
            except OSError:
                self.tcp.bind(("", 0))
            self.tcp.listen(8)
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                self.udp.bind(("", self.port))
            except OSError:  # another program has it: this computer can still call, only not hear
                self.udp.bind(("", 0))
                log.warning("link: UDP port %s is used by another program, so linked computers must find this one the other way round", self.port)
            self.running = True
        for job in (self._accept, self._hear, self._call_out):
            threading.Thread(target=job, daemon=True).start()

    def close(self):
        self.running = False
        for s in (self.tcp, self.udp):
            if s:
                try:
                    s.shutdown(socket.SHUT_RDWR)  # Linux: a thread waiting on it would keep it open
                except OSError:
                    pass
                s.close()
        for p in list(self.online.values()):
            p.wire.close()

    def _targets(self) -> set:
        """Where "I'm here" goes: each network's broadcast address."""
        import psutil
        found = {"255.255.255.255"}
        for addresses in psutil.net_if_addrs().values():
            for a in addresses:
                if a.family == socket.AF_INET and a.netmask and self.allowed(a.address):
                    net = ipaddress.ip_network(f"{a.address}/{a.netmask}", strict=False)
                    if net.prefixlen < 31:
                        found.add(str(net.broadcast_address))
        return found

    def _call_out(self):
        while self.running:
            if self.pairing or any(i not in self.online for i in self.partners):
                hello = json.dumps({"jarvis": self.id, "port": self.tcp.getsockname()[1], "pairing": self.pairing}).encode()
                for ip in self._targets():
                    try:
                        self.udp.sendto(hello, (ip, self.port))
                    except OSError:
                        pass
            time.sleep(HELLO_EVERY)

    def _hear(self):
        while self.running:
            try:
                data, sender = self.udp.recvfrom(512)
            except OSError:  # Windows reports an unreachable receiver here
                if self.running:
                    time.sleep(0.05)
                continue
            if not self.running:
                return
            try:
                m, ip = json.loads(data), sender[0]
                pid, port = str(m["jarvis"]), int(m["port"])
            except (ValueError, KeyError, TypeError):
                continue
            wanted = (pid in self.partners and pid not in self.online) or (self.pairing and m.get("pairing") is True)
            if pid == self.id or not wanted or not 0 < port < 65536 or not self.allowed(ip) or len(self.dialing) > 8 or pid in self.dialing:
                continue
            self.dialing.add(pid)  # it may be heard on several networks at once
            threading.Thread(target=self._dial, args=(ip, port, pid), daemon=True).start()

    # -- the connection --
    def _accept(self):
        busy = threading.BoundedSemaphore(16)  # strangers can't pile up threads

        def welcome(sock, ip):
            try:
                self._greet(sock, True)
            except (OSError, ValueError, ConnectionError, KeyError, TypeError, struct.error) as e:
                log.info("link: a connection from %s was refused: %s", ip, e)
                sock.close()
            finally:
                busy.release()
        while self.running:
            try:
                sock, (ip, _) = self.tcp.accept()
            except OSError:
                if self.running:
                    time.sleep(0.05)
                continue
            if not self.running or not self.allowed(ip) or not busy.acquire(blocking=False):
                sock.close()
                continue
            threading.Thread(target=welcome, args=(sock, ip), daemon=True).start()

    def _dial(self, ip: str, port: int, pid: str):
        try:
            sock = socket.create_connection((ip, port), 5)
            try:
                self._greet(sock, False, pid)
            except BaseException:
                sock.close()
                raise
        except (OSError, ValueError, ConnectionError, KeyError, TypeError, struct.error) as e:
            log.info("link: %s did not connect: %s", ip, e)
        finally:
            self.dialing.discard(pid)

    def _greet(self, sock, server: bool, pid: str = ""):
        """Who is it? The caller proves itself first, over a connection it knows ends at the right computer or, with a code, whose
        certificate is part of the proof. Both proofs name the certificate, so someone in between can't hand them on."""
        sock.settimeout(8)
        wire = Wire(sock, self.server_tls if server else self.client_tls, server)
        if server:
            m = wire.read(4096)
            pid, nonce = str(m["me"]), str(m["nonce"])
            known = self.partners.get(pid)
            if m.get("pair"):
                with self.lock:
                    # used up by the first computer; that one may ask again, if the answer was lost
                    if not (self.pairing or (pid == self.used and time.monotonic() < self.code_until)) or \
                            not _same(m["proof"], _proof(self.key, "caller", self.print, nonce, pid, m["print"])):
                        raise ConnectionError("wrong code")
                    self._remember(pid, m["name"], m["print"])
                    code_key, self.code, self.used = self.key, None, pid
                wire.send({"me": self.id, "name": self.name, "proof": _proof(code_key, "host", self.print, nonce, self.id)})
            else:
                if not known or not _same(m["proof"], _proof(bytes.fromhex(known["key"]), "caller", self.print, nonce, pid)):
                    raise ConnectionError("not linked")
                wire.send({"proof": _proof(bytes.fromhex(known["key"]), "host", self.print, nonce, self.id)})
        else:
            theirs = hashlib.sha256(wire.tls.getpeercert(binary_form=True)).hexdigest()
            nonce, known = secrets.token_hex(16), self.partners.get(pid)
            if self.pairing:
                code_key = self.key
                wire.send({"pair": True, "me": self.id, "name": self.name, "nonce": nonce, "print": self.print,
                           "proof": _proof(code_key, "caller", theirs, nonce, self.id, self.print)})
                m = wire.read(4096)
                if m["me"] != pid or not _same(m["proof"], _proof(code_key, "host", theirs, nonce, pid)):
                    raise ConnectionError("wrong code")
                with self.lock:
                    if code_key != self.key:
                        raise ConnectionError("a newer code is in use")
                    self._remember(pid, m["name"], theirs)
                    self.code, self.used = None, pid
            else:
                if not known or not _same(known["print"], theirs):
                    raise ConnectionError("another certificate than before")
                wire.send({"me": self.id, "nonce": nonce, "proof": _proof(bytes.fromhex(known["key"]), "caller", theirs, nonce, self.id)})
                if not _same(wire.read(4096)["proof"], _proof(bytes.fromhex(known["key"]), "host", theirs, nonce, pid)):
                    raise ConnectionError("wrong key")
        partner = Partner(self, pid, wire)
        with self.lock:
            # both may have called at once: both ends keep the connection the computer with the smaller id made
            old = self.online.get(pid)
            if old and (self.id < pid) == server and time.monotonic() - old.heard < 10:
                raise ConnectionError("already connected")
            self.online[pid] = partner
        if old:
            old.wire.close()
        log.info("link: %s is connected", partner.name)
        threading.Thread(target=partner.run, daemon=True).start()

    def _remember(self, pid: str, name: str, fingerprint: str):
        if not re.fullmatch(r"[0-9a-f]{16}", pid) or pid == self.id or not re.fullmatch(r"[0-9a-f]{64}", str(fingerprint)):
            raise ConnectionError("not a proper answer")
        key = _proof(self.key, "partners", *sorted((self.id, pid)))  # the same on both, also when both called at once
        if self.partners.get(pid, {}).get("key") == key:
            return
        with self.lock:
            self.partners[pid] = {"name": self._free_name(name, pid), "key": key, "print": fingerprint}
            self._save()
            self.online.pop(pid, None)
        self.note(f"Linked with {self.partners[pid]['name']}. You can now ask for things on it, for example: ask {self.partners[pid]['name']} how much disk space is left.")

    def gone(self, partner: Partner):
        with self.lock:
            if self.online.get(partner.id) is partner:
                del self.online[partner.id]
                log.info("link: %s is gone", partner.name)
