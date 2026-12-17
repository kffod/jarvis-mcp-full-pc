# Security policy

Jarvis lets an AI model run commands and change files on your computer, so security reports matter a lot here.

## Reporting a vulnerability

Please **don't open a public issue**. Use GitHub's private reporting instead: **Security** tab → **Report a vulnerability** on this repository. Include steps to reproduce and what an attacker could achieve.

You can expect a first reply within 7 days. Fixes are released as soon as they are ready, and reporters are credited unless they prefer not to be.

## In scope

- Ways to get destructive actions past the spoken confirmation (`_RISKY`, `_voice_confirm` in `server.py`)
- Prompt injection that makes Jarvis act on instructions hidden in files, web pages or clipboard content
- API keys leaking from encrypted storage, logs, config files or process arguments
- The Electron app: escaping the preload bridge, loading remote content, IPC abuse
- Anything that sends the conversation log or the lessons file off the machine, other than a prompt (with the lessons that apply to it) going to a brain you set up

## Known limits

- The risky-command check is keyword-based. A disguised command (aliases, encoded commands, scripts written to disk and then run) can slip past it. Hardening ideas are welcome.
- The keyboard and mouse tools (`press_keys`, `type_text`, `click`) can do anything you could do at the keyboard, and what they type is not checked for risky commands.
- Whoever can speak to your microphone can talk to Jarvis. Mute it (tray or title bar) when you don't want that.
- The brain that answers sees your prompt, the lessons that apply to it and tool results. If your chosen brain fails, Jarvis asks the next brain that is set up, which may be a cloud service. For anything that must stay on your PC, set up only the local model.

## Supported versions

Only the latest release gets security fixes.
