"""Phase 5 checks (PRD §9): calculation on the November fixture + unit cases."""
import hashlib
from datetime import date
from decimal import Decimal

import pytest

from src.cli import main
from src.common import load_csv
from src.rules import calculate, deduction_for, load_protected_table, match_employees
from tests.conftest import DATA

EMPLOYEES = load_csv(DATA / "עובדים.csv")
ACTIVE = load_csv(DATA / "עיקולים_פעילים.csv")
TABLE = load_protected_table(DATA, date(2026, 12, 3))
D = Decimal


@pytest.fixture
def calc(routing):
    matched = match_employees(routing["orders"], EMPLOYEES)["matched"]
    return calculate(matched, ACTIVE, routing["cancellations"], routing["notes"], EMPLOYEES, TABLE)


def by_case(calc):
    return {g["case"]: g for g in calc["garnishments"]}


def test_formula_three_cases():
    assert deduction_for(D(3900), D(5018), D(0), D(15300)) == (D(0), D(0))                # א'
    assert deduction_for(D(11400), D(4876), D(0), D(62000)) == (D(6524), D(6524))         # ב'
    assert deduction_for(D(10500), D(2463), D(0), D(1150)) == (D(8037), D(1150))          # ג'


def test_three_cases_in_fixture(calc):
    g = by_case(calc)
    noa, michal, omer = g["447102-08-26"], g["612077-02-26"], g["845113-11-26"]
    assert (noa["case_letter"], noa["deduction"]) == ("א", 0)
    assert (michal["case_letter"], michal["deduction"]) == ("ב", 6524)
    assert (omer["case_letter"], omer["deduction"], omer["net_to_pay"]) == ("ג", 1150, 9350)


def test_section_11_amounts(calc):
    expected = {"612077-02-26": 6524, "447102-08-26": 0, "501234-06-25": 6737, "290316-04-26": 437,
                "266904-10-26": 3837, "845113-11-26": 1150, "771035-11-26": 5637, "771036-11-26": 1567,
                "790412-11-26": 4615, "204417-03-26": 0, "118830-09-25": 2100}
    g = by_case(calc)
    assert {case: g[case]["deduction"] for case in expected} == {k: D(v) for k, v in expected.items()}


def test_existing_garnishments(calc):
    g = by_case(calc)
    assert g["204417-03-26"]["status"] == "closed"                        # Galit: cancelled
    david = g["118830-09-25"]
    assert david["status"] == "active"                                    # BR-20: handwritten note not linked
    assert david["available"] == 3424 and david["deduction"] == 2100      # 2,100 stays inside 3,424
    assert david["balance"] == 41750 - 2100                               # A6
    itai = g["330951-01-26"]                                              # A6: 3,600 - 3,600 = 0
    assert itai["status"] == "awaiting_bureau" and itai["deduction"] == 0
    assert any(e["rule"] == "BR-13" and "330951-01-26" in e["reason"] for e in calc["exceptions"])


def test_balance_reaches_zero_awaits_bureau(calc):
    omer = by_case(calc)["845113-11-26"]
    assert omer["status"] == "awaiting_bureau" and omer["new_balance"] == 0
    assert any(e["rule"] == "BR-13" and "845113-11-26" in e["reason"] for e in calc["exceptions"])


def test_typed_note_marks_case_disputed():
    """BR-06 for a typed note: linked by name to the active case, deduction unchanged."""
    note = {"record": {"debtor_name": "דוד פרץ", "debtor_id": None}, "rule": "BR-06"}
    g = by_case(calculate([], ACTIVE, [], [note], EMPLOYEES, TABLE))
    assert g["118830-09-25"]["status"] == "active_disputed" and g["118830-09-25"]["deduction"] == 2100


def test_daily_worker_note(calc):
    samer = by_case(calc)["266904-10-26"]
    assert samer["deduction"] == 3837 and "שכר יומי – הסכום ישתנה מחודש לחודש" in samer["notes"]


