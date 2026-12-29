"""Training data for Full PC MCP's local model.

Generated tasks for Windows, macOS and Linux (the right tool with the right arguments, then a short spoken reply), in
every reply style, plus your own conversations from the Learning panel's export. Writes train.jsonl and eval.jsonl:
chat messages with tool calls (the format the export uses, which Ollama, TRL and Unsloth read) and the tool list the
model is given. Eval uses phrasings and targets training never sees, so it measures what the model learned, not
what it memorized.

    python training/make_data.py                      # your conversations from the installed Full PC MCP, if any
    python training/make_data.py --real-data <dir>    # a Full PC MCP data folder (holds interactions.jsonl)
"""
import argparse
import collections
import json
import os
import platform
import random
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pc-mcp-engine"))
import jarvis_engine as j  # noqa: E402  (its prompts, tool list, reply styles and export)
import server  # noqa: E402

TRASH = {"win32": "the Recycle Bin", "darwin": "the Trash", "linux": "the Trash"}
APPS = {"win32": (["notepad", "calc", "chrome", "explorer"], ["spotify", "msedge"]),
        "darwin": (["TextEdit", "Calculator", "Safari", "Finder"], ["Spotify", "Notes"]),
        "linux": (["gedit", "gnome-calculator", "firefox", "nautilus"], ["spotify", "thunderbird"])}
# (train phrasings, eval phrasings, slot: folder / name / None, command per OS with {x}, tool result, reply)
COMMANDS = [
    (["what's my IP address", "tell me my local IP"], ["which IP do I have on this network"], None,
     {"win32": "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -notmatch 'Loopback').IPAddress",
      "darwin": "ipconfig getifaddr en0", "linux": "hostname -I"}, "192.168.1.42", "Your IP is 192.168.1.42."),
    (["how big is my {x} folder", "how much space does {x} take"], ["what's the size of {x}"], "folder",
     {"win32": '"{0:N1} GB" -f ((Get-ChildItem ~/{x} -Recurse -File | Measure-Object Length -Sum).Sum / 1GB)',
      "darwin": "du -sh ~/{x}", "linux": "du -sh ~/{x}"}, "3.4 GB", "Your {x} folder takes 3.4 gigabytes."),
    (["find the PDFs in {x}", "list every PDF in my {x}"], ["are there any PDF files in {x}"], "folder",
     {"win32": "Get-ChildItem ~/{x} -Recurse -Filter *.pdf | Select-Object -First 20 -ExpandProperty FullName",
      "darwin": "find ~/{x} -name '*.pdf' | head -20", "linux": "find ~/{x} -name '*.pdf' | head -20"},
     "report.pdf\ninvoice.pdf", "I found two PDFs in {x}: report and invoice."),
    (["how long has the computer been on", "what's the uptime"], ["when did this machine last start"], None,
     {"win32": "(Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime",
      "darwin": "uptime", "linux": "uptime -p"}, "up 3 hours, 12 minutes", "It's been on for about 3 hours."),
    (["what are the biggest files in {x}", "show the largest files in my {x}"], ["which files in {x} take the most space"],
     "folder",
     {"win32": "Get-ChildItem ~/{x} -File | Sort-Object Length -Descending | Select-Object -First 5 Name, Length",
      "darwin": "ls -lS ~/{x} | head -6", "linux": "ls -lS ~/{x} | head -6"},
     "movie.mp4 2.1 GB\nsetup.exe 600 MB", "The biggest is movie.mp4 at 2.1 gigabytes, then setup.exe."),
    (["how many files are on my {x}", "count the files in {x}"], ["number of files in {x}?"], "folder",
     {"win32": "(Get-ChildItem ~/{x} -File).Count", "darwin": "ls -1 ~/{x} | wc -l", "linux": "ls -1 ~/{x} | wc -l"},
     "37", "There are 37 files in {x}."),
    (["which wifi am I on", "what network am I connected to"], ["name of my wireless network?"], None,
     {"win32": "netsh wlan show interfaces", "darwin": "networksetup -getairportnetwork en0",
      "linux": "nmcli -t -f active,ssid dev wifi | grep '^yes'"}, "SSID : HomeNet", "You're on HomeNet."),
    (["make a folder called {x} in Documents", "create a new folder {x} in my Documents"], ["new folder named {x} under Documents"],
     "name",
     {"win32": "New-Item -ItemType Directory -Path ~/Documents/{x}", "darwin": "mkdir -p ~/Documents/{x}",
      "linux": "mkdir -p ~/Documents/{x}"}, "", "I made the {x} folder in Documents."),
]
FOLDERS = (["Downloads", "Desktop", "Documents"], ["Pictures", "Music"])
FILES = ([("Documents", "notes.txt", "buy milk"), ("Downloads", "list.txt", "water the plants"),  # (folder, file, text)
          ("Desktop", "ideas.txt", "paint the fence")], [("Desktop", "todo.txt", "call the bank")])
