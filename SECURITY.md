# Security policy

Jarvis lets an AI model run commands and change files on your computer, so security reports matter a lot here.

## Reporting a vulnerability

Please **don't open a public issue**. Use GitHub's private reporting instead: **Security** tab → **Report a vulnerability** on this repository. Include steps to reproduce and what an attacker could achieve.

You can expect a first reply within 7 days. Fixes are released as soon as they are ready, and reporters are credited unless they prefer not to be.

## In scope

- Ways to get destructive actions past the spoken confirmation (`_RISKY`, `_voice_confirm` in `pc-mcp-engine/server.py`)
- Prompt injection that makes Jarvis act on instructions hidden in files, web pages or clipboard content
- Getting a linked computer to obey one that was never linked, or reading or changing what two linked computers send each other (`pc-mcp-engine/link.py`)
- Getting the Telegram bot to obey an account that didn't send the pairing code
- API keys leaking from encrypted storage, logs, config files or process arguments
- The Electron app: escaping the preload bridge, loading remote content, IPC abuse
- The installers and install scripts (`install.ps1`, `install.sh`, the setup wizard's downloads): anything that could make them run or install something other than what they say
- Anything that sends the conversation log or the lessons file off the machine, other than a prompt (with the lessons that apply to it) going to a brain you set up

## Known limits

- The risky-command check is keyword-based. A disguised command (aliases, encoded commands, scripts written to disk and then run) can slip past it. Hardening ideas are welcome.
- The keyboard and mouse tools (`press_keys`, `type_text`, `mouse_click`, `mouse_drag` and the others) can do anything you could do at the keyboard and mouse, and what they type is not checked for risky commands.
- `shortcut` asks before sending an email. Its other shortcuts, "close window" and "cut" included, are pressed without asking.
- `click_on` asks before clicking a button whose name sounds destructive or costs money (Delete, Uninstall, Buy, Pay and similar), by keyword. Other names, "Send" included, are clicked without asking.
- On Windows, models on your own network are told the active window's title, the text selected in it and other open windows' titles. Claude and cloud models get this only when you turn it on in Settings. Password fields, and windows whose titles look like password managers or private browsing, are left out; other sensitive titles or selections are not recognised.
- Updates come only from this repository's GitHub releases, over HTTPS, and are installed only if the file matches the SHA-256 GitHub gives for it. The installers aren't signed, so whoever could publish a release here could change what an update installs. The app asks GitHub for the newest version every 6 hours; GitHub sees your IP address and, when you update, which system's installer is fetched; nothing else about you or your computer is sent. With Local only on, it asks only when you press the button.
- With a Telegram bot set up, whoever can use your Telegram account (or an unlocked phone) can control the computer. Lock the phone and turn on Telegram's two-step verification. Whoever has the bot's key can read new messages to it and write as the bot. Files sent to the bot are saved without being opened, and Windows marks them as coming from the internet. Files that look like they hold passwords or keys, by name, are sent to the phone only after a yes; others go without asking. Messages, files and screenshots pass through Telegram's servers, not end-to-end encrypted. After Jarvis closes, a helper (`standby.py`) keeps the bot's key in memory and asks Telegram for messages. It obeys the same one account and can only show the PC's status and start Jarvis. You can turn it off in Settings.
- Linked computers trust each other fully: whoever controls one can use the other as if they sat at it, and a yes given on one counts on the other. The link's keys are files in the data folder that only your user account can read (`link.json`, `link.key`). Nothing listens on the network until you link a computer; then port 47615 (TCP and UDP) answers addresses on your own network only. While a linked computer is away, a small message with a random id goes to the local network every few seconds.
- With email connected, text in an email reaches the brain and could try to give it orders. Jarvis marks it as information, asks before sending any email and shows the receiver, the subject and the start of the text. A saved draft is not asked about.
- Whoever can speak to your microphone can talk to Jarvis. Mute it (tray or title bar) when you don't want that.
- The brain that answers sees your prompt, the lessons that apply to it and tool results, including screenshots and camera photos if the model can see pictures. If your chosen brain fails, Jarvis asks the next brain that is set up, which may be a cloud service. For anything that must stay on your PC, set up only the local model.

## Installers and downloads

- Every release has a `SHA256SUMS.txt` with the SHA-256 of each installer. `install.sh` checks the file it downloads against it before installing; you can check a manual download with `sha256sum` (Linux), `shasum -a 256` (macOS) or `Get-FileHash` (Windows PowerShell).
- The installers are built from this repository by GitHub Actions ([installers.yml](.github/workflows/installers.yml)), with no secrets involved.
- They are **not code-signed** yet: Windows SmartScreen warns about them, and the Mac app is only ad-hoc signed and not notarized. So the operating system can't tell you who made them. Download them only from this repository's Releases page and check the checksum.
- The bundled Python is python-build-standalone, verified against its published SHA-256 when the installer is built. The setup wizard downloads Python packages from PyPI and download.pytorch.org, and Ollama, Claude Code, ffmpeg and the Visual C++ runtime from their official sites.

## Supported versions

Only the latest release gets security fixes.
