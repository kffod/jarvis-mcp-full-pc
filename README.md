<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
  <img src="docs/logo-light.png" width="420" alt="Full PC MCP">
</picture>

# Full PC MCP: your own open-source JARVIS

### Talk to your computer. It does the work.

**Say "Jarvis" (or any name you give it) and ask. It runs commands, opens apps, manages files, uses the mouse and keyboard, and answers out loud.<br>It checks its own work, asks before anything risky, and runs on the brain you choose: Claude, any OpenAI-compatible API, or a model on your own GPU.**

[![GitHub stars](https://img.shields.io/github/stars/kffod/jarvis-mcp-full-pc?style=social)](https://github.com/kffod/jarvis-mcp-full-pc/stargazers)
[![Latest release](https://img.shields.io/github/v/release/kffod/jarvis-mcp-full-pc?color=5ee0ff)](https://github.com/kffod/jarvis-mcp-full-pc/releases/latest)
[![CI](https://github.com/kffod/jarvis-mcp-full-pc/actions/workflows/ci.yml/badge.svg)](https://github.com/kffod/jarvis-mcp-full-pc/actions/workflows/ci.yml)
[![Installers](https://github.com/kffod/jarvis-mcp-full-pc/actions/workflows/installers.yml/badge.svg)](https://github.com/kffod/jarvis-mcp-full-pc/actions/workflows/installers.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Windows | macOS | Linux](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0078d4)
![MCP](https://img.shields.io/badge/MCP-server-8a2be2)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[![Watch the 8-minute live demo](docs/demo-thumb.jpg)](https://youtu.be/LvD0o_LCkp4)

**[▶ Watch the live demo](https://youtu.be/LvD0o_LCkp4)** (8 min, one take, all by voice) · **[20-second version](https://sophisticated.co.in/reel.mp4)** · **[Website](https://sophisticated.co.in)** · **[Download](https://github.com/kffod/jarvis-mcp-full-pc/releases/latest)**

<sub>⭐ **If you want a JARVIS of your own, star the repo.** It helps others find it and tells us what to build next.</sub>

</div>

## At a glance

| | |
|---|---|
| 🗣️ **Truly hands-free** | Wake word, follow-ups without repeating it, talk over it to interrupt. Replies start speaking while the model is still writing. |
| 🧠 **Bring any brain** | Claude, OpenAI, Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI, your own vLLM / NIM / llama.cpp / LM Studio server, or Ollama. Backups take over in order. **You are not locked into any one vendor.** |
| 🔒 **Local only, one switch** | Whisper, the voice and the model on your own hardware. No cloud model, not even as a backup. |
| ✅ **Checks its own work** | After it opens, types, moves, writes or deletes, the tools look whether it really happened. No fake "done". |
| 🛑 **Asks before anything risky** | Delete, kill, overwrite, uninstall, shut down: all wait for your yes, inside the tool, so no model or agent can skip it. |
| 🧰 **50+ tools** | Shell, files, apps, windows, mouse and keyboard, screenshots, webcam, clipboard, network checks, PDFs and Office files, reminders, routines, calendar, email, media, the web. |
| 📱 **Your phone and your other PCs** | Text or voice-note your PC through your own Telegram bot. Link your computers and ask one to work for another. |
| 📈 **Learns, then fine-tunes** | "That's wrong", 👍/👎 and "remember that" become lessons. One click exports SFT + preference data to train your own local model. |
| 🔌 **Also a plain MCP server** | Plug the same tools into **AWS Quick**, **Claude Desktop**, **Claude Code** or any MCP client. See [Use it as an MCP server only](#use-it-as-an-mcp-server-only). |

**Built fast, tested hard:** 390+ automated tests in CI, installers for Windows, macOS and Linux (x64 and arm64), and 16 releases in its first 14 days ([changelog](CHANGELOG.md)).

## Who it's for

- **Power users** who'd rather say it than click it.
- **Privacy-first and local-LLM fans** running Ollama, LM Studio or a DGX Spark.
- **AI agent and MCP builders** who want 50+ tested PC tools with voice confirmation built in.
- **Anyone who wants hands-free**: from across the room, or from your phone when you're away.

## Get started in 3 steps

1. **Download** the installer for your computer from the [latest release](https://github.com/kffod/jarvis-mcp-full-pc/releases/latest) (details below).
2. **Open it** and follow the 5-step setup wizard. It detects your GPU and picks a preset.
3. **Say "Jarvis"** and ask for something: *"what's eating my RAM?"*

> **About the name:** the project is Full PC MCP. JARVIS, Tony Stark's AI assistant from the Iron Man films, is our inspiration: an assistant you just talk to while it runs your whole computer. That's why the app it installs is still called **Jarvis** in menus, installers, system settings and folders, and "Jarvis" is its default wake word. Give the assistant your own name in Settings.

<details>
<summary><b>Contents</b></summary>

- [Download](#download) · [Platform support](#platform-support) · [Why Full PC MCP](#why-full-pc-mcp) · [Screenshots](#screenshots)
- [Talking to Full PC MCP](#talking-to-full-pc-mcp) · [From your phone](#from-your-phone) · [Your computers together](#your-computers-together)
- [Brains](#brains) · [Hardware presets](#hardware-presets) · [What it can do](#what-it-can-do) · [How it learns](#how-it-learns)
- [Use it as an MCP server only](#use-it-as-an-mcp-server-only) (AWS Quick, Claude, any MCP client) · [How it works](#how-it-works)
- [Troubleshooting](#troubleshooting) · [Security](#security) · [Roadmap](#roadmap-help-wanted) · [Support the project](#support-the-project)

</details>

## Download

Get the installer for your computer from the **[latest release](https://github.com/kffod/jarvis-mcp-full-pc/releases/latest)**. Nothing else needs to be installed first: Python comes inside, and the setup wizard downloads the rest.

| Computer | File | Tested by hand |
|---|---|---|
| Windows 10 or 11, 64-bit | `Full-PC-MCP-Setup-<version>.exe` | ✅ Yes |
| Mac with Apple Silicon (M1 or newer), macOS 14 or later | `Full-PC-MCP-<version>-mac-arm64.dmg` (1.6.0 to 1.9.0 have none) | ⚠️ Partly |
| Linux x64: Ubuntu, Debian and others with apt | `full-pc-mcp_<version>_amd64.deb` | ⚠️ Not yet |
| Linux x64: any distribution | `Full-PC-MCP-<version>-linux-x86_64.AppImage` | ⚠️ Not yet |
| Linux arm64 (DGX Spark, other arm64 PCs): Ubuntu, Debian | `full-pc-mcp_<version>_arm64.deb` | ⚠️ Not yet |
| Linux arm64: any distribution | `Full-PC-MCP-<version>-linux-arm64.AppImage` | ⚠️ Not yet |

> **⚠️ Note: little tested on Mac and Linux.** Full PC MCP is developed and tested by hand on Windows. The macOS and Linux versions are built and checked automatically (the self-test and an install from each installer run on GitHub's Mac and Linux machines). By hand, the engine was tried on one MacBook with Apple Silicon, and on Linux only under WSL on Windows. Expect rough edges there, and please [report what you find](https://github.com/kffod/jarvis-mcp-full-pc/issues/new/choose).

Intel Macs are not supported: PyTorch, which the speech and voice models need, no longer makes builds for them.
Each release also has `SHA256SUMS.txt` to check your download.

**Updates:** open **Settings** and press **Check for updates**, then **Update and restart**. Full PC MCP also looks by itself every 6 hours (not while **Local only** is on) and puts a dot on the gear when a new version is out; it never installs one without you. The Linux `.deb` asks for your password. Run from source, it opens the download page instead.

### Or install with one command

**macOS or Linux**: open a terminal, paste this and press Enter. It downloads the right installer, checks it, installs it and starts Full PC MCP.

```bash
curl -fsSL https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.sh | bash
```

A fresh Ubuntu has no `curl`. Use `wget` instead:

```bash
wget -qO- https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.sh | bash
```

On Linux it uses the `.deb` when your system has `apt` and you can use `sudo` (it asks for your password), otherwise the AppImage in `~/Applications` with a menu entry. Options go after `bash -s --`, for example `... | bash -s -- --no-launch` or `--version v1.1.0`.

**Windows, from source**: open **PowerShell** (Start menu → type `PowerShell` → Enter), paste this and press Enter.

```powershell
irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1 | iex
```

This one doesn't use the `.exe`. It downloads the source to `%LOCALAPPDATA%\Programs\Jarvis-source` (no Git needed; an existing 1.0 install in `Programs\Jarvis` is updated in place), installs Python, ffmpeg and the Visual C++ runtime if they're missing (with `winget`, or from the official sites), creates a private Python environment with PyTorch for your hardware, runs a self-test, adds **Jarvis** to the Start menu and opens the setup wizard. Running it again updates Full PC MCP and keeps your settings. Options:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1))) -WithOllama   # also install Ollama
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1))) -Cpu          # CPU PyTorch even with an NVIDIA GPU
```

### First start

The installers are not signed yet, so your system warns you the first time.

- **Windows**: "Windows protected your PC" appears. Click **More info**, then **Run anyway**. Full PC MCP installs for your user only (no administrator needed) in `%LOCALAPPDATA%\Programs\Jarvis`. If Smart App Control is turned on, Windows blocks unsigned apps and has no exception for one app; use the PowerShell command above instead.
- **macOS**: the one-command install needs nothing more. With the `.dmg`: drag **Jarvis** to **Applications** and open it. When macOS says it can't verify Jarvis, click **Done**, then open **System Settings → Privacy & Security** and click **Open Anyway** next to Jarvis (on macOS 14 you can instead right-click Jarvis and choose **Open**). Or run this once in Terminal:

  ```bash
  xattr -dr com.apple.quarantine /Applications/Jarvis.app
  ```

  Then allow what Full PC MCP asks for, in **System Settings → Privacy & Security**:
  - **Microphone**: to hear you (macOS asks the first time Full PC MCP listens).
  - **Accessibility**: for the mouse, keyboard and window tools. Turn on **Jarvis** in the list.
  - **Screen & System Audio Recording**: for screenshots.
  - **Camera**: for the `camera` tool, the first time Full PC MCP looks.
  - **Local Network**: to link this Mac with your other computers.

  After an update, macOS may ask again.
- **Linux**: the `.deb` also installs PortAudio (`libportaudio2`), which the microphone needs. With the AppImage, install it yourself (`sudo apt install libportaudio2`) or let the setup wizard do it. On a **Wayland** desktop (the default on Ubuntu), the mouse, keyboard and window tools only reach X11 / Xwayland apps, not native Wayland windows. For full control, log in with an X11 session ("Ubuntu on Xorg") if your system still offers one. Screenshots (through the desktop's screenshot permission) and the clipboard (with `wl-clipboard` or `xclip`) work on Wayland too.

### What the setup wizard installs

On first start the wizard detects your hardware and picks a preset. Its last step, **Download and set up**, installs everything your choices need, with progress for each step:

- The Python packages, with the right **PyTorch** for your hardware (see below). They go into Full PC MCP's own Python, not into any Python you already have.
- The speech recognition model and, if chosen, the neural voice.
- **Ollama**, if the local model runs on this computer and Ollama is missing.
- **Claude Code**, if you chose a Claude brain and it's missing (Anthropic's official installer). A **Sign in to Claude** button opens a terminal to sign in once.
- **ffmpeg** and the **Visual C++ runtime** on Windows, **PortAudio** on Linux.
- The **pc-control MCP server** in **Claude Desktop** and **Claude Code**, so they get the same tools (checked by default when they're installed; see [below](#use-it-as-an-mcp-server-only)).

Plan for about 10 GB of free disk space (PyTorch and the models).

**PyTorch build** chosen for you:

| Your computer | PyTorch |
|---|---|
| Mac | The standard build from PyPI |
| NVIDIA GPU with driver 580 or newer, RTX 20 series / compute capability 7.5 or newer (8.0 on arm64, e.g. DGX Spark) | CUDA 13.2 (`cu132`) |
| Older NVIDIA card or older driver (x64 only) | CUDA 12.6 (`cu126`) |
| No NVIDIA GPU, or an RTX 50 card with a driver older than 580 | CPU (update the driver for GPU speed, then run setup again) |

## Platform support

| | Windows 10/11 x64 | macOS 14+ Apple Silicon | Linux x64 | Linux arm64 |
|---|---|---|---|---|
| Installer | `.exe` | `.dmg` | `.deb`, AppImage | `.deb`, AppImage |
| Shell for `run_command` | PowerShell | your login shell (zsh) | your login shell (bash) | your login shell |
| Speech recognition (Whisper) | NVIDIA GPU or CPU | CPU | NVIDIA GPU or CPU | CPU |
| Neural voice (XTTS-v2) | Yes | Yes (slow on the CPU; the preset uses the system voice) | Yes | No: system voice |
| System voice | Windows voices, including the newer ones from Settings > Speech (e.g. English (India)) | macOS voices (`say`) | `spd-say` or `espeak-ng` | `spd-say` or `espeak-ng` |
| Mouse, keyboard, windows | Yes | Yes, after you allow Accessibility | X11 and Xwayland apps | X11 and Xwayland apps |
| Deleted files go to | Recycle Bin | Trash | Trash | Trash |
| Local models (Ollama) | Yes | Yes (Apple GPU) | Yes | Yes |

**DGX Spark and other Linux arm64 machines**: Whisper runs on the CPU there (its GPU library has no arm64 CUDA build), and the voice is the system voice, because the neural voice package can't be installed on Linux arm64 without a compiler. The GPU is still used by Ollama or your model server, which is where it matters most. Use Full PC MCP on the Spark itself, or keep Full PC MCP on your laptop and point it at the Spark (see [Big hardware](#big-hardware-dgx-spark-gpu-servers-multi-gpu-boxes)).

## Why Full PC MCP

- **Checks its own work.** After opening, closing, typing, moving, writing or deleting, the tools look whether it really happened and say so when it didn't, so Jarvis tries again or tells you instead of saying "done".
- **"Restart yourself", "shut yourself down"** restart or close Jarvis. "Shut down" alone could mean the PC, so it asks.
- **Voice first, no clicking.** Always-on wake word, follow-up questions without repeating "Jarvis" (or the name you give it), barge-in ("stop"), and a global hotkey (`Ctrl+Alt+V`, on a Mac `Control+Option+V`). Replies start speaking while the model is still writing.
- **Bring any brain.** Claude (your subscription or an API key), **any OpenAI-compatible API** (OpenAI, Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI, Together), your **own model server** (vLLM, NVIDIA NIM, SGLang, llama.cpp, LM Studio), or **Ollama** on this computer or on another box like a **DGX Spark**. If the default brain can't answer, the backups you tick take over, in order. Setup finds LM Studio, llama.cpp and vLLM servers already running on this computer, and its **Test** button says whether a model can use tools (which is how Full PC MCP controls the computer).
- **Fits your hardware.** The setup wizard detects your GPUs, VRAM, RAM and microphones and picks the biggest preset its VRAM estimate says fits (CPU only, 6 GB+ GPU, 10 GB+ GPU, Apple Silicon). You can choose the GPU, the models, the context size, how many layers go on the GPU and how long models stay loaded, with a live VRAM estimate.
- **Full computer control, with guardrails.** Shell (PowerShell on Windows, your login shell on macOS and Linux), files, apps, windows, keyboard and mouse, clipboard, processes, screenshots, system info. Anything destructive (delete, kill, shutdown, uninstall, overwrite) asks you first: say **yes** or **no**, or click in the app. The delete tool uses the Recycle Bin or Trash.
- **Learns from its mistakes.** Every request is logged on your computer. Failures are flagged automatically (tool errors, refusals, fallbacks, interruptions, asking again). 👍/👎, "thanks" and "that's wrong" turn into lessons that shape later answers, and one click exports **fine-tuning data** (SFT + preference pairs) for your local model.
- **Answers the way you need right now.** Full PC MCP learns your normal voice and notices when you sound rushed, tense or worried, then answers to suit: shorter, calmer, or reassuring first. It stays on your computer; brains only get the reply style, never how you sound. Reset or turn it off any time.
- **Also a plain MCP server.** Setup adds it to Claude Desktop and Claude Code for you, or point any MCP client at `server.py`. Your agent gets the same tools, plus a voice to talk to you and ask you questions.

## Screenshots

| Main window | Learning panel |
|---|---|
| <img src="docs/screenshots/main.png" width="380" alt="Main window with status orb, a conversation (a reminder, an internet check, the volume) and the tools each reply used"> | <img src="docs/screenshots/learning.png" width="380" alt="Learning panel with stats, lessons and failures"> |
| Live status orb, the conversation, which tools ran, and 👍/👎 on every reply | What it learned, what failed, and one-click export of training data |

**Confirmation**: closing apps, deleting or overwriting files and risky shell commands wait for a yes. Click a button, or just say yes or no.

<img src="docs/screenshots/confirm.png" width="380" alt="Confirmation card asking to update all apps with winget, with Yes and No buttons">

**Overlay**: a click-through status bar above every window, so you see what Full PC MCP heard and says without switching apps.

<img src="docs/screenshots/overlay.png" width="640" alt="Overlay pill showing Full PC MCP's spoken reply">

<details>
<summary><b>Setup wizard</b> (5 steps, click to expand)</summary>

| 1. Your PC | 2. Performance | 3. Brain |
|---|---|---|
| <img src="docs/screenshots/setup-welcome.png" width="260" alt="Setup step 1: detected hardware"> | <img src="docs/screenshots/setup-performance.png" width="260" alt="Setup step 2: presets, graphics card and estimated video memory use"> | <img src="docs/screenshots/setup-brain.png" width="260" alt="Setup step 3: local model and LM Studio as backups, each with a passed Test, and the optional web search key"> |

| 4. Voice & phone | 5. Install |
|---|---|
| <img src="docs/screenshots/setup-voice.png" width="260" alt="Setup step 4: microphone, voice, follow-up time"> | <img src="docs/screenshots/setup-install.png" width="260" alt="Setup step 5: model downloads, shortcut, start at login"> |

</details>

## Setup wizard

| Step | What you choose |
|---|---|
| 1. Your PC | Detected GPUs, VRAM, RAM, microphones, Claude Code, Claude Desktop, Ollama, and anything missing on this system |
| 2. Performance | Preset, which GPU, and under Advanced: speech model and device, voice engine and device, local model, context, GPU layers, keep-alive |
| 3. Brain | **Local only** switch. Default brain, and which others are **backups**; only brains in use show their settings. Claude subscription or Anthropic API key. Local model on this computer or a remote machine. Any API provider, base URL, model (press **Load** to list the endpoint's models, or pick a server found running on this computer) and key. **Test** checks the address, the model and tool support |
| 4. Voice & phone | Microphone, voice, what Full PC MCP calls you ("sir" by default, so replies end like "Done, sir."; leave it blank for nothing), how long it keeps listening after a reply. Optional: the key of your Telegram bot, to use it [from your phone](#from-your-phone), and your [calendar and email](#calendar-and-email) |
| 5. Install | **Download and set up** everything above, with progress. Add pc-control to Claude Desktop / Claude Code. Desktop shortcut, start at login |

**Open Full PC MCP later:** from the Start menu, Applications or your app menu, or the desktop shortcut. Closing the window keeps it running in the tray / menu bar (click the icon to bring it back); **Quit Jarvis** in its menu exits it.

<details>
<summary><b>From a Git clone</b> (for developers)</summary>

See [CONTRIBUTING.md](CONTRIBUTING.md) for Windows, macOS and Linux. On Windows, in short:

```powershell
git clone https://github.com/kffod/jarvis-mcp-full-pc.git
cd jarvis-mcp-full-pc
powershell -ExecutionPolicy Bypass -File install.ps1 -NoLaunch   # same installer, uses this folder
cd full-pc-mcp-app
npm install       # needs Node.js; only for development
npm start
```
</details>

## Talking to Full PC MCP

| Say or do | What happens |
|---|---|
| "Jarvis, open Spotify" | Wake word + command in one breath |
| "Jarvis" ... "what's eating my RAM?" | Just the name: it beeps and listens |
| A follow-up within ~18 s | No wake word needed (adjustable up to 60 s) |
| "Listen longer" / "give me a minute" | Waits a full minute for your next words, until it goes quiet |
| "Stop" / "Jarvis" while it talks, or `Ctrl+Alt+V` (Mac: `Control+Option+V`) | Interrupts immediately |
| Just talk over a reply ("no, the other one") | It stops and does that instead; "okay" or "uh-huh" lets it carry on. With speakers instead of a headset, once it has heard its own voice only "stop" or its name interrupts |
| Pause in the middle of a sentence | It waits about 2 seconds for the rest when the last word ("the", "and", "um") or your tone says there is more ([Smart Turn](https://github.com/pipecat-ai/smart-turn), 8 MB, downloaded once, runs on the CPU). `"natural_talk": false` in the config turns this and talking over it off |
| "Show numbers", then "click 7" (Windows) | Numbers everything clickable in the window you're in; no AI needed. "Hide numbers" removes them |
| "Remember that my projects are in D:\Work" | Saves a lesson that is used in later answers |
| "That's wrong" | Flags the last answer and asks what it should have done |
| "Should I close Edge?" (Full PC MCP asks) | Say yes or no, type it, or click **Yes** / **No** in the app. Silence means no |
| Type in the window | Same as speaking |
| Tray / menu bar icon | Switch brain, mute the mic, open settings, restart, quit |

### Focus on one app

Say or write "only focus on VS Code", or pick the app under **Work in** in Jarvis's window. Until you say "stop focusing", Jarvis works only there:

- Requests that don't say where mean that app, and it can look up on the web how the app works.
- Clicks, typing, shortcuts and opening other apps are refused by the tools themselves, whatever the model tries. "Focus on this app" takes the one in front.
- It turns down requests that have nothing to do with the app. Only you can end the focus; the model can't.

Once a day, when it starts, Jarvis asks whether to work in one app or help with everything. Turn that off in **Settings > Voice & phone**.
Commands (`run_command`) and files stay available, because work in an app often needs them; there the model is told to keep to the app, but nothing blocks it.

### Helpers in the background

"Use a helper to compare these three reports, and meanwhile open my mail." A helper (subagent) is a second assistant with one task. You go on talking to Jarvis; when it is done, Jarvis says so, and its report is in the window and on your phone.

- Up to three at once, each for at most half an hour. A model on this computer does them one after the other.
- They read and write files, run commands, look things up and make documents. They can't touch your screen, mouse, keyboard, sound, mail or calendar.
- Nobody could answer their questions, so whatever needs your yes (deleting, for one) is refused to them and ends up in the report.
- "How are the helpers doing?" lists them, "stop the helpers" ends them. Closing Jarvis ends them too.

Each helper uses the same model as Jarvis and counts towards the same plan or bill, so Jarvis starts one only when you ask for it.

### Servers for one app

"Make a server for Excel that reads and fills in my sheets." Jarvis then writes a small [MCP](https://modelcontextprotocol.io) server for that app, so it can work in it directly instead of clicking through its windows. "Switch on the Excel server" shows what it can do and asks for your yes; "remove the Excel server" deletes it.

Not every model may do this, because a badly written server is worse than none:

| | Make a server | Use reading tools | Use tools that change something |
|---|---|---|---|
| Model that passed the exam | ✅ (a local one also needs a context of 32K) | ✅ | ✅ after your yes, each time |
| Model that did not pass | ❌ | ✅ | ❌ |

- **The exam**: the model writes a small practice server, and a program tests it with right, wrong and damaged input. Every point has to be right. The name of the model doesn't matter, and Claude takes it too. A pass counts for 90 days; after a fail, it may try again in a week.
- **The finished server** has to follow fixed rules, start, and pass a test call. After three failed tries nothing is installed.
- **It stays off until you say yes**, and goes off by itself when its file is changed.

These checks are for quality; they are not a sandbox. A server runs with your rights, like any program, so say yes only to what you asked for. The servers are in the data folder under `servers`, and other MCP clients can use them too.

### Work notes

Jarvis remembers what you worked on, without dragging whole conversations along:

- When a piece of work is over (ten quiet minutes, or you say "we're done with this"), it writes a note of up to three lines: what you wanted, what was done, what is still open.
- A new conversation gets the newest notes and those about the same thing, so "carry on with the sales report" works the next day. What isn't in a note yet stops being used after 24 hours.
- "What do you remember?" reads the latest ones. "Forget that" drops the current conversation from them, "forget everything" all of them, after a yes. The **Learning** panel lists them under **Earlier work**, each with a **Remove** button.

The notes are one small file on this computer (`notes.json`). The full history and the training data are never deleted or shortened. The model that answered writes the note, in one short extra call. A cloud model only gets notes on conversations it had itself; what a local model did stays with local models. Passwords, keys and codes are taken out, as far as they can be recognized, and requests that read your mail or calendar are left out.

### Token usage

"How many tokens did you use today?" is answered at once, without a model, by voice, in the window and from Telegram. The **Learning** panel lists today, the last 7 and the last 30 days for each model: what was new, what was reused from the cache (cloud models charge much less for that) and what was written.

The counts are the ones the models report, with helpers, work notes and web searches included, and they stay on this computer (`tokens.json`). They are tokens, not money: prices differ per provider, and a Claude subscription has limits instead. An API server that reports no counts isn't in the list, and of an answer you interrupt, the last part may be missing.

### From your phone

Text your PC or send it voice notes from anywhere, through your own Telegram bot:

1. In Telegram, message [@BotFather](https://t.me/BotFather), send `/newbot` and follow it. It gives you a key.
2. Put the key in **Settings > Voice & phone** and finish setup. Never share it: whoever has it controls the bot.
3. Full PC MCP shows an 8-digit code in its window. Send it to your bot. From then on it obeys only your Telegram account.

It answers in the chat, not out loud, with short messages: the answer first, lists one item per line. When it asks for your go-ahead ("Want me to delete them?"), tap **Yes** or **No**. "Send me a screenshot" (or "SS", or "open Notepad and send a screenshot") sends a picture of the screen. A voice note is answered with a voice message as well as text; for a written request, ask for "a voice message". "Stop" stops what it's doing, and risky actions ask with **Yes** / **No** buttons (two minutes without an answer means no). Several requests are done one after the other. Reminders arrive there too.

**Quick buttons** stay under the chat: Screenshot, Downloads, PC status, Tasks, My day, Lock PC, Stop and Restart yourself. They need no model, so they answer at once. **Downloads** is one message that updates itself: how many are left, the speed and the free space, until all are done (browsers and Internet Download Manager). **Tasks** lists what Jarvis is doing, what waits its turn, and your reminders, alerts and routines, each with a button to stop, cancel or run it.

**Commands, replies and progress.** Tap `/` for the command menu (`/screen`, `/status`, `/tasks`, `/downloads`, `/day`, `/lock`, `/stop`, `/brain`). `/brain` shows which model answers ("Local · qwen2.5:7b") and switches it with one tap. **Reply** to any message, an answer, a screenshot or a file, and Jarvis works on exactly that: "close the second one", "send me that file". While it works, one message shows each tool as it runs and ends with the model that answered and how long it took. If other requests are waiting, it says where yours is in line. Play, pause, next, mute, the volume, "what's eating my RAM?" and "find my tax report pdf" need no model, so they are instant with every brain.

**With a local model**, phone requests get the tools that matter from afar first, the model stays loaded for 30 minutes after you last wrote (a cold start adds 10 to 30 seconds), long answers are kept short, and "what's on my screen?" works with a model that can't see pictures: the computer reads the words on the screen first.

**When Jarvis is off** but the PC is on, a small helper answers instead: it tells you that Jarvis is off (once by itself, a minute after it closed or crashed, and whenever you write), shows the PC's status, and starts Jarvis when you tap **Start** or send "start". You get a message when Jarvis is ready; then send your request again. The helper uses about 40 MB of memory and starts when you log in. Turn it off with **Answer me when Jarvis is off** in Settings > Voice & phone; on macOS and Linux, do that before you remove the app, which also removes its login entry.

**Files, both ways.** Send the bot a file or photo (up to 20 MB) and it is saved in **Downloads > From phone**, never opened by itself and never over another file; a caption ("what does this error mean?", "turn this bill into an Excel sheet") is the request, and so is a question you send in the next minutes. "Send the report from my desktop to my phone" sends one the other way (up to 50 MB). "Tell me when my downloads finish", "stay awake until my downloads finish" and "lock the PC" work from the phone too; a locked PC can only be unlocked at the PC.

Rate an answer with the 👍 / 👎 under it (an emoji reaction counts too, if Telegram passes it on to the bot). That counts like the thumbs in the app: good answers are marked as verified in the exported training data, bad ones are left out, and after a 👎 your reply to "What should I have done?" becomes a lesson.

The computer must be on, awake, online and logged in; if it isn't, nothing on it can answer you. A message it gets more than two minutes late is not done, only reported. Behind the lock screen, screenshots, clicking and typing don't work. Messages, voice notes, files and screenshots pass through Telegram's servers and are not end-to-end encrypted. With **Local only** on, the phone is off unless you tick **Use the phone with Local only** in Settings > Voice & phone: the model, speech recognition and tools stay on your hardware, and only the chat goes through Telegram.

### Your computers together

Full PC MCP on two or more computers (Windows, Linux, macOS, in any mix) can use each other's files, programs, screen and models. Both must be on the same network.

1. On one, say or type **"link another PC"** (also in the tray menu). It shows a code like `KWGQ-2Q5K-5KQC`, good for 10 minutes and one use.
2. On the other, type **`link KWGQ-2Q5K-5KQC`**. They find each other and stay linked, also after a restart or a new address.

For example, with a Windows desktop called Office and a MacBook:

| You say on the MacBook | What happens |
|---|---|
| "Ask Office how much disk space is left" | Office looks it up and the answer comes back |
| "On Office, make a PDF of my notes from Monday" | Office does it with its own files, model and graphics card |
| "Ask Office to send a screenshot" | Its screen opens on the MacBook |
| "Get D:\Work\plan.docx from Office", "send this file to Office" | The file lands in **Downloads > From other PCs** |
| "Ask Office to delete the old backups" | Office's question, "Should I delete ...?", is asked on the MacBook |
| "Which PCs are linked?", "call Office desktop", "unlink Office" | List, rename, end it |

If the firewall of one asks about Python or Full PC MCP, choose **Allow** (private networks); one of the two is enough. A Mac also needs **System Settings > Privacy & Security > Local Network** turned on for Jarvis. Guest and company networks often keep computers apart; then they can't find each other. What a linked computer can do is what you can do on it, so link only your own. Its owner sees every request in its window. A computer set to **Local only** answers only computers that are Local only too, and never uses a cloud model for them.

### Calendar and email

Optional, under **Settings > Voice & phone**. Both are stored encrypted, like the other keys.

- **Calendar:** its private address in iCal format. Google Calendar on the web: Settings, your calendar, Integrate calendar, "Secret address in iCal format". Whoever has this address can read the calendar, so never share it. Jarvis can only read it.
- **Email:** your address and an **app password**, not your normal one. Gmail: turn on 2-Step Verification, then make one at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords). Also for Yahoo, iCloud and other providers with IMAP; Outlook.com no longer allows it.

What Jarvis reads there goes to the brain that answers you, so to Claude or your API provider if you use those; it is left out of the log and the training data. For a work account, check your company's rules first. As an MCP server only, set `PC_CALENDAR_URL`, `PC_MAIL_ADDRESS` and `PC_MAIL_PASSWORD`.

## Brains

| Brain | How it connects | Best for |
|---|---|---|
| **Claude** | One long-running [Claude Code](https://docs.anthropic.com/en/docs/claude-code) process in lean headless mode, using your Claude subscription or an Anthropic API key | Hardest tasks, best tool use |
| **Local** | [Ollama](https://ollama.com) with native tool calling (default `qwen2.5:3b`), on this computer or another machine | Privacy, offline, zero cost |
| **API / server** | Any OpenAI-compatible `/v1/chat/completions` endpoint with streaming and tool calls | Your existing API keys, or your own GPU server |

Order of fallback: your default brain first, then the others that are set up. A failed attempt is logged so it can become training data.

**Local only.** Turn on **Local only** on the Brain page of the setup wizard to keep every request on your own hardware. Full PC MCP then never uses Claude, not even as a backup, and uses the local model or an API server only when its address is on this computer or your own network: `localhost`, private addresses such as `192.168.x.x` or `10.x.x.x`, VPN addresses such as Tailscale's `100.x.x.x`, and names like `spark.local` or `gpu-box`. Internet addresses are never used, and neither are Ollama's cloud models (names ending in `-cloud`), which run on ollama.com. Seeing the screen, using the camera and pointing with the mouse need a local model that can see pictures (one with *vision* in Ollama's list); everything else works with any model that can use tools, though small ones make more mistakes. Setup still needs the internet once, to download the models.

### Big hardware: DGX Spark, GPU servers, multi-GPU boxes

Run the model where the memory is and let Full PC MCP call it over the network.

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

Base URL `http://<server>:8000/v1`. Press **Load** next to the Model box to list what the server serves. The API key can stay blank for most self-hosted servers. If a server can't do tool calls, Full PC MCP falls back to chat-only answers for that brain; **Test** tells you before you start (on llama.cpp, start `llama-server` with `--jinja` for tool calls). Local models with less than 8K context get the core tools only, so the tool list fits.

## Hardware presets

| Preset | Target | Speech recognition | Voice | Local model | Context |
|---|---|---|---|---|---|
| **Light** | Any computer, CPU only | Whisper `base`, CPU | System voice | `qwen2.5:1.5b`, CPU | 4K |
| **Balanced** | 6 GB+ NVIDIA GPU | Whisper `small`, GPU | XTTS-v2 neural voice, GPU | `qwen2.5:3b` | 4K |
| **Performance** | 10 GB+ NVIDIA GPU | Whisper `medium`, GPU | XTTS-v2 neural voice, GPU | `qwen2.5:7b` | 8K |
| **Apple Silicon** | Mac with an M-series chip | Whisper `small`, CPU | macOS voice | `qwen2.5:3b` on the Apple GPU | 4K |
| **Custom** | 24 GB+, DGX Spark | up to `large-v3` | either | any Ollama model (`qwen2.5:32b`, `llama3.3:70b`, ...) | up to 32K |

Every value can be changed later in **Settings**. The VRAM meter warns before you overcommit the card.

## What it can do

| Tool | Does | Asks first? |
|---|---|---|
| `run_command` | Any shell command: PowerShell on Windows, your login shell (zsh, bash) on macOS and Linux | Yes, if it deletes, kills, formats a disk, uninstalls, shuts down, uses `sudo` or edits the registry (keyword check) |
| `list_dir`, `read_file` | Browse and read files: text, PDF, Word, Excel and PowerPoint. Finds the parts of a long one that answer a question. A scanned PDF holds no text to read | |
| `look_at` | Look at a picture file, such as a photo you sent from your phone. A model that can't see pictures gets the words in it (Windows' own reader; `tesseract` on Linux if installed) | |
| `write_file` | Create or append to files | Yes, before overwriting |
| `delete_path` | Delete one or several files or folders (to the Recycle Bin or Trash) | Yes, one question for all of them |
| `move_path` | Move or rename (never overwrites) | |
| `undo` | "Undo that": put back a file Jarvis overwrote, remove one it made, move back one it moved or renamed, or say where deleted ones are. The last 20 changes are kept, with copies up to 20 MB. A change to a file you edited since is left alone and skipped, so the next "undo that" reaches the one before. Plain "undo" is still the app's own Ctrl+Z. Needs no model | Yes |
| `open_item` | Open apps, files, folders, URLs | |
| `web_inspect` | Inspect a website like a browser's developer tools: console errors, network requests, load times, tags, structure, accessibility gaps, security headers, robots.txt and sitemap. Uses your Chrome or Edge, hidden, with an empty profile (not signed in). On Windows, without an address: the page open in your browser | Yes, for addresses on this computer or your own network |
| `web_fetch` | Fetch a web page and return its readable text, tables and links (no browser window); long pages come in parts | Yes, for addresses on this computer or your own network |
| `net_check` | Is a site or server reachable, and if not, is it the site or this computer's internet? Name lookup, connection, web request | |
| `port_check` | Is something answering on a host and port | |
| `network_info` | Adapters and addresses, router, DNS servers, Wi-Fi network and signal, VPN; the public address on request | |
| `listening_ports` | Which program listens on which port, and whether other computers can reach it | |
| `lan_scan` | Devices on your local network (address, name, hardware address), with nmap if installed; never more than the 256 addresses around this computer | Yes |
| `disk_hogs` | The biggest folders and files under a folder: what fills the disk | |
| `find_files` | Find files and folders by name pattern or words, size and age, newest first | |
| `check_up` (macOS) | "Why is my Mac slow?", "why is the battery draining?", "why can't you hear me?": the likely cause and the next step, from the processor, memory, heat, disk, battery and Jarvis's permissions. Said on its own, it needs no brain | |
| `recent_errors` | Recent errors and crashes: Windows event logs, macOS crash and panic reports, Linux journal and coredumps | |
| `startup_apps` | Programs that start at sign-in, on or off (Task Manager's list on Windows, login items on macOS, autostart on Linux) | Yes, to turn one on or off |
| `apps_update` | Apps with updates, and updating one or all (winget, Homebrew, apt / dnf / pacman / flatpak) | Yes, before updating |
| `reminder` | Reminders and timers ("in 20 minutes", "at 6:30 pm"); Full PC MCP says them when due, and ones missed while it was off when it starts. As an MCP server only, the server says them | |
| `make_pdf` | "Make a PDF about ..." or "turn notes.md into a PDF": a well laid out A4 document with a title, headings, tables, lists, pictures and page numbers, in the colour you like. The layout is built in, so it looks the same with every model; the words are the model's. Printed by your Chrome or Edge, hidden. Saved in Downloads unless you say where, never over another file | |
| `make_office` | "Make an Excel sheet of ...", "a presentation about ...", "a Word letter to ...", or "turn bank.csv into Excel": designed like the PDFs, with real numbers and totals. Needs no Office. Saved in Downloads unless you say where, never over another file | |
| `daily_summary` | "My day": weather, calendar, reminders, unread email, new downloads and the PC's health. Needs no model | |
| `routine` | Your own commands ("when I say work mode, open VS Code and set the volume to 20%") and requests at a set time ("every weekday at 7 pm, check my downloads"). Up to three hours late if the PC was off | Yes, before saving one; its risky steps ask again |
| `weather` | Now and up to 7 days, from [Open-Meteo](https://open-meteo.com) (free for personal use, no key); remembers your city | |
| `agenda` | What is in your calendar. It can't change it. See [Calendar and email](#calendar-and-email) | |
| `mail` | New email, search, read, save a draft, send. Reading leaves mail unread | Yes, before sending, every time |
| `alert` | "Tell me when my downloads finish" (browsers and Internet Download Manager), when a drive has less than X GB free, when a program closes or when a file appears: said out loud, and on your phone if it's connected | |
| `power` | Keep the computer awake for a time, until the downloads finish or until you say so ("stay awake for 2 hours", "you can sleep now"), or lock it ("lock the PC"). The screen may still turn off. Closing the lid can still make a laptop sleep, and so can running on battery | |
| `other_pc` | Ask your [other linked computers](#your-computers-together) to do something, list them, get and send files (up to 2 GB) | Yes, for files that look like they hold passwords or keys; what the other one does asks as usual |
| `send_to_phone` | Send a file, up to 50 MB, to your [connected phone](#from-your-phone) | Yes, for files that look like they hold passwords or keys |
| `media` | Play / pause, next, previous, stop for whatever is playing; volume: read, set 0-100, up, down, mute | |
| `web_search` | Search the web: titles, links and snippets (Brave Search; add a free key in setup). The Claude brain uses Claude's own web search instead | |
| `window` | List, focus, minimize, maximize, restore or close windows | |
| `click_on`, `show_labels` (Windows, macOS) | Click a button, link, tab or field by its name, or by a number shown on it. No screenshot, so the local model can use them too | Yes, before buttons such as Delete, Uninstall, Buy or Pay |
| `show_panel`, `change_panel` | "Show graphs", "show running processes", "show agents": a live panel on the overlay with CPU, memory, GPU (NVIDIA) and network graphs, the busiest apps, and the AI agents running (Claude, Codex, Ollama and others) with what Jarvis is working on. It ignores the mouse and changes only when you ask (`change_panel`): "move the panel to the top left", "make the panel bigger", "switch the panel to agents", "put the panel on monitor 2", "hide the panel after 5 minutes". Your changes stay until you ask again or close it. "Hide graphs" closes it; otherwise it closes after 10 minutes or the time you gave. Several can be open at once, one per view, each with its own place, size and time: "system graphs in the top left corner", "agents in the top right corner", then "make the top left panel bigger" or "hide the agents" (or by the number each one shows) | |
| `shortcut` (Windows, macOS) | Do something with the app's own keyboard shortcut, by name: "new tab", "save", "command palette", "snap left", "show desktop". Knows the keys for browsers, File Explorer, VS Code, terminals, Office, Outlook and Notepad, with the Mac's own keys on a Mac, where any command in the app's menus works by its name too ("export as PDF"). Said on its own ("new tab"), it needs no brain | Before sending an email |
| `press_keys`, `type_text` | Keyboard shortcuts and typing into any app (e.g. Space in the Camera app takes the photo) | |
| `mouse_move`, `mouse_click`, `mouse_scroll`, `mouse_drag` | Point, click (left, right, middle, double), scroll and drag where a screenshot shows something. Coordinates are screenshot pixels. For Claude and for models that can see pictures | |
| `screenshot` | Capture the screen, for Claude and for models that can see pictures | |
| `camera` | Take one photo with the webcam, to see you or something you hold up, for Claude and for models that can see pictures. With several cameras, ask Full PC MCP which ones there are and pick one by number or name ("use camera 2", "switch to the USB camera"): it keeps using that one until you pick another. `PC_CAMERA` sets the default. Needs ffmpeg | Asks first, every time |
| `get_clipboard`, `set_clipboard` | Clipboard | |
| `list_processes`, `kill_process` | Processes | Yes, before killing |
| `system_info` | CPU, RAM, disks, battery | |
| `speak`, `ask_user` | Talk to you and listen for the answer (MCP-only use) | |

## How it learns

Everything stays on your computer, in the `data` folder next to the settings (see [How it works](#how-it-works)):

- `interactions.jsonl`: every request with the brain used, tool calls, results, reply, outcome and flags.
- `notes.json`: the [work notes](#work-notes), the newest 50 in full and 100 older ones as one line.
- `tokens.json`: the [token usage](#token-usage), one line per model for each day.
- `lessons.json`: things you taught it ("remember that ...", 👎 corrections, or added in the Learning panel). The relevant ones are added to each prompt, for every brain.
- **Export training data** (Learning panel) writes `training/`:
  - `sft.jsonl`: good answers as chat transcripts **with tool calls**, in the `messages` format used by Ollama, TRL and Unsloth.
  - `preferences.jsonl`: `prompt / chosen / rejected` pairs from cases where one brain failed and another answered. Ready for DPO.
  - `failures.jsonl`: everything that went wrong, to review.

A typical loop: use Claude or a big server model day to day, export, fine-tune a small local model on what worked, load it in Ollama, and switch the default brain to Local.

### Fine-tune the local model

`training/` does that loop on your own GPU (a 4 GB card trains Qwen2.5-0.5B) or a Mac's Apple graphics. It needs PyTorch, `transformers` and `peft`:

```bash
python training/make_data.py            # generated tasks for Windows, macOS and Linux + your exported conversations
python training/finetune.py eval        # how often the base model picks the right tool and arguments
python training/finetune.py train       # LoRA -> training/out/adapter
python training/finetune.py eval --adapter training/out/adapter
python training/finetune.py eval --ollama qwen2.5:3b     # the same requests to the model you use now
python training/finetune.py ollama      # merge and `ollama create jarvis-local`; then set the local model to jarvis-local
```

No GPU, or want a bigger model? Open `training/colab.ipynb` in [Google Colab](https://colab.research.google.com): it trains Qwen2.5-1.5B on Google's GPU, from generated tasks only unless you choose to upload your conversations.

If your Ollama can't import the merged model directly ("unsupported architecture"), convert it to GGUF with llama.cpp's `convert_hf_to_gguf.py` (it needs `pip install gguf sentencepiece`) and run `finetune.py ollama --gguf <file>`; the command prints the exact steps.

The generated tasks (`training/tasks.py`) cover apps, files, windows, sound, timers, the clipboard, keys and shell commands, worded the way speech is heard, with the prompt and the tools Full PC MCP really gives the model for each. Results vary and sometimes fail, so the model learns to read them and to say when something didn't work; unclear requests are answered with a question. Your conversations are read from a copy of the Full PC MCP data folder; any about logins, passwords or codes, or that name people or employers found in email addresses and Teams window titles, are left out, so the model can't learn to repeat them (other names can remain: look through `training/data` before you share a model). So are requests that need tools a small local model doesn't get, such as clicking on a screenshot. Requests that only make sense with what was said before ("yes, do that") are left out as well. Conversations from another computer: `make_data.py --real-data <its data folder> --real-os win32`. Some of yours stay out of the training and become a test, `eval_yours.jsonl`. `training/data` and `training/out` stay out of git.

## Use it as an MCP server only

`server.py` works on its own with any MCP client that runs local (stdio) servers, such as **AWS Quick**, **Claude Desktop** and **Claude Code**. It needs the MCP Python SDK 2.x: `mcp>=2.3`. Your agent gets the tools above, including `speak` and `ask_user`, so it can talk to you and ask you questions by voice. Risky actions are still confirmed by voice.

**Automatic:** the setup wizard adds a `pc-control` server to **Claude Desktop** and **Claude Code** (for all your projects) when you leave those boxes checked. Restart Claude Desktop afterwards. Your other Claude Desktop settings are kept, and a copy of the old file is saved next to it as `claude_desktop_config.json.before-jarvis`.

**By hand:** use Full PC MCP's Python and `server.py`:

| Installed with | Python | server.py |
|---|---|---|
| Windows `.exe` | `%LOCALAPPDATA%\Jarvis\runtime\python\python.exe` | `%APPDATA%\Jarvis\engine\server.py` |
| macOS `.dmg` | `~/Library/Application Support/Jarvis/runtime/python/bin/python3` | `~/Library/Application Support/Jarvis/engine/server.py` |
| Linux `.deb` / AppImage | `~/.config/Jarvis/runtime/python/bin/python3` | `~/.config/Jarvis/engine/server.py` |
| `install.ps1` (Windows, from source) | `%LOCALAPPDATA%\Programs\Jarvis-source\.venv\Scripts\python.exe` | `%LOCALAPPDATA%\Programs\Jarvis-source\pc-mcp-engine\server.py` |
| A Git clone | `.venv\Scripts\python.exe` or `.venv/bin/python` | `pc-mcp-engine/server.py` in the clone |

The installed app's paths exist after the setup wizard has run once. Claude Desktop (Settings → Developer → Edit Config):

```json
{
  "mcpServers": {
    "pc-control": {
      "command": "C:\\Users\\YOU\\AppData\\Local\\Jarvis\\runtime\\python\\python.exe",
      "args": ["C:\\Users\\YOU\\AppData\\Roaming\\Jarvis\\engine\\server.py"],
      "env": { "PC_MIC": "Headset Microphone (Realtek(R) Audio)" }
    }
  }
}
```

Claude Code (replace the two paths with yours from the table):

```bash
claude mcp add -s user pc-control -- <python> <server.py>
```

**AWS Quick** (desktop app): AWS Quick can use local MCP servers through its desktop app, so Full PC MCP's tools work there as an alternative to Claude.

1. Open **Customize → Connectors** and add a local MCP server.
2. Use Full PC MCP's Python as the command and `server.py` as its argument (paths from the table above). Add the same `env` values as in the Claude Desktop example if you need them.
3. Confirm the local command when your system asks. The tools are available while the desktop app is running and connected.

**Any other MCP client**: use the same three things: the Python path, `server.py` as the argument, and optional `env` variables.

| Variable | Default | Meaning |
|---|---|---|
| `PC_MIC` | first microphone | Microphone name, as shown in the setup wizard |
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
    local[Ollama<br>this computer or remote]
  end
  brains <--> tools[pc-control tools<br>server.py]
  brains --> tts[XTTS-v2 or system voice] --> spk([Speakers])
  brains --> mem[(Log, lessons,<br>training export)]
  app[Electron app, tray, overlay] <-->|JSON lines| engine[jarvis_engine.py]
```

| Path | What it is |
|---|---|
| [`pc-mcp-engine/server.py`](pc-mcp-engine/server.py) | MCP server: PC tools, voice confirmation, Whisper loader |
| [`pc-mcp-engine/jarvis_engine.py`](pc-mcp-engine/jarvis_engine.py) | The assistant: ears, brains, voice, learning. Runs headless; `--detect`, `--prepare`, `--selftest` modes |
| [`full-pc-mcp-app/`](full-pc-mcp-app) | Electron app: setup wizard, main window, learning panel, tray, click-through overlay, global hotkey, installers |
| [`install.sh`](install.sh) | One-command install of the app on macOS and Linux |
| [`install.ps1`](install.ps1) | One-command install from source on Windows |

Settings, logs and the learning data live in Full PC MCP's folder:

| | Folder |
|---|---|
| Windows | `%APPDATA%\Jarvis` (the Python packages: `%LOCALAPPDATA%\Jarvis\runtime`) |
| macOS | `~/Library/Application Support/Jarvis` |
| Linux | `~/.config/Jarvis` |

It holds `config.json`, `engine.log` and `data/`. API keys are **encrypted with the system's key store** (Windows DPAPI, macOS Keychain, Linux Secret Service, through Electron `safeStorage`) in separate files and never written to the config.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Microphone: none found" | Windows: run setup again (it adds ffmpeg). Linux: install PortAudio (`sudo apt install libportaudio2`). macOS: allow Jarvis under Privacy & Security → Microphone. Then restart the app |
| It doesn't react to "Jarvis" | Check the right mic is selected in Settings, and that the mic button in the title bar is on |
| Mouse, keyboard or window tools do nothing | macOS: turn on Jarvis under Privacy & Security → Accessibility. Linux on Wayland: only X11 / Xwayland apps can be controlled |
| Screenshots are black or empty (macOS) | Turn on Jarvis under Privacy & Security → Screen & System Audio Recording, then restart Full PC MCP |
| "Jarvis is damaged and can't be opened" (macOS) | Run `xattr -dr com.apple.quarantine /Applications/Jarvis.app`, or install with the one-command install |
| Full PC MCP answers its own voice | Fixed in 1.1.2: it ignores its own echo from the speakers. If it still happens, turn the speaker volume down or use a headset; `engine.log` shows each ignored echo as `own voice: ...` |
| Speech recognition is slow | Use a smaller Whisper model, or move it to the GPU in Settings → Advanced |
| GPU out of memory | Use the system voice, set the local model to "processor only", or pick a smaller local model |
| Local brain greyed out | Ollama isn't running, the model isn't pulled, or the remote address is unreachable |
| Claude or API greyed out with Local only on | Expected: Local only allows only servers on this computer or your own network. Turn it off in Settings → Brain to use them |
| A setup step failed | The wizard shows the error and what to do. Fix it, then press the button again |
| Electron failed to install (`install.ps1`) | Delete `full-pc-mcp-app\node_modules` and run the installer again |
| Anything else | Read `engine.log` in Full PC MCP's folder, then [open an issue](https://github.com/kffod/jarvis-mcp-full-pc/issues/new/choose) |

## Security

Full PC MCP gives an AI control of your computer. Treat it like giving someone your keyboard.

- **Permissions** (Settings > Voice & phone): set any tool to **Ask every time** or **Never**, and list words that make a command ask first (`git push`, `npm publish`). The rule is checked inside the tool, for every brain, the phone and the MCP server, and it lives in memory, so a command can't switch it off while Jarvis runs; the file tools also leave Jarvis's own settings alone. The command words are matched word by word (`git  push`, `git -C . push` and `git.exe push` all ask), but a command can still be disguised (a script, an alias), so for full control set **Run commands** itself to **Ask every time**.
- Destructive actions need a "yes" (spoken, typed or clicked, or tapped on your phone). **Yes to all** also covers the same kind of step (deleting, closing, overwriting, updating) for the rest of that request; shell commands, emails, purchases and the camera are asked about every time. The `delete_path` tool sends files to the Recycle Bin or Trash; shell commands you approve run as written, so a deletion through `run_command` is permanent. The check is keyword-based: a cleverly disguised command can slip past it. Don't point Full PC MCP at content you don't trust (web pages, emails) and then ask it to act on that content.
- Conversation logs and the lessons file stay on your computer. Each prompt, with the lessons that apply to it, goes to the brain that answers it. If your chosen brain fails, Full PC MCP asks the next brain that is set up, which may be a cloud service (Claude or your API). For prompts that must stay local, turn on **Local only** (see [Brains](#brains)): Full PC MCP then never sends a request to Claude or an internet API.
- The installers are not code-signed yet. Download them only from this repository's releases, and check them against `SHA256SUMS.txt`.
- Report vulnerabilities privately: see [SECURITY.md](SECURITY.md).

## Roadmap: help wanted

- [ ] Signed Windows installer and a notarized Mac app
- [ ] Better control of native Wayland apps on Linux
- [x] Custom wake word: give the assistant your own name in Settings
- [ ] A lighter always-on wake-word model
- [ ] Languages other than English
- [ ] Plugin tools (Home Assistant, Spotify, calendar, browser control)
- [ ] One-click fine-tune of the local model from the app (the scripts are in `training/`)

See [CONTRIBUTING.md](CONTRIBUTING.md). Good first issues are labelled [`good first issue`](https://github.com/kffod/jarvis-mcp-full-pc/labels/good%20first%20issue).

## Support the project

Full PC MCP is free and open source, built and maintained in spare time. If it saves you time, you can help keep it going:

- **[Sponsor on GitHub](https://github.com/sponsors/kffod)**, monthly or once. It pays for test hardware, CI minutes and the time new features take.
- **Star the repo**, so others can find it.
- **Contribute**: report a bug, suggest a feature, or pick something from the [roadmap](#roadmap-help-wanted). [CONTRIBUTING.md](CONTRIBUTING.md) shows how to start.

## Credits and licenses

MIT © kffod. Built on [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Silero VAD](https://github.com/snakers4/silero-vad), [Coqui TTS](https://github.com/idiap/coqui-ai-TTS), [Ollama](https://ollama.com), [MCP](https://modelcontextprotocol.io), [Electron](https://www.electronjs.org) and [python-build-standalone](https://github.com/astral-sh/python-build-standalone).

The **XTTS-v2 voice model** is released under the [Coqui Public Model License](https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt), which **does not allow commercial use**. Choose the system voice if that matters to you. Models you download through Ollama or an API keep their own licenses and terms.

Full PC MCP is an independent project, not affiliated with Marvel, Anthropic, OpenAI, Google, Apple or NVIDIA.

<div align="center">

**If Full PC MCP saves you clicks, a ⭐ helps others find it.**

[![Star History Chart](https://api.star-history.com/svg?repos=kffod/jarvis-mcp-full-pc&type=Date)](https://star-history.com/#kffod/jarvis-mcp-full-pc&Date)

</div>