NAMES = (["Invoices", "Taxes", "Holiday"], ["Projects2027", "Recipes"])
CHAT = (  # (question, answer): general knowledge needs no tool
    [("what's 15 percent of 80", "That's 12."), ("tell me a joke", "I told my computer a joke. It didn't laugh; it just crashed."),
     ("who wrote Hamlet", "William Shakespeare."), ("how many days are in a leap year", "366."),
     ("what's the capital of Japan", "Tokyo."), ("good morning", "Good morning. What can I do for you?")],
    [("what's 20 percent of 150", "That's 30."), ("who painted the Mona Lisa", "Leonardo da Vinci."),
     ("what's the boiling point of water", "100 degrees Celsius at sea level.")])


def task_bank(osn: str, split: int) -> list:
    """(user text, tool name or None, args, tool result, reply, kind) for one OS; split 0 = train, 1 = eval."""
    rnd, out = random.Random(f"{osn}{split}"), []
    apps, folders, names = APPS[osn][split], FOLDERS[split], NAMES[split]
    say = (["open {x}", "launch {x}", "start {x} for me"], ["could you bring up {x}", "fire up {x}"])[split]
    for a in apps:
        out += [(p.format(x=a), "open_item", {"target": a}, f"Opened {a}", "Opened it.", "app") for p in say]
    for site in (["youtube.com", "github.com"], ["wikipedia.org"])[split]:
        out.append(((f"go to {site}", f"open {site} in the browser")[split], "open_item", {"target": f"https://{site}"},
                    f"Opened https://{site}", f"Opened {site.split('.')[0].capitalize()}.", "site"))
    for f in folders:
        out.append(((f"open my {f} folder", f"show me {f} in the file manager")[split], "open_item", {"target": f"~/{f}"},
                    f"Opened ~/{f}", f"Opened your {f} folder.", "folder"))
    for q, a in [(("what's my battery at", "how much battery is left")[split], "Battery is at 84 percent and charging."),
                 (("how much memory am I using", "is my RAM full")[split], "Memory is at 61 percent, so you're fine.")]:
        out.append((q, "system_info", {}, "CPU 12% of 8 cores\nRAM 9/15 GB (61%)\nBattery 84% charging", a, "info"))
    out.append((("what's using the most memory", "which programs are hogging memory")[split], "list_processes", {},
                "  4120   820 MB  chrome.exe\n   980   310 MB  code.exe", "Chrome is using the most, about 800 megabytes.",
                "info"))
    win = ("chrome", "spotify")[split]
    for verb, action, done in [("minimize", "minimize", "Minimized"), ("close", "close", "Asked to close"),
                               ("maximize", "maximize", "Maximized")]:
        out.append(((f"{verb} {win}", f"please {verb} the {win} window")[split], "window", {"action": action, "title": win},
                    f"{done}: {win}", f"{done.replace('Asked to close', 'Closed')} {win}.", "window"))
    out.append((("save this file", "save what I'm working on")[split], "press_keys", {"keys": "^s"}, "Pressed ^s", "Saved.", "keys"))
    out.append((("type hello team", "write good morning everyone")[split], "type_text",
                {"text": ("hello team", "good morning everyone")[split]}, "Typed it", "Typed it.", "keys"))
    if split == 0:  # no place named: notes go to Documents
        out.append(("make a note that says buy milk", "write_file", {"path": "~/Documents/notes.txt", "content": "buy milk\n"},
                    "Wrote 9 chars to ~/Documents/notes.txt", "Saved the note.", "file"))
    for folder, name, item in FILES[split]:
        path, old = f"~/{folder}/{name}", f"~/{folder}/old-{name}"
        for w in ((path, f"{name} in my {folder} folder"), (f"{name} on my {folder}",))[split]:
            out += [
                ((f"write {item} to {w}", f"put {item} into a new file, {w}")[split], "write_file",
                 {"path": path, "content": item + "\n"}, f"Wrote {len(item) + 1} chars to {path}", "Saved the note.", "file"),
                ((f"add pay rent to {w}", f"append pay rent to {w}")[split], "write_file",
                 {"path": path, "content": "pay rent\n", "append": True}, f"Wrote 9 chars to {path}", "Added it.", "file"),
                ((f"read me {w}", f"what's in {w}")[split], "read_file", {"path": path},
                 f"{item}\npay rent\n", f"It says: {item}, and pay rent.", "file"),
                ((f"rename {w} to old-{name}", f"change the name of {w} to old-{name}")[split], "move_path",
                 {"src": path, "dst": old}, "Moved to ...", "Renamed it.", "risky"),
                ((f"delete {w}", f"get rid of {w}")[split], "delete_path", {"path": path},
                 f"Moved to {TRASH[osn].replace('the ', '').title()}: {path}", f"Moved it to {TRASH[osn]}.", "risky"),
            ]
    for f in (folders, folders[:1])[split]:
        for p in (["what's in my {x} folder", "what files are in {x}"], ["list the files in {x}"])[split]:
            out.append((p.format(x=f), "list_dir", {"path": f"~/{f}"}, "D   photos\n      2048 report.pdf",
                        "There's a photos folder and report.pdf.", "file"))
    for train_p, eval_p, slot, cmd, result, reply in COMMANDS:
        for p in (train_p, eval_p)[split]:
            for x in {"folder": folders, "name": names}.get(slot, [""]):
                c = cmd[osn].replace("{x}", x)
                out.append((p.format(x=x), "run_command", {"command": c}, f"exit=0\n{result}", reply.format(x=x), "command"))
    for q, a in CHAT[split]:
        out.append((q, None, {}, "", a, "chat"))
    rnd.shuffle(out)
    return out


