<div align="center">

<img src="jarvis-app/icon.png" width="96" alt="Jarvis icon">

# Jarvis: hands-free AI for your whole PC

**Say "Jarvis" and talk. It runs commands, opens apps, manages files and answers out loud,<br>with Claude, any OpenAI-compatible API, or a local model on your own GPU or DGX Spark.**

[![CI](https://github.com/kffod/jarvis-mcp-full-pc/actions/workflows/ci.yml/badge.svg)](https://github.com/kffod/jarvis-mcp-full-pc/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Windows 10/11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078d4)
![MCP](https://img.shields.io/badge/MCP-server-8a2be2)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

<img src="docs/screenshots/main.png" width="320" alt="Jarvis main window: glowing orb, conversation with tool chips"> &nbsp;
<img src="docs/screenshots/setup-brain.png" width="320" alt="Setup: pick Claude, a local model, or any API / your own server">

</div>

## Why Jarvis

- **Voice first, no clicking.** Always-on wake word, follow-up questions without repeating "Jarvis", barge-in ("stop"), and a global hotkey (`Ctrl+Alt+V`). Replies start speaking while the model is still writing.
- **Bring any brain.** Claude (your subscription or an API key), **any OpenAI-compatible API** (OpenAI, Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI, Together), your **own model server** (vLLM, NVIDIA NIM, SGLang, llama.cpp, LM Studio), or **Ollama** on this PC or on another box like a **DGX Spark**. If one brain fails, the next one takes over automatically.
- **Fits your hardware.** The installer detects your GPUs, VRAM, RAM and microphones and picks a preset (CPU only, 4-6 GB GPU, 8 GB+ GPU). You can choose the GPU, the models, the context size, how many layers go on the GPU and how long models stay loaded, with a live VRAM estimate.
- **Full PC control, with guardrails.** Shell (PowerShell), files, apps, windows, keyboard and mouse, clipboard, processes, screenshots, system info. Anything destructive (delete, kill, shutdown, uninstall, overwrite) asks you first: say **yes** or **no**, or click in the app. The delete tool uses the Recycle Bin.
- **Learns from its mistakes.** Every request is logged on your PC. Failures are flagged automatically (tool errors, refusals, fallbacks, interruptions). 👍/👎 and "that's wrong" turn into lessons that shape later answers, and one click exports **fine-tuning data** (SFT + preference pairs) for your local model.
- **Also a plain MCP server.** Don't want the app? Point Claude Desktop, Claude Code or any MCP client at `server.py` and your agent gets the same PC tools, plus a voice to talk to you and ask you questions.

## Screenshots

| Main window | Learning panel |
|---|---|
| <img src="docs/screenshots/main.png" width="380" alt="Main window with status orb, conversation and tool chips"> | <img src="docs/screenshots/learning.png" width="380" alt="Learning panel with stats, lessons and failures"> |
| Live status orb, the conversation, which tools ran, and 👍/👎 on every reply | What it learned, what failed, and one-click export of training data |

**Confirmation**: closing apps, deleting or overwriting files and risky shell commands wait for a yes. Click a button, or just say yes or no.

<img src="docs/screenshots/confirm.png" width="380" alt="Confirmation card asking to run a command, with Yes and No buttons">

**Overlay**: a click-through status bar above every window, so you see what Jarvis heard and says without switching apps.

<img src="docs/screenshots/overlay.png" width="640" alt="Overlay pill showing Jarvis's spoken reply">

<details>
<summary><b>Setup wizard</b> (5 steps, click to expand)</summary>

| 1. Your PC | 2. Performance | 3. Brain |
|---|---|---|
| <img src="docs/screenshots/setup-welcome.png" width="260" alt="Setup step 1: detected hardware"> | <img src="docs/screenshots/setup-performance.png" width="260" alt="Setup step 2: presets, GPU and VRAM estimate"> | <img src="docs/screenshots/setup-brain.png" width="260" alt="Setup step 3: Claude, local model, any API or own server"> |

| 4. Voice & mic | 5. Install |
|---|---|
| <img src="docs/screenshots/setup-voice.png" width="260" alt="Setup step 4: microphone, voice, follow-up time"> | <img src="docs/screenshots/setup-install.png" width="260" alt="Setup step 5: model downloads, shortcut, start with Windows"> |

</details>

## Quick start

**Works on a brand-new PC.** Windows 10 or 11, nothing else needed: no Git, Python or Node.js. An NVIDIA GPU is optional (everything also runs on the CPU). Plan for about 10 GB of free disk space (PyTorch and the models).

Open **PowerShell** (Start menu → type `PowerShell` → Enter), paste this and press Enter:

```powershell
irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1 | iex
```

That's it. The installer:

1. Downloads Jarvis to `%LOCALAPPDATA%\Programs\Jarvis` (no Git needed).
2. Installs what's missing: Python, ffmpeg and the Visual C++ runtime, with `winget` or straight from the official sites if `winget` isn't there.
3. Creates a private Python environment with PyTorch for your hardware (CUDA build if it finds an NVIDIA GPU) and the speech, voice and MCP packages.
4. Downloads the desktop app, runs a self-test, adds **Jarvis** to the Start menu and opens the setup wizard.

Options: add local models with Ollama, or force the CPU build:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1))) -WithOllama
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1))) -Cpu
```

Running the same command again updates Jarvis to the latest release and keeps your settings.

The **setup wizard** opens at the end and walks you through five steps:

| Step | What you choose |
|---|---|
| 1. Your PC | Detected GPUs, VRAM, RAM, microphones, Claude Code, Ollama, ffmpeg |
| 2. Performance | Preset, which GPU, and under Advanced: speech model and device, voice engine and device, local model, context, GPU layers, keep-alive |
| 3. Brain | Default brain. Claude subscription or Anthropic API key. Local model on this PC or a remote machine. Any API provider, base URL, model (press **Load** to list the endpoint's models) and key |
| 4. Voice & mic | Microphone, voice, how long it keeps listening after a reply |
| 5. Install | Downloads the models your choices need, with progress. Desktop shortcut, start with Windows |

**Open Jarvis later:** Start menu → **Jarvis**, or the desktop shortcut. Closing the window keeps it running in the tray (click the tray icon to bring it back); **Quit Jarvis** in the tray menu exits it.

<details>
<summary><b>From a Git clone</b> (for developers)</summary>

```powershell
git clone https://github.com/kffod/jarvis-mcp-full-pc.git
cd jarvis-mcp-full-pc
powershell -ExecutionPolicy Bypass -File install.ps1 -NoLaunch   # same installer, uses this folder
cd jarvis-app
npm install       # needs Node.js; only for development
npm start
```

For Claude with your subscription, also install [Claude Code](https://docs.anthropic.com/en/docs/claude-code) and sign in once.
</details>

## Talking to Jarvis

| Say or do | What happens |
|---|---|
| "Jarvis, open Spotify" | Wake word + command in one breath |
| "Jarvis" ... "what's eating my RAM?" | Just the name: it beeps and listens |
| A follow-up within ~8 s | No wake word needed (adjustable) |
| "Stop" / "Jarvis" while it talks, or `Ctrl+Alt+V` | Interrupts immediately |
| "Remember that my projects are in D:\Work" | Saves a lesson that is used in later answers |
| "That's wrong" | Flags the last answer and asks what it should have done |
| "Should I close Edge?" (Jarvis asks) | Say yes or no, type it, or click **Yes** / **No** in the app. Silence means no |
| Type in the window | Same as speaking |
| Tray icon | Switch brain, mute the mic, open settings, restart, quit |

## Brains

| Brain | How it connects | Best for |
|---|---|---|
| **Claude** | One long-running [Claude Code](https://docs.anthropic.com/en/docs/claude-code) process in lean headless mode, using your Claude subscription or an Anthropic API key | Hardest tasks, best tool use |
| **Local** | [Ollama](https://ollama.com) with native tool calling (default `qwen2.5:3b`), on this PC or another machine | Privacy, offline, zero cost |
| **API / server** | Any OpenAI-compatible `/v1/chat/completions` endpoint with streaming and tool calls | Your existing API keys, or your own GPU server |

Order of fallback: your default brain first, then the others that are set up. A failed attempt is logged so it can become training data.

### Big hardware: DGX Spark, GPU servers, multi-GPU boxes

Run the model where the memory is and let Jarvis call it over the network.

**Ollama on the other machine** (simplest; set in the wizard as *Local model, runs on another machine*):

```bash
OLLAMA_HOST=0.0.0.0 ollama serve        # on the server; for the systemd service, set it with: systemctl edit ollama
ollama pull qwen2.5:32b                 # a 128 GB DGX Spark can also hold 70B-class models such as llama3.3:70b
```

Then use `http://<server>:11434` as the Ollama address and raise the context to 16K or 32K.