def test_monthly_column(calc):
    m = calc["monthly"]
    assert m["1011"] == 6524 and m["1017"] == 0 and m["1046"] == 0      # Michal, Noa, Galit (cancelled)
    assert m["1059"] == 2100 and m["1101"] == 0                         # David; Uri has no garnishment


# --- unit cases -----------------------------------------------------------------------------

def _matched(emp_id, debt, received=date(2026, 11, 20), employees=EMPLOYEES):
    rec = {"case_number": "999999-11-26", "debtor_name": "x", "debtor_id": emp_id, "debt_amount": D(debt),
           "doc_date": received, "received_date": received, "warnings": [], "check_first": "", "creditor": "z"}
    return match_employees([{"record": rec, "urgent": False}], employees)["matched"]


def test_second_garnishment_gets_what_is_left():  # David Peretz: net 8,300, married + 4, existing 2,100
    calc = calculate(_matched("019139065", 50000), ACTIVE, [], [], EMPLOYEES, TABLE)
    assert by_case(calc)["999999-11-26"]["deduction"] == 1324
    assert calc["monthly"]["1059"] == 2100 + 1324


def test_daily_worker_weak_month():
    emp = {**EMPLOYEES[7], "שכר_נטו_חודש_אחרון": "2000"}  # Samer Houri, daily, single
    assert emp["סוג_שכר"] == "יומי"
    calc = calculate(_matched(emp["תעודת_זהות"], 9450, employees=[emp]), [], [], [], [emp], TABLE)
    g = calc["garnishments"][0]
    assert g["deduction"] == 0 and g["case_letter"] == "א"
    assert "שכר יומי – הסכום ישתנה מחודש לחודש" in g["notes"]


# --- the process command writes the CSV copies, never the sources ---------------------------

def _hash(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def processed(routing, extracted):
    out, _ = extracted
    sources = sorted(DATA.glob("*.csv"))
    before = {p.name: _hash(p) for p in sources}
    assert main(["process", "--out", str(out), "--today", "2026-12-03"]) == 0
    return out, before, {p.name: _hash(p) for p in sources}


def test_sources_unchanged(processed):
    _, before, after = processed
    assert before == after and len(before) == 3


def test_active_csv_copy(processed):
    out = processed[0]
    rows = load_csv(out / "עיקולים_פעילים.csv")
    assert list(rows[0]) == list(ACTIVE[0]) + ["סטטוס", "הערות", "תאריך_עדכון"]
    cases = {r["מספר_תיק"]: r for r in rows}
    assert len(rows) == 3 + 9                                             # 3 existing + 9 valid new orders
    assert cases["204417-03-26"]["סטטוס"] == "closed"
    assert cases["118830-09-25"]["ניכוי_בחודש_האחרון"] == "2100" and cases["118830-09-25"]["יתרת_חוב"] == "39650"
    assert cases["612077-02-26"]["ניכוי_בחודש_האחרון"] == "6524" and cases["612077-02-26"]["סטטוס"] == "active"
    assert "158640-07-26" not in cases and "073355-10-24" not in cases    # not employed, alimony
    assert "A6" in cases["330951-01-26"]["הערות"]


def test_employees_csv_copy(processed):
    out = processed[0]
    rows = load_csv(out / "עובדים.csv")
    assert list(rows[0]) == list(EMPLOYEES[0]) + ["ניכוי_עיקול_חודשי"]
    for src, new in zip(EMPLOYEES, rows, strict=True):                    # BR-14: existing columns identical
        assert {k: new[k] for k in src} == src
    monthly = {r["שם_מלא"]: r["ניכוי_עיקול_חודשי"] for r in rows}
    assert (monthly["מיכל אהרוני"], monthly["נועה חדד"], monthly["גלית רוזן"], monthly["אורי קפלן"]) == ("6524", "0", "0", "0")
