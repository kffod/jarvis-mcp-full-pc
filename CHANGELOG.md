# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org).

## [1.1.0] - 2026-12-18

Driven by real failure logs from the learning panel.

### Added
- **Control apps, not just the shell**: `window` (list, focus, minimize, maximize, restore, close), `press_keys` (shortcuts like Ctrl+S, Page Down, Space for the Camera shutter), `type_text`, and `click` at a point seen in a screenshot. Works on scaled (125%/150%) displays.
- **Yes / No buttons** in the app for risky actions, next to the spoken answer.

### Fixed
- **Voice confirmations with Claude took 30-45 s and often missed the answer.** Risky tools now ask through Jarvis itself: its own voice, its always-on microphone and the already-loaded speech model, instead of a second recording and a second Whisper model in the tool process. Only speech that starts after the question counts, so Jarvis can't answer itself from the speakers' echo, and the answer no longer starts a new request.
- **Training data paired tool results with the wrong call** when Claude ran the same tool twice at once (e.g. Chrome's process list recorded under the Edge query). Results are now matched by call id, and Claude's `{"result": ...}` wrapper is removed so exported data looks like what the local model sees.

## [1.0.1] - 2026-12-18

### Fixed
- Fresh installs failed to start: the MCP Python SDK 2.x renamed `FastMCP`. `requirements.txt` now pins `mcp>=1.2,<2`.
- RTX 50-series (Blackwell) GPUs get the CUDA 12.8 build of PyTorch; the CUDA 12.6 build has no kernels for them. Re-running the installer switches an existing install to the right build.
- The installer uses a supported 64-bit Python (3.10 to 3.14, preferring 3.12) and installs 3.12 next to a newer one such as 3.15, which the voice package doesn't support yet. A broken private environment is rebuilt.
- The installer stops with a clear message when the Visual C++ runtime could not be installed, and falls back to direct downloads when winget is present but broken.
- The setup wizard's **Install Ollama** button works without winget, reports a failed download instead of "Done", and no longer waits forever for the Ollama app it starts.
- When the chosen brain fails, Jarvis tries every other brain that is set up, instead of stopping at the first one that isn't.
- `run_command` also asks before `Format-Volume`, `Clear-Disk`, `Uninstall-*`, `Remove-AppxPackage`, `reg add` and `New-ItemProperty`.
- The app prefers its private Python environment over an older Python saved in the settings.

### Changed
- **One-line install on a brand-new PC**: `irm .../install.ps1 | iex` downloads Jarvis without Git, installs Python, ffmpeg and the Visual C++ runtime (winget, or direct downloads if winget is missing), and no longer needs Node.js: the app runtime is downloaded directly.
- Jarvis gets its own Python environment (`.venv`), and a Start menu entry.
- CI moves to the Node 24 versions of the GitHub Actions it uses.
- README and SECURITY: clearer privacy notes (prompts can fall back to another brain), and the XTTS license link works again.

## [1.0.0] - 2026-12-18

First public release.

### Voice assistant
- Always-on microphone with Silero VAD and faster-whisper (GPU or CPU), wake word "Jarvis", follow-ups without the wake word, barge-in ("stop") and a global hotkey (`Ctrl+Alt+V`).
- Neural voice (XTTS-v2, sentence by sentence while the brain is still writing) or the Windows system voice.

### Brains
- **Claude** through one long-running Claude Code process: your subscription or an Anthropic API key.
- **Local** models through Ollama with native tool calling, on this PC or a remote machine (DGX Spark, GPU server).
- **Any OpenAI-compatible API**: OpenAI, Google Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI, Together AI, and self-hosted vLLM, NVIDIA NIM, SGLang, llama.cpp and LM Studio. Streaming tool calls, with a chat-only fallback for servers without tool support.
- Automatic fallback between brains when one fails.

### PC control (MCP server)
- Tools: PowerShell, files, open apps/URLs, screenshots, clipboard, processes, system info, and voice (`speak`, `ask_user`).
- Spoken yes/no confirmation before deleting, killing, overwriting, uninstalling or shutting down; deletes go to the Recycle Bin.
- Works on its own with Claude Desktop, Claude Code or any MCP client.

### Desktop app
- Setup wizard with hardware detection, presets (Light / Balanced / Performance), GPU selection, VRAM estimate, model, context, GPU-layer and keep-alive settings, provider presets with model listing, and model downloads with progress.
- Main window with live status orb, conversation, tool chips and feedback; tray menu; click-through overlay; desktop shortcut and start with Windows.
- API keys encrypted with Windows DPAPI, never stored in the config file.

### Learning
- Every request logged locally; failures flagged automatically (tool errors, refusals, fallbacks, interruptions).
- Lessons from "remember that ...", "that's wrong" and 👎 corrections, added to later prompts.
- Export of fine-tuning data: SFT transcripts with tool calls, preference pairs, and a failure list.

### Tooling
- `install.ps1` one-step installer, quick self-test, CI on Windows (Python 3.10 and 3.12).

[1.1.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.1.0
[1.0.1]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.0.1
[1.0.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.0.0