**vLLM / NVIDIA NIM / SGLang** (best throughput; set in the wizard as *API / server*, provider *Own server*):

```bash
vllm serve Qwen/Qwen2.5-32B-Instruct --enable-auto-tool-choice --tool-call-parser hermes
# Llama 3.x: --tool-call-parser llama3_json
```

Base URL `http://<server>:8000/v1`. Press **Load** next to the Model box to list what the server serves. The API key can stay blank for most self-hosted servers. If a server can't do tool calls, Jarvis falls back to chat-only answers for that brain.

## Hardware presets

| Preset | Target | Speech recognition | Voice | Local model | Context |
|---|---|---|---|---|---|
| **Light** | Any PC, CPU only | Whisper `base`, CPU | Windows voice | `qwen2.5:1.5b`, CPU | 2K |
| **Balanced** | 4-6 GB GPU | Whisper `small`, GPU | XTTS-v2 neural voice, GPU | `qwen2.5:3b` | 4K |
| **Performance** | 8 GB+ GPU | Whisper `medium`, GPU | XTTS-v2 neural voice, GPU | `qwen2.5:7b` | 8K |
| **Custom** | 24 GB+, DGX Spark | up to `large-v3` | either | any Ollama model (`qwen2.5:32b`, `llama3.3:70b`, ...) | up to 32K |

