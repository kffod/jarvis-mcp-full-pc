"""What's on a Mac's screen, through the Accessibility API (what VoiceOver uses): windows, what can be clicked in them, the
app's menu commands, the selected text. Reads and acts; server.py decides what may be done and asks first."""
import contextlib
import time

CONTROLS = {"AXButton": "button", "AXCheckBox": "checkbox", "AXSwitch": "checkbox", "AXPopUpButton": "dropdown", "AXMenuButton": "dropdown",
            "AXComboBox": "field", "AXTextField": "field", "AXTextArea": "field", "AXSearchField": "field", "AXLink": "link",
            "AXRadioButton": "option", "AXDisclosureTriangle": "button", "AXRow": "row", "AXMenuItem": "menu item"}
_NODE = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXPosition", "AXSize", "AXEnabled", "AXChildren")
_NAMES = {"AXCloseButton": "Close", "AXMinimizeButton": "Minimize", "AXZoomButton": "Full screen", "AXFullScreenButton": "Full screen"}
_BROWSERS = ("Google Chrome", "Microsoft Edge", "Brave Browser", "Vivaldi", "Chromium", "Arc")
_WINDOW_KINDS = ("AXStandardWindow", "AXDialog", "AXFloatingWindow", "AXSystemDialog")
_GONE = (-25202, -25204)  # invalid element; cannot complete


def attr(element, name):
    from ApplicationServices import AXUIElementCopyAttributeValue
    err, value = AXUIElementCopyAttributeValue(element, name, None)
    return None if err else value


def _many(element, names) -> list:
    """Several attributes in one call to the app: much faster than one by one."""
    from ApplicationServices import AXUIElementCopyMultipleAttributeValues, AXValueGetType, kAXValueAXErrorType
    err, values = AXUIElementCopyMultipleAttributeValues(element, names, 0, None)
    if err or values is None:
        return [None] * len(names)
    failed = lambda v: type(v).__name__ == "AXValueRef" and AXValueGetType(v) == kAXValueAXErrorType
    return [None if failed(v) else v for v in values]


def _app(pid: int):
    from ApplicationServices import AXUIElementCreateApplication, AXUIElementSetMessagingTimeout
    app = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(app, 2.0)  # a hung app must not hang the tool
    return app


def _rect(position, size):
    """(left, top, right, bottom) in points from the top left of the main screen, or None."""
    from ApplicationServices import AXValueGetValue, kAXValueCGPointType, kAXValueCGSizeType
    if position is None or size is None:
        return None
    p, s = AXValueGetValue(position, kAXValueCGPointType, None)[1], AXValueGetValue(size, kAXValueCGSizeType, None)[1]
    return p.x, p.y, p.x + s.width, p.y + s.height


def frame(window):
    return _rect(attr(window, "AXPosition"), attr(window, "AXSize"))


def is_front(pid: int) -> bool:
    return bool(attr(_app(pid), "AXFrontmost"))


def windows() -> list:
    """Every window, front to back: {title, app, pid, front, ax}. The Quartz list is in order only for what is on screen, so
    that comes first; NSWorkspace is not asked, because without a main run loop it never updates."""
    import Quartz
    apps = {}  # pid -> app name
    for which in (Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGWindowListOptionAll):
        for info in Quartz.CGWindowListCopyWindowInfo(which, Quartz.kCGNullWindowID) or []:
            if info.get(Quartz.kCGWindowLayer) == 0:  # app windows; the menu bar, the Dock and overlays are on other layers
                apps.setdefault(int(info[Quartz.kCGWindowOwnerPID]), str(info.get(Quartz.kCGWindowOwnerName) or "?"))
    rows, active = [], None
    for pid, app in apps.items():
        element = _app(pid)
        if active is None and attr(element, "AXFrontmost"):
            active = pid
        found = []
        for w in attr(element, "AXWindows") or []:
            role, kind, title, small = _many(w, ("AXRole", "AXSubrole", "AXTitle", "AXMinimized"))
            if role == "AXWindow" and kind in _WINDOW_KINDS:  # not the desktop itself, nor widgets
                found.append({"title": str(title or ""), "app": app, "pid": pid, "front": False, "small": bool(small), "ax": w})
        main = attr(element, "AXFocusedWindow") if pid == active else None
        found.sort(key=lambda r: (r["small"], r["ax"] != main))  # minimized ones last; the one typed in before its tool panels
        if pid == active:
            if not found or found[0]["small"]:  # an app stays active without windows: it is the one meant, not the app behind it
                found.insert(0, {"title": "", "app": app, "pid": pid, "small": False, "ax": element})
            found[0]["front"] = True
        rows += found
    return sorted(rows, key=lambda r: (not r["front"], r["small"]))


# ---------------- what can be clicked ----------------

