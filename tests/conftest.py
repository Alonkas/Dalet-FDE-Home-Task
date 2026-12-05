"""Shared test data: what Claude should return for each November unit.

Values were read by hand from the images (not the text layers), so the fake stands in for
a correct model. Tests then check the code around the model: splitting, cross-checks,
review.csv, HITL routing and Phase 3. The live model is checked separately (PRD Phase 2)."""
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "data"
INBOX = DATA / "דואר נכנס - נובמבר 2026"
EMPLOYER = 'חברת הדוגמה בע"מ'


def order(case, name, debtor_id, amount, doc_date, deadline, case_type="ביצוע שטר", **extra):
    doc = {"doc_type": "order", "case_number": case, "debtor_name": name, "debtor_id": debtor_id,
           "creditor": "זוכה", "case_type": case_type, "debt_amount": amount, "debt_amount_words_text": None,
           "monthly_alimony": None, "doc_date": doc_date, "received_stamp_date": None,
           "reply_deadline": deadline, "is_resend": False, "is_handwritten": False, "addressee": EMPLOYER,
           "has_signature_or_stamp": False, "has_registrar_signoff": True,
           "bureau_address": "לשכת ההוצאה לפועל (תרגיל)", "confidence": 0.95, "warnings": []}
    doc.update(extra)
    return doc


def other(doc_type, name=None, case=None, doc_date=None, **extra):
    doc = order(case, name, None, None, doc_date, None)
    doc.update(doc_type=doc_type, case_type=None, creditor=None, **extra)
    return doc


FAKE = {
    ("doc03112026.pdf", 1): [order("447102-08-26", "נועה חדד", "063154143", "15300.00", "04.11.2026", "04.12.2026")],
    ("scan_20261102_0931.pdf", 1): [order("501234-06-25", "אבי שמואלי", "019883357", "38450.00", "02.11.2026", "02.12.2026")],
    ("scan_20261105_1412.pdf", 1): [order("290316-04-26", "יוסי בן דוד", "077264060", "7840.00", "05.11.2026", "07.12.2026",
                                          case_type="תביעה על סכום קצוב")],
    ("scan_20261108_1004.pdf", 1): [order("073355-10-24", "רון אזולאי", "049828885", "24000.00", "08.11.2026", "08.12.2026",
                                          case_type="מזונות", monthly_alimony="3000.00")],
    ("scan_20261109_0850.pdf", 1): [order("158640-07-26", "אלון פרידמן", "089806916", "21900.00", "09.11.2026", "09.12.2026",
                                          case_type="פסק דין כספי")],
    ("scan_20261112_1127.pdf", 1): [order("702581-09-26", "תומר גבאי", "014217504", "29300.00", "12.11.2026", "14.12.2026")],
    ("scan_20261116_0915.pdf", 1): [order("501234-06-25", "אבי שמואלי", "019883357", "38450.00", "16.11.2026", "02.12.2026",
                                          is_resend=True)],
    ("scan_20261118_1540.pdf", 1): [other("cancellation", "גלית רוזן", "204417-03-26", "18.11.2026", debtor_id="097155322")],
    # image says 4,200; the PDF text layer says 42,000
    ("scan_20261119_1010.pdf", 1): [order("733190-11-26", "נדב אשכנזי", "026531916", "4200.00", "19.11.2026", "21.12.2026")],
    ("scan_20261123_1033.pdf", 1): [order("845113-11-26", "עומר נחום", "015277349", "1150.00", "23.11.2026", "23.12.2026",
                                          case_type="חוב ארנונה")],
    ("scan_20261125_0912.pdf", 1): [other("general_notice", doc_date="25.11.2026")],
    # digits 1,980; words "אלף שמונה מאות ותשעים" = 1,890
    ("scan_20261126_1345.pdf", 1): [order("655902-10-26", "עידו שחר", "031396925", "1980.00", "26.11.2026", "28.12.2026", case_type="תביעה על סכום קצוב",
                                          debt_amount_words_text="אלף שמונה מאות ותשעים")],
    ("scan_20261127_0905.pdf", 1): [order("771035-11-26", "קרן לוי", "010697897", "14300.00", "26.11.2026", "28.12.2026",
                                          case_type="פסק דין כספי")],
    ("scan_20261127_0905.pdf", 2): [order("771036-11-26", "רחל וקנין", "077809070", "6900.00", "26.11.2026", "28.12.2026",
                                          case_type="תביעה על סכום קצוב")],
    ("scan_20261130_1121.pdf", 1): [order("790412-11-26", "שני דהן", "033277107", "9750.00", "29.11.2026", "30.12.2026",
                                          case_type="ביצוע פסק דין")],
    # typed fax: the original (and its signature) is at reception -> is_signed unknown
    ("FW פקס מההוצאה לפועל.txt", 1): [order("381209-05-26", "שירה כהן טל", "086253740", "12640", "09.11.2026", "10.12.2026",
                                             case_type="שטר", has_signature_or_stamp=None, has_registrar_signoff=None)],
    ("IMG_4471.png", 1): [order("612077-02-26", "מיכל אהרוני", "040627674", "62000.00", "03.11.2026", "03.12.2026",
                                case_type="פסק דין כספי")],
    ("IMG_4502.png", 1): [order("266904-10-26", "סאמר חורי", "027603136", "9450.00", "17.11.2026", "17.12.2026",
                                case_type="תביעה על סכום קצוב")],
    ("IMG_4533.png", 1): [order("804417-11-26", "הילה ברק", "096527075", None, "25.11.2026", "28.12.2026",
                                case_type="פסק דין כספי", received_stamp_date="26.11.2026", confidence=0.5,
                                warnings=["חותמת 'קבלתי' מכסה את סכום החוב (נראה רק ...,650.00)"])],
    ("IMG_8671.JPG", 1): [other("internal_note", "דוד פרץ", doc_date="19.11.2026",
                                is_handwritten=True, warnings=["פתק בכתב יד: העובד טוען ששילם את החוב"])],
}


def fake_extract(unit, hint=None):
    return FAKE[(unit["source_file"], unit["page"])]


@pytest.fixture
def extracted(tmp_path):
    """Run Phase 2 on the real November inbox with the fake model. Returns (out_dir, records)."""
    from src.extract import run_extract
    return tmp_path, run_extract(INBOX, tmp_path, extract_fn=fake_extract)


@pytest.fixture
def routing(extracted):
    """Ronit approves every readable row; the fax gets is_signed=true after she checks the original."""
    from src.common import load_csv
    from src.extract import load_review, read_review, write_review
    from src.rules import classify

    out, _ = extracted
    rows = read_review(out / "review.csv")
    for row in rows:
        if row["doc_type"] != "unreadable":
            row.update(status="approved", reviewed_by="רונית")
        if row["source_file"].startswith("FW"):
            row.update(status="corrected", is_signed="true")
    write_review(rows, out / "review.csv")
    approved = load_review(out / "review.csv")["approved"]
    summary = load_csv(DATA / "ריכוז צווים 24-11-2026.csv")
    return classify(approved, load_csv(DATA / "עיקולים_פעילים.csv"), summary, load_csv(DATA / "עובדים.csv"))
