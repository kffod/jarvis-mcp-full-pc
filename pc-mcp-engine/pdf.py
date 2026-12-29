"""Markdown as a well laid out A4 page for the make_pdf tool. The look is fixed here, so every model's PDFs come out the same:
a model only writes the words. Everything from the text is escaped, and the page may load nothing and run nothing."""
import base64
import html
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote

COLORS = {"blue": "#1f4e79", "green": "#2a6041", "red": "#8f2d2d", "purple": "#54407a", "orange": "#9a4d12", "teal": "#17605f",
          "gray": "#3f4750", "grey": "#3f4750", "black": "#16191d", "pink": "#96345f", "brown": "#6b4a32"}
IMAGES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp", ".bmp": "bmp"}
MAX_IMAGE = 20 * 1024 * 1024
_ITEM = re.compile(r"^(\s*)(?:([-*+•])|(\d{1,4})[.)])\s+(.*)$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_NUMBER = re.compile(r"^[-+(]?\s*(?:[$€£₹¥]|Rs\.?|USD|EUR|INR)?\s*[-+]?[\d.,]*\d[\d.,]*\s*(?:%|[A-Za-z]{1,4})?\)?$")

CSS = """
@page { size: A4; margin: 20mm 19mm 21mm; @bottom-left { content: "TITLE"; font: 8pt FONT; color: #7a828b; }
  @bottom-right { content: counter(page) " / " counter(pages); font: 8pt FONT; color: #7a828b; } }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font: 10.5pt/1.55 FONT; color: #22272c; overflow-wrap: anywhere; }
header { border-bottom: 2.5pt solid var(--accent); padding-bottom: 6mm; margin-bottom: 8mm; }
h1 { font-size: 25pt; line-height: 1.15; font-weight: 650; letter-spacing: -.3pt; margin: 0; color: var(--accent); text-wrap: balance; }
.sub { font-size: 12.5pt; line-height: 1.4; color: #4d565f; margin: 2.5mm 0 0; }
.date { font-size: 9pt; color: #6b747d; margin: 3mm 0 0; }
h2, h3, h4 { line-height: 1.25; break-after: avoid; text-wrap: balance; }
h2 { font-size: 15.5pt; font-weight: 650; color: var(--accent); margin: 8.5mm 0 2.5mm; }
h3 { font-size: 12pt; font-weight: 650; margin: 6mm 0 1.5mm; }
h4 { font-size: 10.5pt; font-weight: 650; color: #4d565f; margin: 4.5mm 0 1mm; }
p { margin: 0 0 3mm; orphans: 3; widows: 3; }
ul, ol { margin: 0 0 3.5mm; padding-left: 6mm; }
li { margin: 0 0 1.2mm; padding-left: 1mm; break-inside: avoid; }
li::marker { color: var(--accent); font-weight: 600; }
li > ul, li > ol { margin: 1.2mm 0 0; }
li.task { list-style: none; margin-left: -5mm; }
li.task i { display: inline-block; width: 3.2mm; height: 3.2mm; border: 1pt solid var(--accent); border-radius: .6mm; margin-right: 2mm; vertical-align: -.4mm; }
li.task.done i { background: var(--accent); position: relative; }
li.task.done i::after { content: ""; position: absolute; left: .95mm; top: .3mm; width: .9mm; height: 1.7mm; border: solid #fff; border-width: 0 1.1pt 1.1pt 0; transform: rotate(45deg); }
a { color: var(--accent); text-underline-offset: 1.5pt; }
table { width: 100%; border-collapse: collapse; margin: 3.5mm 0 6mm; font-size: 9.5pt; line-height: 1.4; font-variant-numeric: tabular-nums; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th { background: var(--accent); color: #fff; font-weight: 600; text-align: left; padding: 2.2mm 3mm; }
td { padding: 2.1mm 3mm; border-bottom: .6pt solid #d9dee3; vertical-align: top; }
tbody tr:nth-child(even) td { background: #f5f7f9; }
tbody tr.total td { font-weight: 650; border-top: 1.2pt solid var(--accent); background: #fff; }
.r { text-align: right; } .c { text-align: center; }
blockquote { margin: 4mm 0 5mm; padding: 3.5mm 5mm; background: color-mix(in srgb, var(--accent) 7%, #fff); border-radius: 1.5mm; break-inside: avoid; }
blockquote > :last-child { margin-bottom: 0; }
code { font: .9em/1.4 Consolas, "SF Mono", Menlo, "DejaVu Sans Mono", monospace; background: #eef1f4; padding: .2mm 1mm; border-radius: .7mm; }
pre { background: #f3f5f7; border: .6pt solid #dde2e7; border-radius: 1.5mm; padding: 3.5mm 4mm; margin: 3mm 0 5mm; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 8.8pt; }
hr { border: 0; border-top: .6pt solid #cfd5da; margin: 7mm 0; }
figure { margin: 4mm 0 6mm; break-inside: avoid; text-align: center; }
figure img { max-width: 100%; max-height: 150mm; border-radius: 1mm; }
figcaption { font-size: 9pt; color: #5b646d; margin-top: 1.5mm; }
"""
FONT = '"Segoe UI", "Helvetica Neue", "Noto Sans", "Nirmala UI", "Noto Sans Devanagari", Arial, sans-serif'


def _inline(text: str) -> str:
    """Bold, italic, code and links; all else is plain text."""
    kept = []

    def keep(markup: str) -> str:
        kept.append(markup)
        return f"\x00{len(kept) - 1}\x00"
    text = re.sub(r"`([^`]+)`", lambda m: keep(f"<code>{html.escape(m[1])}</code>"), text.replace("\x00", ""))
    text = re.sub(r"\[([^\]]+)\]\(((?:https?://|mailto:)[^\s)]+)\)", lambda m: keep(f'<a href="{html.escape(m[2])}">{html.escape(m[1])}</a>'), text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # a link to anything else: only its words
    text = re.sub(r"\\([*_`#\[\]|~>.-])", lambda m: keep(html.escape(m[1])), text)
    text = html.escape(text)
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"<strong>\2</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])|(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)", lambda m: f"<em>{m[1] or m[2]}</em>", text)
    text = re.sub(r"~~(?=\S)(.+?)~~", r"<s>\1</s>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], text))


def _image(caption: str, path: str) -> str:
    """A picture from this computer, held in the page itself; its caption if it can't be read."""
    path = path.strip().strip('<>"')
    if sys.platform == "darwin" and path.startswith("file://"):
        path = unquote(path.removeprefix("file://"))  # the third slash is the start of the path
    f = Path(path.removeprefix("file:///")).expanduser()
    try:
        if f.suffix.lower() in IMAGES and f.stat().st_size <= MAX_IMAGE:
            data = base64.b64encode(f.read_bytes()).decode()
            return (f'<figure><img alt="{html.escape(caption)}" src="data:image/{IMAGES[f.suffix.lower()]};base64,{data}">'
                    + (f"<figcaption>{_inline(caption)}</figcaption>" if caption else "") + "</figure>")
    except (OSError, ValueError):
        pass
    return f"<p><em>{_inline(caption or 'Picture not found')}</em></p>"


def _cells(row: str) -> list:
    return [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", row.strip().removeprefix("|").removesuffix("|"))]


def _table(head: list, marks: list, rows: list) -> str:
    n = len(head)
    rows = [(r + [""] * n)[:n] for r in rows]
    plain = lambda c: re.sub(r"[*_`]", "", c)
    side = []
    for i in range(n):
        mark, filled = marks[i] if i < len(marks) else "", [plain(r[i]) for r in rows if r[i]]
        side.append("c" if mark.startswith(":") and mark.endswith(":") else
                    "r" if mark.endswith(":") or (filled and all(_NUMBER.match(c) for c in filled)) else "")
    cell = lambda tag, i, c: f"<{tag}{f' class={side[i]}' if side[i] else ''}>{_inline(c)}</{tag}>"
    body = "".join(f"<tr{' class=total' if len(rows) > 1 and r is rows[-1] and re.match(r'(grand |sub)?total', plain(r[0]), re.I) else ''}>"
                   + "".join(cell("td", i, c) for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f"<table><thead><tr>{''.join(cell('th', i, c) for i, c in enumerate(head))}</tr></thead><tbody>{body}</tbody></table>"


def _list(lines: list) -> str:
    """Items, each with the more indented ones below it as a list of its own."""
    out, i, tag, level = [], 0, "", len(_ITEM.match(lines[0])[1])
    while i < len(lines):
        m, i, more, below = _ITEM.match(lines[i]), i + 1, [], []
        while i < len(lines) and not ((n := _ITEM.match(lines[i])) and len(n[1]) <= level):
            (below if n or below else more).append(lines[i])
            i += 1
        if tag != (kind := "ol" if m[3] else "ul"):  # bullets right after numbers are a list of their own
            out.append((f"</{tag}>" if tag else "") + (f'<ol start="{int(m[3])}">' if m[3] and int(m[3]) != 1 else f"<{kind}>"))
            tag = kind
        text = " ".join([m[4], *(x.strip() for x in more)])
        task = re.match(r"\[([ xX])\]\s+(.*)", text)
        done = " done" if task and task[1] != " " else ""
        out.append(f'<li class="task{done}"><i></i>' if task else "<li>")
        out.append(_inline(task[2] if task else text) + (_list(below) if below else "") + "</li>")
    return "".join(out) + f"</{tag}>"


def body(text: str) -> str:
    lines, out, i = text.expandtabs(4).splitlines(), [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        if m := _FENCE.match(line):
            code = []
            while i < len(lines) and not lines[i].strip().startswith(m[1]):
                code.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(code))}</code></pre>")
        elif m := re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*$", line):
            level = min(max(len(m[1]), 2), 4)  # the title is the only h1
            out.append(f"<h{level}>{_inline(m[2])}</h{level}>")
        elif _RULE.match(line):
            out.append("<hr>")
        elif m := re.match(r"^\s*!\[([^\]]*)\]\((.+)\)\s*$", line):
            out.append(_image(m[1], m[2]))
        elif line.lstrip().startswith(">"):
            quote = [line]
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i])
                i += 1
            out.append("<blockquote>" + body("\n".join(re.sub(r"^\s*>\s?", "", q) for q in quote)) + "</blockquote>")
        elif "|" in line and i < len(lines) and re.match(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$", lines[i]) and "|" in lines[i]:
            marks, rows = _cells(lines[i]), []
            i += 1
            while i < len(lines) and "|" in lines[i]:
                rows.append(_cells(lines[i]))
                i += 1
            out.append(_table(_cells(line), marks, rows))
        elif _ITEM.match(line):
            items = [line]
            while i < len(lines) and (_ITEM.match(lines[i]) or lines[i].startswith("  ") and lines[i].strip()
                                      or not lines[i].strip() and i + 1 < len(lines) and _ITEM.match(lines[i + 1])):
                if lines[i].strip():
                    items.append(lines[i])
                i += 1
            out.append(_list(items))
        else:
            words = _inline(line.strip())
            while i < len(lines) and lines[i].strip() and not re.match(r"^\s*(#{1,6}\s|>|```|~~~|!\[)", lines[i]) \
                    and not _ITEM.match(lines[i]) and not _RULE.match(lines[i]):
                # a short line was ended on purpose (an address, a signature); a long one was only wrapped
                words += ("<br>" if len(lines[i - 1]) < 60 or lines[i - 1].endswith("  ") else " ") + _inline(lines[i].strip())
                i += 1
            out.append(f"<p>{words}</p>")
    return "".join(out)


def accent(color: str) -> str:
    """A colour's name or #rrggbb as #rrggbb; blue for anything else."""
    return COLORS.get(color.strip().lower()) or (color.strip() if re.fullmatch(r"#[0-9a-fA-F]{6}", color.strip()) else COLORS["blue"])


def page(title: str, text: str, subtitle: str = "", color: str = "") -> str:
    """The whole HTML page."""
    in_css = "".join(c for c in title if c.isprintable() and c not in '"\\<>')[:70]  # goes into a quoted CSS string
    css = CSS.replace("TITLE", in_css).replace("FONT", FONT)
    now = time.localtime()
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{html.escape(title)}</title>"
            "<meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:\">"
            f"<style>:root{{--accent:{accent(color)}}}{css}</style></head><body><header><h1>{_inline(title)}</h1>"
            + (f"<p class=sub>{_inline(subtitle)}</p>" if subtitle.strip() else "")
            + f"<p class=date>{now.tm_mday} {time.strftime('%B %Y', now)}</p></header>{body(text)}</body></html>")
