"""Unit tests for the MCP server's pure helpers: yes / no answers, risky-command detection and camera choice.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import os
import unittest
from pathlib import Path
from unittest import mock

from support import server, TMP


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
                    "reg delete HKCU\\Software\\X", "Uninstall-Package foo", "taskkill /im chrome.exe"):
            self.assertTrue(server._RISKY_WIN.search(cmd), cmd)

    def test_safe_commands(self):
        for cmd in ("Get-ChildItem", "Get-Process | Format-Table", "Get-Date -Format yyyy", "dir", "echo hello"):
            self.assertFalse(server._RISKY_WIN.search(cmd), cmd)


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


if __name__ == "__main__":
    unittest.main()
