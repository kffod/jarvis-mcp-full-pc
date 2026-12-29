"""Unit tests for the MCP server's pure helpers: yes / no answers, risky-command detection and camera choice.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import json
import types
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import server, TMP


class Names(unittest.TestCase):
    def test_nothing_is_defined_twice(self):
        """In files this long a second function of the same name silently replaces the first."""
        import ast
        for file in ("server.py", "jarvis_engine.py", "phone.py", "pdf.py", "office.py", "agenda.py", "mac_ax.py"):
            tree = ast.parse((Path(server.__file__).parent / file).read_text(encoding="utf-8"))
            names = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
            names += [t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets
                      if isinstance(t, ast.Name) and "compile" in ast.dump(n.value)]
            self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [], file)


class AlertsAndPower(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP))
        self.downloads = self.dir / "Downloads"
        self.downloads.mkdir()
        for name, value in (("REMINDER_DIR", self.dir / "reminders"), ("downloads_folder", lambda: self.downloads)):
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"APPDATA": str(self.dir / "AppData")})  # not the real download manager
        p.start()
        self.addCleanup(p.stop)

    def test_downloads_finish_once_after_three_looks(self):
        self.assertTrue(server.alert(kind="downloads").startswith("Error"))
        old = self.downloads / "given-up.crdownload"
        old.write_text("x")
        os.utime(old, (1, 1))
        self.assertTrue(server.alert(kind="downloads").startswith("Error"))
        part = self.downloads / "film.crdownload"
        part.write_text("x")
        self.assertIn("downloads finish", server.alert(kind="downloads"))
        looks = {}
        self.assertEqual(server.take_alerts(looks), [])
        part.unlink()
        self.assertEqual([server.take_alerts(looks), server.take_alerts(looks)], [[], []])
        part.write_text("the next one started")
        self.assertEqual(server.take_alerts(looks), [])
        part.unlink()
        self.assertEqual([len(server.take_alerts(looks)) for _ in range(4)], [0, 0, 1, 0])
        self.assertEqual(server.alert("list"), "No alerts.")

    @unittest.skipUnless(server.IS_WIN, "Internet Download Manager")
    def test_idm_folder_with_parts_is_unfinished(self):
        d = self.dir / "AppData" / "IDM" / "DwnlData" / "me" / "game_12"
        d.mkdir(parents=True)
        self.assertEqual(server.unfinished_downloads(), {})
        (d / "part1").write_text("x")
        self.assertEqual(list(server.unfinished_downloads()), [str(d)])

    def test_disk_file_and_program(self):
        with mock.patch.object(server, "_free_gb", lambda drive: 30.0):
            self.assertTrue(server.alert(kind="disk", amount=40).startswith("No alert needed"))
            self.assertIn("less than 20 GB", server.alert(kind="disk", amount=20))
            self.assertEqual(server.take_alerts({}), [])
        with mock.patch.object(server, "_free_gb", lambda drive: 19.0):
            self.assertIn("19.0 GB free", server.take_alerts({})[0])
        f = self.dir / "result.txt"
        server.alert(kind="file", target=str(f))
        self.assertEqual(server.take_alerts({}), [])
        f.write_text("x")
        self.assertEqual(len(server.take_alerts({})), 1)
        self.assertTrue(server.alert(kind="closed", target="no-such-program-xyz").startswith("Error"))
        self.assertTrue(server.alert(kind="file", target="result.txt").startswith("Error"))
        with mock.patch.object(server, "_program_open", lambda name: True):
            server.alert(kind="closed", target="Photoshop")
            self.assertIn("Word closes", server.alert("closed", "disk", target="Word"))  # as a small model says it
        self.assertIn("Photoshop closes", server.alert("list"))
        self.assertTrue(server.alert("cancel", which="photoshop").startswith("Cancelled"))

    def test_stay_awake_until_time_or_downloads(self):
        self.assertFalse(server._awake_wanted({}, True))
        self.assertIn("until you tell me", server.power("stay_awake"))
        self.assertTrue(server._awake_wanted({}, True))
        self.assertIn("can sleep", server.power("allow_sleep"))
        self.assertFalse(server._awake_wanted({}, True))
        self.assertTrue(server.power("stay_awake", until_downloads_finish=True).startswith("Error"))
        part = self.downloads / "a.part"
        part.write_text("x")
        self.assertIn("downloads finish", server.power("stay_awake", until_downloads_finish=True))
        looks = {}
        self.assertTrue(server._awake_wanted(looks, True))
        part.unlink()
        self.assertEqual([server._awake_wanted(looks, True) for _ in range(3)], [True, True, False])
        server.power("stay_awake", minutes=5)
        self.assertTrue(server._awake_wanted({}, True))
        with mock.patch.object(server.time, "time", lambda: 9e9):
            self.assertFalse(server._awake_wanted({}, True))
        self.assertIn("as usual", server.power())

    def test_files_that_may_hold_keys(self):
        for name in ("C:/u/.ssh/config", "/home/u/.env", "D:/x/passwords.xlsx", "vault.kdbx", "C:/u/telegram.key", "aws_credentials"):
            self.assertTrue(server._PRIVATE_FILE.search(name), name)
        for name in ("C:/u/holiday.jpg", "D:/work/report.pdf", "keyboard.txt"):
            self.assertFalse(server._PRIVATE_FILE.search(name), name)


class MakePdf(unittest.TestCase):
    def setUp(self):
        self.dir, self.pages = Path(tempfile.mkdtemp(dir=TMP)), []

        def printed(page, target):  # not a real browser
            self.pages.append(page)
            target.write_bytes(b"%PDF-1.4 /Type /Pages /Type /Page /Type /Page")
        for name, value in (("_print_pdf", printed), ("downloads_folder", lambda: self.dir)):
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_nothing_in_the_text_becomes_code_or_loads_anything(self):
        page = server.pdf.page("<script>x</script>", "<img src=http://a/b.png onerror=x>\n\n[go](javascript:alert(1)) ![x](http://a/b.png)\n\n"
                               "![p](http://a/b.png)\n\n`</style><script>`\n\n[a](https://x.com/\"onclick=1)", "</style>", "red;}</style>")
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)
        self.assertNotIn("javascript:", page)
        self.assertEqual(page.count("</style>"), 1)
        self.assertNotIn('"onclick', page)
        self.assertIn("default-src 'none'", page)

    def test_layout(self):
        made = server.pdf.body("# Top\n## Part\nSome **bold**, *slanted*, 2 * 3 * 4, snake_case_name and `a*b*c`.\n\n"
                               "1. one\n2. two\n   - inner\n     more\n3. three\n\n- [x] done\n- [ ] open\n\n"
                               "| Name | Cost |\n|---|---|\n| Tea | 1,200 |\n| Total | $5.50 |\n\nKind regards,\nThe team\n\n---\n> note\n> **two**\n\n```\n<b>\n```")
        for part in ("<h2>Top</h2><h2>Part</h2>", "<strong>bold</strong>, <em>slanted</em>, 2 * 3 * 4, snake_case_name and <code>a*b*c</code>.",
                     "<ol><li>one</li><li>two<ul><li>inner more</li></ul></li><li>three</li></ol>", '<li class="task done"><i></i>done</li>',
                     "<th class=r>Cost</th>", "<td class=r>1,200</td>", "<tr class=total>", "<p>Kind regards,<br>The team</p>", "<hr>",
                     "<blockquote><p>note<br><strong>two</strong></p></blockquote>", "<pre><code>&lt;b&gt;</code></pre>"):
            self.assertIn(part, made)
        self.assertEqual(server.pdf.body("1. a\n- b\n2. c"), '<ol><li>a</li></ol><ul><li>b</li></ul><ol start="2"><li>c</li></ol>')
        self.assertIn("हिन्दी रिपोर्ट", server.pdf.page("हिन्दी रिपोर्ट", "x").split("</style>")[0])

    def test_where_it_is_saved(self):
        self.assertIn("2 pages", server.make_pdf("Plan: A/B", "Text."))
        self.assertTrue((self.dir / "Plan AB.pdf").exists())
        self.assertIn("Plan AB (2).pdf", server.make_pdf("Plan: A/B", "Text."))  # never over another file
        self.assertIn("own.pdf", server.make_pdf("Plan", "Text.", str(self.dir / "own.pdf")))
        notes = self.dir / "notes.md"
        notes.write_text("# My notes\n\nHello there", encoding="utf-8")
        self.assertIn("notes.pdf", server.make_pdf("notes", str(notes)))
        self.assertIn("Hello there", self.pages[-1])
        server.make_pdf("", "# Trip\\n\\n- pack")  # as a small model writes it
        self.assertIn("<h1>Trip</h1>", self.pages[-1])
        self.assertIn("<li>pack</li>", self.pages[-1])
        self.assertTrue(server.make_pdf("Empty", " ").startswith("Error"))
        with mock.patch.object(server, "_print_pdf", mock.Mock(side_effect=OSError("no browser"))):
            self.assertTrue(server.make_pdf("x", "y").startswith("Error: the PDF was not made: no browser"))


class DeleteSeveral(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP))
        self.files = [self.dir / f"it's {n}.txt" for n in range(7)]
        for f in self.files:
            f.write_text("x")
        self.asked, self.answer = [], True
        for name, value in (("confirm_hook", lambda action: self.asked.append(action) or self.answer), ("_recycle", self.gone), ("_trash", self.gone)):
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    def gone(self, paths):  # not the real Recycle Bin
        for p in paths if isinstance(paths, list) else [paths]:
            p.unlink()
        return "" if isinstance(paths, list) else f"Moved to Trash: {paths}"

    def test_one_question_for_all(self):
        self.answer = False
        self.assertTrue(server.delete_path("\n".join(map(str, self.files))).startswith("NOT DONE"))
        self.assertTrue(all(f.exists() for f in self.files))
        self.answer = True
        self.assertIn("all 7 items", server.delete_path("\n".join(map(str, self.files)) + "\n\n"))
        self.assertEqual(len(self.asked), 2)
        self.assertIn(f"delete 7 items in {self.dir.name}: it's 0.txt", self.asked[1])
        self.assertIn("and 2 more", self.asked[1])
        self.assertFalse(any(f.exists() for f in self.files))

    def test_missing_ones_are_named(self):
        r = server.delete_path(f"{self.files[0]}\n{self.files[1]}\n{self.dir / 'none.txt'}")
        self.assertTrue(r.startswith("Not found"))
        self.assertIn("2 of 3 were deleted", r)
        self.assertTrue(server.delete_path(" ").startswith("Error"))

    def test_what_yes_to_all_can_cover(self):
        for action in ("delete a.txt", "close Notepad", "overwrite b.txt", "update Firefox with winget"):
            self.assertTrue(server.batch_kind(action), action)
        for action in ("run this command: del x", "close myself, not the PC", "look through your camera", "send the email x", "click Buy in Shop"):
            self.assertFalse(server.batch_kind(action), action)
        for text, want in (("yes to all", "all"), ("Yes, all of them", "all"), ("yes", True), ("no to all", False), ("all", None)):
            self.assertEqual(server.yes_no_all(text), want, text)


class YesNo(unittest.TestCase):
    def test_clear_yes(self):
        for text in ("yes", "Yeah, go ahead", "okay", "sure, proceed", "haan"):
            self.assertIs(server.parse_yes_no(text), True, text)

    def test_clear_no(self):
        for text in ("no", "nope", "don't do that", "cancel it", "nahi"):
            self.assertIs(server.parse_yes_no(text), False, text)

    def test_a_no_word_wins(self):
        self.assertIs(server.parse_yes_no("yes, no wait, stop"), False)

    def test_unclear_is_none(self):
        for text in ("", "what was that", "maybe later"):
            self.assertIsNone(server.parse_yes_no(text), text)


class RiskyWindows(unittest.TestCase):
    def test_destructive_commands(self):
        for cmd in ("Remove-Item C:\\temp -Recurse", "del x.txt", "Stop-Process -Id 4", "shutdown /s",
                    "reg delete HKCU\\Software\\X", "Uninstall-Package foo", "taskkill /im chrome.exe",
                    "Clear-RecycleBin -Force", "clear-recyclebin -DriveLetter C"):
            self.assertTrue(server._RISKY_WIN.search(cmd), cmd)

    def test_safe_commands(self):
        for cmd in ("Get-ChildItem", "Get-Process | Format-Table", "Get-Date -Format yyyy", "dir", "echo hello"):
            self.assertFalse(server._RISKY_WIN.search(cmd), cmd)


class OpenItemWindows(unittest.TestCase):
    def test_the_home_folder_and_nothing_else_is_spelled_out(self):
        opened, gui = [], mock.Mock()
        gui.GetWindowText.return_value = "Home"
        with mock.patch.object(server, "IS_WIN", True), mock.patch.dict(sys.modules, win32gui=gui), \
                mock.patch.object(server, "_windows", lambda: []), mock.patch.object(server, "_wait_for", lambda seen, seconds: False), \
                mock.patch.object(server.os, "startfile", opened.append, create=True):
            for target in ("~/Downloads", "~\\Downloads", "~", "notepad", "https://example.com/~ann", "C:/a~1.txt", "~backup"):
                server.open_item(target)
        home = Path.home()
        self.assertEqual(Path(opened[0]), home / "Downloads")
        if os.name == "nt":  # elsewhere a backslash is part of a name
            self.assertEqual(Path(opened[1]), home / "Downloads")
        self.assertEqual(Path(opened[2]), home)
        self.assertEqual(opened[3:], ["notepad", "https://example.com/~ann", "C:/a~1.txt", "~backup"])


class RiskyUnix(unittest.TestCase):
    def test_destructive_commands(self):
        for cmd in ("rm -rf ~/x", "sudo apt update", "kill 42", "dd if=/dev/zero of=/dev/sda", "git reset --hard",
                    "git push --force origin main", "find . -delete", "brew uninstall wget", "systemctl stop ssh",
                    "chmod -R 777 /", ":(){ :|:& };:"):
            self.assertTrue(server._RISKY_UNIX.search(cmd), cmd)

    def test_safe_commands(self):
        for cmd in ("ls -la", "date +%d/%m/%Y", "git status", "git push origin main", "find . -name '*.py'",
                    "brew install wget", "systemctl status ssh", "cat dd.txt"):
            self.assertFalse(server._RISKY_UNIX.search(cmd), cmd)


class CameraListings(unittest.TestCase):
    def test_dshow_names_in_ffmpeg_order(self):
        listing = ('[dshow @ 0] "USB Camera" (video)\n[dshow @ 0] "Microphone (USB Audio)" (audio)\n'
                   '[dshow @ 0] "Virtual Cam" (video)\n')
        with mock.patch.object(server, "_ffmpeg_devices", return_value=listing):
            self.assertEqual(server._dshow_devices("video"), ["USB Camera", "Virtual Cam"])
            self.assertEqual(server._dshow_devices("audio"), ["Microphone (USB Audio)"])

    def test_avfoundation_skips_screen_capture(self):
        listing = ("AVFoundation video devices:\n[0] FaceTime HD Camera\n[1] Capture screen 0\n[2] Desk View Camera\n"
                   "AVFoundation audio devices:\n[0] MacBook Microphone\n")
        self.assertEqual(server._avf_cameras(listing), [("0", "FaceTime HD Camera"), ("2", "Desk View Camera")])

    def test_v4l2_skips_metadata_nodes_and_sorts_numerically(self):
        root = TMP / "video4linux"
        for name, index, label in (("video0", "0", "Webcam"), ("video1", "1", "Webcam"), ("video10", "0", "Capture card"),
                                   ("video2", "0", "USB Camera")):
            d = root / name
            d.mkdir(parents=True, exist_ok=True)
            (d / "index").write_text(index)
            (d / "name").write_text(label + "\n")
        self.assertEqual(server._v4l2_cameras(str(root)),
                         [("/dev/video0", "Webcam"), ("/dev/video2", "USB Camera"), ("/dev/video10", "Capture card")])


class PickCamera(unittest.TestCase):
    CAMS = [("Integrated Webcam", ["-i", "video=Integrated Webcam"]),
            ("USB Camera", ["-i", "video=USB Camera"]),
            ("Logi Capture", ["-i", "/dev/video4"])]

    def setUp(self):
        server.CAMERA_FILE.unlink(missing_ok=True)
        self.addCleanup(server.CAMERA_FILE.unlink, missing_ok=True)

    def test_by_number(self):
        self.assertEqual(server._pick_camera("2", self.CAMS)[0], "USB Camera")

    def test_by_name_any_case_and_by_part(self):
        self.assertEqual(server._pick_camera("usb camera", self.CAMS)[0], "USB Camera")
        self.assertEqual(server._pick_camera("logi", self.CAMS)[0], "Logi Capture")

    def test_by_linux_device_path(self):
        self.assertEqual(server._pick_camera("/dev/video4", self.CAMS)[0], "Logi Capture")

    def test_unknown_pick_lists_the_cameras(self):
        for bad in ("9", "0", "thermal"):
            with self.assertRaises(server._Unavailable) as err:
                server._pick_camera(bad, self.CAMS)
            self.assertIn("2. USB Camera", str(err.exception))

    def test_no_cameras(self):
        with self.assertRaises(server._Unavailable):
            server._pick_camera("", [])

    def test_default_order_saved_then_env_then_first(self):
        self.assertEqual(server._pick_camera("", self.CAMS)[0], "Integrated Webcam")
        with mock.patch.dict(os.environ, {"PC_CAMERA": "Logi"}):
            self.assertEqual(server._pick_camera("", self.CAMS)[0], "Logi Capture")
            Path(server.CAMERA_FILE).write_text("USB Camera", encoding="utf-8")
            self.assertEqual(server._pick_camera("", self.CAMS)[0], "USB Camera")

    def test_list_marks_the_camera_in_use(self):
        Path(server.CAMERA_FILE).write_text("2", encoding="utf-8")
        listing = server._camera_list(self.CAMS)
        self.assertIn("2. USB Camera (in use)", listing)
        self.assertNotIn("1. Integrated Webcam (in use)", listing)


class ClickByName(unittest.TestCase):
    CONTROLS = [{"name": n, "kind": "button", "x": i * 50, "y": 9} for i, n in
                enumerate(["Save", "Save As...", "View Details", "Don't save", "Close", "Close", ""])]

    def names(self, said):
        return [c["name"] for c in server._match_controls(said, self.CONTROLS)]

    def test_best_match(self):
        self.assertEqual(self.names("save"), ["Save"])  # not Save As
        self.assertEqual(self.names("Save as"), ["Save As..."])
        self.assertEqual(self.names("details"), ["View Details"])
        self.assertEqual(self.names("view detail"), ["View Details"])  # misheard
        self.assertEqual(self.names("close"), ["Close", "Close"])
        self.assertEqual((self.names("print"), self.names("...")), ([], []))

    def test_risky_buttons(self):
        for name in ("Delete", "Buy now", "Don't save", "Don\u2019t Save", "Place your order", "Uninstall"):
            self.assertTrue(server._RISKY_BUTTON.search(name), name)
        for name in ("Save", "Payments overview", "Format", "Undeleted files"):
            self.assertFalse(server._RISKY_BUTTON.search(name), name)

    def test_labels_expire(self):
        with mock.patch.object(server, "LABELS_FILE", server.LABELS_FILE.with_name("pc_mcp_test_labels.json")):
            self.addCleanup(server.LABELS_FILE.unlink, missing_ok=True)
            server.LABELS_FILE.write_text(json.dumps({"until": 1, "items": []}))
            self.assertIsNone(server.labels_now())
            server.LABELS_FILE.write_text(json.dumps({"until": 9e9, "items": []}))
            self.assertEqual(server.labels_now()["items"], [])
            server.hide_labels()
            self.assertIsNone(server.labels_now())


class WebInspect(unittest.TestCase):
    def site(self, pages):
        """_web_get answering from a dict of address -> body (missing: 404)."""
        def get(url, asked):
            r = mock.MagicMock(status_code=200 if url in pages else 404)
            r.iter_content.return_value = [pages.get(url, b"")]
            return r, url
        return mock.patch.object(server, "_web_get", side_effect=get)

    def test_sitemap_index_from_robots(self):
        import gzip
        pages = {"https://a.com/map.xml": b"<sitemapindex><sitemap><loc>https://a.com/one.xml.gz</loc></sitemap></sitemapindex>",
                 "https://a.com/one.xml.gz": gzip.compress(b"<urlset><url><loc> https://a.com/?a=1&amp;b=2 </loc></url></urlset>")}
        with self.site(pages):
            got = server._sitemap("https://a.com", "User-agent: *\nSitemap: https://a.com/map.xml", set())
            self.assertEqual(got, "Sitemap: 1 pages. First ones:\n- https://a.com/?a=1&b=2")
            self.assertEqual(server._sitemap("https://b.com", "", set()), "Sitemap: none found.")

    def test_report_names_what_is_wrong(self):
        call = {"type": "Script", "bytes": 10, "error": "", "status": 200}
        got = "\n".join(server._browser_report({}, [{**call, "url": "https://a.com/x.js", "status": 404}, {**call, "url": "https://cdn.net/y.js"},
                                                    {**call, "url": "data:text/css,"}], ["error: boom", "error: boom"], "a.com"))
        for part in ("2 requests", "1 failed; 1 other sites (cdn.net)", "failed: 404 https://a.com/x.js", "Console: 1 errors"):
            self.assertIn(part, got)

    def test_report_does_not_call_an_unfinished_page_instant(self):
        got = server._browser_report({"paint": 900, "ready": 0, "load": 0}, [], [], "a.com")[0]
        self.assertIn("first content 900 ms", got)
        self.assertIn("fully loaded not reached", got)
        self.assertNotIn(" 0 ms", got)

    def test_devtools_messages_split_and_interrupted(self):
        import socket
        ours, chrome = socket.socketpair()
        self.addCleanup(ours.close)
        self.addCleanup(chrome.close)
        dev = server._DevTools.__new__(server._DevTools)
        dev.sock, dev.buf, dev.id, dev.events = ours, b"", 0, []
        body = json.dumps({"id": 1, "x": "y" * 300}).encode()
        frames = b"\x01\x05" + body[:5] + b"\x80\x7e" + (len(body) - 5).to_bytes(2, "big") + body[5:]
        chrome.sendall(frames[:40])
        self.assertIsNone(dev.read(0.05))  # only part of it arrived: nothing yet, and nothing lost
        chrome.sendall(frames[40:])
        self.assertEqual(dev.read(1)["x"], "y" * 300)

    def test_only_web_addresses(self):
        self.assertTrue(server.web_inspect("file:///etc/passwd").startswith("Error: only http"))


class Shortcuts(unittest.TestCase):
    def test_only_a_whole_request_is_a_shortcut(self):
        known = server._shortcuts_in(None) | server._WINDOW_KEYS | server._BROWSER_KEYS
        for said, name in (("Open a new tab, please.", "new tab"), ("copy this", "copy"), ("Go back.", "go back"), ("back", "go back"),
                           ("Scroll to the top", "top"), ("reload the page", "refresh"), ("Show the desktop.", "show desktop"),
                           ("save this file as report", ""), ("copy the invoice to my desktop", ""), ("find my keys", ""), ("open", ""), ("", "")):
            self.assertEqual(server._shortcut_name(said, known), name, said)

    def test_every_shortcut_can_be_pressed(self):
        for keys in (server._SYSTEM_KEYS, server._WINDOW_KEYS, *server._APP_KEYS.values()):
            for name, k in keys.items():
                if k:
                    for mods, key in server._parse_keys(k):
                        self.assertTrue(len(key) == 1 or key in server._VK, name)
                        self.assertTrue(set(mods) <= set(server._VK), name)
        self.assertLessEqual({k for k in server._KEY_NAMES.values() if len(k) > 1}, set(server._VK))

    def test_spelled_out_keys_are_refused(self):
        for keys in ("^alt+r", "ctrl+s", "Ctrl + Shift + T", "^enter", "cmd+c", "%tab", "alt+{F4}"):
            self.assertTrue(server.press_keys(keys).startswith("Error: nothing pressed"), keys)
        for keys in ("^s", "^+t", "%{F4}", "{CTRL}c", "{WIN}+s", "{CTRL}+{ESC}", "+{TAB}", "^a", "hello", "^(ac)", "{DOWN 3}", " ", "%f", "1+2", "^%{RIGHT}", "{ENTER}"):
            self.assertIsNone(server._SPELLED.search(keys), keys)
        for table in (server._SYSTEM_KEYS, server._WINDOW_KEYS, server._MAC_EDIT, *server._APP_KEYS.values(), *server._MAC_KEYS.values()):
            for keys in table.values():
                self.assertIsNone(server._SPELLED.search(keys), keys)

    def test_aliases_lead_somewhere(self):
        known = set(server._SYSTEM_KEYS).union(*server._APP_KEYS.values())
        self.assertLessEqual(set(server._SHORTCUT_ALIASES.values()), known)

    def test_the_app_decides_the_keys(self):
        with mock.patch.object(server, "_proc_name", side_effect=lambda h: h):
            self.assertNotIn("find", server._shortcuts_in("OUTLOOK.EXE"))  # Ctrl+F forwards there
            self.assertNotEqual(server._shortcuts_in("WindowsTerminal.exe")["copy"], "^c")  # stops the program
            self.assertNotIn("print", server._shortcuts_in("Code.exe"))
            self.assertEqual(server._shortcuts_in("unknown.exe")["save"], "^s")


class Panel(unittest.TestCase):
    def test_agents_are_known_by_name_or_script(self):
        for process, script, name in (("claude.exe", "", "Claude"), ("ollama.exe", "", "Ollama"), ("chrome.exe", "", ""),
                                      ("node.exe", r"C:\x\node_modules\@openai\codex\bin\codex.js", "Codex"), ("node.exe", "vite.js", ""),
                                      ("python.exe", "engine/jarvis_engine.py", "Jarvis")):
            self.assertEqual(server._agent_name(process, script), name, process)

    def test_process_table_has_this_process(self):
        me = server.psutil.Process()
        pid, name, cpu, rss = next(r for r in server._process_table() if r[0] == me.pid)
        self.assertEqual(name.lower(), me.name().lower())
        self.assertAlmostEqual(cpu, sum(me.cpu_times()[:2]), delta=1)
        self.assertLess(abs(rss - me.memory_info().rss), 50 * 2 ** 20)

    def test_cpu_is_a_share_of_the_whole_computer(self):
        with mock.patch.object(server, "_process_table", return_value=[(0, "", 99, 0), (7, "app.exe", 5.0, 2 ** 20), (8, "app.exe", 9.0, 2 ** 20)]), \
                mock.patch.object(server.psutil, "cpu_count", return_value=4), mock.patch.object(server.time, "monotonic", return_value=12.0):
            apps, agents, _ = server._running((10.0, {7: 3.0}))  # 2 CPU seconds in 2 s on 4 cores; 8 is new
        self.assertEqual((apps, agents), ([{"name": "app", "count": 2, "cpu": 25.0, "mb": 2}], []))

    def setUp(self):
        import tempfile
        from pathlib import Path
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.now = server.time.time()
        # the server's own copy: threads left from other tests would spin at full speed without a real sleep
        clock = types.SimpleNamespace(**{**vars(server.time), "sleep": lambda s: None, "time": lambda: self.now})
        for target, name, value in ((server, "PANEL_FILE", Path(d.name) / "p.json"), (server, "time", clock), (server, "_monitors", lambda: [(0, 0), (-1920, 0), (1920, 0)])):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def shown(self):
        return {p["view"]: p["position"] for p in server.open_panels()}

    def test_open_until_hidden_or_too_old(self):
        self.assertEqual(server.open_panels(), [])
        self.assertIn("Busiest apps: ", server.show_panel("processes"))
        self.assertEqual(self.shown(), {"processes": "bottom right"})
        self.assertTrue(server.show_panel("nonsense").startswith("Error"))
        self.now += 601
        self.assertEqual(server.open_panels(), [])
        server.show_panel("agents")
        server.show_panel(hide=True)
        self.assertEqual(server.open_panels(), [])

    def test_several_at_once(self):
        server.show_panel("system", position="top left")
        server.show_panel("agents", position="top right", minutes=2)
        server.show_panel("processes")
        self.assertEqual(self.shown(), {"system": "top left", "agents": "top right", "processes": "bottom right"})
        self.assertEqual([p["id"] for p in server.open_panels()], [1, 2, 3])
        self.assertIn("is already there", server.show_panel("all", position="top left"))
        server.show_panel("system", position="bottom left")  # the same view again: moved, not doubled
        self.assertEqual(self.shown()["system"], "bottom left")
        self.now += 121  # each has its own time
        self.assertEqual(set(self.shown()), {"system", "processes"})
        server.show_panel(hide=True, panel="bottom left")
        self.assertEqual(self.shown(), {"processes": "bottom right"})

    def test_a_free_place_when_none_is_asked_for(self):
        for v in server._PANEL_VIEWS:
            server.show_panel(v)
        self.assertEqual(len(set(self.shown().values())), 4)

    def test_change_one_of_several(self):
        server.show_panel("system", position="top left")
        server.show_panel("agents", position="top right")
        self.assertTrue(server.change_panel(size="bigger").startswith("Error: say which one"))
        for target, size in (("agents", "small"), ("top right", "large"), ("2", "medium"), ("the right one", "extra large"), ("top right agents", "small")):
            self.assertFalse(server.change_panel(size=size, panel=target).startswith("Error"), target)
            self.assertEqual([p["size"] for p in sorted(server.open_panels(), key=lambda p: p["id"])], ["medium", size], target)
        for target in ("processes", "bottom left", "7", "blue", "top"):
            self.assertTrue(server.change_panel(size="small", panel=target).startswith("Error"), target)
        self.assertIn("already there", server.change_panel(position="right", panel="system"))
        self.assertIn("already shows that", server.change_panel(view="agents", panel="system"))
        self.assertFalse(server.change_panel(position="right", monitor="2", panel="system").startswith("Error"))  # same corner, other screen
        server.change_panel(view="processes", panel="agents")
        self.assertEqual(self.shown(), {"system": "top right", "processes": "top right"})

    def test_a_part_of_the_all_panel_means_that_panel(self):
        server.show_panel("all")
        self.assertFalse(server.change_panel(size="large", panel="system").startswith("Error"))

    def test_places(self):
        for said, now, place in (("top left", "bottom right", "top left"), ("to the upper-right corner", "bottom left", "top right"),
                                 ("left", "top right", "top left"), ("up", "bottom left", "top left"), ("the middle", "top left", "middle center"),
                                 ("top center", "bottom left", "top center"), ("center left", "top right", "middle left"), ("over there", "top left", "")):
            self.assertEqual(server._place(said, now), place, said)

    def test_changes_stay_until_closed(self):
        self.assertTrue(server.change_panel("top left").startswith("Error: the panel is not open"))
        server.show_panel("processes")
        opened = server.open_panels()[0]["until"]
        server.change_panel(position="top left", size="bigger", view="agents", monitor="right monitor")
        mine = {"id": 1, "view": "agents", "position": "top left", "size": "large", "monitor": 3, "minutes": 10, "until": opened}
        self.assertEqual(server.open_panels(), [mine])
        for bad in ({"position": "somewhere"}, {"size": "blue"}, {"view": "x"}, {"monitor": "4"}, {"monitor": "x"}, {"minutes": -1},
                    {"minutes": 9999}, {}, {"size": "small", "view": "x"}):
            self.assertTrue(server.change_panel(**bad).startswith("Error"), bad)
        self.assertEqual(server.open_panels(), [mine])  # a refused change changes nothing
        server.change_panel(size="extra large")
        self.assertIn("as large as it gets", server.change_panel(size="bigger"))
        self.now += 601  # time ran out: not closed by the user
        self.assertEqual(server.open_panels(), [])
        server.show_panel("agents")
        self.assertEqual((server.open_panels()[0]["position"], server.open_panels()[0]["size"]), ("top left", "extra large"))
        server.show_panel(hide=True)
        server.show_panel("agents")
        self.assertEqual((server.open_panels()[0]["position"], server.open_panels()[0]["size"]), ("bottom right", "medium"))

    def test_custom_time(self):
        server.show_panel("agents", minutes=2)
        self.assertEqual(server.open_panels()[0]["until"], self.now + 120)
        server.change_panel(minutes=30)
        self.now += 1790
        self.assertEqual(len(server.open_panels()), 1)
        self.now += 11
        self.assertEqual(server.open_panels(), [])
        self.assertTrue(server.show_panel(minutes=-1).startswith("Error"))

    def test_monitor_words(self):
        screens = [(0, 0), (-1920, 0), (1920, 0)]
        for said, now, number in (("2", 1, 2), ("second monitor", 1, 2), ("screen three", 1, 3), ("the left display", 1, 2), ("right", 1, 3),
                                  ("other", 3, 1), ("main screen", 2, 1), ("top left screen", 1, 0), ("monitor 9", 1, 9)):
            self.assertEqual(server._monitor(said, now, screens), number, said)
        self.assertEqual(server._monitor("other", 1, [(0, 0)]), 2)  # reported as "only one monitor"

    def test_network_speed_is_per_second(self):
        net = types.SimpleNamespace
        with mock.patch.object(server.psutil, "net_io_counters", return_value=net(bytes_recv=3000, bytes_sent=500)), \
                mock.patch.object(server.time, "monotonic", return_value=12.0), mock.patch.object(server.shutil, "which", return_value=None):
            got, _ = server.panel_sample("system", (net(bytes_recv=1000, bytes_sent=900), 10.0, None))
        self.assertEqual((got["down"], got["up"]), (1000, 0))  # a counter that went back is not negative traffic


class SelfChecks(unittest.TestCase):
    def test_files(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "a.txt")
            self.assertTrue(server.write_file(str(f), "one\r\ntwo\n").startswith("Wrote"))
            self.assertEqual(f.read_bytes().split(), [b"one", b"two"])
            self.assertNotIn(b"\r\r", f.read_bytes())
            self.assertTrue(server.write_file(str(f), "three é", append=True).startswith("Wrote"))
            self.assertTrue(server.move_path(str(f), str(Path(d, "b.txt"))).startswith("Moved"))
            with mock.patch.object(server.shutil, "move", return_value=str(f)):
                self.assertTrue(server.move_path(str(Path(d, "b.txt")), str(f)).startswith("Not confirmed"))

    @unittest.skipUnless(server.IS_WIN, "Windows only")
    def test_typed_text_is_looked_for(self):
        def typed(text, *fields):
            left = list(fields)
            with mock.patch.object(server, "_target", return_value=(1, "Notes")), mock.patch.object(server, "_send_keys"), \
                    mock.patch.object(server, "_wait_for", lambda seen, s: seen()), \
                    mock.patch.object(server, "_field_text", lambda: left.pop(0) if len(left) > 1 else left[0]):
                return server.type_text(text)
        self.assertIn("it is there", typed("hi there", "", "well, hi there"))
        self.assertIn("did not change", typed("hi", "old", "old"))
        self.assertIn("something else", typed("hi", "old", "new"))
        self.assertIn("can't be read back", typed("hi", None))
        with mock.patch.object(server, "_send_unicode") as sent:  # SendKeys would leave the é out
            self.assertIn("it is there", typed("café", "", "café"))
            sent.assert_called_once_with("café")
        self.assertTrue(typed("send\n", "", "").startswith("Typed"))

    @unittest.skipUnless(server.IS_WIN, "Windows only")
    def test_no_keys_when_the_window_is_not_in_front(self):
        import win32gui
        with mock.patch.object(server, "_find_window", return_value=1), mock.patch.object(server, "_focus"), \
                mock.patch.object(win32gui, "GetWindowText", return_value="Notes"), mock.patch.object(server, "_in_front", return_value=False), \
                mock.patch.object(server, "_send_keys") as keys:
            for did in (server.press_keys("^s"), server.type_text("x")):
                self.assertTrue(did.startswith("Error: nothing done"), did)
        keys.assert_not_called()


class CudaLibs(unittest.TestCase):
    @unittest.skipUnless(server.IS_WIN, "Windows only")
    def test_every_folder_is_searched(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(server.os.environ), mock.patch.object(server.os, "add_dll_directory") as add:
            for part in ("cublas", "cudnn"):
                Path(d, part, "bin").mkdir(parents=True)
            nvidia = types.SimpleNamespace(submodule_search_locations=[d])
            with mock.patch("importlib.util.find_spec", side_effect=lambda n: nvidia if n == "nvidia" else None):
                server.find_cuda_libs.__wrapped__()
            self.assertEqual([Path(c.args[0]).parent.name for c in add.call_args_list], ["cublas", "cudnn"])
            self.assertIn(str(Path(d, "cudnn", "bin")), server.os.environ["PATH"])


if __name__ == "__main__":
    unittest.main()
