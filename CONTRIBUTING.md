# Contributing to Jarvis

Thanks for helping. Bug reports, new tools, new providers, docs and platform fixes are all welcome.

## Get set up

You need Git, Python 3.12 (3.10 to 3.13 work too) and, for the app, Node.js 22.12 or newer (24 recommended).

**Windows** (PowerShell). The installer creates the private Python environment (`.venv`), installs the packages and the app runtime:

```powershell
git clone https://github.com/<you>/jarvis-mcp-full-pc.git
cd jarvis-mcp-full-pc
powershell -ExecutionPolicy Bypass -File install.ps1 -NoLaunch
cd full-pc-mcp-app; npm install; npm start
```

**macOS** (Apple Silicon):

```bash
git clone https://github.com/<you>/jarvis-mcp-full-pc.git
cd jarvis-mcp-full-pc
python3.12 -m venv .venv                       # e.g. from python.org or Homebrew
.venv/bin/python -m pip install torch torchaudio
.venv/bin/python -m pip install -r pc-mcp-engine/requirements.txt
cd full-pc-mcp-app && npm install && npm start
```

**Linux** (x64 or arm64):

```bash
sudo apt install python3-venv libportaudio2 git   # Ubuntu / Debian
git clone https://github.com/<you>/jarvis-mcp-full-pc.git
cd jarvis-mcp-full-pc
python3 -m venv .venv
.venv/bin/python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu   # or cu132 / cu126, see the README
.venv/bin/python -m pip install -r pc-mcp-engine/requirements.txt
.venv/bin/python -m pip install --no-deps pynput==1.8.2   # its evdev dependency needs a compiler; the X11 part doesn't use it
cd full-pc-mcp-app && npm install && npm start
```

From a clone, the app uses `../.venv` and the repo's `pc-mcp-engine/server.py`, so your edits take effect on the next start. Its setup wizard can register that `server.py` with Claude Desktop and Claude Code.

Useful engine modes (no app needed). On Windows use `.venv\Scripts\python` instead of `.venv/bin/python`:

```bash
.venv/bin/python pc-mcp-engine/jarvis_engine.py --selftest --quick   # fast checks, no GPU, models, display or sound card needed (this is what CI runs)
.venv/bin/python pc-mcp-engine/jarvis_engine.py --selftest           # full: Whisper + voice + local model if installed
.venv/bin/python pc-mcp-engine/jarvis_engine.py --detect             # hardware report as JSON
```

Unit tests (CI runs these too; neither needs an install beyond the core packages and Node):

```bash
.venv/bin/python -m unittest discover -s pc-mcp-engine/tests -v   # engine and MCP server helpers
cd full-pc-mcp-app && npm test                                    # the orb and what the installers pack
```

When run from the app, the engine log is `engine.log` in Jarvis's folder: `%APPDATA%\Jarvis` on Windows, `~/Library/Application Support/Jarvis` on macOS, `~/.config/Jarvis` on Linux.

## Build the installers

Each OS builds its own installer: Windows the `.exe`, a Mac the `.dmg`, Linux the AppImage and `.deb` for its CPU.

```bash
cd full-pc-mcp-app
npm ci
npm run fetch-python   # downloads the standalone Python for this OS and CPU, checks its SHA-256, unpacks it to ../python-dist/
npm run dist:win       # on Windows: dist/Full-PC-MCP-Setup-<version>.exe
npm run dist:mac       # on a Mac:   dist/Full-PC-MCP-<version>-mac-arm64.dmg
npm run dist:linux     # on Linux:   dist/Full-PC-MCP-<version>-linux-<arch>.AppImage and dist/full-pc-mcp_<version>_<arch>.deb
```

`python-dist/` and `dist/` are not committed.

To test a build the way CI does, without touching your own settings, run the unpacked app with `--self-install-test`. It copies the bundled Python, installs every package (a few GB), and runs the hardware report and the quick self-test. Always set `JARVIS_USER_DATA` to a scratch folder:

```powershell
# Windows
$env:JARVIS_USER_DATA = "$env:TEMP\jarvis-test"; $env:JARVIS_TORCH_BUILD = 'cpu'
Start-Process dist\win-unpacked\Jarvis.exe -ArgumentList '--self-install-test' -Wait
Get-Content "$env:TEMP\jarvis-test\self-install-test.log" -Tail 5   # ends with SELF-INSTALL TEST OK
```

