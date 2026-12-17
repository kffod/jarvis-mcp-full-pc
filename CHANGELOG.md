# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org).

## [1.0.1] - 2026-12-18

### Fixed
- Fresh installs failed to start: the MCP Python SDK 2.x renamed `FastMCP`. `requirements.txt` now pins `mcp>=1.2,<2`.

### Changed
- **One-line install on a brand-new PC**: `irm .../install.ps1 | iex` downloads Jarvis without Git, installs Python, ffmpeg and the Visual C++ runtime (winget, or direct downloads if winget is missing), and no longer needs Node.js: the app runtime is downloaded directly.
- Jarvis gets its own Python environment (`.venv`), and a Start menu entry.
- CI uses current GitHub Actions versions.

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

[1.0.1]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.0.1
[1.0.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.0.0
