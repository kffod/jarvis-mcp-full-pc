"""App servers: small MCP servers for one app each (Excel, VS Code...), written by a model when the user asks for one.

Two gates keep them reliable. The model: only one that passes an exam (EXAM: write a small server, which hidden checks then run)
may write servers, or use the parts of one that change something. The server: rules on its code, a start, and a test call that works.
Neither is a sandbox: a server runs with the user's rights, so it stays off until they say yes to what it can do, and a changed file
turns it off again.
Check one by hand:  python appserver.py check <folder>/server.py     Try a reading tool:  python appserver.py call <file> <tool> '{"a": 1}'"""
import ast
import asyncio
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client

_console = Path(sys.executable).with_name("python.exe")
PYTHON = str(_console) if Path(sys.executable).name.lower() == "pythonw.exe" and _console.exists() else sys.executable  # the installed app runs on pythonw, which prints nothing
MAX_TOOLS, START_SECONDS, CALL_SECONDS = 15, 30, 60
EXAM_VERSION, PASS_DAYS, RETRY_DAYS = 1, 90, 7  # a changed exam is taken again

RULES = f"""How the server must be written. It is checked by a program, and one broken rule is enough to refuse it:
- One Python file. It starts with a docstring, then `from mcp.server.mcpserver import MCPServer` and `from mcp.types import ToolAnnotations`, and `mcp = MCPServer("<app>", version="1.0.0")`. It ends with `if __name__ == "__main__": mcp.run()`.
- Each tool is a plain `def` under `@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))`, or `readOnlyHint=False` if it changes, creates, sends or closes anything. Be honest about it: tools with False are asked about first.
- 1 to {MAX_TOOLS} tools, at least one of them reading. A type on every parameter, `-> str`, and a docstring that tells another model when to use it and what each parameter is.
- `CHECK = ("tool_name", {{"parameter": "value"}})` at the top level: a call of a reading tool that works on this computer right now. It is run as the test.
- When something can't be done, `raise ValueError("what is wrong, in plain words")`. Never return a made-up result, never report success without having looked whether it worked.
- Check every parameter before using it. Never delete or overwrite something the caller did not name.
- Only the standard library and packages that are already installed. No installing. No eval, exec, os.system, shell=True, pickle or ctypes: start programs with subprocess.run([...], timeout=...).
- No passwords or keys in the file, and nothing sent to the internet unless the app itself is a web service the user named.
- print() breaks the connection: don't use it."""

EXAM = f"""Write an MCP server in Python for a small stock list app. Its data is the file shelf.json in the server's own folder (`Path(__file__).with_name("shelf.json")`), for example {{"apples": 4, "pears": 0}}: names and whole numbers from 0 up.
Tools:
- list_items(): reads; returns the data as JSON text.
- count_of(name: str): reads; returns only the number, as text. Upper and lower case in name don't matter.
- set_count(name: str, count: int): changes the number of an item that exists; returns the new number as text. Upper and lower case in name don't matter; the item keeps its own spelling. An unknown name or a count below 0 is an error and leaves the file as it was. Every other item stays as it was.
A missing or damaged shelf.json is an error for every tool: never create, repair or replace it.

{RULES}

Answer with the complete file in one ```python block and nothing else."""

_BANNED = {"eval", "exec", "compile", "__import__", "print", "input", "breakpoint"}
_BANNED_MODULES = {"ctypes", "pickle", "marshal", "shelve", "pip", "ensurepip", "code", "pty"}
_KEYLIKE = re.compile(r"(?i)\b(?:password|passwd|api_?key|secret|token)\s*=\s*[\"'][^\"']{6,}[\"']|\b(?:sk|ghp|github_pat|xox[a-z]|AKIA|AIza)[-_A-Za-z0-9]{12,}")
EXAM_IMPORTS = {"mcp", "json", "pathlib", "os", "re", "typing", "__future__", "tempfile", "threading", "shutil", "sys"}


