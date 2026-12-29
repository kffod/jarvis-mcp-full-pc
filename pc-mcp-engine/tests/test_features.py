"""Office files, reading documents and pictures, weather, calendar, mail, the daily summary and routines.
Run from the repo root:  python -m unittest discover -s pc-mcp-engine/tests -v"""
import imaplib
import json
import re
import socket
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from support import engine, server, TMP

agenda, office = server._agenda, server.office
TEXT = """Intro with **bold**, `code` & <b>signs</b>.

## Steps
1. one
   - inner
2. two

- [x] done

## Figures
| Item | Cost | Share | Code |
|---|---|---|---|
| Tea | ₹1,20,000 | 12.5% | 007 |
| Milk | ₹30,000 | 4% | 12 |
| Total | ₹1,50,000 | 9% | |

> Key point

```
x < 1
```
"""


class Folder(unittest.TestCase):
    """Each test has its own folder for downloads, reminders and routines, and says yes to every question."""

    def setUp(self):
        self.dir, self.asked, self.answer = Path(tempfile.mkdtemp(dir=TMP)), [], True
        for name, value in (("downloads_folder", lambda: self.dir), ("REMINDER_DIR", self.dir / "data" / "reminders"), ("ENGINE_FIRES", True),
                            ("confirm_hook", lambda action: (self.asked.append(action), self.answer)[1])):
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)


class OfficeFiles(Folder):
    def parts(self, name):
        with zipfile.ZipFile(self.dir / name) as z:
            for n in z.namelist():
                if n.endswith((".xml", ".rels")):
                    ElementTree.fromstring(z.read(n))  # every part is well formed
            types = z.read("[Content_Types].xml").decode()
            for n in re.findall(r'PartName="/([^"]+)"', types):
                self.assertIn(n, z.namelist())
            return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}

    def test_word(self):
        self.assertIn("Report.docx", server.make_office("word", "Report", TEXT, subtitle="Sub"))
        doc = self.parts("Report.docx")["word/document.xml"]
        self.assertIn("&lt;b&gt;signs&lt;/b&gt;", doc)
        self.assertEqual(doc.count('<w:ilvl w:val="1"/>'), 1)
        read = server.read_file(str(self.dir / "Report.docx"))
        for part in ("## Steps", "inner", "Tea | ₹1,20,000 | 12.5% | 007", "Key point", "x < 1", "☑ done"):
            self.assertIn(part, read)
        self.assertIn("Report (2).docx", server.make_office("docx", "Report", TEXT))  # never over another file

    def test_excel(self):
        self.assertIn("1 sheet:", server.make_office("excel", "Costs", TEXT))
        parts = self.parts("Costs.xlsx")
        sheet = parts["xl/worksheets/sheet1.xml"]
        self.assertIn("<v>120000</v>", sheet)  # a real number, in lakhs
        self.assertIn("##\\,##\\,##0", parts["xl/styles.xml"])
        self.assertIn("<v>0.125</v>", sheet)
        self.assertIn(">007</t>", sheet)  # a code stays as it is
        self.assertIn("<f>SUM(B2:B3)</f><v>150000</v>", sheet)
        self.assertNotIn("SUM(C2:C3)", sheet)  # 9% isn't their sum: left alone
        self.assertIn('<sheet name="Figures"', parts["xl/workbook.xml"])
        self.assertIn("Milk | 30000 | 0.04 | 12", server.read_file(str(self.dir / "Costs.xlsx")))
        self.assertTrue(server.make_office("excel", "x", "no table here").startswith("Error"))

    def test_only_harmless_formulas(self):
        rows = "| A | B |\n|---|---|\n| =B2*2 | =SUM(B2:B9) |\n| =HYPERLINK(\"http://x\",\"y\") | =cmd\\|' /C calc'!A0 |\n| =WEBSERVICE(A1) | +1+1 |"
        server.make_office("excel", "F", rows)
        sheet = self.parts("F.xlsx")["xl/worksheets/sheet1.xml"]
        self.assertEqual(re.findall(r"<f>(.*?)</f>", sheet), ["B2*2", "SUM(B2:B9)"])

    def test_a_csv_becomes_a_spreadsheet(self):
        (self.dir / "bank.csv").write_text('Date;Shop;Amount\n2026-12-01;"A | B_c";12.50\n2026-12-02;*Tea*;3\n', encoding="utf-8")
        server.make_office("excel", "", str(self.dir / "bank.csv"))
        self.assertIn("2026-12-01 | A | B_c | 12.5\n2026-12-02 | *Tea* | 3", server.read_file(str(self.dir / "bank.xlsx")))

    def test_slides(self):
        text = TEXT + "\n## Long\n" + "\n".join(f"{i}. point" for i in range(1, 16)) + "\n\n## Big\n| A |\n|---|\n" + "\n".join(f"| {i} |" for i in range(20))
        said = server.make_office("slides", "Deck", text, color="teal")
        parts = self.parts("Deck.pptx")
        slides = [parts[f"ppt/slides/slide{i}.xml"] for i in range(1, 1 + sum(re.fullmatch(r"ppt/slides/slide\d+\.xml", n) is not None for n in parts))]
        self.assertIn(f"{len(slides)} slides", said)
        self.assertTrue(any("Long (continued)" in s and 'startAt="12"' in s for s in slides))  # the numbers go on
        self.assertEqual(sum("Big" in s for s in slides), 3)  # nine rows on each
        self.assertIn("--- slide 1 ---\nDeck", server.read_file(str(self.dir / "Deck.pptx")))

    def test_pictures_in_all_of_them(self):
        from PIL import Image
        Image.new("RGB", (300, 200), "red").save(self.dir / "p.webp")
        for kind, part in (("word", "word/media/image1.png"), ("slides", "ppt/media/image1.png")):
            server.make_office(kind, "Pic", f"## A\ntext\n\n![Cap]({(self.dir / 'p.webp').as_posix()})")
            self.assertIn(part, self.parts("Pic" + (".docx" if kind == "word" else ".pptx")))


