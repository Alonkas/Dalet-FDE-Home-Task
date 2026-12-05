"""Phase 3 checks (PRD §9): classification and dedupe on the November fixture."""
from datetime import date
from decimal import Decimal

import pytest

from src.cli import main
from src.extract import read_review, write_review
from src.rules import classify
from tests.conftest import EMPLOYER


def cases(entries):
    return [e["record"]["case_number"] for e in entries]


def test_duplicate_handled_once_and_urgent(routing):
    avi = [o for o in routing["orders"] if o["record"]["case_number"] == "501234-06-25"]
    assert len(avi) == 1 and avi[0]["urgent"]
    assert avi[0]["record"]["source_file"] == "scan_20261102_0931.pdf"  # first copy kept
    assert cases(routing["duplicates"]) == ["501234-06-25"]


def test_cancellation_closes_case(routing):
    galit, = routing["cancellations"]
    assert galit["record"]["case_number"] == "204417-03-26"
    assert galit["status"] == "closed" and galit["deduction"] == 0


def test_handwritten_note_goes_to_ronit(routing):
    """BR-20: the name in a handwritten note is not used. The note is an exception, not linked."""
    assert routing["notes"] == []
    exc, = [e for e in routing["exceptions"] if e["rule"] == "BR-20"]
    assert exc["record"]["source_file"] == "IMG_8671.JPG" and "השם שנקרא: דוד פרץ" in exc["reason"]
    # the 2,100 deduction of case 118830-09-25 is untouched: not cancelled, not an order
    assert "118830-09-25" not in cases(routing["cancellations"]) + cases(routing["orders"])


def test_typed_note_documented_only():
    """BR-06 still holds for a typed note: documented, no exception."""
    rec = {"doc_type": "internal_note", "is_handwritten": False, "debtor_name": "דוד פרץ", "case_number": None,
           "received_date": date(2026, 11, 19), "source_file": "note.txt", "page": 1, "warnings": []}
    out = classify([rec], [])
    assert len(out["notes"]) == 1 and out["exceptions"] == []


def test_handwritten_note_carries_the_suggestion():
    rec = {"doc_type": "internal_note", "is_handwritten": True, "debtor_name": "פוך פרנץ", "case_number": None,
           "received_date": date(2026, 11, 19), "source_file": "IMG_8671.JPG", "page": 1,
           "warnings": ["השם בפתק (פוך פרנץ) לא נמצא ב-עובדים.csv. אולי: דוד פרץ"]}
    exc, = classify([rec], [])["exceptions"]
    assert exc["rule"] == "BR-20" and exc["reason"].endswith("השם שנקרא: פוך פרנץ. אולי: דוד פרץ")


def test_general_notice_no_action(routing):
    notice, = routing["notices"]
    assert notice["record"]["source_file"] == "scan_20261125_0912.pdf"


def test_summary_list_pending(routing):
    assert [e["case_number"] for e in routing["summary_pending"]] == ["918204-11-26", "918377-11-26", "919012-11-26"]
    assert [e["case_number"] for e in routing["summary_known"]] == ["330951-01-26"]


def test_alimony_exception(routing):
    alimony = [e for e in routing["exceptions"] if e["rule"] == "BR-04"]
    assert cases(alimony) == ["073355-10-24"]
    assert "073355-10-24" not in cases(routing["orders"])


def test_orders_reaching_phase_4(routing):
    assert sorted(cases(routing["orders"])) == sorted([
        "612077-02-26", "447102-08-26", "501234-06-25", "290316-04-26", "381209-05-26", "158640-07-26",
        "702581-09-26", "733190-11-26", "266904-10-26", "845113-11-26", "804417-11-26", "655902-10-26",
        "771035-11-26", "771036-11-26", "790412-11-26"])


def _order(**extra):
    rec = {"doc_type": "order", "case_number": "111111-01-26", "addressee": EMPLOYER, "is_signed": True,
           "case_type": "ביצוע שטר", "is_resend": False, "received_date": date(2026, 11, 1),
           "source_file": "x.pdf", "page": 1, "debt_amount": Decimal("100")}
    rec.update(extra)
    return rec


@pytest.mark.parametrize("bad", [{"is_signed": False}, {"is_signed": None},
                                 {"addressee": 'חברה אחרת בע"מ'}, {"addressee": None}])
def test_br19_unsigned_or_other_employer(bad):
    r = classify([_order(**bad)], [])
    assert r["orders"] == [] and [e["rule"] for e in r["exceptions"]] == ["BR-19"]


def test_employer_name_variants_accepted():
    r = classify([_order(addressee="חברת הדוגמה בע״מ"), _order(case_number="2", addressee="חברת  הדוגמה בעמ")], [])
    assert len(r["orders"]) == 2


def test_order_for_case_already_active_is_duplicate():
    active = [{"מספר_תיק": "111111-01-26"}]
    r = classify([_order()], active)
    assert r["orders"] == [] and r["duplicates"][0]["rule"] == "BR-07"


def test_cancellation_for_unknown_case_is_exception():
    r = classify([_order(doc_type="cancellation", case_number="999999-01-26")], [])
    assert r["cancellations"] == [] and r["exceptions"][0]["rule"] == "BR-09"


CANCEL_ACTIVE = [{"מספר_תיק": "204417-03-26", "מספר_עובד": "1046"}]
CANCEL_EMPLOYEES = [{"מספר_עובד": "1046", "תעודת_זהות": "097155322"}]


def _cancel(**extra):
    return _order(**{"doc_type": "cancellation", "case_number": "204417-03-26", "debtor_id": "097155322", **extra})


@pytest.mark.parametrize("bad, why", [({"debtor_id": "019883357"}, "שונה מת.ז של בעל התיק"),
                                      ({"debtor_id": None}, "אין ת.ז"),
                                      ({"addressee": 'חברה אחרת בע"מ'}, "לא ממוענת")])
def test_cancellation_must_fit_the_case(bad, why):
    """BR-09: a notice that does not fit the case never stops a deduction."""
    r = classify([_cancel(**bad)], CANCEL_ACTIVE, employees=CANCEL_EMPLOYEES)
    assert r["cancellations"] == [] and r["exceptions"][0]["rule"] == "BR-09"
    assert why in r["exceptions"][0]["reason"]


def test_cancellation_without_employees_is_exception():
    r = classify([_cancel()], CANCEL_ACTIVE)
    assert r["cancellations"] == [] and "לא נמצא ב-עובדים.csv" in r["exceptions"][0]["reason"]


def test_unsigned_cancellation_still_closes_with_warning():
    """Open question 16, decided: stop deducting, but say the notice was not signed."""
    c, = classify([_cancel(is_signed=None)], CANCEL_ACTIVE, employees=CANCEL_EMPLOYEES)["cancellations"]
    assert c["status"] == "closed" and "לא חתומה" in c["warnings"][0]
    signed, = classify([_cancel()], CANCEL_ACTIVE, employees=CANCEL_EMPLOYEES)["cancellations"]
    assert signed["warnings"] == []


def test_process_command_end_to_end(extracted):
    out, _ = extracted
    rows = read_review(out / "review.csv")
    rows[0].update(status="approved", reviewed_by="רונית")
    write_review(rows, out / "review.csv")
    assert main(["process", "--out", str(out)]) == 0
    report = (out / "exceptions.md").read_text(encoding="utf-8")
    assert report.count("| BR-17 |") >= 21  # every row without a status
    assert report.count("| BR-05 |") == 3  # summary list: pending a signed order
