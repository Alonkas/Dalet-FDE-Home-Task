"""Phase 3 checks (PRD §9): classification and dedupe on the November fixture."""
import json
from datetime import date
from decimal import Decimal

import pytest

from src.cli import main
from src.common import load_csv
from src.extract import load_review, read_review, write_review
from src.rules import classify
from tests.conftest import DATA, EMPLOYER


@pytest.fixture
def routing(extracted):
    """Ronit approves every readable row; the fax gets is_signed=true after she checks the original."""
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
    return classify(approved, load_csv(DATA / "עיקולים_פעילים.csv"), summary)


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


def test_internal_note_documented_only(routing):
    note, = routing["notes"]
    assert note["record"]["debtor_name"] == "דוד פרץ"
    # the 2,100 deduction of case 118830-09-25 is untouched: not cancelled, not an order
    assert "118830-09-25" not in cases(routing["cancellations"]) + cases(routing["orders"])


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


def test_process_command_end_to_end(extracted):
    out, _ = extracted
    rows = read_review(out / "review.csv")
    rows[0].update(status="approved", reviewed_by="רונית")
    write_review(rows, out / "review.csv")
    assert main(["process", "--out", str(out)]) == 0
    routing = json.loads((out / "routing.json").read_text(encoding="utf-8"))
    assert len(routing["exceptions"]) >= 21  # every row without a status
    assert len(routing["summary_pending"]) == 3
