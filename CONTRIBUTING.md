# Contributing to Jarvis

Thanks for helping. Bug reports, new tools, new providers, docs and platform ports are all welcome.

## Get set up

```powershell
git clone https://github.com/<you>/jarvis-mcp-full-pc.git
cd jarvis-mcp-full-pc
powershell -ExecutionPolicy Bypass -File install.ps1 -NoLaunch   # private Python env (.venv), packages, app runtime
cd jarvis-app; npm install; npm start                           # needs Node.js (development only)
```

Useful engine modes (no app needed):

```powershell
.venv\Scripts\python jarvis_engine.py --selftest --quick   # fast checks, no GPU or models needed (this is what CI runs)
.venv\Scripts\python jarvis_engine.py --selftest           # full: Whisper + neural voice + local model if installed
.venv\Scripts\python jarvis_engine.py --detect             # hardware report as JSON
```

When run from the app, the engine log is `%APPDATA%\Jarvis\engine.log`.

## Where things live

| File | Change it to |
|---|---|
| `server.py` | Add or change PC tools (`@mcp.tool()`). The docstring is what the model reads, so make it clear. Anything destructive must call `_voice_confirm()` first |
| `jarvis_engine.py` | Ears (VAD, Whisper), brains (`ClaudeBrain`, `LocalBrain`, `ApiBrain`), voices, learning (`Memory`), presets (`PRESETS`), hardware detection |
| `jarvis-app/main.js` | Electron main process: windows, tray, hotkey, IPC, encrypted keys |
| `jarvis-app/setup.js` | Setup wizard. Add API providers to `PROVIDERS` |
| `jarvis-app/app.js`, `index.html`, `app.css` | Main window and learning panel |
| `jarvis-app/overlay.html` | Click-through status overlay |

The app and the engine talk in JSON lines; the protocol is listed at the top of `jarvis_engine.py`.

## Pull requests

1. Open an issue first for anything bigger than a bug fix, so we agree on the approach.
2. Keep PRs focused: one feature or fix per PR.
3. Add a check to `selftest()` for new logic (parsers, regexes, brain protocols). Use `quick` mode for anything that doesn't need a GPU.
4. Run `.venv\Scripts\python jarvis_engine.py --selftest --quick` and try the change in the app.
5. Explain what you tested in the PR description, including on what hardware for GPU or audio changes.

### Style

- Small, readable functions; comments explain *why*, not *what*.
- No new dependency for something a few lines can do.
- UI text: short, plain words. Say what happened and what to do next.
- Never log or store API keys. Keys go through `safeStorage` in `main.js`, nothing else.

## Privacy

Never commit your `config.json`, `data/` folder, `*.key` files, logs or screenshots showing personal information. `.gitignore` covers the defaults; double-check `git status` before you commit.

## Good first issues

Look for the [`good first issue`](https://github.com/kffod/jarvis-mcp-full-pc/labels/good%20first%20issue) label. Ideas that are always welcome: new tools (with confirmation where needed), provider presets, translations of the wake word and confirmations, and better troubleshooting messages.

By contributing you agree that your contributions are licensed under the MIT License and that you'll follow the [Code of Conduct](CODE_OF_CONDUCT.md).
