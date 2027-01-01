"""Per-tool permissions, set by the user in Settings.

The rules live in memory only, never in a file a command could change: the engine reads them from its config at start
and gives them to the server Claude runs through its environment, when that process starts (JARVIS_RULES).

Each tool is "auto" (its own checks: it asks before anything risky, as always), "ask" (a yes before every use) or "never"
(refused by the tool). Plus words that make run_command ask first ("git push", "npm publish"). Those are matched by the
words of the command, so "git  push", "git -C . push" and "git.exe push" ask too. A command can still be disguised (a
script, an alias, a variable), so words are a safety net, not a wall: for full control set run_command itself to "ask"."""
import json
import re

CHOICES = ("auto", "ask", "never")
MAX_WORDS = 50
_PROGRAM_END = re.compile(r"\.(?:exe|cmd|bat|com|ps1|sh)$", re.I)
_SEGMENTS = re.compile(r"[;|&\n\r]+|\$\(|`")  # separate commands: a; b, a | b, a && b, $(b)


def _word(token: str) -> str:
    """A command word as people name it: no quotes, no folder, no .exe; lower case."""
    token = token.strip("\"'()[]{}").replace("\\", "/").rsplit("/", 1)[-1]
    return _PROGRAM_END.sub("", token).lower()


def words(text: str) -> list:
    return [w for w in (_word(t) for t in text.split()) if w]


def asks(command: str, phrases: list) -> bool:
    """Does the command say any phrase: its first word as a word of one command, the others later in that command, in order."""
    low = " ".join(command.lower().split())
    for phrase in phrases:
        if not phrase:
            continue
        if re.search(rf"(?<![\w-]){re.escape(' '.join(phrase))}(?![\w-])", low):  # as whole words, also in a quoted string: 'x "git push"'
            return True
        for segment in _SEGMENTS.split(command):
            said = words(segment)
            for i, w in enumerate(said):
                if w != phrase[0]:
                    continue
                rest = iter(said[i + 1:])
                if all(any(x == want for x in rest) for want in phrase[1:]):
                    return True
    return False


class Rules:
    def __init__(self, tools=None, shell_ask=None):
        self.set(tools, shell_ask)

    def set(self, tools=None, shell_ask=None):
        """The user's choices; unknown choices and "auto" are left out."""
        self.tools = {str(k): v for k, v in (tools or {}).items() if v in ("ask", "never")} if isinstance(tools, dict) else {}
        kept = [w.strip() for w in (shell_ask or []) if isinstance(w, str) and w.strip()] if isinstance(shell_ask, list) else []
        self.shell_ask = kept[:MAX_WORDS]
        self.phrases = [p for p in (words(w) for w in self.shell_ask) if p]

    @classmethod
    def from_env(cls, text: str):
        """The rules the engine passed in JARVIS_RULES; nothing readable there means no extra rules."""
        try:
            data = json.loads(text) if text else {}
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        return cls(data.get("tools"), data.get("shell_ask"))

    def to_env(self) -> str:
        return json.dumps({"tools": self.tools, "shell_ask": self.shell_ask})

    def check(self, name: str, args: dict = None) -> str:
        """"auto", "ask" or "never" for this call."""
        rule = self.tools.get(name, "auto")
        if rule == "auto" and name == "run_command" and self.phrases and asks(str((args or {}).get("command", "")), self.phrases):
            return "ask"
        return rule


def summary(args: dict, limit: int = 120) -> str:
    """The call's main argument, to name it in the question: the command, the path, the target."""
    for key in ("command", "path", "target", "src", "to", "action", "name", "url", "text"):
        if isinstance(args.get(key), str) and args[key].strip():
            value = " ".join(args[key].split())
            return value if len(value) <= limit else value[:limit - 1] + "…"
    return ""
