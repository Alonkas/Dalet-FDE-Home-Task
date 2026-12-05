"""Phase 6 checks (PRD §9): email drafts, exceptions report, run summary."""
from datetime import date

import pytest

from src.cli import main
from src.outputs import timing

WARNING = "חושב לפי טבלה מ-03-2024 – לא מאושר לשימוש"
VALID = ["612077-02-26", "447102-08-26", "501234-06-25", "290316-04-26", "266904-10-26",
         "845113-11-26", "771035-11-26", "771036-11-26", "790412-11-26"]
NOT_EMPLOYED = ["158640-07-26", "381209-05-26"]


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    """Same approval as the routing fixture, then `process` on 03.12.2026."""
    from src.extract import read_review, run_extract, write_review
    from tests.conftest import INBOX, fake_extract

    out = tmp_path_factory.mktemp("out")
    run_extract(INBOX, out, extract_fn=fake_extract)
    rows = read_review(out / "review.csv")
    for row in rows:
        if row["doc_type"] != "unreadable":
            row.update(status="approved", reviewed_by="רונית")
        if row["source_file"].startswith("FW"):
            row.update(status="corrected", is_signed="true")
        if row["source_file"] == "IMG_4533.png":
            row.update(status="unclear", note="הסכום מוסתר בחותמת")
    write_review(rows, out / "review.csv")
    assert main(["process", "--out", str(out), "--today", "2026-12-03"]) == 0
    return out


def read(path):
    return path.read_text(encoding="utf-8")


def test_drafts_for_valid_and_not_employed_only(out):
    names = sorted(p.stem for p in (out / "emails").glob("*.md"))
    assert names == sorted(VALID + NOT_EMPLOYED)
    for none in ("073355-10-24", "702581-09-26", "733190-11-26", "655902-10-26", "804417-11-26"):
        assert none not in names                                           # alimony + exceptions


def test_draft_content(out):
    michal = read(out / "emails" / "612077-02-26.md")
    for text in ("612077-02-26", "מיכל אהרוני", "040627674", "6,524", "12/2026", "03.12.2026", "דחוף"):
        assert text in michal
    shira = read(out / "emails" / "381209-05-26.md")
    assert "31.08.2026" in shira and "אינו/ה מועסק/ת" in shira
    noa = read(out / "emails" / "447102-08-26.md")
    assert "מועסק, ניכוי 0" in noa
    samer = read(out / "emails" / "266904-10-26.md")
    assert "שכר יומי – הסכום ישתנה מחודש לחודש" in samer


def test_every_draft_has_creditor_bureau_and_warning(out):
    for p in (out / "emails").glob("*.md"):
        text = read(p)
        assert WARNING in text, p.name
        assert "| הזוכה | – |" not in text, p.name
        assert "**אל:** לשכת" in text, p.name


def test_overdue_and_urgent():
    today = date(2026, 12, 3)  # Thursday
    assert timing(date(2026, 12, 2), today) == "באיחור"                # Avi Shmueli
    assert timing(date(2026, 12, 3), today) == "דחוף"                  # Michal Aharoni
    assert timing(date(2026, 12, 8), today) == ""                      # Sun 6, Mon 7, Tue 8 = 3 work days
    assert timing(date(2026, 12, 30), today, urgent=True) == "דחוף"    # resend


def test_exceptions_report(out):
    text = read(out / "exceptions.md")
    assert WARNING in text
    for must in ("scan_20261120_1458.pdf", "scan_20261124_1602.pdf", "הילה ברק", "BR-04", "תומר גבאי",
                 "נדב אשכנזי", "עידו שחר", "BR-13", "330951-01-26", "845113-11-26",   # awaiting_bureau
                 "918204", "918377", "919012",                                          # summary pending
                 "BR-20", "IMG_8671.JPG"):                                              # handwritten note
        assert must in text, must
    assert "501234-06-25" not in text  # Avi is valid: in the drafts, not in the exceptions report
    deadlines = [line.split("|")[2].strip() for line in text.splitlines() if line.startswith("| ") and line[2].isdigit()]
    dated = [date(*map(int, reversed(d.split(".")))) for d in deadlines if d != "–"]
    assert dated == sorted(dated)


def test_all_open_questions_in_report(out):
    text = read(out / "exceptions.md")
    checks = {
        1: "מה הסיסמה ל-scan_20261120_1458.pdf", 2: "scan_20261124_1602.pdf ריק. יש מקור",
        3: "הסכום מוסתר בחותמת", 4: "עידו שחר: מה סכום החוב הנכון", 5: "לפנות ללשכה",
        6: "ליאת מזרחי: הנטו 128000 נכון", 7: "מה המצב המשפחתי של יעל שגיא",
        8: "גרוש/ה עם ילדים", 9: "עוצרים, או ממשיכים עד הודעת ביטול", 10: "לפני או אחרי ניכוי_בחודש_האחרון",
        11: "עובד יומי", 12: "כבר משלם מזונות", 13: "גם צו מזונות וגם צו רגיל", 14: "רשם ההוצאה לפועל",
        15: "כתובת הלשכה", 16: "הודעת ביטול בלי חתימה",
    }
    missing = {n: t for n, t in checks.items() if t not in text}
    assert not missing


def test_summary(out):
    text = read(out / "summary.md")
    assert WARNING in text
    for must in ("| צווים תקינים (ניכוי חושב) | 9 |", "| לא מועסקים | 2 |", "| טיוטות מייל | 11 |",
                 "ממתין לאישור הלשכה"):
        assert must in text, must
    # 6524+0+6737+437+3837+1150+5637+1567+4615 new + 2100 David (Galit closed, Itai 0)
    assert "| סכום ניכויים חודשי כולל | 32,604 ₪ |" in text
    rows = [line for line in text.split("## טיוטות")[1].split("##")[0].splitlines() if line[2:3].isdigit()]
    assert rows[0].startswith("| 02.12.2026 | באיחור | 501234-06-25")    # sorted by deadline, Avi first
    assert rows[1].startswith("| 03.12.2026 | דחוף | 612077-02-26")      # Michal


def test_net_with_comma_does_not_crash():
    """עובדים.csv saved from Excel can hold '9,200'. Raw Decimal() crashed the report mid-write."""
    from decimal import Decimal
    from src.outputs import exception_rows
    from src.rules import parse_net
    assert parse_net("9,200") == Decimal(9200)
    assert parse_net("abc") is None and parse_net("") is None and parse_net("128000") is None
    emp = {"מספר_עובד": "1", "שם_מלא": "א", "תעודת_זהות": "1", "מצב_משפחתי": "רווק", "מספר_ילדים": "0",
           "סוג_שכר": "חודשי", "שכר_נטו_חודש_אחרון": "9,200", "סיום_עבודה": ""}
    rows = exception_rows({"exceptions": [], "summary_pending": []}, {"exceptions": []}, [emp], date(2026, 12, 3))
    assert rows == []
    bad = exception_rows({"exceptions": [], "summary_pending": []}, {"exceptions": []},
                         [{**emp, "שכר_נטו_חודש_אחרון": "abc"}], date(2026, 12, 3))
    assert "נטו לא סביר" in bad[0]["problem"]