@contextlib.contextmanager
def page_open(row: dict):
    """Chrome-like browsers and Electron apps (VS Code, Slack, Teams...) show their page only when asked, and only for a window
    that can be seen. Asked only while it is needed: left on, VS Code would change to its screen reader mode."""
    from ApplicationServices import AXUIElementSetAttributeValue
    app, window = _app(row["pid"]), row["ax"]
    switch = "AXEnhancedUserInterface" if row["app"] in _BROWSERS else "AXManualAccessibility"
    ours = attr(app, switch) is False
    if ours:
        AXUIElementSetAttributeValue(app, switch, True)  # Chrome answers "not implemented" and does it all the same
    try:
        if ours:
            end, before = time.monotonic() + 2.5, -1
            while time.monotonic() < end:  # until the page is there and has stopped growing
                time.sleep(0.25)
                now = len(controls(window, seconds=1))
                if now == before and now > 3:
                    break
                before = now
        yield
    finally:
        if ours:
            AXUIElementSetAttributeValue(app, switch, False)


def controls(window, seconds: float = 4) -> list:
    """What can be clicked in a window, in reading order: {name, kind, x, y, left, top} in points. Never what's typed in a
    field, only its name. What is scrolled out of view is left out."""
    whole = frame(window)
    if not whole:
        return []
    out, seen, end = [], set(), time.monotonic() + seconds
    todo = [(window, whole, None)]  # element, the part of the screen it can be seen in, the control it belongs to
    while todo and time.monotonic() < end:
        element, view, owner = todo.pop()
        role, subrole, title, about, position, size, enabled, children = _many(element, _NODE)
        box = _rect(position, size)
        if box and box[2] > box[0] and box[3] > box[1]:
            seen_part = (max(box[0], view[0]), max(box[1], view[1]), min(box[2], view[2]), min(box[3], view[3]))
            if seen_part[0] >= seen_part[2] or seen_part[1] >= seen_part[3]:
                continue
            if role in ("AXScrollArea", "AXWebArea"):
                view = seen_part
        if role == "AXStaticText" and owner is not None and not owner["name"]:  # a button or row named by the text in it
            owner["name"] = " ".join(str(attr(element, "AXValue") or title or about or "").split())[:80]
        kind = "tab" if subrole == "AXTabButton" else CONTROLS.get(role)
        if kind and enabled is not False and box and box[2] - box[0] >= 4 and box[3] - box[1] >= 4:
            x, y = int(box[0] + box[2]) // 2, int(box[1] + box[3]) // 2
            if view[0] <= x < view[2] and view[1] <= y < view[3]:
                name = title or about or _NAMES.get(subrole)
                if not name and kind == "field":
                    label = attr(element, "AXTitleUIElement")
                    name = attr(element, "AXPlaceholderValue") or (label is not None and (attr(label, "AXValue") or attr(label, "AXTitle")))
                c = {"name": " ".join(str(name or "").split())[:80], "kind": kind, "x": x, "y": y, "left": int(box[0]), "top": int(box[1])}
                out.append(c)
                owner = None if kind == "field" else c
        if kind != "field":
            todo += [(child, view, owner) for child in reversed(children or [])]
    kept = []
    for c in out:
        key = (c["name"].lower(), c["x"] // 12, c["y"] // 12)
        if key not in seen:  # a link inside a row with the same name
            seen.add(key)
            kept.append(c)
    return sorted(kept, key=lambda c: (c["y"] // 16, c["x"]))


def owner_at(x: int, y: int) -> int:
    """The process whose window is at that point of the screen, floating ones too; -1 when unknown."""
    import Quartz
    for info in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID) or []:
        b = info.get(Quartz.kCGWindowBounds) or {}
        if 0 <= info.get(Quartz.kCGWindowLayer, -1) < 20 and info.get(Quartz.kCGWindowAlpha, 1) > 0 and \
                b["X"] <= x < b["X"] + b["Width"] and b["Y"] <= y < b["Y"] + b["Height"]:
            return int(info[Quartz.kCGWindowOwnerPID])
    return -1


# ---------------- menus ----------------

def menu(pid: int, seconds: float = 3) -> list:
    """The app's menu commands that can be used now: {name, path, ax}. Not the Apple menu (shut down, log out)."""
    bar, out, end = attr(_app(pid), "AXMenuBar"), [], time.monotonic() + seconds
    todo = [(m, ()) for m in reversed(list(attr(bar, "AXChildren") or [])[1:])] if bar is not None else []
    while todo and time.monotonic() < end:
        element, path = todo.pop()
        role, title, enabled, children = _many(element, ("AXRole", "AXTitle", "AXEnabled", "AXChildren"))
        name = str(title or "").strip()
        if role == "AXMenuItem" and name and enabled and not children:
            out.append({"name": name.rstrip(".…"), "path": " > ".join((*path, name)), "ax": element})
        inside = path if role == "AXMenu" else (*path, name)
        todo += [(child, inside) for child in reversed(children or [])]
    return out


def key(code: int, *held: str):
    """Press a key with the flags the real keyboard gives it; the system's own arrow shortcuts need them."""
    import Quartz
    flags = sum(getattr(Quartz, f"kCGEventFlagMask{h}") for h in held)
    for down in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
        Quartz.CGEventSetFlags(event, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def press(element) -> bool:
    from ApplicationServices import AXUIElementPerformAction
    # a command that opens a dialog answers only when the dialog closes, so running out of time is not a failure
    return AXUIElementPerformAction(element, "AXPress") in (0, -25204)


# ---------------- the selected text, moving windows ----------------

def selected_text(pid: int) -> str:
    """What is selected in the app; "" for a password field or when it can't be read."""
    field = attr(_app(pid), "AXFocusedUIElement")
    if field is None:
        return ""
    subrole, text = _many(field, ("AXSubrole", "AXSelectedText"))
    return str(text or "") if subrole != "AXSecureTextField" else ""


def field_text(pid: int) -> str | None:
    """What the field with the cursor holds; None when there is none, it can't be read, or it is a password."""
    field = attr(_app(pid), "AXFocusedUIElement")
    if field is None:
        return None
    role, subrole, value = _many(field, ("AXRole", "AXSubrole", "AXValue"))
    known = role in ("AXTextField", "AXTextArea", "AXComboBox", "AXSearchField") and subrole != "AXSecureTextField"
    return str(value) if known and isinstance(value, str) else None


def _work_area(window):
    """The part of the window's screen that the menu bar and the Dock leave free, as (left, top, right, bottom)."""
    import Quartz
    from AppKit import NSScreen
    left, top, right, bottom = frame(window)
    x, y = (left + right) / 2, (top + bottom) / 2
    ids = Quartz.CGGetActiveDisplayList(16, None, None)[1]
    at = {i: Quartz.CGDisplayBounds(i) for i in ids}
    inside = lambda b: b.origin.x <= x < b.origin.x + b.size.width and b.origin.y <= y < b.origin.y + b.size.height
    which = next((i for i in ids if inside(at[i])), Quartz.CGMainDisplayID())
    b = at[which]
    for s in NSScreen.screens():
        f, v = s.frame(), s.visibleFrame()
        if s.deviceDescription()["NSScreenNumber"] == which and f.size == b.size:  # AppKit counts from the bottom
            above = f.size.height - (v.origin.y - f.origin.y) - v.size.height
            return (b.origin.x + v.origin.x - f.origin.x, b.origin.y + above,
                    b.origin.x + v.origin.x - f.origin.x + v.size.width, b.origin.y + above + v.size.height)
    return b.origin.x, b.origin.y + 38, b.origin.x + b.size.width, b.origin.y + b.size.height  # a screen AppKit hasn't noticed


def _set(window, name: str, value) -> bool:
    from ApplicationServices import AXUIElementSetAttributeValue
    return AXUIElementSetAttributeValue(window, name, value) == 0


def _place(window, box) -> bool:
    from ApplicationServices import AXValueCreate, kAXValueCGPointType, kAXValueCGSizeType
    from Quartz import CGPoint, CGSize
    if attr(window, "AXFullScreen"):
        _set(window, "AXFullScreen", False)
        time.sleep(1.2)  # the animation
    for _ in range(2):  # twice: the size is limited by where the window was
        _set(window, "AXPosition", AXValueCreate(kAXValueCGPointType, CGPoint(box[0], box[1])))
        _set(window, "AXSize", AXValueCreate(kAXValueCGSizeType, CGSize(box[2] - box[0], box[3] - box[1])))
        time.sleep(0.15)
    now = frame(window)
    return bool(now) and all(abs(a - b) <= 24 for a, b in zip(now, box))  # terminals grow by whole lines


_before = []  # (window, where it was) for windows made bigger here, so restore can put them back


def fill(window, where: str = "") -> bool:
    """Make the window fill its screen, or the "left" / "right" half of it. True when it did."""
    was = frame(window)
    if not was:
        return False
    if attr(window, "AXMinimized"):
        _set(window, "AXMinimized", False)
        time.sleep(0.5)
    left, top, right, bottom = _work_area(window)
    if not any(w == window for w, _ in _before):
        _before.append((window, was))
        del _before[:-20]
    middle = (left + right) / 2
    return _place(window, (left if where != "right" else middle, top, right if where != "left" else middle, bottom))


def unfill(window) -> bool:
    """Back to what it was before fill, out of the Dock and out of full screen."""
    ok = True
    if attr(window, "AXMinimized"):
        ok = _set(window, "AXMinimized", False)
    if attr(window, "AXFullScreen"):
        ok = _set(window, "AXFullScreen", False)
    for pair in [p for p in _before if p[0] == window]:
        _before.remove(pair)
        ok = _place(window, pair[1])
    return ok


def closed(window) -> bool:
    from ApplicationServices import AXUIElementCopyAttributeValue
    return AXUIElementCopyAttributeValue(window, "AXRole", None)[0] in _GONE
