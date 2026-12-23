"""Loads the engine and the MCP server for the tests with a throwaway config and data folder, so the tests never read
or change the user's own settings, lessons or saved camera."""
import os
import sys
import tempfile
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent
_TMP = Path(tempfile.mkdtemp(prefix="pc-mcp-tests-"))
os.environ["JARVIS_CONFIG"] = str(_TMP / "config.json")  # missing file: the engine uses its defaults
os.environ["JARVIS_DATA"] = str(_TMP / "data")
os.environ.pop("PC_CAMERA", None)
sys.path.insert(0, str(ENGINE_DIR))

import server  # noqa: E402
import jarvis_engine as engine  # noqa: E402

server.CAMERA_FILE = _TMP / "camera.txt"  # never the user's ~/.pc_control/camera.txt
TMP = _TMP
