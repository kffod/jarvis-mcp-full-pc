# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

## [1.13.0] - 2027-01-01

Jarvis does only what you allow, undoes its last change, and has a new look.

### Added
- **Permissions**: set any tool to "Ask every time" or "Never" in Settings, and list words that make a command ask first ("git push" also catches "git -C . push" and "git.exe push"). Checked inside the tool, for every brain, the phone and Claude. The rules are kept in memory, so a command can't switch them off while Jarvis runs, and the file tools leave Jarvis's own settings alone. A disguised command can still get past the words, so set "Run commands" to "Ask every time" for full control.
- **Undo**: "undo that" puts back a file Jarvis overwrote, removes one it made, or moves back one it moved or renamed (the last 20 changes). It asks first, needs no model, and never overwrites a file that changed since: that change is skipped, and the next "undo that" goes one step further back. Plain "undo" is still the app's own Ctrl+Z.

### Changed
- **A new logo and app icon**: the orb as a 3D network of nodes around a glowing core, in the installers, the taskbar, the tray and the menu bar, with a simpler version for the smallest sizes.
- **The website** has a section on using Jarvis from your phone, the new features, a new favicon and a new preview image for shared links.

## [1.12.0] - 2027-01-01

The phone keeps up with what Jarvis is doing, and the window shows which model answers and what each tool did.

### Added
- **Telegram, from anywhere**: a `/` command menu; `/brain` to see which model answers and switch it (saved as the default); one live message that shows each tool as it runs and ends with the model that answered; your place in line when other requests wait; "typing…" that stays on until the answer comes.
- **Replies keep their context**: reply to an answer, a screenshot or a file on Telegram, and Jarvis works on exactly that message, with the request it answered.
- **Use the phone with Local only** (Settings > Voice & phone): the model, speech recognition and tools stay on your hardware; only the chat goes through Telegram.
- **No model needed** for play, pause, next, previous, mute and volume up / down on every system, and from the phone for "what's eating my RAM?" (each app added up) and "find my … pdf".
- **Local models on the phone**: the tools useful from afar come first, the model stays loaded for 30 minutes after a phone message, answers are tidied and kept under 1,500 characters, and "what's on my screen?" works with a model that can't see pictures.
- **Main window**: the active model next to the brain switcher, tool chips you can click to see what a tool was asked and what it returned, a compact orb once you talk, first-run suggestions, dark scrollbars.
- **Setup**: named steps you can click to go back, and backup brains folded to one line.
- **Token usage**: ask "how many tokens did you use today?" by voice, in the window or from Telegram, or open the Learning panel for today, the last 7 and the last 30 days, for each model. It covers Claude, local models and API servers, including helpers, work notes and web searches. Counting starts with this version.

## [1.11.0] - 2026-12-31

Jarvis makes its own servers for the apps you use.

### Added
- **Servers for one app**: "make a server for Excel that ..." has a small MCP server written and tested in the background, for any app that can be controlled from outside. It stays off until you say yes to what it can do, and every change it makes is asked first. Only models that pass an exam may write servers or use the parts that change something; the others can use the reading parts.

## [1.10.0] - 2026-12-31

Jarvis keeps to one app when you ask, remembers earlier work, and hands long tasks to helpers.

