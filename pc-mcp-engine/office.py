"""Word, Excel and PowerPoint files from the same Markdown as make_pdf, and the text of documents. Office files are zipped XML, so
no package is needed to write them. PDFs are read with pypdf (BSD licence), a wheel next to this file that Python imports as it is."""
import base64
import io
import json
import re
import subprocess
import sys
import time
import zipfile
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import pdf

READS = (".pdf", ".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm")
MAX_PART = 60_000_000  # bytes of one unpacked part: a small zip can hold a huge one
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPE = "application/vnd.openxmlformats-officedocument."
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
EMU = 914400  # per inch


def esc(text: str) -> str:
    """Text as XML: also without the control characters XML can't hold."""
    return escape(re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text), {'"': "&quot;"})


# ---------------- the Markdown as blocks ----------------
class _Blocks(HTMLParser):
    """pdf.body()'s HTML as a flat list of blocks. A run is (text, styles, link)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.runs, self.styles, self.link = [], None, [], ""
        self.lists, self.quote, self.count, self.table, self.row, self.side, self.item = [], 0, 0, None, None, "", None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("h2", "h3", "h4", "p", "figcaption", "pre"):
            self.runs = []
        elif tag in ("ul", "ol"):
            self._end_item()
            self.count += 1
            self.lists.append({"n": self.count, "ordered": tag == "ol", "start": int(a.get("start") or 1)})
        elif tag == "li":
            self.runs = []
            self.item = {"k": "li", "depth": len(self.lists) - 1, **self.lists[-1], "task": "done" in a["class"] if "task" in a.get("class", "") else None}
        elif tag == "blockquote":
            self.quote += 1
        elif tag == "table":
            self.table = {"k": "table", "rows": [], "total": False}
        elif tag == "tr":
            self.row = []
            self.table["total"] = a.get("class") == "total"
        elif tag in ("td", "th"):
            self.runs, self.side = [], a.get("class", "")
        elif tag == "img":
            self.out.append({"k": "img", "data": base64.b64decode(a["src"].partition(",")[2]), "alt": a.get("alt", ""), "runs": []})
        elif tag == "br":
            self.handle_data("\n")
        elif tag == "hr":
            self.out.append({"k": "hr"})
        elif tag == "a":
            self.link = a.get("href", "")
        elif tag in ("strong", "em", "s", "code"):
            self.styles.append(tag)

    def _end_item(self):
        if self.item:
            self.out.append({**self.item, "runs": self.runs or []})
            self.item = self.runs = None

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4"):
            self.out.append({"k": "h", "level": int(tag[1]) - 1, "runs": self.runs})
        elif tag == "p":
            self.out.append({"k": "quote" if self.quote else "p", "runs": self.runs})
        elif tag == "pre":
            self.out.append({"k": "pre", "runs": self.runs})
        elif tag == "figcaption":
            self.out[-1]["runs"] = self.runs
        elif tag == "li":
            self._end_item()
        elif tag in ("ul", "ol"):
            self.lists.pop()
        elif tag == "blockquote":
            self.quote -= 1
        elif tag in ("td", "th"):
            self.row.append((self.runs, self.side))
        elif tag == "tr":
            self.table["rows"].append(self.row)
        elif tag == "table":
            self.out.append(self.table)
        elif tag == "a":
            self.link = ""
        elif tag in ("strong", "em", "s", "code"):
            self.styles.remove(tag)

    def handle_data(self, data):
        if self.runs is not None:
            self.runs.append((data, frozenset(self.styles), self.link))


def blocks(text: str) -> list:
    p = _Blocks()
    p.feed(pdf.body(text))
    p.close()
    return p.out


def plain(runs: list) -> str:
    return "".join(r[0] for r in runs)


def _picture(data: bytes) -> tuple:
    """(PNG or JPEG bytes, extension, width, height): the kinds every Office version shows."""
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    if im.format not in ("PNG", "JPEG"):
        out = io.BytesIO()
        im.convert("RGBA").save(out, "PNG")
        data = out.getvalue()
    return data, "jpeg" if im.format == "JPEG" else "png", *im.size


def _rels(items: list) -> str:
    """items: (id, type, target, external?)"""
    return (_HEAD + f'<Relationships xmlns="{_REL}">' + "".join(
        f'<Relationship Id="{i}" Type="{_R}/{kind}" Target="{esc(target)}"{" TargetMode=" + chr(34) + "External" + chr(34) if ext else ""}/>'
        for i, kind, target, ext in items) + "</Relationships>")


def _pack(target: Path, main: str, main_type: str, title: str, parts: dict, types: dict):
    """Write the file. parts: {name: text or bytes}; types: {name: content type}."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    core = (_HEAD + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{esc(title)}</dc:title><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')
    listed = {main: main_type, **types, "docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml"}
    kinds = (_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
             'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
             '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
             + "".join(f'<Override PartName="/{n}" ContentType="{t}"/>' for n, t in listed.items()) + "</Types>")
    top = _rels([("rId1", "officeDocument", main, False)]).replace("</Relationships>", '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/'
                 'package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as z:  # x: never over another file
        for name, data in {"[Content_Types].xml": kinds, "_rels/.rels": top, "docProps/core.xml": core, **parts}.items():
            z.writestr(name, data)


# ---------------- Word ----------------
def _word_styles(accent: str) -> str:
    def style(sid, name, ppr="", rpr="", based="Normal", kind="paragraph"):
        return (f'<w:style w:type="{kind}" w:styleId="{sid}"{" w:default=" + chr(34) + "1" + chr(34) if sid == "Normal" else ""}><w:name w:val="{name}"/>'
                + (f'<w:basedOn w:val="{based}"/>' if based and sid != "Normal" else "") + "<w:qFormat/>"
                + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "") + (f"<w:rPr>{rpr}</w:rPr>" if rpr else "") + "</w:style>")

    def head(n, size, before, color):
        return style(f"Heading{n}", f"heading {n}", f'<w:keepNext/><w:keepLines/><w:spacing w:before="{before}" w:after="80" w:line="264" w:lineRule="auto"/><w:outlineLvl w:val="{n - 1}"/>',
                     f'<w:b/><w:bCs/><w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    return (_HEAD + f'<w:styles xmlns:w="{_W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Nirmala UI"/>'
            '<w:color w:val="22272C"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
            '<w:spacing w:after="140" w:line="283" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            + style("Normal", "Normal")
            + style("Title", "Title", '<w:spacing w:after="60" w:line="240" w:lineRule="auto"/>', f'<w:b/><w:bCs/><w:color w:val="{accent}"/><w:sz w:val="52"/><w:szCs w:val="52"/>')
            + style("Subtitle", "Subtitle", '<w:spacing w:after="80"/>', '<w:color w:val="4D565F"/><w:sz w:val="26"/><w:szCs w:val="26"/>')
            + style("Date", "Date", f'<w:pBdr><w:bottom w:val="single" w:sz="18" w:space="10" w:color="{accent}"/></w:pBdr><w:spacing w:after="320"/>',
                    '<w:color w:val="6B747D"/><w:sz w:val="18"/><w:szCs w:val="18"/>')
            + head(1, 32, 360, accent) + head(2, 26, 260, "22272C") + head(3, 22, 200, "4D565F")
            + style("ListParagraph", "List Paragraph", '<w:spacing w:after="60"/>')
            + style("Quote", "Quote", f'<w:pBdr><w:left w:val="single" w:sz="24" w:space="10" w:color="{accent}"/></w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="F0F3F6"/>'
                    '<w:spacing w:before="120" w:after="180"/><w:ind w:left="240" w:right="120"/>')
            + style("Code", "Code", '<w:shd w:val="clear" w:color="auto" w:fill="F3F5F7"/><w:spacing w:before="80" w:after="180" w:line="252" w:lineRule="auto"/><w:ind w:left="120" w:right="120"/>',
                    '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:sz w:val="18"/><w:szCs w:val="18"/>')
            + style("Caption", "caption", '<w:spacing w:before="40" w:after="240"/><w:jc w:val="center"/>', '<w:color w:val="5B646D"/><w:sz w:val="18"/><w:szCs w:val="18"/>')
            + style("Cell", "Table Text", '<w:spacing w:before="50" w:after="50" w:line="252" w:lineRule="auto"/>', '<w:sz w:val="20"/><w:szCs w:val="20"/>')
            + "</w:styles>")