Every value can be changed later in **Settings**. The VRAM meter warns before you overcommit the card.

## What it can do

| Tool | Does | Asks first? |
|---|---|---|
| `run_command` | Any PowerShell command | Yes, if it deletes, kills, formats a disk, uninstalls, shuts down or edits the registry (keyword check) |
| `list_dir`, `read_file` | Browse and read files | |
| `write_file` | Create or append to files | Yes, before overwriting |
| `delete_path` | Delete (to the Recycle Bin) | Yes |
| `move_path` | Move or rename (never overwrites) | |
| `open_item` | Open apps, files, folders, URLs | |
| `window` | List, focus, minimize, maximize, restore or close windows | |
| `press_keys`, `type_text` | Keyboard shortcuts and typing into any app (e.g. Space in the Camera app takes the photo) | |
| `click` | Click where a screenshot shows something (Claude only: it needs to see the screen) | |
| `screenshot` | Capture the screen (Claude can see it) | |
| `get_clipboard`, `set_clipboard` | Clipboard | |
| `list_processes`, `kill_process` | Processes | Yes, before killing |
| `system_info` | CPU, RAM, disks, battery | |
| `speak`, `ask_user` | Talk to you and listen for the answer (MCP-only use) | |

## How it learns

Everything stays on your PC in `%APPDATA%\Jarvis\data`:

- `interactions.jsonl`: every request with the brain used, tool calls, results, reply, outcome and flags.
- `lessons.json`: things you taught it ("remember that ...", 👎 corrections, or added in the Learning panel). The relevant ones are added to each prompt, for every brain.
- **Export training data** (Learning panel) writes `training/`:
  - `sft.jsonl`: good answers as chat transcripts **with tool calls**, in the `messages` format used by Ollama, TRL and Unsloth.
  - `preferences.jsonl`: `prompt / chosen / rejected` pairs from cases where one brain failed and another answered. Ready for DPO.
  - `failures.jsonl`: everything that went wrong, to review.

A typical loop: use Claude or a big server model day to day, export, fine-tune a small local model on what worked, load it in Ollama, and switch the default brain to Local.

## Use it as an MCP server only

`server.py` works on its own with any MCP client. Your agent gets the tools above, including `speak` and `ask_user`, so it can talk to you and ask you questions by voice. Risky actions are still confirmed by voice.

**Claude Desktop:** Settings → Developer → Edit Config:

```json
{
  "mcpServers": {
    "pc-control": {
      "command": "C:\\Users\\YOU\\AppData\\Local\\Programs\\Jarvis\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Users\\YOU\\AppData\\Local\\Programs\\Jarvis\\server.py"],
      "env": { "PC_MIC": "Headset Microphone (Realtek(R) Audio)" }
    }
  }
}
```

**Claude Code** (in PowerShell):

```powershell
claude mcp add pc-control -- "$env:LOCALAPPDATA\Programs\Jarvis\.venv\Scripts\python.exe" "$env:LOCALAPPDATA\Programs\Jarvis\server.py"
```

Paths are for the one-line installer (replace `YOU` with your Windows user name); for a Git clone, use the clone's `.venv` and `server.py`.

| Variable | Default | Meaning |
|---|---|---|
| `PC_MIC` | first microphone | Exact name from `ffmpeg -list_devices true -f dshow -i dummy` |
| `PC_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3` |
| `PC_WHISPER_DEVICE` | GPU if available | Set to `cpu` to keep the GPU free |

## How it works

