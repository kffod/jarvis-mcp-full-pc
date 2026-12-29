"""Tests for linking computers (link.py) and how the engine uses it: real connections between two "computers" on this one."""
import base64
import json
import os
import re
import socket
import ssl
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from support import engine, server
import link
import phone


def until(seen, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if seen():
            return True
        time.sleep(0.02)
    return False


def free_port():
    """Free for TCP and UDP."""
    while True:
        with socket.socket() as s, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            s.bind(("", 0))
            try:
                u.bind(s.getsockname())
                return s.getsockname()[1]
            except OSError:
                pass


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.notes, self.asked, self.port = [], [], free_port()
        patch = mock.patch.object(link, "HELLO_EVERY", 0.1)
        patch.start()
        self.addCleanup(patch.stop)

    def links(self, name, serve=None, **kw):
        def nothing(served):
            self.asked.append(served.message)
        l = link.Links(self.dir / name, serve or nothing, self.notes.append, name, kw.pop("port", self.port), **kw)
        self.addCleanup(l.close)
        return l

    def pair(self, a, b):
        name = b.join(a.show_code())
        self.assertTrue(until(lambda: a.online and b.online))
        time.sleep(0.3)  # both may have called at once: one connection is dropped
        self.assertTrue(until(lambda: a.online and b.online))
        return name


class Pairing(Case):
    def test_one_code_links_both_and_is_used_up(self):
        a, b = self.links("Desk"), self.links("Laptop")
        self.assertEqual((a.running, b.running), (False, False))  # nothing listens before
        code = a.show_code()
        self.assertRegex(code, r"^[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.assertEqual(b.join(f" {code.lower().replace('-', ' ')} "), "Desk")
        self.assertTrue(until(lambda: [p["name"] for p in a.partners.values()] == ["Laptop"]))
        self.assertFalse(a.pairing or b.pairing)
        self.assertEqual(next(iter(a.partners.values()))["key"], next(iter(b.partners.values()))["key"])
        third = self.links("Third")
        with self.assertRaises(link.LinkError):
            third.join(code, 1)
        self.assertFalse(third.partners)

    def test_both_calling_at_once_end_with_one_key_and_one_connection(self):
        for n in range(8):
            a, b = (self.links(f"{side}{n}", port=free_port()) for side in ("Desk", "Laptop"))
            with mock.patch.object(link.Links, "_targets", lambda s: set()):  # no hello: the calls are made here
                b._pairing(a.show_code())
                calls = [threading.Thread(target=x._dial, args=("127.0.0.1", y.port, y.id)) for x, y in ((a, b), (b, a))]
                [c.start() for c in calls], [c.join() for c in calls]
                self.assertEqual(a.partners[b.id]["key"], b.partners[a.id]["key"])
                self.assertTrue(until(lambda: a.online and b.online))
                self.assertFalse(a.pairing or b.pairing)
                time.sleep(0.1)
                self.assertTrue(until(lambda: a.online and b.online))
                got = []
                a.serve = lambda s: got.append(s.message["op"])
                self.assertEqual(link.receive(link.Call(b.find(), op="hi"), self.dir, None), ([], None))
                self.assertEqual(got, ["hi"])

    def test_a_connection_that_dies_at_once_is_not_kept(self):
        a, b = self.links("Desk"), self.links("Laptop")
        self.pair(a, b)
        dead = link.Partner(a, b.id, a.online[b.id].wire)
        dead.wire.close()
        a.online[b.id] = dead
        dead.run()
        self.assertIsNot(a.online.get(b.id), dead)
        self.assertTrue(until(lambda: a.online and b.online))

    def test_a_lost_answer_is_asked_for_again(self):
        a, b = (self.links(name, port=free_port()) for name in ("Desk", "Laptop"))
        with mock.patch.object(link.Links, "_targets", lambda s: set()):
            b._pairing(a.show_code())
            real, wires = link.Wire.send, []

            def lost(wire, message):
                if "pair" not in message and not wires:
                    wires.append(wire)
                    return wire.close()
                real(wire, message)
            with mock.patch.object(link.Wire, "send", lost):
                b._dial("127.0.0.1", a.port, a.id)
                self.assertFalse(b.partners)
                b._dial("127.0.0.1", a.port, a.id)
            self.assertEqual(a.partners[b.id]["key"], b.partners[a.id]["key"])

    def test_a_wrong_or_old_code_links_nothing(self):
        a, b = self.links("Desk"), self.links("Laptop")
        code = a.show_code()
        with self.assertRaises(link.LinkError):
            b.join(link.new_code(), 1)
        self.assertFalse(a.partners or b.partners)
        self.assertTrue(a.pairing)  # a typo doesn't use it up
        a.code_until = 0
        with self.assertRaises(link.LinkError):
            b.join(code, 1)
        self.assertFalse(a.partners or b.partners)

    def test_they_find_each_other_again_after_a_restart(self):
        a, b = self.links("Desk"), self.links("Laptop")
        self.pair(a, b)
        a.close()
        self.assertTrue(until(lambda: not b.online))
        with self.assertRaisesRegex(link.LinkError, "can't be reached"):
            b.find("desk")
        again = self.links("Desk")
        self.assertTrue(until(lambda: again.online and b.online))

    def test_unlinking_closes_the_door(self):
        a, b = self.links("Desk"), self.links("Laptop")
        self.pair(a, b)
        a.forget(b.id)
        self.assertTrue(until(lambda: not b.online))
        time.sleep(0.6)
        self.assertFalse(a.online or b.online)


class Strangers(Case):
    def call(self, a, first):
        """What a computer that made the TLS connection gets for its first message."""
        with socket.create_connection(("127.0.0.1", a.tcp.getsockname()[1]), 5) as s:
            s.settimeout(5)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
            wire = link.Wire(s, tls, False)
            wire.send(first)
            return wire.read()

    def test_nobody_gets_in_without_the_key(self):
        a, b = self.links("Desk"), self.links("Laptop")
        self.pair(a, b)
        key = bytes.fromhex(a.partners[b.id]["key"])
        for first in ({"me": b.id, "nonce": "1", "proof": "0" * 64}, {"me": "nobody", "nonce": "1", "proof": ""}, {"id": "1", "op": "get", "path": "x"}, {}, {"me": b.id, "nonce": "1", "proof": None},
                      {"pair": True, "me": "f" * 16, "name": "x", "nonce": "1", "print": "0" * 64, "proof": "0" * 64},
                      # the right key, but the proof was made for another certificate: passed on by someone in between
                      {"me": b.id, "nonce": "1", "proof": link._proof(key, "caller", "0" * 64, "1", b.id)}):
            with self.assertRaises((OSError, ConnectionError), msg=first):
                self.call(a, first)
        self.assertEqual(self.asked, [])

    def test_the_code_cannot_be_passed_on(self):
        """Someone in between has its own certificate: the caller's proof names that one, so the real computer refuses it."""
        a = self.links("Desk")
        key = link._stretch(a.show_code())
        with self.assertRaises((OSError, ConnectionError)):
            self.call(a, {"pair": True, "me": "e" * 16, "name": "x", "nonce": "1", "print": "1" * 64,
                          "proof": link._proof(key, "caller", "0" * 64, "1", "e" * 16, "1" * 64)})
        self.assertTrue(a.pairing and not a.partners)

    def test_a_partner_with_another_certificate_is_refused(self):
        a, b = self.links("Desk"), self.links("Laptop")
        self.pair(a, b)
        a.close()
        for f in ("link.crt", "link.key"):
            (self.dir / "Desk" / f).unlink()
        self.assertTrue(until(lambda: not b.online))
        b.partners[a.id]["print"] = "0" * 64
        self.links("Desk")
        time.sleep(0.8)
        # b calls only to a computer with the certificate it knows; a stranger's proof can't be made without the key either way
        with self.assertLogs("jarvis", "INFO") as logs:
            b._dial("127.0.0.1", self.port, a.id)
        self.assertIn("another certificate", " ".join(logs.output))

    def test_only_the_own_network_is_answered(self):
        a = self.links("Desk", allowed=lambda ip: False)
        a.show_code()
        with self.assertRaises((OSError, ConnectionError)):
            self.call(a, {"pair": True})
        for ip, ok in (("8.8.8.8", False), ("192.168.1.5", True), ("100.101.1.1", True), ("172.20.0.3", True)):
            self.assertEqual(engine.on_own_network(ip), ok, ip)

    def test_the_hello_gives_nothing_away(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other, self.assertLogs("jarvis", "WARNING"):
            other.bind(("", self.port))  # another program has the port: it is said in the log, and this PC still calls
            other.settimeout(10)
            self.links("Desk").show_code()
            self.assertEqual(set(json.loads(other.recv(512))), {"jarvis", "port", "pairing"})


class Requests(Case):
    def test_files_arrive_whole_or_not_at_all(self):
        data = os.urandom(1_500_000)
        (self.dir / "a b.bin").write_bytes(data)
        (self.dir / "empty.txt").write_bytes(b"")

        def serve(s):
            if s.message["op"] == "get":
                return s.send_file(self.dir / s.message["path"])
            s.reply(file="../../evil.txt" if s.message["op"] == "evil" else "half.txt", size=4)
            s.reply(part=base64.b64encode({"half": b"ab", "evil": b"abcd", "more": b"abcdef"}[s.message["op"]]).decode())
        a, b = self.links("Desk", serve), self.links("Laptop")
        self.pair(a, b)
        into = self.dir / "in"
        get = lambda **what: link.receive(link.Call(b.find(), **what), into, phone.save_file)[1]
        self.assertEqual(get(op="get", path="a b.bin").read_bytes(), data)
        self.assertEqual(get(op="get", path="a b.bin").name, "a b (2).bin")
        self.assertEqual(get(op="get", path="empty.txt").read_bytes(), b"")
        self.assertEqual(get(op="evil"), into / "evil.txt")  # a path in the name stays in the folder
        for op in ("half", "more"):
            with self.assertRaises(link.LinkError):
                get(op=op)
        self.assertEqual(sorted(p.name for p in into.iterdir()), ["a b (2).bin", "a b.bin", "empty.txt", "evil.txt"])

    def test_names(self):
        a = self.links("Desk")
        a.partners = {"1": {"name": "OFFICE-PC"}, "2": {"name": "Laptop"}}
        for said, pid in (("office pc", "1"), ("the office", "1"), ("my laptop", "2"), ("LAPTOP", "2")):
            self.assertEqual(a.which(said), pid, said)
        for said in ("", "the other pc", "phone", "p"):
            with self.assertRaises(link.LinkError, msg=said):
                a.which(said)
        del a.partners["2"]
        for said in ("", "the other pc", "my other computer"):
            self.assertEqual(a.which(said), "1", said)
        with self.assertRaises(link.LinkError):  # never another computer than the one they said
            a.which("laptop")


class Commands(unittest.TestCase):
    def test_what_needs_no_brain(self):
        for text, want in {
            "link another PC": ("link_new", {}), "Connect my laptop": ("link_new", {}), "pair a computer please": ("link_new", {}), "show me the link code": ("link_new", {}),
            "link ABCD-EFGH-JKLM": ("link_join", {"code": "ABCD-EFGH-JKLM"}), "abcd-efgh-jklm": ("link_join", {"code": "ABCD-EFGH-JKLM"}),
            "link with the code abcd efgh jklm": ("link_join", {"code": "ABCD-EFGH-JKLM"}),
            "ask my office pc to open notepad": ("other_pc", {"action": "ask", "pc": "my office pc", "text": "open notepad"}),
            "on Laptop, how much space is left?": ("other_pc", {"action": "ask", "pc": "Laptop", "text": "how much space is left?"}),
            "tell the other computer to lock itself": ("other_pc", {"action": "ask", "pc": "the other computer", "text": "lock itself"}),
            "which PCs are linked?": ("other_pc", {"action": "list"}), "unlink laptop": ("link_end", {"pc": "laptop"}),
            "call office pc desktop": ("link_name", {"pc": "office pc", "name": "desktop"}),
            "play that game": None, "connect to wifi": None, "ask me later": None, "call mom": None, "forget it": None, "on monday, remind me": None, "open my computer": None, "link in the chat": None,
        }.items():
            self.assertEqual(engine.link_command(text, ["Office PC", "Laptop"]), want, text)
        self.assertIsNone(engine.link_command("ask laptop to sleep", []))


class ThroughTheEngine(Case):
    """This engine and another computer, in both roles."""

    def setUp(self):
        super().setUp()
        self.eng = eng = engine.Engine()
        self.said, self.prompts = [], []
        eng.speaker = types.SimpleNamespace(busy=False, said=[], say=self.said.append, wait_idle=lambda: None, interrupt=lambda: None,
                                            synth=lambda text: np.zeros(2400, np.float32))
        self.work = lambda turn: turn.say("Done it.")
        test = self

        class Brain:
            def available(self):
                return True

            def ask(self, text, turn, lessons):
                test.prompts.append((text, lessons))
                test.work(turn)
                return True

            def cancel(self):
                pass
        off = types.SimpleNamespace(available=lambda: False)
        eng.brains, eng.brain = {"claude": Brain(), "local": off, "api": off}, "claude"
        eng.ready.set()
        for patch in (mock.patch.object(engine, "emit"), mock.patch.object(server, "downloads_folder", lambda: self.dir / "dl"),
                      mock.patch.object(server, "link_hook", eng.other_pc), mock.patch.object(server, "confirm_hook", eng.confirm)):
            patch.start()
            self.addCleanup(patch.stop)
        eng.links = self.links("Here", eng.link_serve)
        self.there = self.links("There", lambda s: self.serve(s))
        self.pair(eng.links, self.there)

    def ask_here(self, seconds=20, answer=None, **what):
        """The other computer asks this one."""
        return link.receive(link.Call(self.there.find(), **what), self.dir / "got", phone.save_file, seconds, on_question=answer or (lambda q: False))

    def test_a_request_from_the_other_computer(self):
        self.assertEqual(self.ask_here(op="ask", text="open notepad"), (["Done it."], None))
        self.assertEqual(self.said, [])  # not out loud here
        text, lessons = self.prompts[0]
        self.assertEqual(text, "open notepad")
        self.assertTrue(any("other computer, There" in l for l in lessons) and not any("phone" in l for l in lessons))

    def test_the_yes_comes_from_where_the_user_is(self):
        asked = []
        self.work = lambda turn: turn.say("Deleted." if self.eng.confirm("delete x.txt") else "I left it.")
        for yes, want in ((True, "Deleted."), (False, "I left it.")):
            texts, _ = self.ask_here(op="ask", text="delete x.txt", answer=lambda q: asked.append(q) or yes)
            self.assertEqual(texts, [want])
        self.assertEqual(asked, ["Should I delete x.txt?"] * 2)

    def test_files_that_may_hold_passwords_are_asked_about(self):
        secret, plain = self.dir / "passwords.txt", self.dir / "plan.txt"
        secret.write_text("x"), plain.write_text("y")
        asked = []
        with self.assertRaisesRegex(link.LinkError, "NOT DONE"):
            self.ask_here(op="get", path=str(secret), answer=lambda q: asked.append(q) or False)
        self.assertEqual(len(asked), 1)
        self.assertEqual(self.ask_here(op="get", path=str(plain))[1].read_text(), "y")
        with self.assertRaisesRegex(link.LinkError, "full path"):
            self.ask_here(op="get", path="plan.txt")

    def test_local_only_keeps_what_is_here_from_a_cloud_brain(self):
        with mock.patch.dict(engine.CFG, local_only=True):
            for op in ("ask", "get", "status"):
                with self.assertRaisesRegex(link.LinkError, "Local only"):
                    self.ask_here(op=op, text="hi", path="x")
        # and the other way round: they are Local only, so Claude here must not see it
        texts, _ = self.ask_here(op="ask", text="read my notes", home=True)
        self.assertEqual((self.prompts, len(texts)), ([], 1))
        self.assertIn("Local only", texts[0])

    def test_a_stop_there_stops_it_here(self):
        started, let_go = threading.Event(), threading.Event()
        self.addCleanup(let_go.set)

        def work(turn):
            started.set()
            let_go.wait(5)
        self.work = work
        with self.assertRaisesRegex(link.LinkError, "stopped"):
            link.receive(link.Call(self.there.find(), op="ask", text="a long job"), self.dir, phone.save_file, 20, started.is_set)
        self.assertTrue(until(lambda: self.eng.turn > 0))

    def test_no_ping_pong(self):
        got = []
        self.work = lambda turn: (got.append(server.other_pc("ask", "", "do it yourself")), turn.say("ok"))
        self.ask_here(op="ask", text="open notepad")
        self.assertIn("came from another computer", got[0])

    def test_its_screen(self):
        with mock.patch.object(server, "screenshot", lambda scale: types.SimpleNamespace(data=b"jpeg")):
            _, picture = self.ask_here(op="ask", text="send a screenshot")
        self.assertEqual((picture.name, picture.read_bytes()), ("Screen of Here.jpg", b"jpeg"))

    def test_asking_the_other_computer(self):
        def serve(s):
            if s.message["op"] == "ask":
                s.reply(text="yes" if s.ask("Should I delete x.txt?", 5) else "no")
            elif s.message["op"] == "take":
                _, got = link.receive(link.Call(s.partner, op="fetch", token=s.message["token"]), self.dir / "there", phone.save_file)
                s.reply(text=f"it is there as {got.name}")
            elif s.message["op"] == "get":
                raise link.LinkError("there is no file x there")
            else:
                s.reply(text="CPU 3%")
        self.serve = serve
        questions = []
        with mock.patch.object(self.eng, "confirm", lambda action: questions.append(action) or True):
            self.assertEqual(server.other_pc("ask", "there", "delete x.txt"), "yes")
        self.assertEqual(questions, ["delete x.txt (on There)"])
        self.assertEqual(server.other_pc("list"), "There: connected. CPU 3%")
        self.assertEqual(server.other_pc("get", path="C:/x"), "Error: there is no file x there.")
        (self.dir / "plan.txt").write_text("y")
        self.assertIn("it is there as plan.txt", server.other_pc("send", path=str(self.dir / "plan.txt")))
        self.assertEqual((self.dir / "there" / "plan.txt").read_text(), "y")
        self.assertEqual(self.eng.links.offers, {})
        with self.assertRaises(link.LinkError):  # only a file that is being sent can be fetched
            self.ask_here(op="fetch", token=None)

    def test_said_to_this_computer(self):
        self.serve = lambda s: s.reply(text=f"There says {s.message['text']}")
        self.eng.run("ask there to say hello")
        self.assertTrue(until(lambda: self.said))
        self.assertIn("There says say hello", self.said[0])
        self.assertTrue(until(lambda: not self.eng.busy))
        self.assertEqual(self.eng.memory.turns[self.eng.last_turn_id]["reply"], "(private, not kept)")


if __name__ == "__main__":
    unittest.main()