```bash
# macOS: dist/mac-arm64/Jarvis.app/Contents/MacOS/Jarvis   Linux: dist/linux-unpacked/jarvis (arm64: dist/linux-arm64-unpacked/jarvis)
JARVIS_USER_DATA=/tmp/jarvis-test JARVIS_TORCH_BUILD=cpu dist/linux-unpacked/jarvis --self-install-test
```

The [Installers workflow](.github/workflows/installers.yml) does all of this on GitHub's Windows and Linux (x64 and arm64) runners (macOS is on hold) for every pull request that touches the app or the engine.

## Where things live

| File | Change it to |
|---|---|
| `pc-mcp-engine/server.py` | Add or change PC tools (`@tool`). The docstring is what the model reads, so make it clear. Anything destructive must call `_voice_confirm()` first. New tools need to work, or say clearly why they can't, on Windows, macOS and Linux |
| `pc-mcp-engine/jarvis_engine.py` | Ears (VAD, Whisper), brains (`ClaudeBrain`, `LocalBrain`, `ApiBrain`), voices, learning (`Memory`), presets (`PRESETS`), hardware detection and the PyTorch choice (`torch_plan`) |
| `pc-mcp-engine/requirements.txt` | Python packages, with platform markers for OS-specific ones |
| `full-pc-mcp-app/main.js` | Electron main process: windows, tray, hotkey, IPC, encrypted keys, first-run runtime copy, setup installs, MCP registration |
| `full-pc-mcp-app/setup.js` | Setup wizard. Add API providers to `PROVIDERS` |
| `full-pc-mcp-app/app.js`, `index.html`, `app.css` | Main window and learning panel |
| `full-pc-mcp-app/overlay.html` | Click-through status overlay |
| `full-pc-mcp-app/package.json` | Version and the installer settings (`build`) |
| `full-pc-mcp-app/scripts/fetch-python.js` | Which standalone Python the installers bundle |
| `install.ps1`, `install.sh` | One-command installs (Windows from source; macOS and Linux from the release) |
| `.github/workflows/` | CI (`ci.yml`) and installers + releases (`installers.yml`) |

The app and the engine talk in JSON lines; the protocol is listed at the top of `pc-mcp-engine/jarvis_engine.py`.

## Pull requests

1. Open an issue first for anything bigger than a bug fix, so we agree on the approach.
2. Keep PRs focused: one feature or fix per PR.
3. Add a unit test in `pc-mcp-engine/tests/` or `full-pc-mcp-app/test/` for new logic (parsers, regexes, helpers), or a check to `selftest()` for brain protocols and anything that needs the running engine. Use `quick` mode for anything that doesn't need a GPU, and print a "skipped: ..." line instead of failing when a check needs a display or a sound card.
4. Run the quick self-test and try the change in the app. Say which OS you tried it on.
5. Explain what you tested in the PR description, including on what hardware for GPU or audio changes.

### Style

- Small, readable functions; comments explain *why*, not *what*.
- No new dependency for something a few lines can do.
- UI text: short, plain words. Say what happened and what to do next.
- Never log or store API keys. Keys go through `safeStorage` in `main.js`, nothing else.

## Releasing (maintainers)

1. Set the version in `full-pc-mcp-app/package.json` and add its section to `CHANGELOG.md`.
2. Push a tag such as `v1.2.0`. The Installers workflow checks that the tag matches `package.json`, builds and tests every installer, and publishes the release with notes from `CHANGELOG.md` and `SHA256SUMS.txt`.

## Privacy

Never commit your `config.json`, `data/` folder, `*.key` files, logs or screenshots showing personal information. `.gitignore` covers the defaults; double-check `git status` before you commit.

## Good first issues

Look for the [`good first issue`](https://github.com/kffod/jarvis-mcp-full-pc/labels/good%20first%20issue) label. Ideas that are always welcome: new tools (with confirmation where needed), provider presets, translations of the wake word and confirmations, and better troubleshooting messages.

By contributing you agree that your contributions are licensed under the MIT License and that you'll follow the [Code of Conduct](CODE_OF_CONDUCT.md).