def styled(reply: str, mood: str | None, kind: str, osn: str) -> str:
    """The reply in the style STYLE_HINTS asks for."""
    if mood == "rushed" or mood == "confident":
        return reply.split(". ")[0].rstrip(".") + "."
    if mood in ("anxious", "afraid") and kind == "risky":
        undo = "You can get it back from there." if "Trash" in reply or "Recycle" in reply else "You can rename it back."
        return f"{'Nothing is lost. ' if mood == 'afraid' else ''}{reply} {undo}"
    if mood == "afraid":
        return "Don't worry, nothing is lost. " + reply
    return reply


def example(osn: str, tools: list, text: str, tool, args: dict, result: str, reply: str, kind: str, mood=None,
            declined=False) -> dict:
    claude, local = j.prompts(osn)
    hint = j.STYLE_HINTS.get(mood)
    when = time.strftime("%A %d %B %Y, %I:%M %p", time.localtime(1_800_000_000 + random.randrange(10 ** 8)))
    system = " ".join(filter(None, (f"{local} Now: {when}.", hint)))
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": text}]
    if tool:
        if declined:  # a risky tool asked and the user said no: say so, don't try again
            result, reply = server._declined(text), "Okay, I left it as it is."
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": tool, "arguments": args}}]},
                 {"role": "tool", "tool_name": tool, "content": result}]
    reply = j.with_address(styled(reply, mood, kind, osn) if not declined else reply)
    msgs.append({"role": "assistant", "content": reply})
    return {"messages": msgs, "tools": tools, "os": osn, "kind": kind, "mood": mood,
            "expect": {"tool": tool, "args": args}}


def os_tools(osn: str) -> list:
    """The core tools, all a small local model gets (more don't fit finetune.py's --max-len), on that OS
    (descriptions differ: PowerShell vs bash, Recycle Bin vs Trash)."""
    tools = []
    for t in (j.LOCAL_TOOLS[name] for name in j.CORE_TOOLS):
        docs = getattr(getattr(server, t.name, None), "os_docs", None) or {}
        tools.append({"type": "function", "function": {"name": t.name, "description": docs.get(osn, t.description or ""),
                                                       "parameters": t.input_schema}})
    return tools


# a model can repeat what it was trained on: conversations about logins may hold a typed password, so they stay out
SENSITIVE = re.compile(r"pass(?:word|code|phrase)?\b|\bpin\b|\botp\b|token|secret|api[ _-]?key|credential|log ?in\b|"
                       r"sign ?in\b|user ?name|\b\d{6}\b", re.I)
assert SENSITIVE.search("type my password") and SENSITIVE.search("the code is 492817") and not SENSITIVE.search("open chrome")


EMAIL = re.compile(r"([\w.+-]+)@([\w-]+)\.\w+")
TITLE_NAME = re.compile(r"(\w+), (\w+)(?: \(You\))? \|[^|\"]*\| \S+@")  # a Teams window title: "Doe, Jane | Org | mail"
COMMON = {"gmail", "outlook", "hotmail", "yahoo", "icloud", "github", "example", "info", "support", "admin", "contact",
          "hello", "team", "noreply", "reply", "mail"}  # in email addresses, but nobody's name
HOME = re.compile(rf"(?:[a-z]:)?[\\/]+(?:users|home)[\\/]+(?:{re.escape(Path.home().name)}|[^\\/\"'\s]+)", re.I)


def private_words(text: str) -> set:
    """Names of people and employers in the log, from its email addresses and Teams window titles."""
    words = {w for names in TITLE_NAME.findall(text) for w in names}
    for user, domain in EMAIL.findall(text):
        words |= {domain, *(w for w in re.split(r"[\W\d_]+", user) if len(w) > 3)}
    return {w.lower() for w in words if len(w) > 2} - COMMON


