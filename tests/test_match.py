"""Phase 4 checks (PRD §9): employee match & routing on the November fixture."""
from datetime import date
from decimal import Decimal

import pytest

from src.common import load_csv
from src.rules import match_employees
from tests.conftest import DATA

EMPLOYEES = load_csv(DATA / "עובדים.csv")


@pytest.fixture
def matched(routing):
    return match_employees(routing["orders"], EMPLOYEES)


def by_case(entries):
    return {e["record"]["case_number"]: e for e in entries}


def test_alon_friedman_not_employed(matched):
    alon = by_case(matched["not_employed"])["158640-07-26"]
    assert alon["employee"] is None and alon["left_on"] is None


def test_shira_found_by_id_and_left(matched):
    shira = by_case(matched["not_employed"])["381209-05-26"]
    assert shira["record"]["debtor_name"] == "שירה כהן טל"  # order spells it without the dash
    assert shira["employee"]["שם_מלא"] == "שירה כהן-טל"
    assert shira["left_on"] == date(2026, 8, 31)


def test_tomer_suspect_id(matched):
    tomer = by_case(matched["exceptions"])["702581-09-26"]
    assert tomer["rule"] == "BR-02" and "ת.ז חשודה" in tomer["reason"]
    assert tomer["employee"]["תעודת_זהות"] == "014215704"
    assert "014215704" in tomer["reason"]


def test_unclear_amounts_are_exceptions(matched):
    exc = by_case(matched["exceptions"])
    for case in ("733190-11-26", "655902-10-26", "804417-11-26"):  # Nadav, Ido, Hila
        assert exc[case]["rule"] == "BR-15"
        assert case not in by_case(matched["matched"])


def test_samer_daily_ok(matched):
    samer = by_case(matched["matched"])["266904-10-26"]
    assert samer["daily"] and "שכר יומי" in samer["warnings"][0]


def test_november_split(matched):
    assert sorted(by_case(matched["matched"])) == sorted([
        "612077-02-26", "447102-08-26", "501234-06-25", "290316-04-26", "266904-10-26",
        "845113-11-26", "771035-11-26", "771036-11-26", "790412-11-26"])
    assert sorted(by_case(matched["not_employed"])) == ["158640-07-26", "381209-05-26"]
    assert sorted(by_case(matched["exceptions"])) == ["655902-10-26", "702581-09-26", "733190-11-26", "804417-11-26"]
    avi = by_case(matched["matched"])["501234-06-25"]
    assert avi["urgent"] and avi["category"] == "single"


# --- unit cases for employees with no order in November -----------------------------------

def _entry(name, debtor_id, **extra):
    rec = {"case_number": "1", "debtor_name": name, "debtor_id": debtor_id, "debt_amount": Decimal("100"),
           "doc_date": date(2026, 11, 1), "received_date": date(2026, 11, 1), "warnings": [], "check_first": ""}
    rec.update(extra)
    return {"record": rec, "urgent": False}


def test_missing_marital_status_is_exception():  # Yael Sagi
    r = match_employees([_entry("יעל שגיא", "028689936")], EMPLOYEES)
    assert r["matched"] == [] and "מצב משפחתי" in r["exceptions"][0]["reason"]


def test_implausible_net_is_exception():  # Liat Mizrahi: 128,000
    r = match_employees([_entry("ליאת מזרחי", "015936761")], EMPLOYEES)
    assert r["matched"] == [] and "נטו לא סביר" in r["exceptions"][0]["reason"]


def test_name_differs_is_warning_not_exception():
    r = match_employees([_entry("משה כהן", "019883357")], EMPLOYEES)  # Avi Shmueli's ID
    assert len(r["matched"]) == 1 and "שונה מהשם בקובץ" in r["matched"][0]["warnings"][0]


def test_left_after_order_date_is_still_employed():
    r = match_employees([_entry("שירה כהן-טל", "086253740", doc_date=date(2026, 8, 1))], EMPLOYEES)
    assert len(r["matched"]) == 1


def test_corrected_amount_passes():
    flagged = dict(check_first="debt_amount | warnings", warnings=["סכום בספרות שונה"])
    assert match_employees([_entry("נדב אשכנזי", "026531916", **flagged)], EMPLOYEES)["exceptions"]
    ok = match_employees([_entry("נדב אשכנזי", "026531916", status="corrected", **flagged)], EMPLOYEES)
    assert len(ok["matched"]) == 1
