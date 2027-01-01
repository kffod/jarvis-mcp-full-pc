"""Undo for file changes. write_file, move_path and delete_path note what they did in a small journal (undo/journal.json in
the data folder), with a copy of a file before it was overwritten or appended to, so "undo that" can put it back.

Only the last KEEP changes are kept, copies up to MAX_COPY each. An undo is refused when the file changed since Jarvis wrote it,
or when something else is now where a moved file came from: it never overwrites what it didn't write. A refused change is set
aside, so the next "undo that" reaches the one before it. Deleted files are in the Recycle Bin or Trash; that is where they
come back from."""
import hashlib
import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

KEEP = 20
MAX_COPY = 20 * 1024 * 1024
BIN = "Recycle Bin" if os.name == "nt" else "Trash"


def _sum(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    except OSError:
        return ""
    return h.hexdigest()


class Journal:
    def __init__(self, where, trash=None):
        """where: the journal's folder, or a function that gives it. trash(path) -> text: how a file made by Jarvis is removed
        again (to the Recycle Bin or Trash); without one it is deleted."""
        self.where, self.trash, self.lock = where, trash, threading.RLock()

    def dir(self) -> Path:
        return Path(self.where() if callable(self.where) else self.where)

    def _load(self) -> list:
        try:
            data = json.loads((self.dir() / "journal.json").read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, entries: list):
        d = self.dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "journal.tmp"
        tmp.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, d / "journal.json")

    def _add(self, entry: dict):
        with self.lock:
            entries = (self._load() + [{**entry, "id": uuid.uuid4().hex[:10], "ts": time.time()}])[-KEEP:]
            self._save(entries)
            self._sweep(entries)

    def _sweep(self, entries: list):
        """Copies no change points to any more (older than KEEP, or left by a write that failed) go."""
        kept = {e.get("copy") for e in entries if e.get("copy")}
        try:
            for f in (self.dir() / "copies").iterdir():
                if f.name not in kept:
                    f.unlink(missing_ok=True)
        except OSError:
            pass

    def discard(self, entry: dict):
        """A write that failed: its copy of the old file isn't needed."""
        if entry:
            self._drop_copy(entry)

    def _drop_copy(self, entry: dict):
        if entry.get("copy"):
            (self.dir() / "copies" / entry["copy"]).unlink(missing_ok=True)

    # -- what the tools note --
    def before_write(self, path) -> dict:
        """Call before writing a file: keeps a copy of it if it is there. Give the result to after_write."""
        p = Path(path).expanduser().absolute()
        entry = {"kind": "write", "path": str(p), "existed": p.is_file(), "copy": None}
        if entry["existed"]:
            if p.stat().st_size > MAX_COPY:
                entry["too_big"] = True
            else:
                name = f"{uuid.uuid4().hex}{p.suffix[:20]}"
                (self.dir() / "copies").mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(p, self.dir() / "copies" / name)
                    entry["copy"] = name
                except OSError:
                    entry["too_big"] = True  # can't be kept: no undo for it
        return entry

    def after_write(self, entry: dict):
        if entry:
            self._add({**entry, "sum": _sum(Path(entry["path"]))})

    def moved(self, src, dst):
        self._add({"kind": "move", "from": str(Path(src).absolute()), "to": str(Path(dst).absolute())})

    def deleted(self, paths):
        if paths:
            self._add({"kind": "delete", "paths": [str(p) for p in paths]})

    # -- undo --
    def last(self):
        entries = self._load()
        return entries[-1] if entries else None

    def recent(self, n: int = 5) -> list:
        return self._load()[-n:][::-1]

    @staticmethod
    def describe(entry: dict) -> str:
        """What undoing it does, as a question can name it."""
        if entry["kind"] == "write":
            name = Path(entry["path"]).name
            return f"put back {name} as it was before I wrote it" if entry.get("existed") else f"remove {name}, which I made"
        if entry["kind"] == "move":
            return f"move {Path(entry['to']).name} back to {Path(entry['from']).parent}" if Path(entry["from"]).name == Path(entry["to"]).name \
                else f"rename {Path(entry['to']).name} back to {Path(entry['from']).name}"
        n = len(entry.get("paths", []))
        return f"bring back {Path(entry['paths'][0]).name if n == 1 else f'{n} deleted items'} from the {BIN}"

    def problem(self, entry: dict) -> str:
        """Why this change can't be undone now ("Error: ..."), or "". Looks only; changes nothing."""
        p = Path(entry.get("path") or entry.get("to") or ".")
        if entry["kind"] == "write":
            if entry.get("too_big"):
                return f"Error: {p.name} was too big to keep a copy of, so I can't put back the old one."
            if _sum(p) != entry.get("sum"):
                return f"Error: {p.name} has changed since I wrote it, so I left it as it is."
            if entry.get("existed") and not (entry.get("copy") and (self.dir() / "copies" / entry["copy"]).is_file()):
                return f"Error: the copy of the old {p.name} is gone."
        elif entry["kind"] == "move":
            src, dst = Path(entry["from"]), Path(entry["to"])
            if not dst.exists():
                return f"Error: {dst.name} isn't at {dst.parent} any more."
            if src.exists():
                return f"Error: something else is at {src} now, so I left {dst.name} where it is."
        return ""

    def set_aside(self, entry: dict) -> str:
        """A change that can't be undone leaves the list, so it doesn't block the ones before it. What to add to the answer."""
        with self.lock:
            self._forget(entry)
            return " Say \"undo that\" again to go one step further back." if self._load() else ""

    def undo(self, entry: dict) -> str:
        """Undo this change. The result starts with "Error:" when it couldn't be done; that change is then set aside."""
        with self.lock:
            if bad := self.problem(entry):
                return bad + self.set_aside(entry)
            done = getattr(self, f"_undo_{entry['kind']}")(entry)
            if done.startswith("Error"):
                return done + self.set_aside(entry)
            if entry["kind"] != "delete":
                self._forget(entry)
            return done

    def _forget(self, entry: dict):
        entries = self._load()
        self._drop_copy(entry)
        self._save([e for e in entries if e.get("id") != entry.get("id")])

    def _undo_write(self, entry: dict) -> str:
        p = Path(entry["path"])
        if entry.get("too_big"):
            return f"Error: {p.name} was too big to keep a copy of, so I can't put back the old one."
        if _sum(p) != entry.get("sum"):
            return f"Error: {p.name} has changed since I wrote it, so I left it as it is."
        if not entry.get("existed"):
            if self.trash:
                said = self.trash(p)
                if p.exists():
                    return f"Error: {said}"
                return f"Removed {p.name}, which I had made (it's in the {BIN})."
            p.unlink()
            return f"Removed {p.name}, which I had made."
        copy = self.dir() / "copies" / (entry.get("copy") or "")
        if not entry.get("copy") or not copy.is_file():
            return f"Error: the copy of the old {p.name} is gone."
        tmp = p.with_name(f".{p.name}.jarvis-undo")
        shutil.copy2(copy, tmp)
        os.replace(tmp, p)
        return f"Put back the old {p.name}."

    def _undo_move(self, entry: dict) -> str:
        src, dst = Path(entry["from"]), Path(entry["to"])
        if not dst.exists():
            return f"Error: {dst.name} isn't at {dst.parent} any more."
        if src.exists():
            return f"Error: something else is at {src} now, so I left {dst.name} where it is."
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(src))
        return f"Moved {dst.name} back to {src}." if src.exists() else f"Error: {src} is not there after moving it back."

    def _undo_delete(self, entry: dict) -> str:
        names = ", ".join(Path(p).name for p in entry["paths"][:5]) + (f" and {len(entry['paths']) - 5} more" if len(entry["paths"]) > 5 else "")
        self._forget(entry)  # told once; the next undo goes further back
        return (f"{names} {'is' if len(entry['paths']) == 1 else 'are'} in the {BIN}. I can't take things out of it myself: "
                f"open the {BIN}, right-click and choose Restore.")