### Added
- **Focus on one app**: say or write "only focus on VS Code" (or pick it under **Work in** in Jarvis's window) and Jarvis works only there. It can still look up how that app works; clicks, typing, shortcuts and opening things elsewhere are refused, and it turns down requests that have nothing to do with it. "Stop focusing" ends it. Once a day, at start, Jarvis asks whether to work in one app or help with everything; turn that off in Settings > Voice & phone.
- **Helpers in the background**: "use a helper to ..." starts a second assistant (a subagent) for one long task while you go on; up to three at once, with every model. They have no access to the screen, mouse or keyboard, and what needs your yes is refused to them. "Stop the helpers" ends them.
- **Work notes**: when a piece of work is over, Jarvis writes a note of up to three lines on this computer, and a new conversation picks up from there. "We're done with this" writes it at once; "what do you remember?", "forget that" and "forget everything" do what they say, and the Learning panel lists the notes. The full history and the training data are never deleted or shortened. A cloud model only gets notes on conversations it had itself.

### Fixed
- Programs opened by Jarvis (VS Code, a browser, anything) no longer close by themselves when it starts a fresh conversation after ten quiet minutes, or when you interrupt it.
- Programs opened by Jarvis no longer inherit two of its internal settings, which made another copy of its tools started from them wait for answers that never came.

## [1.9.1] - 2026-12-31

Mac is back: fixes for macOS. Windows and Linux work as in 1.9.0.

### Fixed
- macOS, local model: a screenshot is taken first only when the question is about the screen, it is listed with the turn's tools, and "take a screenshot and mute the sound" does both.
- macOS, local model: an action that worked is not asked for a second time when the request has the word "type" in it.
- macOS, local model: a text you asked for ("write an out of office message") is read out instead of "Sorry, I didn't do that."
- macOS, local model: there is an answer when the last try of a request goes wrong, and a tool call that can't be read no longer puts its text in the log.
- macOS: "open my desktop" no longer opens GitHub Desktop.
- macOS: text with a Tab in it, typed into two fields, is no longer reported as not confirmed.

## [1.9.0] - 2026-12-30

Telegram that answers even when Jarvis is off, updates from Settings, your computers together, and Mac again.

### Added
- **Update from the app**: Settings has a **Check for updates** button. When a new version is out, a dot appears on the gear; **Update and restart** downloads, checks and installs it. Your settings, keys and history stay. Versions up to 1.8.0 don't have the button, so install the next one by hand.
- **Mac is back**: new versions have a Mac installer again (Apple Silicon, macOS 14 or later), and the one-command install gives a Mac the newest one.
- **Telegram when Jarvis is off**: a small helper tells you that Jarvis is off, shows the PC's status and starts Jarvis when you tap Start, also after a crash or a reboot (once you are logged in). On for connected phones; turn it off in Settings > Voice & phone.
- Telegram: **Tasks** lists the current work, waiting requests, reminders, alerts and routines, with buttons to stop, cancel or run them. **Restart yourself** restarts Jarvis, which says when it is back.
- **Your computers together**: say "link another PC" on one, type the code it shows on the other, done. Then "ask the office PC to ...", "on Laptop, how much space is left?", "get the report from the laptop" or "send this file to the office PC". The other computer answers with its own files, programs, screen and model; a yes or no is asked where you are. Windows, Linux and macOS, on your own network, encrypted, without a server in between.
- macOS: click by name ("click Sign in"), numbers on everything clickable ("show numbers", "click 7") and shortcuts by name ("new tab", "snap left", "show desktop"), as on Windows. Any command in an app's menus works by its name too.
- macOS: the local model knows the active window, the selected text and the other open windows, as on Windows. Private windows, Safari pages and password fields are left out.
- macOS: "why is my Mac slow?", "why is the battery draining?" or "why can't you hear me?" gives the likely cause and the next step (`check_up`).
- Fine-tuning on a Mac's graphics (`training/finetune.py`).
- Setup shows how much of the neural voice has been downloaded.
- Better training data for the local model: about 1,400 different requests instead of 104 per system, worded the way speech is heard, with the tools and the prompt Jarvis really gives the model, results that vary and sometimes fail, follow-up requests, volume, timers, clipboard and shortcuts. `finetune.py eval` checks the whole answer and can score a model in Ollama (`--ollama`).
- `training/make_data.py --real-os` takes conversations from another computer, leaves out requests that only make sense with what was said before, and keeps some of yours apart as a test.

### Fixed
- Windows: Settings shows "Start Jarvis when I log in" as on when it is on. It showed off, and finishing setup then turned it off.
- A neural voice whose download was interrupted is completed the next time setup runs, instead of being taken as ready.
- Windows: "open my Downloads folder" works when a model gives the folder as `~/Downloads`.
- Windows and macOS: "press enter" works with a small local model, which was given the click tools instead of the one for keys.
- Keys written out in words, such as `ctrl+s` or `^alt+r`, are refused instead of being typed over your text.
- Windows: the `Clear-RecycleBin` command asks for a yes first, like the other delete commands.
- macOS: requests without a window name ("copy this", "close this window") go to the window you are in, not to another one.
- macOS: maximize fills the screen instead of going full screen, restore brings back the old size, and window actions say when they did not work.
- macOS: play, pause, next and previous reach whatever is playing, a browser too; "stop" no longer fails when nothing plays.
- macOS: Wi-Fi is no longer reported as not connected, "what is using port 3000?" no longer fails, `recent_errors` tells crashes from harmless reports, and `disk_hogs` counts the space files really take.
- macOS: the app shows its hotkey as Control+Option+V.
- macOS: "open Chrome" or "open Word" finds the app without its full name, and opens it at once, without a model.
- macOS: "lower the volume by 20 percent" and "set the volume to 40" are exact. A small local model set a level it made up.
- macOS: the local model no longer says it did something it didn't do: a promise without an action is sent back once, then Jarvis says it wasn't done.
- macOS: an action that may have worked is checked before it is repeated, and a tool call the model wrote wrongly gets one more try.
- macOS: text typed into a field is read back, as on Windows. Password fields are never read.
- macOS: "hide this window" always minimizes it, and "stop" on its own never goes to a model.
- macOS: a local model that can see looks at the screen before it answers a question about it, and models that think first answer at once.
- macOS: Hindi and Marathi requests give a local model the right tools (typed; speech is still understood in English only).
- macOS: when Local Network, Screen Recording or Downloads is not allowed, Jarvis says which setting to turn on.
- macOS: a linked computer is also asked about before it gets Jarvis's own files when their path is typed in other upper and lower case.
- macOS: pictures given as `file:///` addresses show up in PDFs, and a finished PDF is no longer reported as failed when Chrome is just closing.
- macOS: "how much disk space is left?" counts your files and says what is really free, not only what the system itself takes.
- macOS: `training/make_data.py` finds your own conversations, and `finetune.py` needs about 3 GB instead of 17 and shows its highest memory use.

## [1.8.0] - 2026-12-29

Your day at a glance, your own commands, documents and photos.

### Added
- **Daily summary**: "my day" (or the new button on your phone) gives the weather, your calendar, reminders, unread email, new downloads and the PC's health. "Every day at 8, send me my daily summary" sends it by itself.
- **Routines**: "when I say work mode, open VS Code and set the volume to 20%" makes a command of your own. Any request can also run at a set time: "every weekday at 7 pm, check my downloads". Jarvis reads a routine back and asks before saving it.
- **Photos and pictures**: send a photo with a question from your phone, or ask about a picture on the PC. Models that can't see pictures get the words in it, read by Windows itself (tesseract on Linux).
- **Questions about your files**: Jarvis reads PDF, Word, Excel and PowerPoint files, and finds the right part of a long one.
- **Word, Excel and PowerPoint files**: designed like the PDFs, with real numbers and totals in Excel. No Office needed to make them.
- **Calendar and email** (optional, Settings > Voice & phone): "what's on tomorrow?", "any new email?", drafts, and sending after your yes. Works with a calendar's private iCal address and an app password; both are stored encrypted, and what they hold is kept out of the log and the training data.
- **Weather**: "will it rain in Pune tomorrow?" No key needed (data by Open-Meteo.com).
- **Beautiful PDFs**: "make a PDF about ..." gives a properly laid out document with a title, headings, tables, lists, pictures and page numbers, whichever model writes it. Also turns a Markdown or text file into a PDF. Needs Chrome, Edge or Chromium.
- **One yes for many files**: deleting several files asks one question that says how many and which. **Yes to all** (button, or said) covers the same kind of step for the rest of that request. Shell commands, emails and purchases are still asked about each time.

### Changed
- The app now runs on Electron 45 (was 39), which fixes 12 published security problems.
- Local models with less than a 16K context get the tools a request asks for, so more of the context is left for the conversation. The smallest context is now 4K.

### Fixed
- The Light setup could not answer at all with the newest Ollama, which refuses requests longer than the context instead of cutting them.

## [1.7.0] - 2026-12-29

Alerts, files to and from your phone, quick buttons in the chat, and everything with local models too.

### Added
- **Alerts**: "tell me when my downloads finish" (browsers and Internet Download Manager), when a drive runs low, a program closes or a file appears. Out loud and on your phone.
- **Files to and from your phone**: files you send the bot are saved in Downloads > From phone, with the caption as the request; "send the report to my phone" sends one back.
- **Quick buttons on your phone**: Screenshot, Downloads, PC status, Lock PC and Stop, always under the chat.
- **Live download progress**: one chat message that updates itself with what is left, the speed and the free space until all are done.
- **Clearer chat on your phone**: short messages with the answer first, lists one item per line, no filler or stray formatting signs, whichever model answers. When Jarvis asks for your go-ahead, Yes / No buttons are under the question.
- **Stay awake and lock**: "stay awake until my downloads finish", "you can sleep now", "lock the PC".
- **Everything with local models too**: a model with a small context now gets the tools a request asks for (reminders, music, panels, alerts and the rest) instead of only the core ones, and models that can see pictures (such as a vision model in Ollama) get screenshots, the camera and the mouse. Plain alert, awake, lock and reminder requests need no model at all.

### Fixed
- Local and API models no longer say something is done when the tool failed: they are told to correct the call, and if they still claim it, Jarvis says it didn't work.
- Letters such as é came out garbled from API servers that don't name their text encoding.
- A live panel could fail to open on Windows when its file was being read at that moment.

## [1.6.0] - 2026-12-29

Use Jarvis from your phone, by text or voice.

### Added
- **From your phone**: text Jarvis or send it voice notes from anywhere, through your own Telegram bot (Settings > Voice & phone). It answers in the chat, sends screenshots and voice messages, and asks before risky actions with Yes / No buttons. Only the account that sent the pairing code is obeyed, and the bot's key is stored encrypted like the other keys. Off while Local only is on.
- **Teach it from your phone**: 👍 / 👎 under an answer (or an emoji reaction, if Telegram passes it on to the bot) counts as feedback for the training data; after a 👎 your reply becomes a lesson.
- **Fine-tuning that survives a disconnect**: `training/finetune.py` saves a copy every few steps and continues from one (`--resume`), and `training/make_kaggle.py` builds a notebook for Kaggle's free graphics cards.

### Changed
- **Mac is on hold**: new versions are built for Windows and Linux only. 1.5.0 stays the last Mac version for now, and the one-command install gives a Mac that one.

## [1.5.0] - 2026-12-29

Jarvis sees what's on screen, clicks by name, shows live graphs, checks its own work, and holds a more natural conversation.

> **Not tested on Mac or Linux yet:** this release is tested by hand on Windows only. The macOS and Linux versions pass the automated checks but haven't been used on a real Mac or Linux PC. Please report what you find.

### Added
- **Inspect a website**: `web_inspect` opens a page in a hidden Chrome or Edge with an empty profile and reports what developer tools show (console, network, load times, structure, accessibility), plus tags, security headers, robots.txt and the sitemap.
- **Click by name** (Windows): `click_on("View Details")` finds buttons, links, tabs and fields through Windows' accessibility interface, without a screenshot. When several fit it numbers them instead of guessing; it won't click something another window covers; and it asks before Delete, Buy and the like.
- **Self-checking tools** (Windows; files on every OS): opening, closing, focusing, typing, clipboard, file and process actions look at the result and answer "Not confirmed" when it isn't there. Keys are no longer sent when the window could not be brought to the front, and `open_item` reports what Windows could not open.
- **Close or restart by voice**: "restart yourself", "shut yourself down".
- **Faster start**: Jarvis listens and answers with the system voice at once, and changes to the neural voice when it has loaded.
- **Live panel on the overlay**: say "show graphs", "show running processes" or "show agents" for CPU, memory, GPU and network over the last minute, the busiest apps and the AI agents running. A small see-through card in the bottom-right corner that clicks pass through, only while you want it, and nothing is measured while it is closed. It ignores the mouse; ask Jarvis to move it, resize it, switch its view, put it on another monitor or hide it after a time you choose. Changes stay until you ask again or close it. Several panels can be open at once, one per view, each named by its view, place or number.
- **Shortcut keys by name** (Windows): `shortcut("new tab")` presses the right keys for the app in front, and saying just "new tab", "copy this" or "show desktop" does it at once, without a brain. `press_keys` can now press the Windows key (`{WIN}d`).
- **Numbered labels** (Windows): "show numbers" puts a number on everything clickable, "click 7" clicks it. Neither needs a brain.
- **What's on screen** (Windows): models on your own network get the active window, the selected text and the open windows with each request. Off for Claude and cloud models until you turn it on under Settings > Brain.
- **Waits while you think**: a request that stops at a word like "the", "and" or "um" waits about 2 seconds for the rest and is joined with it. A small model (Smart Turn v3.2, 8 MB, on the CPU) also listens for a mid-sentence tone; it misses many, so it can only lengthen the pause, never shorten it.
- **Talk over it**: speaking during a reply stops it and becomes the new request, while "okay" or "uh-huh" lets it carry on. While it works in silence only "stop", its name or a correction ("no, ...", "wait") interrupts, so talk in the room doesn't cancel a task. If the microphone hears the speakers, only "stop" or its name interrupts. `natural_talk: false` turns both off.

### Fixed
- **Stuck at "Loading voice..."** on Windows once the neural voice's packages were complete.
- Typing left out characters the keyboard has no key for (é, –, हिन्दी, emoji), and on Windows a file written with Windows line endings got doubled blank lines.

## [1.4.0] - 2026-12-23

A new look: the orb is now a turning 3D neural network that listens, works and talks. Plus unit tests for the app and the engine, and the project website.

> **Not tested on Mac or Linux yet:** this release is tested by hand on Windows only. The macOS and Linux versions pass the automated checks (self-test, unit tests and an install from each installer on GitHub's Mac and Linux machines) but haven't been used on a real Mac or Linux PC. Please report what you find.

### Added
- **A 3D neural-network orb**: the orb in the app is now a turning 3D network: shells of nodes like network layers, each inner node wired to its nearest nodes on the next shell out (like a CNN's local receptive fields), with signals running along the links. Signals flow inward while it listens, both ways while it works and outward while it speaks, and the network swells with the voice. It keeps the state colours, idles at a low frame rate, and holds still when the system asks for reduced motion.
- **Tests**: `npm test` in `full-pc-mcp-app/` checks the orb and what the installers pack; `python -m unittest discover -s pc-mcp-engine/tests` runs unit tests for the engine and the MCP server. CI runs both.
- **Website**: [sophisticated.co.in](https://sophisticated.co.in), published by a GitHub Actions workflow, with the orb animation rendered by `tools/orb-video` (Remotion) from the app's own orb code.

### Changed
- **Download names**: the installers are now called `Full-PC-MCP-Setup-1.4.0.exe`, `Full-PC-MCP-1.4.0-mac-arm64.dmg`, `full-pc-mcp_1.4.0_amd64.deb` and so on. The installed app is still **Jarvis**, so updating keeps your settings, lessons and voice profile, and the `.deb` still updates the `jarvis` package. The one-command install finds both the new and the old names, so `--version` still installs older releases.
- The README screenshots were retaken with the new orb.

## [1.3.0] - 2026-12-23

Webcam vision, your own name for the assistant, "listen longer", Indian English and other newer Windows voices, and the project's new name, Full PC MCP (inspired by JARVIS from Iron Man).

> **Not tested on Mac or Linux yet:** this release is tested by hand on Windows only. The macOS and Linux versions pass the automated checks (self-test and an install from each installer on GitHub's Mac and Linux machines) but haven't been used on a real Mac or Linux PC. Please report what you find.

### Added
- **Webcam vision**: a `camera` tool takes one photo so Claude can see you, the room or something you hold up. Jarvis asks first every time, and the app shows when the camera is on. Works on Windows (DirectShow), macOS (AVFoundation, asks for the Camera permission) and Linux (`/dev/video0`) through ffmpeg; with several cameras, Jarvis lists them and you pick one by number or name, and it keeps using that one until you pick another (`PC_CAMERA` sets the default). The local and API models don't get it, because they can't see images.
- **Give the assistant your own name**: Settings > Voice has an **Assistant's name** field. The name becomes the wake word ("Hey Friday, ..."), what it calls itself to every brain, its greeting, and the name in the app's header and overlay. Whisper listens for it.
- **"Listen longer"**: say it (or "keep listening", "give me a minute", "hold on") and Jarvis waits a full minute for your next words, until the conversation goes quiet. It works the same with every brain.
- **More Windows voices**: the newer voices from Windows Settings > Speech (for example **Ravi** and **Heera**, English (India)) are now offered next to the classic ones.

### Changed
- **Project name**: the README and code comments call the project Full PC MCP; JARVIS from Iron Man is the inspiration. The app keeps the name Jarvis in menus, installers, system settings and folders, and as its default wake word.
- **Repo layout**: the desktop app moved from `jarvis-app/` to `full-pc-mcp-app/`, and the engine (`server.py`, `jarvis_engine.py`, `requirements.txt`) into `pc-mcp-engine/`. Installed apps are not affected. If you run `server.py` from a clone or an `install.ps1` source install, point your MCP client at `pc-mcp-engine/server.py` (setup's "Add to Claude" does it for you); `install.ps1` removes the old copies when it updates to a release with the new layout.
- **Follow-ups**: Jarvis keeps listening 18 s after a reply by default (was 8 s), and Settings allows up to 60 s.

## [1.2.0] - 2026-12-20

Pick a default brain and ticked backups (Claude, a local model, or any OpenAI-compatible server such as LM Studio, llama.cpp or vLLM), with a Test button. New tools: web pages, web search, reminders, music and volume, network checks and system checks.

### Fixed
- **Tool arguments from the local and API models are typed**: they reached the tools as the model wrote them, so a number could arrive as any text. They are now turned into the types each tool declares (as MCP already did for Claude), and a bad one is an error the model sees.
- **Confirmation cards no longer take an Enter as yes**: a "Should I …?" card put the keyboard on **Yes**, so pressing Enter in the message box as it appeared approved the action. **No** now has the focus, and **Yes** is shown as the risky choice.
- **The recommended preset fits the card**: a 4 GB card was recommended Balanced, and the next page showed "5.1 of 4 GB". The recommendation and the memory meter now use one estimate, presets are labelled by what they really need (**Balanced: 6 GB+**, **Performance: 10 GB+**), GPU presets are only offered with an NVIDIA card, and the Apple preset only on M-series Macs.
- **Neural voice without a working GPU**: a config copied from another computer, or a broken graphics driver, stopped Jarvis at start. It now uses the system voice and says so in the chat. Without any config, the engine no longer assumes an NVIDIA card.
- **"Own server" saved a made-up address** (`http://YOUR-SERVER:8000/v1`) as the Base URL. It is now only the box's example text, and an address saved that way is cleared.
- **Overwriting a file can't wipe it any more**: `write_file` writes beside the file and then swaps it in, so a failed or interrupted write leaves the old file whole instead of empty or half-written.
- **Command timeouts on Windows**: a command that started another program (`ping -n 30 …`) held the call until that program ended, even past the timeout (a 2 s timeout took 14 s), and the program kept running. The whole command is now stopped on time, as on macOS and Linux.
- **Command output on Windows** came back garbled for accented and non-Latin text ("héllo" as "h‚llo"): PowerShell now writes UTF-8.
- **Windows on WSL (WSLg) and other displays without a full window manager**: the window list was empty, so Jarvis couldn't find or close an app it had opened. It now finds app windows inside their frames, closes them like the X button, and focuses them; minimize and maximize say they aren't available there. Apps Jarvis opens on WSLg start as X11 apps, which its window, key and mouse tools can reach.

- **No display (SSH, servers)**: opening a file or app said "Opened" although nothing could open, so Jarvis told you it was done. It now says there is no display and points to the command tools.

### Changed
- **One tool loop for the local and API brains**, so a fix reaches both. Local models with less than 8K context get the core tools only: a longer tool list would push the instructions out of the model's memory.
- **Setup: one-click fixes when the card is too full**: the memory meter offers **Use the system voice**, **Smaller local model** and **Local model on the processor** for whatever is on the GPU. **Finish without downloading** is no longer styled as the main button.
- **Commands before clicking**: every brain is told to do a job with a shell command or a file tool whenever one can, and to use windows, keys and the mouse only for work that is really inside an app. A command takes a moment where the screen takes many steps, and it doesn't break when a window moves.

### Added
- **Assistant tools**: `reminder` (reminders and timers, said out loud when due; ones missed while Jarvis was off are said when it starts, with the time they were due), `media` (play / pause, next, previous and the system volume, exact on Windows through Core Audio) and `web_search` (Brave Search, with an optional key on the setup wizard's Brain page, stored encrypted like the other keys). The Claude brain gets Claude's own web search instead. Local models with less than 8K context don't get these tools, to keep their instructions in memory.
- **System tools**: `disk_hogs` (what fills the disk), `find_files` (by name, size and age), `recent_errors` (why did it crash: event logs, crash reports, journal), `startup_apps` (list, and turn programs that start at sign-in on or off, the way Task Manager and the desktop's autostart do) and `apps_update` (list and install app updates with winget, Homebrew, apt, dnf, pacman or flatpak; asks first).
- **Network tools**: `net_check` (is it the site or my internet?), `port_check`, `network_info` (addresses, router, DNS, Wi-Fi signal, VPN), `listening_ports` (what is using port 3000, and can other computers reach it), and `lan_scan` (devices on your network; nmap if installed, else the computer's neighbour table; asks first and never scans beyond the local /24).
- **Backups you choose**: the setup wizard's Brain page has a default brain and a **Backup** tick for each other one; when the default can't answer, the ticked ones are asked in order, and only brains in use show their settings. A setup that only uses LM Studio (or any API) no longer installs Ollama and downloads a local model.
- **Local model servers found for you**: setup lists LM Studio, llama.cpp and vLLM / SGLang / NIM servers already running on this computer, with their models; one click fills in the API settings.
- **Test button** for the local model and the API: says whether the server answers, the model exists and it can use tools, in plain words (chat only, key refused, tool calls written as text so llama.cpp needs `--jinja`, not downloaded yet).
- **`web_fetch`: read a web page without opening a browser.** Give it a URL and it returns the page's readable text (headings and lists kept; menus, scripts and footers dropped; the `<main>` / `<article>` part when there is one), its tables in place as `| a | b |` rows, and its links. Long pages come in parts (`start=`). Only http and https; addresses on this computer or your own network ask first, on every redirect too, so a page can't steer Jarvis to your router. Known limit: cells that span rows or columns aren't laid out, so such tables can look shifted.
- **Replies fit how you sound.** Jarvis learns your normal voice (loudness, pitch and how much it moves, speed, pauses) and compares each request with *your* normal, not an average speaker's, plus a few words ("not sure", "quickly", "what if I lost…"). It reads calm, confident, rushed, anxious, afraid or frustrated, and answers to suit: shorter when you're in a hurry, calmer and step by step when you sound tense, reassuring first when you sound worried. Until it has heard 8 requests, and for typed requests, it goes by your words alone. It stays on this computer (`profile.json`); brains, cloud ones included, only get the reply style ("calm and brief; say what you'll do first"), never how you sound. See and reset it in the Learning panel under **How you sound**, or turn it off on the setup wizard's Voice page (`read_mood`).
- **Silent feedback**: asking for the same thing again in other words within a minute marks the last answer as missed ("you asked again" in Needs attention), and "thanks" / "perfect" counts as a 👍, so training data improves without pressing buttons. Exported training examples carry the reply style they were answered in.
- **Fine-tune the local model yourself** (`training/`): `make_data.py` builds training data from generated tasks for Windows, macOS and Linux (apps, files, windows, keys and many shell commands, every reply style, saying no without retrying) plus your exported conversations, leaving out any about logins, passwords or codes. `finetune.py` trains a LoRA on Qwen2.5-0.5B (fits a 4 GB GPU), scores the right tool and arguments on requests it never saw, and imports the result into Ollama as `jarvis-local`.
- **Task checks** in the self-test: write, append, overwrite (declined, accepted, and failing part way), move, refuse to overwrite and delete, each checked with a checksum; a timed-out command must leave no program behind. `--tasks` also opens a file in its editor, finds the window and closes it (Windows and Linux with a display).

## [1.1.2] - 2026-12-18

Jarvis no longer answers its own voice.

### Fixed
- **Own-voice echo** (macOS, and any computer using speakers instead of a headset): the microphone picked up Jarvis's reply, and Jarvis answered it as a new request, over and over ("Sorry, I couldn't get an answer, sir" heard and answered again; its greeting "Jarvis online, sir" even woke it up). Jarvis now remembers what it said and when. Speech that starts while it is talking (or within a moment after, for speaker lag) has Jarvis's words taken out, so only the user's own words count: "Open Notes. Done, sir." becomes "Open Notes", and a plain echo is ignored. Speech after it finished is ignored only when it repeats one of Jarvis's sentences. This tolerates speech-recognition mistakes ("Online, served." for "online, sir"). "Stop", the wake word and quick answers ("yes", "Chrome") are always kept, even when they repeat a word Jarvis just said.
- **Training export** leaves out those echo turns: a request that repeats Jarvis's previous reply, or its greeting, goes to `failures.jsonl` with an `echo` flag instead of `sft.jsonl`. Export again to clean data logged with an older version.

## [1.1.1] - 2026-12-18

Jarvis can now run strictly on your own hardware, and it calls you "sir".

### Added
- **Local only** switch on the setup wizard's Brain page. When it's on, Jarvis never uses Claude, not even as a backup, and uses the local model or an API server only when its address is on this computer or your own network (localhost, private and VPN addresses, `.local` names), and never an Ollama cloud model. The Claude Code install step, the Claude sign-in and the pc-control registration for Claude are skipped. The engine enforces the setting itself, so a stale brain choice in `config.json` can't start Claude.
- **Jarvis calls you "sir"**: every reply ends with it ("Done, sir.", "Which one, sir?"), and so do Jarvis's own phrases ("Jarvis online, sir."). Change it to anything, or leave it blank, on the setup wizard's Voice page (`address_as` in `config.json`). Every brain is asked to say it, and Jarvis adds it to the reply's last sentence when a model forgets.

## [1.1.0] - 2026-12-18

Jarvis now runs on Windows, macOS and Linux, and installs itself on a brand-new computer.

### Added
- **Installers with Python inside**: `Jarvis-Setup-1.1.0.exe` (Windows 10/11 x64), `Jarvis-1.1.0-mac-arm64.dmg` (Apple Silicon, macOS 14+), and an AppImage and a `.deb` for Linux x64 and arm64. They bundle a standalone CPython 3.12, so nothing needs to be installed first. Every release has `SHA256SUMS.txt`. The installers are not code-signed yet: see the README's first-start notes.
- **One command on macOS and Linux**: `curl -fsSL .../install.sh | bash` (or `wget -qO- ... | bash`) downloads the right installer, checks its SHA-256, installs it (the `.deb` with apt when sudo is available, otherwise the AppImage with a menu entry; on a Mac into Applications without the quarantine flag) and starts Jarvis.
- **Automatic setup**: the wizard's **Download and set up** step installs the Python packages (with the right PyTorch build), the speech and voice models, Ollama when the local model runs on this computer, Claude Code (Anthropic's official installer) when a Claude brain is chosen, ffmpeg and the Visual C++ runtime on Windows, and PortAudio on Linux. Each step shows progress and a clear error.
- **MCP registration**: setup adds the `pc-control` server to Claude Desktop (other settings kept, old file backed up) and Claude Code (user scope), so both get the same tools.
- **macOS and Linux support**: the shell is your login shell, deletes go to the Trash, plus clipboard, screenshots, window control, keyboard and mouse, microphone, beeps and the system voice (`say`, `spd-say` or `espeak-ng`) on each OS. `run_command` also asks before `sudo`, `dd`, `mkfs`, `shred`, `reboot`, `killall`, `systemctl` and similar commands. On Linux Wayland, tools that can't work say so instead of failing silently.
- **Apple Silicon preset**: Whisper on the CPU, the macOS voice, and the local model on the Apple GPU.
- **Mouse tools**: `mouse_move`, `mouse_click` (left, right, middle, double), `mouse_scroll` and `mouse_drag`, in screenshot pixels with the same `scale` as `screenshot`. Bad arguments return an error sentence. Only brains that can see screenshots get them.
- **Control apps, not just the shell**: `window` (list, focus, minimize, maximize, restore, close), `press_keys` (shortcuts like Ctrl+S, Page Down, Space for the Camera shutter) and `type_text`. Works on scaled (125%/150%) displays.
- **Yes / No buttons** in the app for risky actions, next to the spoken answer.
- Start at login on Linux, and a menu entry for the AppImage.
- `--self-install-test` for the app: a fresh install without a window (copy Python, install every package, hardware report, quick self-test). The release workflow runs it on every installer.

### Changed
- **MCP Python SDK 2.x**: `server.py` uses `MCPServer` and needs `mcp>=2.3,<3`. Tool names, parameters and results are unchanged, and tools still run one at a time.
- **PyTorch build rule**: NVIDIA driver 580 or newer with compute capability 7.5+ (8.0+ on arm64) gets CUDA 13.2 (`cu132`), older x64 cards or drivers get CUDA 12.6 (`cu126`), everything else the CPU build; Macs use PyPI. This replaces the CUDA 12.8 rule, whose PyTorch stopped at 2.11. With `cu132`, `nvidia-cublas-cu12` is also installed, because faster-whisper's CTranslate2 still loads cuBLAS 12.
- Prompts name the operating system and shell, so the brain writes zsh or bash on a Mac or Linux PC and PowerShell on Windows.
- CI runs on Windows, macOS and Linux. One workflow builds the installers, tests each one on a clean runner and publishes the release with its checksums.
- The app pins Electron 39.8.10 and builds with electron-builder 26.18.1.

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

[1.13.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.13.0
[1.12.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.12.0
[1.11.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.11.0
[1.10.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.10.0
[1.9.1]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.9.1
[1.9.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.9.0
[1.8.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.8.0
[1.7.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.7.0
[1.6.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.6.0
[1.5.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.5.0
[1.4.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.4.0
[1.3.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.3.0
[1.2.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.2.0
[1.1.2]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.1.2
[1.1.1]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.1.1
[1.1.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.1.0
[1.0.1]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.0.1
[1.0.0]: https://github.com/kffod/jarvis-mcp-full-pc/releases/tag/v1.0.0