assert private_words("Doe, Jane | Acme Corp | j.smithson2@acme.com | Teams") == {"doe", "jane", "smithson", "acme"}
assert HOME.sub("~", r"C:\Users\jane\Desktop\a.txt") == r"~\Desktop\a.txt"


def scrub(v):
    """v with home folders shortened to ~ and this computer's name removed, in every string inside it."""
    if isinstance(v, str):
        return re.sub(rf"\b{re.escape(platform.node() or 'localhost')}\b", "PC", HOME.sub("~", v), flags=re.I)
    if isinstance(v, dict):
        return {k: scrub(x) for k, x in v.items()}
    return [scrub(x) for x in v] if isinstance(v, list) else v


def why_not(msgs: list, offered: set, private: re.Pattern) -> str:
    """Why a logged conversation (without its system prompt) can't be trained on; "" when it can."""
    text, asked = json.dumps(msgs, ensure_ascii=False), msgs[0]["content"]
    if SENSITIVE.search(text):
        return "logins or codes"
    if EMAIL.search(text) or private.search(text):
        return "names or email addresses"
    if any(c["function"]["name"] not in offered for m in msgs for c in m.get("tool_calls", [])):
        return "tools the local model doesn't have"
    if len(msgs) == 2 and len(asked.split()) < 3:
        return "too short to mean anything alone"
    if re.search(r"\bcall me\b|\bboss\b", f"{asked} {msgs[-1]['content']}", re.I):
        return "another way to address you"  # the prompt fixes one
    return ""


def real_examples(data_dir: Path) -> list:
    """Your logged conversations, exported the way the Learning panel does, from a copy (your folder is not touched).
    Left out: logins and codes, people's names, and what the local model can't do or learn from (why_not)."""
    if not (data_dir / "interactions.jsonl").exists():
        return []
    tmp = Path(tempfile.mkdtemp())
    for name in ("interactions.jsonl", "lessons.json"):
        if (data_dir / name).exists():
            shutil.copy2(data_dir / name, tmp / name)
    ex = j.Memory(tmp).export()
    rows = [json.loads(line) for line in (Path(ex["dir"]) / "sft.jsonl").read_text(encoding="utf-8").splitlines()]
    shutil.rmtree(tmp, ignore_errors=True)
    tools = os_tools(sys.platform if sys.platform in TRASH else "linux")
    words = private_words(json.dumps([r["messages"][1:] for r in rows], ensure_ascii=False))
    private = re.compile(rf"\b(?:{'|'.join(map(re.escape, sorted(words)))})" if words else r"(?!)", re.I)
    offered, kept, dropped = {t["function"]["name"] for t in tools}, [], collections.Counter()
    for r in rows:
        msgs = scrub(r["messages"][1:])
        if why := why_not(msgs, offered, private):
            dropped[why] += 1
            continue
        msgs[-1]["content"] = j.with_address(msgs[-1]["content"])
        kept.append({"messages": [r["messages"][0], *msgs], "tools": tools, "os": sys.platform, "kind": "real",
                     "mood": None, "expect": None})
    print(f"your conversations: {len(rows)}, kept {len(kept)}, left out: {dict(dropped)}")
    return kept


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    base = "~/Library/Application Support" if sys.platform == "darwin" else os.environ.get("APPDATA", "~/.config")
    default_real = Path(base).expanduser() / "Jarvis" / "data"
    ap.add_argument("--real-data", type=Path, default=default_real, help="a Jarvis data folder with interactions.jsonl")
    ap.add_argument("--out", type=Path, default=HERE / "data")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    random.seed(a.seed)
    train, evals = [], []
    calm_moods = [None, None, None, "rushed", "confident", "frustrated"]  # worry fits files and commands, not "open chrome"
    all_moods = calm_moods + ["anxious", "afraid"]
    for osn in TRASH:
        tools = os_tools(osn)
        for split, rows in ((0, train), (1, evals)):
            for text, tool, args, result, reply, kind in task_bank(osn, split):
                for _ in range(2 if split == 0 else 1):
                    mood = random.choice(all_moods if kind in ("risky", "file", "command") else calm_moods)
                    declined = kind == "risky" and random.random() < 0.25
                    rows.append(example(osn, tools, text, tool, args, result, reply, kind, mood, declined))
    real = real_examples(a.real_data)
    train += real
    random.shuffle(train)
    a.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("eval", evals)):
        with (a.out / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    kinds = {}
    for r in train:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print(f"train {len(train)} (yours: {len(real)}), eval {len(evals)} -> {a.out}\n  by kind: {kinds}")


if __name__ == "__main__":
    main()