```mermaid
flowchart LR
  mic([Microphone]) --> vad[Silero VAD] --> stt[faster-whisper] --> wake{"Jarvis?"}
  wake --> brains
  subgraph brains [Brains, with automatic fallback]
    claude[Claude Code CLI]
    api[OpenAI-compatible API<br>vLLM / NIM / cloud]
    local[Ollama<br>this PC or remote]
  end
  brains <--> tools[pc-control tools<br>server.py]
  brains --> tts[XTTS-v2 or Windows voice] --> spk([Speakers])
  brains --> mem[(Log, lessons,<br>training export)]
  app[Electron app, tray, overlay] <-->|JSON lines| engine[jarvis_engine.py]
```

| Path | What it is |
|---|---|
| [`server.py`](server.py) | MCP server: PC tools, voice confirmation, Whisper loader |
| [`jarvis_engine.py`](jarvis_engine.py) | The assistant: ears, brains, voice, learning. Runs headless; `--detect`, `--prepare`, `--selftest` modes |
| [`jarvis-app/`](jarvis-app) | Electron app: setup wizard, main window, learning panel, tray, click-through overlay, global hotkey |
| [`install.ps1`](install.ps1) | One-step installer |

Settings live in `%APPDATA%\Jarvis\config.json`. API keys are **encrypted with Windows DPAPI** (Electron `safeStorage`) in separate files and never written to the config. The engine log is `%APPDATA%\Jarvis\engine.log`.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Microphone: none found" | Run the install command again (it adds ffmpeg, with or without winget), or `winget install Gyan.FFmpeg` if you have winget, then restart the app |
| It doesn't react to "Jarvis" | Check the right mic is selected in Settings, and that the mic button in the title bar is on |
| Speech recognition is slow | Use a smaller Whisper model, or move it to the GPU in Settings → Advanced |
| GPU out of memory | Use the Windows voice, set the local model to "processor only", or pick a smaller local model |
| Local brain greyed out | Ollama isn't running, the model isn't pulled, or the remote address is unreachable |
| Electron failed to install | Delete `jarvis-app\node_modules` and run the installer again |
| Anything else | Read `%APPDATA%\Jarvis\engine.log`, then [open an issue](https://github.com/kffod/jarvis-mcp-full-pc/issues/new/choose) |

## Security

Jarvis gives an AI control of your computer. Treat it like giving someone your keyboard.

- Destructive actions need a "yes" (spoken, typed or clicked). The `delete_path` tool sends files to the Recycle Bin; shell commands you approve run as written, so a deletion through `run_command` is permanent. The check is keyword-based: a cleverly disguised command can slip past it. Don't point Jarvis at content you don't trust (web pages, emails) and then ask it to act on that content.
- Conversation logs and the lessons file stay on your PC. Each prompt, with the lessons that apply to it, goes to the brain that answers it. If your chosen brain fails, Jarvis asks the next brain that is set up, which may be a cloud service (Claude or your API). For prompts that must stay local, set up only the local brain.
- Report vulnerabilities privately: see [SECURITY.md](SECURITY.md).

## Roadmap: help wanted

- [ ] macOS and Linux support (audio capture, voice, tools)
- [ ] Packaged installer (`.exe`) with an embedded Python runtime
- [ ] Port `server.py` to the MCP Python SDK 2.x (`MCPServer`)
- [ ] Custom wake words and a lighter always-on wake-word model
- [ ] Languages other than English
- [ ] Vision for local models (screenshots to multimodal Ollama models)
- [ ] Plugin tools (Home Assistant, Spotify, calendar, browser control)
- [ ] One-click fine-tune of the local model from exported data

See [CONTRIBUTING.md](CONTRIBUTING.md). Good first issues are labelled [`good first issue`](https://github.com/kffod/jarvis-mcp-full-pc/labels/good%20first%20issue).

## Credits and licenses

MIT © kffod. Built on [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Silero VAD](https://github.com/snakers4/silero-vad), [Coqui TTS](https://github.com/idiap/coqui-ai-TTS), [Ollama](https://ollama.com), [MCP](https://modelcontextprotocol.io) and [Electron](https://www.electronjs.org).

The **XTTS-v2 voice model** is released under the [Coqui Public Model License](https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt), which **does not allow commercial use**. Choose the Windows voice if that matters to you. Models you download through Ollama or an API keep their own licenses and terms.

Jarvis is an independent project, not affiliated with Marvel, Anthropic, OpenAI, Google or NVIDIA.

<div align="center">

**If Jarvis saves you clicks, a ⭐ helps others find it.**

[![Star History Chart](https://api.star-history.com/svg?repos=kffod/jarvis-mcp-full-pc&type=Date)](https://star-history.com/#kffod/jarvis-mcp-full-pc&Date)

</div>