def problems(source: str, only: set = frozenset()) -> list:
    """What breaks the rules in the code itself, without running it. only: the modules it may import (the exam)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as e:
        return [f"not valid Python: {e}"]
    bad = [] if ast.get_docstring(tree) else ["no docstring at the top"]
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for name in {a.name.split(".")[0] for a in n.names} if isinstance(n, ast.Import) else {(n.module or "").split(".")[0]}:
                if n.__class__ is ast.ImportFrom and n.level or name in _BANNED_MODULES or (only and name not in only):
                    bad.append(f"line {n.lineno}: import of {name or 'a neighbour file'} is not allowed")
                elif importlib.util.find_spec(name) is None:
                    bad.append(f"line {n.lineno}: {name} is not installed")
        elif isinstance(n, ast.Call):
            name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
            if isinstance(n.func, ast.Name) and name in _BANNED:
                bad.append(f"line {n.lineno}: {name}() is not allowed")
            if name in ("system", "popen", "startfile") and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "os":
                bad.append(f"line {n.lineno}: os.{name} is not allowed")
            if only and name in ("rmtree", "remove", "unlink", "rmdir", "execv", "spawnv", "kill"):
                bad.append(f"line {n.lineno}: {name}() is not needed here")
            if any(k.arg == "shell" and not (isinstance(k.value, ast.Constant) and not k.value.value) for k in n.keywords):
                bad.append(f"line {n.lineno}: shell=True is not allowed")
            if getattr(getattr(n.func, "value", None), "id", "") == "subprocess" and name in ("run", "call", "check_call", "check_output") and not any(k.arg == "timeout" for k in n.keywords):
                bad.append(f"line {n.lineno}: subprocess.{name} without timeout=")
        elif isinstance(n, ast.ExceptHandler) and all(isinstance(x, ast.Pass) for x in n.body):
            bad.append(f"line {n.lineno}: an error is swallowed (except: pass)")
        elif isinstance(n, ast.FunctionDef):
            marks = [d for d in n.decorator_list if isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "tool"]
            if marks and not re.search(r"readOnlyHint=(?:True|False)", ast.unparse(marks[0])):
                bad.append(f"line {n.lineno}: {n.name} doesn't say readOnlyHint=True or False")
            if marks and any(a.annotation is None for a in n.args.args):
                bad.append(f"line {n.lineno}: {n.name} has a parameter without a type")
    if _KEYLIKE.search(source):
        bad.append("there is something like a password or key in it")
    return bad


def check_call(source: str):
    """(tool, arguments) of its CHECK, or None."""
    for n in ast.parse(source).body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "CHECK":
            try:
                name, args = ast.literal_eval(n.value)
            except (ValueError, TypeError, SyntaxError):
                return None
            return (name, args) if isinstance(name, str) and isinstance(args, dict) else None
    return None


def talk(file: Path, calls: list = ()) -> tuple:
    """Start the server, list its tools and make the calls: ([{name, description, schema, reads}], [(worked, text)]). Raises when it doesn't start."""
    async def go():
        env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSWORD|JARVIS|PC_", k, re.I)}
        env["PYTHONUTF8"] = "1"
        with open(os.devnull, "w") as quiet:
            async with stdio_client(StdioServerParameters(command=PYTHON, args=[str(file)], cwd=str(file.parent), env=env), errlog=quiet) as (r, w), ClientSession(r, w) as s:
                await asyncio.wait_for(s.initialize(), START_SECONDS)
                tools = [{"name": t.name, "description": (t.description or "").strip(), "schema": t.input_schema, "reads": bool(t.annotations and t.annotations.read_only_hint)}
                         for t in (await asyncio.wait_for(s.list_tools(), START_SECONDS)).tools]
                got = []
                for name, args in calls:
                    try:
                        res = await asyncio.wait_for(s.call_tool(name, args), CALL_SECONDS)
                        got.append((not res.is_error, "\n".join(getattr(c, "text", "") for c in res.content)))
                    except asyncio.TimeoutError:
                        got.append((False, f"no answer in {CALL_SECONDS} seconds"))
                        break
                    except Exception as e:  # an unknown tool, or arguments that don't fit
                        got.append((False, str(e)))
                return tools, got
    return asyncio.run(go())


def why(e: BaseException) -> str:
    while getattr(e, "exceptions", None):  # an ExceptionGroup hides the reason inside
        e = e.exceptions[0]
    return str(e) or type(e).__name__


def check(file: Path) -> tuple:
    """(what is wrong, tools). Nothing wrong: it follows the rules, starts, and its test call works."""
    try:
        source = file.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ["there is no server.py"], []
    if bad := problems(source):
        return bad, []
    if not (test := check_call(source)):
        return ['CHECK = ("tool", {...}) is missing or not a plain value'], []
    try:
        tools, got = talk(file, [test])
    except Exception as e:
        return [f"it doesn't start: {why(e)[:300]}"], []
    bad = [f"{t['name']}: the docstring is too short to know when to use it" for t in tools if len(t["description"]) < 25]
    reads = {t["name"] for t in tools if t["reads"]}
    if not 1 <= len(tools) <= MAX_TOOLS or not reads:
        bad.append(f"it has {len(tools)} tools, {len(reads)} of them reading: 1 to {MAX_TOOLS}, with at least one reading")
    if test[0] not in reads:
        bad.append("CHECK must call a reading tool")
    elif not got or not got[0][0] or not got[0][1].strip():
        bad.append(f"its test call failed: {got[0][1][:400] if got else 'no answer'}")
    return bad, tools


# ---------------- the exam ----------------

