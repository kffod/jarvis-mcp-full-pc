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
import json
import os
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
    note = ("~/Documents/notes.txt", "~/Desktop/todo.txt")[split]
    item = ("buy milk", "call the bank")[split]
    out += [
        ((f"make a note that says {item}", f"write {item} into a new note")[split], "write_file",
         {"path": note, "content": item + "\n"}, f"Wrote {len(item) + 1} chars to {note}", "Saved the note.", "file"),
        ((f"add pay rent to {note}", f"append pay rent to my {Path(note).stem} file")[split], "write_file",
         {"path": note, "content": "pay rent\n", "append": True}, f"Wrote 9 chars to {note}", "Added it.", "file"),
        ((f"read me {note}", f"what's in {Path(note).name}")[split], "read_file", {"path": note},
         f"{item}\npay rent\n", f"It says: {item}, and pay rent.", "file"),
        ((f"what's in my {folders[0]} folder", f"list the files in {folders[0]}")[split], "list_dir", {"path": f"~/{folders[0]}"},
         "D   photos\n      2048 report.pdf", "There's a photos folder and report.pdf.", "file"),
        ((f"rename {note} to old-{Path(note).name}", f"change the name of {Path(note).name} to old-{Path(note).name}")[split],
         "move_path", {"src": note, "dst": str(Path(note).with_name("old-" + Path(note).name)).replace("\\", "/")},
         "Moved to ...", "Renamed it.", "risky"),
        ((f"delete {note}", f"get rid of {Path(note).name}")[split], "delete_path", {"path": note},
         f"Moved to {TRASH[osn].replace('the ', '').title()}: {note}", f"Moved it to {TRASH[osn]}.", "risky"),
    ]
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
    """The tool list the local model gets on that OS (descriptions differ: PowerShell vs bash, Recycle Bin vs Trash)."""
    tools = []
    for t in j.LOCAL_TOOLS.values():
        docs = getattr(getattr(server, t.name, None), "os_docs", None) or {}
        tools.append({"type": "function", "function": {"name": t.name, "description": docs.get(osn, t.description or ""),
                                                       "parameters": t.input_schema}})
    return tools


# a model can repeat what it was trained on: conversations about logins may hold a typed password, so they stay out
SENSITIVE = re.compile(r"pass(?:word|code|phrase)?\b|\bpin\b|\botp\b|token|secret|api[ _-]?key|credential|log ?in\b|"
                       r"sign ?in\b|user ?name|\b\d{6}\b", re.I)
assert SENSITIVE.search("type my password") and SENSITIVE.search("the code is 492817") and not SENSITIVE.search("open chrome")


def real_examples(data_dir: Path) -> list:
    """Your logged conversations, exported the way the Learning panel does, from a copy (your folder is not touched).
    Conversations about logins and codes are left out."""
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
    kept = [r for r in rows if not SENSITIVE.search(json.dumps(r["messages"][1:], ensure_ascii=False))]
    print(f"your conversations: {len(rows)}, left out {len(rows) - len(kept)} about logins or codes")
    return [{"messages": r["messages"], "tools": tools, "os": sys.platform, "kind": "real", "mood": None,
             "expect": None} for r in kept]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    default_real = Path(os.environ.get("APPDATA", "~/.config")).expanduser() / "Jarvis" / "data"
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
