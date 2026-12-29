"""What only a Mac does differently: app names, permissions, upper and lower case in paths."""
import base64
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


if __name__ == "__main__":
    unittest.main()