def _word_lists(lists: dict) -> str:
    """lists: {number of the list: its first number, 0 for bullets}."""
    level = lambda i, fmt, text, font="": (f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/>'
                                           f'<w:pPr><w:ind w:left="{400 + 360 * i}" w:hanging="340"/></w:pPr>{font}</w:lvl>')
    bullets = "".join(level(i, "bullet", "•◦▪"[i % 3], '<w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/></w:rPr>') for i in range(9))
    numbers = "".join(level(i, ("decimal", "lowerLetter", "lowerRoman")[i % 3], f"%{i + 1}.") for i in range(9))
    return (_HEAD + f'<w:numbering xmlns:w="{_W}"><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{bullets}</w:abstractNum>'
            f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{numbers}</w:abstractNum>'
            + "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="{1 if start else 0}"/>' + "".join(
                f'<w:lvlOverride w:ilvl="{i}"><w:startOverride w:val="{start}"/></w:lvlOverride>' for i in range(9) if start) + "</w:num>"
                for n, start in lists.items()) + "</w:numbering>")


def word(target: Path, title: str, text: str, subtitle: str = "", color: str = ""):
    accent, rels, parts, lists, out = pdf.accent(color)[1:], [], {}, {}, []

    def runs(items, extra=""):
        made = []
        for words, styles, link in items:
            pr = ('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>' if "code" in styles else "") + ("<w:b/><w:bCs/>" if "strong" in styles else "") + (
                "<w:i/><w:iCs/>" if "em" in styles else "") + ("<w:strike/>" if "s" in styles else "") + (f'<w:color w:val="{accent}"/><w:u w:val="single"/>' if link else "") + extra
            lines = "<w:br/>".join(f'<w:t xml:space="preserve">{esc(x)}</w:t>' for x in words.split("\n"))
            run = f"<w:r>{f'<w:rPr>{pr}</w:rPr>' if pr else ''}{lines}</w:r>"
            if link:
                rels.append((f"rId{len(rels) + 10}", "hyperlink", link, True))
                run = f'<w:hyperlink r:id="{rels[-1][0]}">{run}</w:hyperlink>'
            made.append(run)
        return "".join(made)

    def par(style, inner, ppr=""):
        return f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{ppr}</w:pPr>{inner}</w:p>'

    def table(b):
        n, wide = len(b["rows"][0]), 9750
        need = [min(46, max(5, *(max(len(x) for x in plain(r[i][0]).split("\n")) for r in b["rows"]))) for i in range(n)]
        width = [round(wide * w / sum(need)) for w in need]
        rows = ""
        for y, r in enumerate(b["rows"]):
            last = b["total"] and y == len(b["rows"]) - 1
            fill = accent if not y else "F5F7F9" if y % 2 == 0 and not last else ""
            cells = "".join(
                f'<w:tc><w:tcPr><w:tcW w:w="{width[i]}" w:type="dxa"/>' + (f'<w:tcBorders><w:top w:val="single" w:sz="10" w:color="{accent}"/></w:tcBorders>' if last else "")
                + (f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else "") + "</w:tcPr>"
                + par("Cell", runs([(t, s | {"strong"}, k) for t, s, k in c] if last or not y else c, '<w:color w:val="FFFFFF"/>' if not y else ""),
                      f'<w:jc w:val="{ {"r": "right", "c": "center"}[side]}"/>' if side else "") + "</w:tc>" for i, (c, side) in enumerate(r))
            rows += f"<w:tr><w:trPr><w:cantSplit/>{'<w:tblHeader/>' if not y else ''}</w:trPr>{cells}</w:tr>"
        return (f'<w:tbl><w:tblPr><w:tblW w:w="{wide}" w:type="dxa"/><w:tblBorders><w:bottom w:val="single" w:sz="4" w:color="D9DEE3"/><w:insideH w:val="single" w:sz="4" w:color="D9DEE3"/></w:tblBorders>'
                '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="120" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tblCellMar></w:tblPr>'
                f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{w}{chr(34)}/>" for w in width)}</w:tblGrid>{rows}</w:tbl>' + '<w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>')

    def picture(b):
        data, ext, w, h = _picture(b["data"])
        n = len(parts) + 1
        parts[f"word/media/image{n}.{ext}"] = data
        rels.append((f"rId{len(rels) + 10}", "image", f"media/image{n}.{ext}", False))
        scale = min(6.7 * EMU / w, 5.8 * EMU / h, EMU / 96 * 1.5)
        cx, cy = int(w * scale), int(h * scale)
        return par("Normal", f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Picture {n}" descr="{esc(b["alt"])}"/>'
                   f'<a:graphic xmlns:a="{_A}"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                   f'<pic:nvPicPr><pic:cNvPr id="{n}" name="Picture {n}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rels[-1][0]}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                   f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>',
                   '<w:keepNext/><w:jc w:val="center"/>' if b["runs"] else '<w:jc w:val="center"/>') + (par("Caption", runs(b["runs"])) if b["runs"] else "")

    for b in blocks(text):
        k = b["k"]
        if k == "h":
            out.append(par(f"Heading{b['level']}", runs(b["runs"])))
        elif k == "li":
            if b["task"] is None:
                lists[b["n"]] = b["start"] if b["ordered"] else 0
                out.append(par("ListParagraph", runs(b["runs"]), f'<w:numPr><w:ilvl w:val="{min(b["depth"], 8)}"/><w:numId w:val="{b["n"]}"/></w:numPr>'))
            else:
                out.append(par("ListParagraph", runs([("☑ " if b["task"] else "☐ ", frozenset(), ""), *b["runs"]]), f'<w:ind w:left="{400 + 360 * b["depth"]}" w:hanging="340"/>'))
        elif k == "table":
            out.append(table(b))
        elif k == "img":
            out.append(picture(b))
        elif k == "hr":
            out.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="CFD5DA"/></w:pBdr></w:pPr></w:p>')
        else:
            out.append(par({"quote": "Quote", "pre": "Code"}.get(k, "Normal"), runs([(t, s - {"code"}, ln) for t, s, ln in b["runs"]] if k == "pre" else b["runs"])))
    now = time.localtime()
    head = par("Title", runs([(title, frozenset(), "")])) + (par("Subtitle", runs([(subtitle, frozenset(), "")])) if subtitle.strip() else "") + par(
        "Date", runs([(f"{now.tm_mday} {time.strftime('%B %Y', now)}", frozenset(), "")]))
    field = lambda name: f'<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> {name} </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
    small = '<w:rPr><w:color w:val="7A828B"/><w:sz w:val="16"/></w:rPr>'
    foot = f'<w:r><w:t xml:space="preserve">{esc(title[:80])}</w:t></w:r><w:r><w:tab/></w:r>{field("PAGE")}<w:r><w:t xml:space="preserve"> / </w:t></w:r>{field("NUMPAGES")}'.replace("<w:r>", f"<w:r>{small}")
    ns = f'xmlns:w="{_W}" xmlns:r="{_R}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
    parts |= {
        "word/document.xml": _HEAD + f'<w:document {ns}><w:body>{head}{"".join(out)}<w:sectPr><w:footerReference w:type="default" r:id="rId3"/><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1077" w:bottom="1134" w:left="1077" w:header="600" w:footer="560" w:gutter="0"/></w:sectPr></w:body></w:document>',
        "word/styles.xml": _word_styles(accent), "word/numbering.xml": _word_lists(lists),
        "word/footer1.xml": _HEAD + f'<w:ftr {ns}><w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="9750"/></w:tabs></w:pPr>{foot}</w:p></w:ftr>',
        "word/_rels/document.xml.rels": _rels([("rId1", "styles", "styles.xml", False), ("rId2", "numbering", "numbering.xml", False), ("rId3", "footer", "footer1.xml", False), *rels])}
    kind = _TYPE + "wordprocessingml."
    _pack(target, "word/document.xml", kind + "document.main+xml", title, parts,
          {"word/styles.xml": kind + "styles+xml", "word/numbering.xml": kind + "numbering+xml", "word/footer1.xml": kind + "footer+xml"})


# ---------------- Excel ----------------
_MONEY = re.compile(r"^(-?)\s*([$€£₹¥]|Rs\.?)?\s*(-?)\s*(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d+)?\s*(%?)$")
_FORMULA = re.compile(r"^=(?:(?:SUM|AVERAGE|MIN|MAX|COUNT|COUNTA|ROUND|ABS|IF|PRODUCT|MEDIAN)(?=\()|\$?[A-Z]{1,2}\$?\d{1,6}|[\d.,:+\-*/()%<>= ])+$")  # no other
# function, sheet or program: the words may come from a web page or someone's CSV
_EPOCH = date(1899, 12, 30)


def cell_value(text: str) -> tuple:
    """(number, Excel's format for it) or (None, "") for words. Codes such as 007 and long numbers stay words."""
    text = text.strip()
    if m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", text):
        try:
            return (date(int(m[1]), int(m[2]), int(m[3])) - _EPOCH).days, "dd mmm yyyy"
        except ValueError:
            return None, ""
    m = _MONEY.match(text)
    if not m or (m[4][0] == "0" and len(m[4]) > 1) or len(m[4].replace(",", "")) > 15 or (len(m[4]) > 9 and "," not in m[4] and not m[2]):
        return None, ""
    n = float(m[4].replace(",", "") + (m[5] or "")) * (-1 if m[1] or m[3] else 1)
    places = "." + "0" * (len(m[5]) - 1) if m[5] else ""
    if m[6]:
        return round(n / 100, 12), f"0{places}%"
    unit = f'"{m[2]}"' if m[2] else ""
    if unit in ('"₹"', '"Rs"', '"Rs."') or re.search(r"\d,\d\d,", m[4]):  # lakh and crore
        return n, f"[>=10000000]{unit}##\\,##\\,##\\,##0{places};[>=100000]{unit}##\\,##\\,##0{places};{unit}##,##0{places}"
    return n, f"{unit}#,##0{places}" if unit or "," in m[4] else f"0{places}" if places else "0"


def _column(i: int) -> str:
    return (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26)


def excel(target: Path, title: str, tables: list, color: str = ""):
    """tables: [(sheet name, table block)]."""
    accent, formats, styles, parts, names = pdf.accent(color)[1:], [], [(0, 0, 0, 0, "")], {}, []

    def style(fmt="", font=0, fill=0, border=1, side=""):
        if fmt and fmt not in formats:
            formats.append(fmt)
        key = (164 + formats.index(fmt) if fmt else 0, font, fill, border, side)
        if key not in styles:
            styles.append(key)
        return styles.index(key)

    for number, (name, b) in enumerate(tables, 1):
        name = re.sub(r"[\[\]:*?/\\]", " ", name).strip(" '")[:31] or f"Sheet{number}"
        while name.lower() in {x.lower() for x in names}:
            name = f"{name[:27]} {number}"
        names.append(name)
        grid = [[plain(c[0]).strip() for c in r] for r in b["rows"]]
        n, total, rows = len(grid[0]), b["total"], []
        columns = [[cell_value(r[i]) for r in grid[1:]] for i in range(n)]
        for y, r in enumerate(grid):
            cells, last = [], total and y == len(grid) - 1
            for i, words in enumerate(r):
                at, (value, fmt), side = f"{_column(i)}{y + 1}", cell_value(words) if y else (None, ""), {"r": "right", "c": "center"}.get(b["rows"][y][i][1], "")
                look = (style("", 1, 2, 0, side) if not y else style(fmt, 2, 0, 2, side) if last else style(fmt, 0, 3 if y % 2 == 0 else 0, 1, side))
                above = [v for v, _ in columns[i][:-1]] if last else []
                if last and value is not None and above and None not in above and abs(sum(above) - value) < 1e-6 * max(1, abs(value)):
                    cells.append(f'<c r="{at}" s="{look}"><f>SUM({_column(i)}2:{_column(i)}{y})</f><v>{value:.15g}</v></c>')  # stays right when a figure changes
                elif y and _FORMULA.match(words) and len(words) > 1:
                    cells.append(f'<c r="{at}" s="{look}"><f>{esc(words[1:])}</f></c>')
                elif value is not None:
                    cells.append(f'<c r="{at}" s="{look}"><v>{value:.15g}</v></c>')
                else:
                    cells.append(f'<c r="{at}" s="{look}" t="inlineStr"><is><t xml:space="preserve">{esc(words[:32000])}</t></is></c>')
            rows.append(f'<row r="{y + 1}"{" ht=" + chr(34) + "21" + chr(34) + " customHeight=" + chr(34) + "1" + chr(34) if not y else ""}>{"".join(cells)}</row>')
        width = [min(60, max(9, *(max(map(len, r[i].split("\n"))) for r in grid)) + 3.5) for i in range(n)]
        end = len(grid) - (1 if total else 0)
        parts[f"xl/worksheets/sheet{number}.xml"] = (
            _HEAD + f'<worksheet xmlns="{_S}"><sheetPr><tabColor rgb="FF{accent}"/><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView showGridLines="0" workbookViewId="0"{" tabSelected=" + chr(34) + "1" + chr(34) if number == 1 else ""}>'
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="17" customHeight="1"/><cols>'
            + "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(width, 1)) + f"</cols><sheetData>{''.join(rows)}</sheetData>"
            + (f'<autoFilter ref="A1:{_column(n - 1)}{end}"/>' if end > 1 else "") + '<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/>'
            '<pageSetup paperSize="9" fitToHeight="0" orientation="landscape"/></worksheet>')
    font = lambda extra="", c="FF22272C": f'<font>{extra}<sz val="11"/><color rgb="{c}"/><name val="Calibri"/></font>'
    fill = lambda c: f'<fill><patternFill patternType="solid"><fgColor rgb="FF{c}"/><bgColor indexed="64"/></patternFill></fill>'
    border = lambda top, bottom: f"<border><left/><right/>{top or '<top/>'}{bottom or '<bottom/>'}<diagonal/></border>"
    line = '<bottom style="thin"><color rgb="FFD9DEE3"/></bottom>'
    parts["xl/styles.xml"] = (
        _HEAD + f'<styleSheet xmlns="{_S}">' + (f'<numFmts count="{len(formats)}">' + "".join(f'<numFmt numFmtId="{164 + i}" formatCode="{esc(f)}"/>' for i, f in enumerate(formats)) + "</numFmts>" if formats else "")
        + f'<fonts count="3">{font()}{font("<b/>", "FFFFFFFF")}{font("<b/>")}</fonts><fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>{fill(accent)}{fill("F5F7F9")}</fills>'
        + f'<borders count="3">{border("", "")}{border("", line)}{border(f"<top style={chr(34)}medium{chr(34)}><color rgb={chr(34)}FF{accent}{chr(34)}/></top>", line)}</borders>'
        + '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' + f'<cellXfs count="{len(styles)}">' + "".join(
            f'<xf numFmtId="{f}" fontId="{o}" fillId="{i}" borderId="{d}" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"{f" horizontal={chr(34)}{a}{chr(34)}" if a else ""}/></xf>'
            for f, o, i, d, a in styles) + "</cellXfs></styleSheet>")
    parts["xl/workbook.xml"] = (_HEAD + f'<workbook xmlns="{_S}" xmlns:r="{_R}"><sheets>' + "".join(f'<sheet name="{esc(x)}" sheetId="{i}" r:id="rId{i}"/>' for i, x in enumerate(names, 1))
                                + '</sheets><calcPr calcId="0" fullCalcOnLoad="1"/></workbook>')
    parts["xl/_rels/workbook.xml.rels"] = _rels([*((f"rId{i}", "worksheet", f"worksheets/sheet{i}.xml", False) for i in range(1, len(names) + 1)), (f"rId{len(names) + 1}", "styles", "styles.xml", False)])
    kind = _TYPE + "spreadsheetml."
    _pack(target, "xl/workbook.xml", kind + "sheet.main+xml", title, parts,
          {"xl/styles.xml": kind + "styles+xml", **{f"xl/worksheets/sheet{i}.xml": kind + "worksheet+xml" for i in range(1, len(names) + 1)}})


# ---------------- PowerPoint ----------------
_WIDE, _HIGH, _EDGE = 12192000, 6858000, 640000  # a 16:9 slide and its margin
_TOP, _ROOM = 1500000, 4650000  # where the content starts, and its height
NO_TOP = '<a:lnT w="0"><a:noFill/></a:lnT>'
LINES = 11  # of 20 pt text on a slide


def _need(b: dict, chars: int) -> int:
    """About how many lines a block takes."""
    return sum(max(1, -(-len(x) // chars)) for x in plain(b["runs"]).split("\n"))


def _slides(title: str, items: list) -> list:
    """[{title, text blocks, show: a table or picture}]: a new slide at each heading, and when one is full."""
    out, name = [], title

    def new(again=False):
        out.append({"title": name + (" (continued)" if again else ""), "text": [], "show": None, "lines": 0})
    for b in items:
        if b["k"] == "h" and b["level"] == 1 or b["k"] == "hr":
            if b["k"] == "h":
                name = plain(b["runs"])
                new()
            continue
        if not out:
            new()
        if b["k"] == "table":
            head, rows = b["rows"][0], b["rows"][1:]
            for i in range(0, max(1, len(rows)), 9):
                if out[-1]["show"] or out[-1]["lines"] > 4:
                    new(True)
                fits = 9 if not out[-1]["lines"] else 9 - out[-1]["lines"]
                part = rows[i:i + 9]
                if len(part) > fits:
                    new(True)
                out[-1]["show"] = {**b, "rows": [head, *part], "total": b["total"] and i + 9 >= len(rows)}
        elif b["k"] == "img":
            if out[-1]["show"]:
                new(True)
            out[-1]["show"] = b
        else:
            need = _need(b, 78)
            if out[-1]["lines"] and out[-1]["lines"] + need > LINES or out[-1]["show"] and out[-1]["show"]["k"] == "table":
                new(True)
            out[-1]["text"].append(b)
            out[-1]["lines"] += need
    return [s for i, s in enumerate(out) if s["text"] or s["show"] or i + 1 == len(out) or not s["title"].startswith(out[i + 1]["title"])]


def slides(target: Path, title: str, text: str, subtitle: str = "", color: str = "") -> int:
    """Write the presentation; returns the number of slides."""
    accent, parts, types, media = pdf.accent(color)[1:], {}, {}, 0
    ns = f'xmlns:a="{_A}" xmlns:r="{_R}" xmlns:p="{_P}"'
    tree = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    solid = lambda c: f'<a:solidFill><a:srgbClr val="{c}"/></a:solidFill>'
    place = lambda x, y, w, h, tag="a": f'<{tag}:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/></{tag}:xfrm>'

    def runs(items, links, size=0, ink="", bold=False):
        made = []
        for words, styles, link in items:
            click = ""
            if link:
                links.append((f"rId{len(links) + 10}", "hyperlink", link, True))
                click = f'<a:hlinkClick r:id="{links[-1][0]}"/>'
            attrs = 'lang="en-US"' + (f' sz="{size}"' if size else "") + (' b="1"' if bold or "strong" in styles else "") + (' i="1"' if "em" in styles else "") + (' strike="sngStrike"' if "s" in styles else "")
            pr = f"<a:rPr {attrs}>{solid(ink) if ink else ''}{'<a:latin typeface=' + chr(34) + 'Consolas' + chr(34) + '/>' if 'code' in styles else ''}{click}</a:rPr>"
            made.append("<a:br/>".join(f"<a:r>{pr}<a:t>{esc(x)}</a:t></a:r>" for x in words.split("\n")))
        return "".join(made) or '<a:endParaRPr lang="en-US"/>'

    def shape(n, name, ph, where, paragraphs, body='<a:normAutofit/>', anchor=""):
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{name}"/><p:cNvSpPr>{"<a:spLocks noGrp=" + chr(34) + "1" + chr(34) + "/>" if ph else ""}</p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr>{where}</p:spPr>'
                f'<p:txBody><a:bodyPr{f" anchor={chr(34)}{anchor}{chr(34)}" if anchor else ""}>{body}</a:bodyPr><a:lstStyle/>{paragraphs}</p:txBody></p:sp>')

    def paragraph(b, links):
        k = b["k"]
        if k == "li":
            pad = 285750 + 342900 * b["depth"]
            mark = "<a:buNone/>" if b["task"] is not None else '<a:buFont typeface="Arial"/><a:buChar char="•"/>'
            if b["ordered"] and b["task"] is None:
                mark = f'<a:buFont typeface="+mj-lt"/><a:buAutoNum type="arabicPeriod" startAt="{b["at"]}"/>'
            items = b["runs"] if b["task"] is None else [("☑ " if b["task"] else "☐ ", frozenset(), ""), *b["runs"]]
            return f'<a:p><a:pPr marL="{pad}" lvl="{min(b["depth"], 8)}" indent="-285750"><a:spcBef><a:spcPts val="700"/></a:spcBef><a:buClr><a:srgbClr val="{accent}"/></a:buClr>{mark}</a:pPr>{runs(items, links, 1800 if b["depth"] else 0)}</a:p>'
        look = {"h": {"ink": accent, "bold": True}, "quote": {"ink": accent}, "pre": {"size": 1400}}.get(k, {})
        return f'<a:p><a:pPr marL="0" indent="0"><a:spcBef><a:spcPts val="{1200 if k == "h" else 800}"/></a:spcBef><a:buNone/></a:pPr>{runs(b["runs"], links, **look)}</a:p>'

    def table(b, y, room):
        rows, n, wide = b["rows"], len(b["rows"][0]), _WIDE - 2 * _EDGE
        need = [min(40, max(6, *(len(plain(r[i][0])) for r in rows))) for i in range(n)]
        width = [int(wide * w / sum(need)) for w in need]
        high, size, out = min(480000, room // len(rows)), 1600 if len(rows) < 8 and n < 6 else 1300, ""
        edge = lambda c, w, s="lnB": f'<a:{s} w="{w}">{solid(c)}</a:{s}>'
        align = {"r": ' algn="r"', "c": ' algn="ctr"', "": ""}
        for i, r in enumerate(rows):
            last = b["total"] and i == len(rows) - 1
            out += f'<a:tr h="{high}">' + "".join(
                f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:pPr{align[side]}/>{runs(c, [], size, "FFFFFF" if not i else "22272C", last or not i)}</a:p></a:txBody>'
                f'<a:tcPr anchor="ctr"><a:lnL w="0"><a:noFill/></a:lnL><a:lnR w="0"><a:noFill/></a:lnR>{edge(accent, 19050, "lnT") if last else NO_TOP}{edge(accent, 19050) if b["total"] and i == len(rows) - 2 else edge("D9DEE3", 9525)}{solid(accent if not i else "F5F7F9" if i % 2 == 0 and not last else "FFFFFF")}</a:tcPr></a:tc>'
                for c, side in r) + "</a:tr>"
        return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="4" name="Table"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>{place(_EDGE, y, wide, high * len(rows), "p")}'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr firstRow="1"/><a:tblGrid>{"".join(f"<a:gridCol w={chr(34)}{w}{chr(34)}/>" for w in width)}</a:tblGrid>{out}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')

    now = time.localtime()
    under = " · ".join(filter(None, (subtitle.strip(), f"{now.tm_mday} {time.strftime('%B %Y', now)}")))
    cover = (shape(2, "Title", '<p:ph type="ctrTitle"/>', place(_EDGE * 1.4, 1900000, _WIDE - 2.8 * _EDGE, 1900000), f"<a:p>{runs([(title, frozenset(), '')], [], 4400, 'FFFFFF', True)}</a:p>", anchor="b")
             + shape(3, "Subtitle", '<p:ph type="subTitle" idx="1"/>', place(_EDGE * 1.4, 3950000, _WIDE - 2.8 * _EDGE, 900000), f'<a:p><a:pPr marL="0" indent="0"><a:buNone/></a:pPr>{runs([(under, frozenset(), "")], [], 2000, "FFFFFF")}</a:p>'))
    made = [(f"<p:bg><p:bgPr>{solid(accent)}<a:effectLst/></p:bgPr></p:bg>", cover, [], 2)]
    count = {}
    for number, s in enumerate(_slides(title, blocks(text)), 2):
        links, show, wide, inside = [], s["show"], _WIDE - 2 * _EDGE, ""
        side = show and show["k"] == "img" and s["text"]
        inside += shape(2, "Title", '<p:ph type="title"/>', "", f"<a:p>{runs([(s['title'], frozenset(), '')], [])}</a:p>")
        used = min(_ROOM, 420000 * s["lines"] + 200000) if show and show["k"] == "table" and s["text"] else 0
        if s["text"]:
            first = {}  # each list's first number on this slide: it may have begun on the one before
            for b in s["text"]:
                if b["k"] == "li":
                    count[b["n"]] = count.get(b["n"], b["start"] - 1) + 1
                    b["at"] = first.setdefault(b["n"], count[b["n"]])
            inside += shape(3, "Text", '<p:ph type="body" idx="1"/>', place(_EDGE, _TOP, wide * .5 if side else wide, used or _ROOM), "".join(paragraph(b, links) for b in s["text"]))
        if show and show["k"] == "table":
            inside += table(show, _TOP + used + (100000 if used else 60000), _ROOM - used)
        elif show:
            data, ext, w, h = _picture(show["data"])
            media += 1
            parts[f"ppt/media/image{media}.{ext}"] = data
            links.append((f"rId{len(links) + 10}", "image", f"../media/image{media}.{ext}", False))
            x, room = (_EDGE + wide * .53, wide * .47) if side else (_EDGE, wide)
            tall = _ROOM - (400000 if show["runs"] else 0)
            scale = min(room / w, tall / h)
            cx, cy = w * scale, h * scale
            inside += (f'<p:pic><p:nvPicPr><p:cNvPr id="5" name="Picture" descr="{esc(show["alt"])}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{links[-1][0]}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                       f'<p:spPr>{place(x + (room - cx) / 2, _TOP + 60000, cx, cy)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
            if show["runs"]:
                inside += shape(6, "Caption", "", place(x, _TOP + 120000 + cy, room, 340000) + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>', f'<a:p><a:pPr algn="ctr"/>{runs(show["runs"], links, 1200, "5B646D")}</a:p>')
        inside += shape(7, "Slide number", '<p:ph type="sldNum" sz="quarter" idx="12"/>', "", f'<a:p><a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="en-US"/><a:t>{number}</a:t></a:fld></a:p>', "")
        made.append(("", inside, links, 1))
    for i, (background, inside, links, layout) in enumerate(made, 1):
        parts[f"ppt/slides/slide{i}.xml"] = _HEAD + f"<p:sld {ns}><p:cSld>{background}<p:spTree>{tree}{inside}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
        parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = _rels([("rId1", "slideLayout", f"../slideLayouts/slideLayout{layout}.xml", False), *links])
        types[f"ppt/slides/slide{i}.xml"] = _TYPE + "presentationml.slide+xml"
    empty = '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    title_at, body_at, number_at = place(_EDGE, 480000, _WIDE - 2 * _EDGE, 860000), place(_EDGE, _TOP, _WIDE - 2 * _EDGE, _ROOM), place(_WIDE - _EDGE - 1200000, 6330000, 1200000, 300000)
    base = (shape(2, "Title", '<p:ph type="title"/>', title_at + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>', empty, anchor="b") + shape(3, "Text", '<p:ph type="body" idx="1"/>', body_at + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>', empty)
            + shape(7, "Slide number", '<p:ph type="sldNum" sz="quarter" idx="12"/>', number_at + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>', empty, "").replace(
                "<a:lstStyle/>", f'<a:lstStyle><a:lvl1pPr algn="r"><a:defRPr sz="1100">{solid("7A828B")}</a:defRPr></a:lvl1pPr></a:lstStyle>'))
    levels = lambda size, extra="": "".join(f'<a:lvl{i}pPr marL="{342900 * (i - 1)}" indent="0" algn="l"><a:lnSpc><a:spcPct val="{95000 if extra else 105000}"/></a:lnSpc><a:buNone/><a:defRPr sz="{size}"{extra}>{solid(accent if extra else "22272C")}<a:latin typeface="+mn-lt"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{i}pPr>' for i in range(1, 10))
    scheme = {"dk1": "22272C", "lt1": "FFFFFF", "dk2": "4D565F", "lt2": "F0F3F6", "accent1": accent, "accent2": "2A6041", "accent3": "9A4D12", "accent4": "54407A", "accent5": "17605F", "accent6": "8F2D2D", "hlink": accent, "folHlink": "54407A"}
    fills = solid("FFFFFF").replace('srgbClr val="FFFFFF"', 'schemeClr val="phClr"') * 3
    parts["ppt/theme/theme1.xml"] = (
        _HEAD + f'<a:theme xmlns:a="{_A}" name="Jarvis"><a:themeElements><a:clrScheme name="Jarvis">' + "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in scheme.items())
        + '</a:clrScheme><a:fontScheme name="Jarvis"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface="Nirmala UI"/></a:majorFont><a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface="Nirmala UI"/></a:minorFont></a:fontScheme>'
        f'<a:fmtScheme name="Jarvis"><a:fillStyleLst>{fills}</a:fillStyleLst><a:lnStyleLst>{f"<a:ln w={chr(34)}9525{chr(34)}>{fills[:len(fills) // 3]}</a:ln>" * 3}</a:lnStyleLst><a:effectStyleLst>{"<a:effectStyle><a:effectLst/></a:effectStyle>" * 3}</a:effectStyleLst><a:bgFillStyleLst>{fills}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')
    parts["ppt/slideMasters/slideMaster1.xml"] = (
        _HEAD + f'<p:sldMaster {ns}><p:cSld><p:bg><p:bgPr>{solid("FFFFFF")}<a:effectLst/></p:bgPr></p:bg><p:spTree>{tree}{base}</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        f'<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/><p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle>{levels(3000, " b=" + chr(34) + "1" + chr(34))}</p:titleStyle><p:bodyStyle>{levels(2000)}</p:bodyStyle><p:otherStyle/></p:txStyles></p:sldMaster>')
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml", False), ("rId2", "slideLayout", "../slideLayouts/slideLayout2.xml", False), ("rId3", "theme", "../theme/theme1.xml", False)])
    for i, (kind, name, inside) in enumerate((("obj", "Title and content", re.sub(r"<p:spPr>.*?</p:spPr>", "<p:spPr/>", base)), ("title", "Title slide", re.sub(r'(<p:ph type=")title("/>)', r"\1ctrTitle\2", re.sub(r'type="body"', 'type="subTitle"', base)))), 1):
        parts[f"ppt/slideLayouts/slideLayout{i}.xml"] = _HEAD + f'<p:sldLayout {ns} type="{kind}"><p:cSld name="{name}"><p:spTree>{tree}{inside}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
        parts[f"ppt/slideLayouts/_rels/slideLayout{i}.xml.rels"] = _rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml", False)])
        types[f"ppt/slideLayouts/slideLayout{i}.xml"] = _TYPE + "presentationml.slideLayout+xml"
    parts["ppt/presentation.xml"] = (
        _HEAD + f'<p:presentation {ns}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>' + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, len(made) + 1))
        + f'</p:sldIdLst><p:sldSz cx="{_WIDE}" cy="{_HIGH}"/><p:notesSz cx="{_HIGH}" cy="9144000"/></p:presentation>')
    parts["ppt/_rels/presentation.xml.rels"] = _rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml", False), *((f"rId{i + 1}", "slide", f"slides/slide{i}.xml", False) for i in range(1, len(made) + 1)),
                                                      (f"rId{len(made) + 2}", "theme", "theme/theme1.xml", False)])
    _pack(target, "ppt/presentation.xml", _TYPE + "presentationml.presentation.main+xml", title, parts, {
        "ppt/slideMasters/slideMaster1.xml": _TYPE + "presentationml.slideMaster+xml", "ppt/theme/theme1.xml": _TYPE + "theme+xml", **types})
    return len(made)


# ---------------- reading ----------------
def _part(z: zipfile.ZipFile, name: str):
    if z.getinfo(name).file_size > MAX_PART:
        raise ValueError("the file is too big to read")
    data = z.read(name)
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:  # Office never writes these
        raise ValueError("the file is damaged")
    return ElementTree.fromstring(data)


def _read_word(z) -> str:
    w, out = f"{{{_W}}}", []

    def words(p):
        return "".join(e.text or "" if e.tag == w + "t" else "\t" if e.tag == w + "tab" else "\n" if e.tag == w + "br" else "" for e in p.iter())

    def walk(parent):
        for e in parent:
            if e.tag == w + "p":
                style = e.find(f"{w}pPr/{w}pStyle")
                level = re.fullmatch(r"Heading(\d)", style.get(w + "val", "")) if style is not None else None
                if text := words(e).strip():
                    out.append("#" * (int(level[1]) + 1) + " " + text if level else text)
            elif e.tag == w + "tbl":
                out.extend(" | ".join(" ".join(words(p).strip() for p in c.iter(w + "p")) for c in r.iter(w + "tc")) for r in e.iter(w + "tr"))
            elif e.tag in (w + "sdt", w + "sdtContent"):
                walk(e)
    walk(_part(z, "word/document.xml").find(w + "body"))
    return "\n".join(out)


def _read_slides(z) -> str:
    a, out = f"{{{_A}}}", []
    names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
    for i, name in enumerate(names, 1):
        lines = ["".join(t.text or "" for t in p.iter(a + "t")).strip() for p in _part(z, name).iter(a + "p")]
        out.append(f"--- slide {i} ---\n" + "\n".join(filter(None, lines)))
    return "\n".join(out)


def _read_excel(z) -> str:
    s, names, out = f"{{{_S}}}", z.namelist(), []
    shared = ["".join(t.text or "" for t in si.iter(s + "t")) for si in _part(z, "xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in names else []
    dates = set()
    if "xl/styles.xml" in names:
        styles = _part(z, "xl/styles.xml")
        own = {f.get("numFmtId"): f.get("formatCode", "") for f in styles.iter(s + "numFmt")}
        for i, xf in enumerate(styles.find(s + "cellXfs") or ()):
            fmt = xf.get("numFmtId", "0")
            if 14 <= int(fmt) <= 22 or re.search(r"[dy]", re.sub(r'"[^"]*"|\[[^\]]*\]', "", own.get(fmt, "")), re.I):
                dates.add(str(i))
    targets = {r.get("Id"): r.get("Target", "") for r in _part(z, "xl/_rels/workbook.xml.rels")}
    for sheet in _part(z, "xl/workbook.xml").iter(s + "sheet"):
        path = targets.get(sheet.get(f"{{{_R}}}id"), "").lstrip("/")
        path = path if path.startswith("xl/") else "xl/" + path
        if path not in names:
            continue  # a chart sheet
        out.append(f"--- sheet {sheet.get('name')} ---")
        for row in _part(z, path).iter(s + "row"):
            cells = {}
            for i, c in enumerate(row.iter(s + "c")):
                letters, value = re.match(r"[A-Z]*", c.get("r", ""))[0], c.findtext(s + "v") or ""
                column = i
                if letters:
                    column = 0
                    for ch in letters:
                        column = column * 26 + ord(ch) - 64
                    column -= 1
                if c.get("t") == "s" and value:
                    value = shared[int(value)]
                elif c.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in c.iter(s + "t"))
                elif c.get("t") is None and value and c.get("s") in dates:
                    try:
                        value = str(datetime(1899, 12, 30) + timedelta(days=float(value)))[:16].removesuffix(" 00:00")
                    except (ValueError, OverflowError):
                        pass
                if value:
                    cells[column] = value
            if cells:
                out.append(" | ".join(cells.get(i, "") for i in range(min(max(cells) + 1, 200))))
    return "\n".join(out)


def _read_pdf(path: Path) -> str:
    sys.path.insert(0, str(next(Path(__file__).parent.glob("pypdf-*.whl"))))
    import pypdf
    reader = pypdf.PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("the PDF is locked with a password")
    return "\n".join(f"--- page {i} ---\n{p.extract_text().strip()}" for i, p in enumerate(reader.pages, 1))


def read(path: Path, seconds: float = 90) -> str:
    """The text of a document. PDFs are read by a process of their own: a damaged or hostile one can take for ever."""
    if path.suffix.lower() == ".pdf":
        try:
            p = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(path)], capture_output=True, timeout=seconds, stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            said = json.loads(p.stdout.decode("utf-8").splitlines()[-1])
        except subprocess.TimeoutExpired:
            raise ValueError("the PDF took too long to read") from None
        except (ValueError, IndexError):
            raise ValueError("the PDF could not be read") from None
        if "error" in said:
            raise ValueError(said["error"])
        if not re.sub(r"--- page \d+ ---|\s", "", said["text"]):
            raise ValueError("the PDF holds only pictures (a scan), no text")
        return said["text"]
    try:
        with zipfile.ZipFile(path) as z:
            return {"d": _read_word, "x": _read_excel, "p": _read_slides}[path.suffix.lower()[1]](z)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError, IndexError) as e:
        raise ValueError("the file is damaged or locked with a password") from e


if __name__ == "__main__":
    try:
        answer = {"text": _read_pdf(Path(sys.argv[1]))}
    except ValueError as e:
        answer = {"error": str(e)[:200]}
    except Exception as e:  # pypdf raises many kinds
        answer = {"error": f"the PDF could not be read ({type(e).__name__})"}
    sys.stdout.buffer.write(json.dumps(answer).encode() + b"\n")
