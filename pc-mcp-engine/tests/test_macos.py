"""What only a Mac does differently: app names, permissions, upper and lower case in paths."""
import base64
import importlib.util
import signal
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from support import engine, server
import link
import pdf

APPLE = unittest.skipUnless(importlib.util.find_spec("Quartz"), "needs pyobjc, which the app's setup installs")


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class Mac(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()

    def test_apps_are_found_by_part_of_their_name(self):
        for name in ("Google Chrome", "Microsoft Word", "Microsoft Teams", "Visual Studio Code", "WordPress", "Notes", "Quick Notes"):
            (self.dir / f"{name}.app").mkdir()
        find = lambda said: [a.stem for a in server._mac_apps(said, (str(self.dir),))]
        self.assertEqual(find("chrome"), ["Google Chrome"])
        self.assertEqual(find("Word"), ["Microsoft Word"])  # whole words: not WordPress
        self.assertEqual(find("vs code"), ["Visual Studio Code"])
        self.assertEqual(find("notes"), ["Notes", "Quick Notes"])
        self.assertEqual((find("excel"), find("")), ([], []))

    def test_open_uses_the_one_app_that_matches_and_never_guesses(self):
        ran = []

        def run(cmd, **kw):
            ran.append(cmd)
            return types.SimpleNamespace(returncode=int(cmd[1] == "-a"), stderr="Unable to find application")
        apps = [Path("/Applications/Google Chrome.app")]
        with mock.patch.object(server.subprocess, "run", run), mock.patch.object(server, "_mac_apps", lambda name: apps):
            self.assertEqual(server._open_unix("chrome"), "Opened Google Chrome")
            self.assertEqual(ran, [["open", "-a", "chrome"], ["open", "/Applications/Google Chrome.app"]])
            apps.append(Path("/Applications/Chrome Beta.app"))
            self.assertIn("several apps", server._open_unix("chrome"))
            apps.clear()
            self.assertIn("Unable to find", server._open_unix("chrome"))

    def test_the_own_folder_is_private_in_any_case(self):
        own = self.dir / "Jarvis" / "data"
        own.mkdir(parents=True)
        (own / "link.json").write_text("{}")
        other = self.dir / "jarvis" / "DATA" / "link.json"
        if not other.exists():
            self.skipTest("this disk tells upper and lower case apart")
        with mock.patch.object(server, "REMINDER_DIR", own / "reminders"):
            self.assertTrue(server.private_file(other.resolve()))
            self.assertFalse(server.private_file(self.dir / "plan.txt"))

    def test_typed_text_is_read_back(self):
        def result(before, after, text="Good morning team"):
            held = [before]
            keys = types.SimpleNamespace(type=lambda t: held.__setitem__(0, after))
            with mock.patch.object(server, "_unix_target", lambda title: ({"pid": 1}, "Notes")), mock.patch.object(server, "_controller", lambda kind: keys), \
                    mock.patch.object(server.mac_ax, "field_text", lambda pid: held[0]), mock.patch.object(server, "_wait_for", lambda test, s: test()):
                return server.type_text(text)
        self.assertIn("and it is there", result("Hi. ", "Hi. Good morning team"))
        self.assertIn("and it is there", result("", "\u201cIt\u2019s 5\u201d", '"it\'s 5"'))  # macOS made the quotes curly
        self.assertIn("and it is there", result("", "->", "->"))
        self.assertIn("did not change", result("Good morning team", "Good morning team"))  # it was there before
        self.assertTrue(result("", "Goo").startswith("Not confirmed"))
        self.assertIn("not checked", result(None, None))
        self.assertEqual(result("", "", "hello\n"), "Typed 6 characters into Notes")  # Enter may have sent it
        self.assertEqual(result("", "Smith", "John\tSmith"), "Typed 10 characters into Notes")  # Tab went to the next field
        self.assertIn("not checked", result(None, None, "John\tSmith"))

    def test_a_password_field_is_never_read(self):
        for about, want in ((("AXTextField", None, "Plans"), "Plans"), (("AXTextArea", None, ""), ""), (("AXTextField", "AXSecureTextField", "secret"), None),
                            (("AXWebArea", None, "page"), None), (("AXTextField", None, 5), None)):
            with mock.patch.object(server.mac_ax, "_app", lambda pid: "app"), mock.patch.object(server.mac_ax, "attr", lambda e, n: "field"), \
                    mock.patch.object(server.mac_ax, "_many", lambda e, n: about):
                self.assertEqual(server.mac_ax.field_text(1), want, about)

    def test_missing_permissions_are_named(self):
        sent = []
        chat = types.SimpleNamespace(send=sent.append)
        with mock.patch.object(server, "screenshot", lambda scale: "Error: allow Screen Recording"):
            engine.Engine._phone_screen(types.SimpleNamespace(phone=None), chat=chat)
        self.assertEqual(sent, ["allow Screen Recording"])
        self.assertIn("Local Network", link.MAC_HINT)
        with mock.patch.object(server.os, "scandir", mock.Mock(side_effect=PermissionError(1, "Operation not permitted"))), \
                mock.patch.object(server, "pc_status", lambda: "ok"), mock.patch.object(server, "CONFIRM_DIR", None):
            self.assertIn("Files & Folders", server.daily_summary())
        with mock.patch.object(server, "downloads_folder", lambda: self.dir / "none"):
            self.assertEqual(server._fresh_downloads(), [])

    def test_a_process_group_that_is_ending_is_no_error(self):
        with mock.patch.object(server.os, "killpg", mock.Mock(side_effect=PermissionError(1, "Operation not permitted"))) as kill:
            server._kill_tree(types.SimpleNamespace(pid=1 << 30))
        kill.assert_called_once_with(1 << 30, signal.SIGKILL)

    def test_pictures_as_file_addresses(self):
        f = self.dir / "a b.png"
        f.write_bytes(b"png")
        for path in (str(f), f.as_uri()):
            self.assertIn(base64.b64encode(b"png").decode(), pdf._image("x", path), path)

    def test_disk_space_counts_the_users_files(self):
        parts = [types.SimpleNamespace(mountpoint="/", fstype="apfs")]
        sizes = {"/": (460, 12, 254, 4.6), server.MAC_DATA: (460, 172, 254, 40.4)}

        def usage(path):
            total, used, free, percent = sizes[path]
            return types.SimpleNamespace(total=total << 30, used=used << 30, free=free << 30, percent=percent)
        with mock.patch.object(server.psutil, "disk_partitions", lambda: parts), mock.patch.object(server.psutil, "disk_usage", usage):
            self.assertIn("Disk / 172/460 GB (40.4%), 254 GB free", server.system_info())


def row(app="Google Chrome", title="Shop", front=True, small=False, pid=7):
    return {"title": title, "app": app, "pid": pid, "front": front, "small": small, "ax": app}


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class Screen(unittest.TestCase):
    """The tools on a pretend screen: no window is touched."""
    def setUp(self):
        self.rows, self.controls, self.menu, self.did = [row()], [], [], []
        import contextlib
        for target, name, new in (
                (server, "_unix_windows", lambda: self.rows), (server, "_need_display", lambda what: None), (server.mac_ax, "windows", lambda: self.rows),
                (server.mac_ax, "page_open", lambda r: contextlib.nullcontext()), (server.mac_ax, "controls", lambda w: self.controls),
                (server.mac_ax, "menu", lambda pid: self.menu), (server.mac_ax, "press", lambda e: self.did.append(("menu", e)) or True),
                (server.mac_ax, "owner_at", lambda x, y: self.over), (server, "_mac_window_do", lambda r, a: self.did.append((a, r["app"])) or True),
                (server, "_pointer_to", lambda x, y: self.did.append(("at", x, y))), (server, "_click_unix", lambda b, n: self.did.append((b, n))),
                (server, "_press_keys_unix", lambda k, t: self.did.append(("keys", k)) or "Pressed"), (server.time, "sleep", lambda s: None),
                (server, "_voice_confirm", lambda q: self.did.append(("asked", q)) or False), (server, "LABELS_FILE", Path(tempfile.mkdtemp()) / "l.json")):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.over = 7

    def control(self, name, kind="button", x=50, y=60):
        return {"name": name, "kind": kind, "x": x, "y": y, "left": x - 9, "top": y - 9}

    def test_every_shortcut_can_be_pressed(self):
        for app, keys in {**server._MAC_KEYS, "other": server._MAC_EDIT}.items():
            for name, k in keys.items():
                if k:
                    server._chords_for_os(server._parse_keys(k), "darwin")  # raises for a key a Mac doesn't have
        known = set(server._MAC_SYSTEM).union(server._MAC_WINDOW, *server._MAC_KEYS.values(), server._SYSTEM_KEYS, *server._APP_KEYS.values())
        self.assertLessEqual(set(server._SHORTCUT_ALIASES.values()), known)
        mean = lambda app, name: server._chords_for_os(server._parse_keys(server._MAC_KEYS[app][name]), "darwin")
        self.assertEqual(mean("Google Chrome", "browser history"), [(("cmd",), "y")])  # not redo
        self.assertEqual(mean("Finder", "parent folder"), [(("cmd",), "up")])
        self.assertEqual(mean("Terminal", "interrupt program"), [(("ctrl",), "c")])
        self.assertEqual(mean("Google Chrome", "next tab"), [(("ctrl",), "tab")])

    def test_shortcuts_go_by_the_app_in_front(self):
        self.assertEqual(server.spoken_shortcut("Open a new tab, please."), "new tab")
        self.assertIn("Did 'new tab'", server.shortcut("new tab"))
        self.assertEqual(self.did, [("keys", "^t")])
        self.rows = [row("Code")]
        self.assertEqual(server.spoken_shortcut("new tab"), "")
        self.assertEqual(server.spoken_shortcut("mission control"), "task view")
        self.assertEqual(engine.Engine.label_command("copy this"), ("shortcut", {"action": "copy"}))

    def test_hiding_a_window_minimizes_it_and_never_closes_it(self):
        said = engine.Engine.label_command
        for text in ("Hide this window for now.", "hide the window", "Please hide my current window", "Minimize this", "tuck this window away",
                     "Put this window away", "minimise it please", "put the window down to the dock"):
            self.assertEqual(said(text), ("window", {"action": "minimize"}), text)
        self.rows = [row("Google Chrome", "Notes on installing"), row("Terminal", "zsh")]
        for text in ("Tuck away the Terminal window.", "Put terminal down to the taskbar.", "hide the terminal window for a minute", "minimize Terminal"):
            self.assertEqual({k: v.lower() for k, v in said(text)[1].items()}, {"action": "minimize", "title": "terminal"}, text)
        for text in ("hide terminal", "hide notes.txt", "hide the other window", "minimize all", "hide the install window", "minimize Slack", "hide this window and open Notes",
                     "don't hide this window", "put this window on the left", "close this window", "put notes in my folder", "hide this", "minimize terminal and open Notes"):
            self.assertNotEqual((said(text) or [""])[0], "window", text)
        self.assertEqual(said("hide the numbers"), ("show_labels", {"hide": True}))
        self.assertEqual(said("hide the graphs")[0], "show_panel")
        self.assertIn("Minimized", server.window(**said("hide the terminal window")[1]))
        self.assertEqual(self.did, [("minimize", "Terminal")])
        for system in ("win32", "linux"):  # as before there
            with mock.patch.object(engine.sys, "platform", system), mock.patch.object(server, "spoken_shortcut", lambda t: ""):
                self.assertIsNone(said("hide this window"))

    def test_any_menu_command_by_name_and_risky_ones_ask(self):
        self.menu = [{"name": n, "path": f"File > {n}", "ax": n} for n in ("Export as PDF", "Empty Bin", "Export")]
        self.assertIn("Chose File > Export as PDF", server.shortcut("export as pdf"))
        self.assertIn("Chose File > Export ", server.click_on("Export"))
        self.did.clear()
        self.assertTrue(server.shortcut("empty bin").startswith("NOT DONE"))
        self.assertEqual([d[0] for d in self.did], ["asked"])
        self.assertTrue(server.click_on("flux capacitor").startswith("Not found"))
        self.menu = [{"name": "Start", "path": f"{m} > Start", "ax": m} for m in ("Run", "Speech")] + \
            [{"name": "Last Saved", "path": "File > Revert To > Last Saved", "ax": 3}, {"name": "Tidy", "path": "View > Tidy…", "ax": "first"}, {"name": "Tidy", "path": "View > Tidy", "ax": "second"}]
        self.assertIn("2 menu commands", server.shortcut("start"))
        self.assertIn("Chose Speech > Start", server.shortcut("Speech > Start"))
        self.assertTrue(server.shortcut("last saved").startswith("NOT DONE"))
        server.shortcut("tidy")
        self.assertEqual(self.did[-1], ("menu", "first"))

    def test_click_by_name_by_number_and_not_through_another_window(self):
        self.controls = [self.control("Sign in"), self.control("Delete", y=90), self.control("Empty Bin", y=120)]
        self.assertIn("Clicked button 'Sign in'", server.click_on("sign in"))
        self.assertIn(("at", 50, 60), self.did)
        self.assertTrue(server.click_on("Delete").startswith("NOT DONE"))
        self.assertTrue(server.click_on("Empty Bin").startswith("NOT DONE"))
        self.over = 8
        self.assertIn("covered", server.click_on("sign in"))
        self.over = 7
        self.assertIn("1 button 'Sign in'", server.show_labels())
        self.assertIn("Clicked button 'Sign in'", server.click_on("1"))
        server.show_labels()
        self.controls = [self.control("Sign out")]
        self.assertIn("the window changed", server.click_on("1"))

    def test_the_screen_note_leaves_out_what_is_private(self):
        self.rows = [row("Safari", "My bank"), row("Google Chrome", "Mail (Incognito)", False), row("Notes", "Plans", False), row("Electron", "Jarvis overlay", False)]
        with mock.patch.object(server.mac_ax, "selected_text", lambda pid: "secret"):
            self.assertEqual(server.screen_context(), "Active window: Safari (Safari)\nAlso open: Plans")
            self.rows = [row("Brave Browser", "Gifts - Brave (Private)")]
            self.assertEqual(server.screen_context(), "")
            self.rows = [row("TextEdit", "Letter")]
            self.assertIn("Selected text: secret", server.screen_context())


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class Windows(unittest.TestCase):
    @APPLE
    def test_the_active_window(self):
        """Not a tool panel, and not another app's when the active one has no window."""
        ax = {"app1": {"AXFrontmost": True, "AXWindows": ["fonts", "letter"], "AXFocusedWindow": "letter"}, "app2": {"AXWindows": ["other"]}}
        about = {"fonts": ("AXWindow", "AXFloatingWindow", "Fonts", False), "letter": ("AXWindow", "AXStandardWindow", "Letter", False), "other": ("AXWindow", "AXStandardWindow", "Other", False)}
        infos = [{"kCGWindowLayer": 0, "kCGWindowOwnerPID": n, "kCGWindowOwnerName": f"App{n}"} for n in (1, 2)]
        with mock.patch("Quartz.CGWindowListCopyWindowInfo", lambda *a: infos), mock.patch.object(server.mac_ax, "_app", lambda pid: f"app{pid}"), \
                mock.patch.object(server.mac_ax, "attr", lambda e, n: ax.get(e, {}).get(n)), mock.patch.object(server.mac_ax, "_many", lambda e, n: about[e]):
            active = lambda: [(r["app"], r["title"]) for r in server.mac_ax.windows() if r["front"]]
            self.assertEqual(active(), [("App1", "Letter")])
            ax["app1"]["AXWindows"] = []
            self.assertEqual(active(), [("App1", "")])

    @APPLE
    def test_a_floating_window_covers_what_is_under_it(self):
        box = {"X": 0, "Y": 0, "Width": 100, "Height": 100}
        infos = [{"kCGWindowLayer": n, "kCGWindowOwnerPID": pid, "kCGWindowBounds": box} for n, pid in ((1000, 5), (3, 99), (0, 7))]  # 1000: Jarvis's own overlay
        with mock.patch("Quartz.CGWindowListCopyWindowInfo", lambda *a: infos):
            self.assertEqual(server.mac_ax.owner_at(50, 50), 99)


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class Trouble(unittest.TestCase):
    def test_reports_say_what_happened(self):
        import json
        d = Path(tempfile.mkdtemp())
        crash = d / "App-1.ips"
        crash.write_text(json.dumps({"app_name": "App", "app_version": "2", "bug_type": "309"}) + "\n" + json.dumps({"exception": {"signal": "SIGSEGV"}}))
        self.assertIn("Crash: App 2: it used memory", server._mac_report(crash))
        note = d / "App_2.diag"
        note.write_text("Event:            disk writes\nCommand:          App\n")
        self.assertEqual(server._mac_report(note), "Note, not a crash: App was busy (disk writes)")
        bad = d / "bad.ips"
        bad.write_text("not json")
        self.assertEqual(server._mac_report(bad), "bad.ips")

    def test_a_connection_is_not_a_listener(self):
        lines = "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME\napp 11 me 5u IPv4 0x1 0t0 UDP 192.0.2.1:500->192.0.2.9:443\napp 11 me 6u IPv4 0x2 0t0 TCP *:3000 (LISTEN)\n"
        with mock.patch.object(server.psutil, "net_connections", side_effect=server.psutil.AccessDenied()), mock.patch.object(server, "_out", lambda *a: lines):
            self.assertEqual(len(server.listening_ports().splitlines()), 1)
            self.assertIn("3000", server.listening_ports(3000))

    def check(self, out, load, about="slow", wrong=()):
        reply = lambda argv, *a: next((v for k, v in out.items() if k in argv), "1\n" if "sysctl" in argv else "")
        with mock.patch.object(server, "_out", reply), mock.patch.object(server, "_mac_load", lambda: load), mock.patch.object(server, "_mac_permissions", lambda part: list(wrong)):
            return server.check_up(about)

    @APPLE
    def test_the_check_up_names_the_cause(self):
        big = 2 ** 33
        self.assertIn("Slack is the busiest", self.check({}, {"Slack": [240.0, 5, False], "Finder": [1.0, 1, True]}))
        self.assertIn("memory is running out; Chrome uses the most", self.check({"kern.memorystatus_vm_pressure_level": "4\n"}, {"Chrome": [5.0, big, False]}))
        self.assertIn("belongs to macOS", self.check({}, {"mdworker_shared": [150.0, 5, True]}))
        self.assertIn("Slack is the busiest", self.check({}, {"Slack": [240.0, 5, False]}, "why is my screen so slow"))
        self.assertIn("turn on", self.check({}, {}, "why can't you hear me", [("macOS doesn't let Jarvis hear you", "turn on Jarvis")]))

    def test_said_without_a_brain(self):
        for text in ("Why is my Mac so slow?", "check my mac", "why can't you hear me", "Why is the fan so loud?"):
            self.assertEqual((engine.Engine.label_command(text) or [""])[0], "check_up", text)
        for text in ("why is my code slow", "check my mail", "why is the sky blue"):
            self.assertNotEqual((engine.Engine.label_command(text) or [""])[0], "check_up", text)


if __name__ == "__main__":
    unittest.main()