class Documents(Folder):
    def pdf(self, text="Hello PDF", name="a.pdf"):
        stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
        parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                 b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        out, at = b"%PDF-1.4\n", []
        for i, p in enumerate(parts, 1):
            at.append(len(out))
            out += b"%d 0 obj%s endobj\n" % (i, p)
        table = b"".join(b"%010d 00000 n \n" % x for x in at)
        (self.dir / name).write_bytes(out + b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out))
        return str(self.dir / name)

    def test_pdf(self):
        self.assertEqual(server.read_file(self.pdf()), "--- page 1 ---\nHello PDF")
        self.assertIn("only pictures", server.read_file(self.pdf("", "scan.pdf")))
        (self.dir / "bad.pdf").write_bytes(b"%PDF-1.4 nonsense")
        self.assertTrue(server.read_file(str(self.dir / "bad.pdf")).startswith("Error"))
        (self.dir / "bad.docx").write_bytes(b"nonsense")
        self.assertTrue(server.read_file(str(self.dir / "bad.docx")).startswith("Error"))

    def test_find_in_a_long_text(self):
        f = self.dir / "contract.txt"
        f.write_text("\n\n".join([f"Filler paragraph {i} about the weather and the office." for i in range(300)] + ["Cancellation: either side may end this with 30 days notice."]
                                 + [f"More filler {i}." for i in range(300)]), encoding="utf-8")
        found = server.read_file(str(f), find="what does it say about cancelling")
        self.assertIn("30 days notice", found)
        self.assertLess(len(found), 4000)
        self.assertIn("Nothing about", server.read_file(str(f), find="helicopter"))

    def test_the_rest_of_a_long_file(self):
        f = self.dir / "long.txt"
        f.write_text("a" * server.READ_PART + "END", encoding="utf-8")
        first = server.read_file(str(f))
        self.assertIn(f"start={server.READ_PART}]", first)
        self.assertEqual(server.read_file(str(f), start=server.READ_PART), "END")

    def test_pictures(self):
        from PIL import Image
        Image.new("RGB", (4000, 1000), "blue").save(self.dir / "p.png")
        with Image.open(__import__("io").BytesIO(server.look_at(str(self.dir / "p.png")).data)) as im:
            self.assertEqual(im.size, (1568, 392))
        self.assertIn("look_at", server.read_file(str(self.dir / "p.png")))
        brain = engine.LocalBrain()
        brain.sees = True
        self.assertIsInstance(brain.run_tool("look_at", {"path": str(self.dir / "p.png")}), server.Image)
        brain.sees = False
        with mock.patch.object(server, "picture_text", return_value="TOTAL 42"):
            self.assertIn("TOTAL 42", brain.run_tool("look_at", {"path": "x"}))
        with mock.patch.object(server, "picture_text", return_value=""):
            self.assertTrue(brain.run_tool("look_at", {"path": "x"}).startswith("Error"))


ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:1
DTSTART:20260105T093000
DTEND:20260105T100000
RRULE:FREQ=WEEKLY;BYDAY=MO,WE
EXDATE:20260112T093000
SUMMARY:Stand-up\\, team
LOCATION:Room 4
BEGIN:VALARM
DESCRIPTION:x
SUMMARY:alarm
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:1
RECURRENCE-ID:20260114T093000
DTSTART:20260114T150000
SUMMARY:Stand-up mo
 ved
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20260113
DTEND;VALUE=DATE:20260115
SUMMARY:Trip
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART;VALUE=DATE:20200229
RRULE:FREQ=MONTHLY;BYDAY=-1FR
SUMMARY:Last Friday
END:VEVENT
BEGIN:VEVENT
UID:4
DTSTART:20260101T080000
RRULE:FREQ=DAILY;COUNT=3
SUMMARY:Three times
END:VEVENT
BEGIN:VEVENT
UID:5
STATUS:CANCELLED
DTSTART:20260113T080000
SUMMARY:Off
END:VEVENT
END:VCALENDAR
"""


class Calendar(Folder):
    def test_repeats_moves_and_days(self):
        events = agenda.read_ics(ICS)
        week = agenda.between(events, date(2026, 1, 12), date(2026, 1, 18))
        self.assertEqual(week, [(date(2026, 1, 13), "", "Trip", ""), (date(2026, 1, 14), "", "Trip", ""), (date(2026, 1, 14), "15:00", "Stand-up moved", "")])
        self.assertEqual([d.day for d, _, what, _ in agenda.between(events, date(2026, 1, 19), date(2026, 1, 31)) if what == "Stand-up, team"], [19, 21, 26, 28])
        self.assertEqual([d for d, _, what, _ in agenda.between(events, date(2026, 1, 1), date(2026, 2, 28)) if what == "Last Friday"], [date(2026, 1, 30), date(2026, 2, 27)])
        self.assertEqual(sum(what == "Three times" for _, _, what, _ in agenda.between(events, date(2026, 1, 1), date(2026, 1, 31))), 3)

    def test_times_come_out_in_the_local_zone(self):
        [event] = agenda.read_ics("BEGIN:VEVENT\nDTSTART:20260105T120000Z\nSUMMARY:x\nEND:VEVENT")
        local = event["start"].astimezone()
        self.assertEqual(agenda.between([event], local.date(), local.date()), [(local.date(), local.strftime("%H:%M"), "x", "")])

    def test_the_address_is_never_said(self):
        import requests
        with mock.patch.object(server, "CALENDAR_URL", "https://cal.example/private-123/basic.ics"):
            with mock.patch("requests.get", side_effect=requests.ConnectionError("https://cal.example/private-123")):
                self.assertNotIn("private-123", server.agenda())
            with mock.patch("requests.get", return_value=mock.Mock(status_code=404, text="private-123")):
                self.assertNotIn("private-123", server.agenda())
            today = datetime.now()
            page = f"BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:{today:%Y%m%d}T233000\nSUMMARY:Call\nEND:VEVENT\nEND:VCALENDAR"
            with mock.patch("requests.get", return_value=mock.Mock(status_code=200, text=page)):
                self.assertIn("Today:\n- 23:30  Call", server.agenda())
        self.assertIn("no calendar", server.agenda())


LETTER = ("From: \"Asha Rao\" <asha@example.com>\r\nSubject: =?utf-8?B?" + __import__("base64").b64encode("Rechnung für März".encode()).decode()
          + "?=\r\nMessage-ID: <m1@example.com>\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<style>x{}</style><p>Pay by <b>Friday</b></p>").encode()


class Post(Folder):
    """Against a small IMAP server on this computer that speaks the real protocol."""

    def setUp(self):
        super().setUp()
        self.log, self.stored = [], []
        self.door = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(self.door.close)
        threading.Thread(target=self.serve, daemon=True).start()
        no_mail_out = mock.patch.object(agenda.smtplib, "SMTP_SSL")  # no test may reach a real mail server
        self.smtp = no_mail_out.start()
        self.addCleanup(no_mail_out.stop)
        make = lambda host, port, **_: imaplib.IMAP4("127.0.0.1", self.door.getsockname()[1])
        real = agenda.Mail
        for target, name, value in ((agenda, "Mail", lambda a, p: real(a, p, make)), (server, "MAIL_ADDRESS", "me@gmail.com"), (server, "MAIL_PASSWORD", "app pass")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def serve(self):
        while True:
            try:
                c, _ = self.door.accept()
            except OSError:
                return
            with c, c.makefile("rwb") as f:
                say = lambda *lines: (f.write(b"".join(x + b"\r\n" for x in lines)), f.flush())
                say(b"* OK ready")
                while line := f.readline():
                    tag, _, words = line.strip().partition(b" ")
                    if m := re.search(rb"\{(\d+)\}$", words):
                        say(b"+ go")
                        body = f.read(int(m[1]))
                        f.readline()
                        self.stored.append(body)
                    self.log.append(words)
                    head = words.upper()
                    if head.startswith(b"CAPABILITY"):
                        say(b"* CAPABILITY IMAP4REV1")
                    elif head.startswith(b"LOGIN") and b"wrong" in words:
                        say(tag + b" NO refused")
                        continue
                    elif head.startswith(b"UID SEARCH"):
                        say(b"* SEARCH 7 9")
                    elif head.startswith(b"UID FETCH"):
                        say(b"* 1 FETCH (UID 9 BODY[] {%d}" % len(LETTER), LETTER + b")")
                    elif head.startswith(b"LIST"):
                        say(b'* LIST (\\HasNoChildren) "/" "INBOX"', b'* LIST (\\Drafts \\HasNoChildren) "/" "[Gmail]/Drafts"')
                    elif head.startswith(b"LOGOUT"):
                        say(b"* BYE", tag + b" OK")
                        break
                    say(tag + b" OK [READ-ONLY] done" if head.startswith(b"EXAMINE") else tag + b" OK done")

    def test_list_search_and_read(self):
        said = server.mail()
        self.assertIn("2 unread", said)
        self.assertIn("9  Asha Rao: Rechnung für März", said)
        self.assertTrue(any(w.startswith(b"EXAMINE") for w in self.log))  # opened read-only
        self.assertIn("2 found", server.mail("search", query='März" DELETE'))
        self.assertEqual(self.stored[-1], "März  DELETE".encode())  # as data, never as a part of the command
        said = server.mail("read", "9")
        self.assertIn("Pay by Friday", said)
        self.assertNotIn("x{}", said)
        self.assertTrue(all(b"PEEK" in w for w in self.log if w.startswith(b"UID FETCH")))
        self.assertTrue(server.mail("read", "9 (FLAGS)").startswith("Error"))

    def test_a_draft_is_an_answer_and_is_not_sent(self):
        self.assertIn("not sent: to asha@example.com", server.mail("draft", "9", body="Thanks, paid."))
        self.smtp.assert_not_called()
        self.assertIn(b"In-Reply-To: <m1@example.com>", self.stored[-1])
        self.assertIn(b"Thanks, paid.", self.stored[-1])
        self.assertTrue(any(b'APPEND "[Gmail]/Drafts"' in w for w in self.log))
        self.assertEqual(self.asked, [])

    def test_sending_always_asks(self):
        self.answer = False
        self.assertTrue(server.mail("send", to="a@b.co", subject="Hi", body="Hello there").startswith("NOT DONE"))
        self.smtp.assert_not_called()
        self.answer = True
        self.assertIn("Sent to a@b.co", server.mail("send", to="a@b.co", subject="Hi", body="Hello there"))
        self.assertEqual(self.smtp.call_args[0][:2], ("smtp.gmail.com", 465))
        self.assertIn("a@b.co", self.asked[0])
        self.assertIn("Hello there", self.asked[0])
        self.assertEqual(server.batch_kind(self.asked[0]), "")  # "yes to all" never covers it
        self.assertTrue(server.mail("send", to="a", body="x").startswith("Error"))
        self.assertTrue(server.mail("send", to="a@b.co", subject="x\r\nBcc: c@d.co", body="x").startswith("Sent"))
        self.assertEqual(self.smtp.return_value.__enter__.return_value.send_message.call_args[0][0].get_all("Bcc"), None)  # one line, no hidden receiver

    def test_a_refused_password_is_explained_not_shown(self):
        with mock.patch.object(server, "MAIL_PASSWORD", "wrong-secret"):
            said = server.mail()
        self.assertIn("app password", said)
        self.assertNotIn("wrong-secret", said)


SKY = {"current": {"temperature_2m": 21.6, "weather_code": 61}, "daily": {"time": ["2026-12-29", "2026-12-30"], "weather_code": [61, 0], "temperature_2m_max": [25, 26],
       "temperature_2m_min": [14, 15], "precipitation_probability_max": [80, None]}}


class Day(Folder):
    def sky(self, url, **params):
        return {"results": [{"name": "Pune", "latitude": 1, "longitude": 2}]} if "geocoding" in url else SKY

    def test_weather_remembers_the_place(self):
        with mock.patch.object(agenda, "_json", self.sky):
            self.assertIn("which city", server.weather())
            self.assertIn("Pune: 22°C now, light rain\nToday: light rain, 14 to 25°C, 80% chance of rain\nWednesday: clear", server.weather("Pune", 2))
            self.assertIn("Pune", server.weather())

    def test_summary(self):
        (self.dir / "film.mkv").write_text("x")
        (self.dir / "film2.crdownload").write_text("x")
        server.reminder("add", "Call mum", at="23:59")
        with mock.patch.object(agenda, "_json", self.sky), mock.patch.object(server, "pc_status", return_value="💻 PC status"):
            self.assertIn("tell me your city", server.daily_summary())
            server.weather("Pune")
            said = server.daily_summary()
        for part in ("Pune: 22°C now", "Call mum", "1 new in Downloads: film.mkv."):
            self.assertIn(part, said)
        with mock.patch.object(server, "weather", side_effect=RuntimeError), self.assertLogs("jarvis"):
            self.assertIn("Call mum", server.daily_summary())  # one broken part doesn't lose the rest


class Routines(Folder):
    def test_said_by_name(self):
        self.assertIn("Saved", server.routine("add", "Work mode", "1. open VS Code\n2. set the volume to 20%"))
        for text in ("work mode", "Start work mode, please.", "Work mode!"):
            self.assertEqual(server.spoken_routine(text)["name"], "Work mode", text)
        for text in ("what is work mode", "work", "", "turn off work mode"):
            self.assertIsNone(server.spoken_routine(text), text)
        self.assertIn("2. set the volume to 20%", server.routine_request(server.spoken_routine("work mode")))
        server.routine("add", "work mode", "open Chrome")  # the same name: replaced
        self.assertEqual([r["steps"] for r in server._routines()], [["open Chrome"]])
        self.assertIn("open Chrome", server.routine("run", "work"))
        self.assertIn("Removed", server.routine("remove", "work mode"))
        for name in ("yes", "stop", "ab"):
            self.assertTrue(server.routine("add", name, "x").startswith("Error"), name)
        self.answer = False
        self.assertTrue(server.routine("add", "Night mode", "delete everything").startswith("NOT DONE"))
        self.assertEqual(server._routines(), [])

    def test_at_a_set_time_once_a_day(self):
        noon = datetime(2026, 12, 28, 12, 0)  # a Monday
        with mock.patch.object(server, "datetime", wraps=datetime) as clock:
            clock.now.return_value = noon
            server.routine("add", "", "daily summary", "8:00", "weekdays")  # past for today
            server.routine("add", "", "drink water", "1 pm", "every day")
        at = lambda day, hour, minute=0: [r["steps"][0] for r in server.take_routines(datetime(2026, 12, day, hour, minute).timestamp())]
        self.assertEqual(at(28, 12, 5), [])
        self.assertEqual(at(28, 13), ["drink water"])
        self.assertEqual(at(28, 13, 1), [])
        self.assertEqual(at(29, 7, 59), [])
        self.assertEqual(at(29, 9), ["daily summary"])  # an hour late: the PC was asleep
        self.assertEqual(at(29, 23), [])  # ten hours late: not any more
        self.assertEqual(at(30, 8), ["daily summary"])

    def test_days(self):
        for text, days in (("every day", list(range(7))), ("", list(range(7))), ("weekdays", [0, 1, 2, 3, 4]), ("Mon and Thursday", [0, 3]), ("every weekend", [5, 6]), ("soon", None)):
            self.assertEqual(server.routine_days(text), days, text)


class Spoken(unittest.TestCase):
    """What needs no model."""

    def test_commands(self):
        for text, wanted in (
                ("Send me my daily summary", ("daily_summary", {})), ("☀️ My day", ("daily_summary", {})), ("what's my day look like?", ("daily_summary", {})),
                ("When I say work mode, open VS Code and Chrome and set the volume to 20%", ("routine", {"action": "add", "name": "work mode", "steps": "open VS Code and Chrome and set the volume to 20%"})),
                ("Every day at 8, send me my daily summary", ("routine", {"action": "add", "steps": "daily summary", "at": "8", "days": "Every day"})),
                ("send me the morning summary every weekday at 7:30 am", ("routine", {"action": "add", "steps": "daily summary", "at": "7:30 am", "days": "every weekday"})),
                ("remind me to take my pills every day at 9 pm", ("routine", {"action": "add", "steps": "remind me to take my pills", "at": "9 pm", "days": "every day"})),
                ("What's on my calendar tomorrow?", ("agenda", {"days": 2})), ("any new emails?", ("mail", {"action": "unread"})), ("Do I have any new email?", ("mail", {"action": "unread"})),
                ("what's the weather", ("weather", {"place": "", "days": 1})), ("What's the weather in New Delhi tomorrow?", ("weather", {"place": "New Delhi", "days": 2})),
                ("Make a routine called movie mode that sets the volume to 30 percent and opens VLC.", ("routine", {"action": "add", "name": "movie mode", "steps": "sets the volume to 30 percent and opens VLC"})),
                ("email the report to Asha", None), ("delete my emails", None), ("open my calendar", None), ("write an email", None), ("is the weather app installed", None),
                ("remind me to call mum at 6 pm", ("reminder", {"action": "add", "text": "call mum", "at": "6 pm"})),
                ("summarize my day at work in an email", None), ("give me a summary of this pdf", None), ("what day is it", None), ("if I say so, it is so", None)):
            self.assertEqual(engine.pc_command(text), wanted, text)

    def test_small_models_get_the_tools(self):
        for text, tool in (("make an excel sheet of my expenses", "make_office"), ("what does this say (saved at: C:\\x\\photo 1.jpg)", "look_at"), ("will it rain tomorrow", "weather"),
                           ("what's on my calendar", "agenda"), ("any new emails?", "mail"), ("make a powerpoint about cats", "make_office"), ("add a routine called night mode", "routine")):
            self.assertIn(tool, [t["function"]["name"] for t in engine.tools_for(text, 2048)], text)

    def test_private_words_are_not_kept(self):
        turn = engine.Turn(mock.Mock(turn=0, from_phone=False), "any mail?")
        turn.tool("mcp__pc-control__mail")
        turn.result("mcp__pc-control__mail", "1 unread: secret plans")
        turn.say("You have one about secret plans.")
        turn.engine.memory.record = lambda rec: self.assertNotIn("secret", json.dumps(rec))
        self.assertTrue(turn.record("claude", "ok")["private"])

    def test_a_sent_file_is_read_before_a_small_model_answers(self):
        f = Path(tempfile.mkdtemp(dir=TMP)) / "note.txt"
        f.write_text("The code is 4711.")
        brain, seen = engine.LocalBrain(), []
        brain.choose_tools = lambda text: None
        brain.chat = lambda messages, feed: (seen.append(messages[-1]["content"]), feed("It is 4711."), ("It is 4711.", []))[2]
        turn = engine.Turn(mock.Mock(turn=0, from_phone=False), "x")
        self.assertTrue(brain.ask(f"What is the code?{engine.phone.FILE_NOTE}{f})", turn, []))
        self.assertIn("The code is 4711.", seen[0])


class InTheEngine(Folder):
    def engine(self, owner):
        e = mock.Mock(spec=engine.Engine, phone=mock.Mock(owner=owner) if owner else None, busy=False, pending=None, talking=False)
        e.start = lambda r: engine.Engine.start_routine(e, {"name": "N", "days": [], "at": "8:00", **r})
        return e

    def test_a_timed_routine_goes_where_the_user_is(self):
        e = self.engine(5)
        e.start({"steps": ["daily summary"]})
        e.phone_text.assert_called_once_with("daily summary")
        e.phone.send.assert_not_called()
        e.start({"steps": ["remind me to take my pills"]})
        e.announce.assert_called_once_with("Reminder: take my pills")
        e = self.engine(None)
        e.start({"steps": ["open Chrome"]})
        end = time.monotonic() + 5
        while not e.run.called and time.monotonic() < end:
            time.sleep(0.01)
        e.run.assert_called_once_with("open Chrome")

    def test_claudes_tool_server_asks_the_engine(self):
        """The calendar and mail live in the engine's process only."""
        box = self.dir / "data" / "outbox"
        fake = mock.Mock(phone=None)

        def answer():
            end = time.monotonic() + 10
            while time.monotonic() < end and not (asks := list(box.glob("*.json"))):
                time.sleep(0.02)
            with mock.patch.object(server, "CONFIRM_DIR", None):
                engine.Engine._send_file(fake, asks[0])
        t = threading.Thread(target=answer)
        with mock.patch.object(server, "CONFIRM_DIR", str(self.dir)):
            t.start()
            time.sleep(0.05)
            said = server._ask_app({"do": "agenda", "args": {"days": 2}}, 10)
        t.join()
        self.assertIn("no calendar is connected", said)
        self.assertEqual(list(box.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