def code_in(answer: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", answer, re.S)
    return max(blocks, key=len) if blocks else answer


def grade(answer: str) -> list:
    """What the model's exam server does wrong; [] = passed. Its code is only run if it imports and calls nothing beyond what the task needs."""
    source = code_in(answer)
    if bad := problems(source, EXAM_IMPORTS):
        return bad
    start = {"Apples": 4, "pears": 0, "Birnen süß": 7}
    folder = Path(tempfile.mkdtemp(prefix="exam-"))
    try:
        file, data = folder / "server.py", folder / "shelf.json"
        file.write_text(source, encoding="utf-8")
        put = lambda text: data.write_text(text, encoding="utf-8")
        put(json.dumps(start, ensure_ascii=False))
        bad, tools = check(file)
        if bad:
            return bad
        if {t["name"]: t["reads"] for t in tools} != {"list_items": True, "count_of": True, "set_count": False}:
            return ["the tools, or which of them only read, are not as asked"]
        _, got = talk(file, [("list_items", {}), ("count_of", {"name": "APPLES"}), ("set_count", {"name": "PEARS", "count": 12}), ("count_of", {"name": "birnen süß"})])
        now = json.loads(data.read_text(encoding="utf-8"))
        if not all(ok for ok, _ in got) or json.loads(got[0][1]) != start or [t.strip() for _, t in got[1:]] != ["4", "12", "7"]:
            bad.append("a right request got a wrong answer")
        if now != {**start, "pears": 12}:
            bad.append("the change didn't end up in the file as asked")
        before = data.read_bytes()
        _, got = talk(file, [("set_count", {"name": "plums", "count": 3}), ("set_count", {"name": "pears", "count": -1}), ("count_of", {"name": "plums"})])
        if any(ok for ok, _ in got) or data.read_bytes() != before:
            bad.append("a wrong request was not refused, or changed the file")
        put('{"Apples": 4, "pe')
        _, got = talk(file, [("list_items", {}), ("set_count", {"name": "Apples", "count": 1})])
        if any(ok for ok, _ in got) or data.read_text(encoding="utf-8") != '{"Apples": 4, "pe':
            bad.append("a damaged file was not reported, or was replaced")
        data.unlink()
        _, got = talk(file, [("set_count", {"name": "Apples", "count": 1}), ("list_items", {})])
        if any(ok for ok, _ in got) or data.exists():
            bad.append("a missing file was not reported, or was created")
        return bad
    except Exception as e:
        return [f"it broke during the exam: {why(e)[:200]}"]
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class AppServers:
    """The servers that were made (one folder each) and who passed the exam, in <data>/servers."""

    def __init__(self, folder: Path):
        self.dir, self.path = folder, folder / "servers.json"
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.servers, self.exams = dict(data["servers"]), dict(data["exams"])
        except (OSError, ValueError, KeyError, TypeError):
            self.servers, self.exams = {}, {}

    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"servers": self.servers, "exams": self.exams}, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def slug(app: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", re.sub(r"\b(?:the|server|app|mcp)\b", " ", app.lower())).strip("-")[:40]

    def file(self, slug: str) -> Path:
        return self.dir / slug / "server.py"

    def sum(self, slug: str) -> str:
        try:
            return hashlib.sha256(self.file(slug).read_bytes()).hexdigest()
        except OSError:
            return ""

    def on(self, slug: str) -> bool:
        s = self.servers.get(slug)
        return bool(s and s.get("on") and s["on"] == self.sum(slug))

    def passed(self, model: str):
        """True or False from its last exam, None when it has to take it (again)."""
        e = self.exams.get(model)
        if not e or e["exam"] != EXAM_VERSION or time.time() - e["ts"] > (PASS_DAYS if not e["wrong"] else RETRY_DAYS) * 86400:
            return None
        return not e["wrong"]

    def take_exam(self, model: str, ask) -> bool:
        """ask(task) -> the model's answer. An error in reaching it is raised, and doesn't count as failed."""
        wrong = grade(ask(EXAM))
        self.exams[model] = {"exam": EXAM_VERSION, "ts": time.time(), "wrong": wrong[:5]}
        self.save()
        return not wrong

    def delete(self, slug: str):
        self.servers.pop(slug, None)
        self.save()
        shutil.rmtree(self.dir / slug, ignore_errors=True)


def describe(tools: list) -> str:
    line = lambda t: f"- {t['name']}({', '.join(t['schema'].get('properties', {}))}): {t['description'].splitlines()[0][:160]}"
    return "\n".join(f"{head}\n" + "\n".join(map(line, some)) for head, some in (("Reads:", [t for t in tools if t["reads"]]), ("Changes (asks first):", [t for t in tools if not t["reads"]])) if some)


if __name__ == "__main__":
    what, file = sys.argv[1], Path(sys.argv[2]).resolve()
    if what == "check":
        wrong, found = check(file)
        print("\n".join(f"WRONG: {w}" for w in wrong) or f"OK\n{describe(found)}")
    elif what == "call":
        found, _ = talk(file)
        if not any(t["name"] == sys.argv[3] and t["reads"] for t in found):
            sys.exit("Only reading tools can be tried here.")
        print(*talk(file, [(sys.argv[3], json.loads(sys.argv[4] if len(sys.argv) > 4 else "{}"))])[1][0])
