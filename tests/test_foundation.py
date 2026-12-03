"""Phase 0 + Phase 1 checks (PRD §9)."""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.cli import main
from src.common import load_csv, normalize_case_number, normalize_id, parse_amount, parse_date
from src.rules import category, find_procedure, load_protected_table, parse_protected_amounts

DATA = Path(__file__).resolve().parent.parent / "data"


# --- Phase 0 ---

def test_normalize_id():
    assert normalize_id("15936761") == "015936761"
    assert normalize_id("040627674") == "040627674"
    for bad in ("", "abc", "1234567890"):
        with pytest.raises(ValueError):
            normalize_id(bad)


def test_normalize_case_number():
    assert normalize_case_number(" 612077 - 02-26 ") == "612077-02-26"
    assert normalize_case_number("612077–02–26") == "612077-02-26"


def test_parse_date():
    assert parse_date("31.08.2026") == date(2026, 8, 31)
    assert parse_date("22/11/2026") == date(2026, 11, 22)
    assert parse_date("") is None
    with pytest.raises(ValueError):
        parse_date("2026-11-22")


def test_parse_amount():
    assert parse_amount("18,900.00") == Decimal("18900.00")
    assert parse_amount("₪ 4,200") == Decimal("4200")
    assert parse_amount("") is None
    with pytest.raises(ValueError):
        parse_amount("ארבעה")


def test_load_summary_list_cp1255_semicolon():
    rows = load_csv(DATA / "ריכוז צווים 24-11-2026.csv")
    assert len(rows) == 4
    assert rows[0]["שם החייב"] == "ליאת מזרחי"
    assert rows[0]["הזוכה"] == 'רשת חשמל ביתי בע"מ'
    assert normalize_id(rows[0]["ת.ז."]) == "015936761"


def test_load_employees_utf8_bom():
    rows = load_csv(DATA / "עובדים.csv")
    assert len(rows) == 24
    assert "מספר_עובד" in rows[0]  # BOM stripped from the first header
    assert rows[1]["שם_מלא"] == "מיכל אהרוני"


def test_load_active_garnishments():
    rows = load_csv(DATA / "עיקולים_פעילים.csv")
    assert [r["מספר_תיק"] for r in rows] == ["204417-03-26", "118830-09-25", "330951-01-26"]


def test_cli_has_both_commands(tmp_path):
    # missing input -> clean error code, not a crash
    assert main(["process", "--out", str(tmp_path)]) == 1
    assert main(["extract", "--inbox", str(tmp_path / "missing"), "--out", str(tmp_path)]) == 1
    assert main(["extract", "--out", str(tmp_path)]) == 1
    with pytest.raises(SystemExit):
        main(["unknown"])


# --- Phase 1 ---

def test_protected_table_values_and_warning():
    t = load_protected_table(today=date(2026, 12, 3))
    assert t["amounts"] == {
        "single": Decimal("2463"), "couple": Decimal("3694"), "couple_1": Decimal("4285"),
        "couple_2plus": Decimal("4876"), "single_parent_1": Decimal("4033"),
        "single_parent_2plus": Decimal("5018"),
    }
    assert t["warning"] == "חושב לפי טבלה מ-03-2024 – לא מאושר לשימוש"
    assert t["source"] == "נוהל עיקולי שכר (עודכן 03-2024).pdf"
    assert load_protected_table(today=date(2024, 6, 1))["warning"] is None


def test_newest_procedure_wins(tmp_path):
    for name in ("(עודכן 03-2024)", "(עודכן 01-2026)", "(עודכן 11-2025)"):
        (tmp_path / f"נוהל עיקולי שכר {name}.pdf").touch()
    path, month, year = find_procedure(tmp_path)
    assert (month, year) == (1, 2026) and "01-2026" in path.name
    with pytest.raises(FileNotFoundError):
        find_procedure(tmp_path / "empty")


ROWS = "הסכומים המוגנים לחודש\nיחיד₪ 2,463\nבני זוג₪ 3,694\n ילד+ בני זוג₪ 4,285\n ילדים2 + בני זוג\nומעלה\n₪ 4,876\n ילד+ הורה יחיד₪ 4,033\n"


def test_parse_rejects_incomplete_or_changed_table():
    with pytest.raises(ValueError, match="missing"):
        parse_protected_amounts(ROWS + ".את הטבלה מעדכנים כל ינואר")
    with pytest.raises(ValueError, match="twice"):
        parse_protected_amounts(ROWS + "יחיד₪ 9\n.את הטבלה מעדכנים כל ינואר")
    with pytest.raises(ValueError, match="unknown"):
        parse_protected_amounts(ROWS + "סבתא₪ 9\n.את הטבלה מעדכנים כל ינואר")
    with pytest.raises(ValueError, match="not found"):
        parse_protected_amounts("טקסט אחר")


@pytest.mark.parametrize("status,kids,expected", [
    ("נשואה", 2, "couple_2plus"),
    ("נשוי", 4, "couple_2plus"),
    ("נשוי", 1, "couple_1"),
    ("נשואה", 0, "couple"),
    ("גרושה", 0, "single"),
    ("רווק", 0, "single"),
    ("הורה יחיד", 1, "single_parent_1"),
    ("הורה יחיד", "2", "single_parent_2plus"),
    ("גרוש", 2, "single_parent_2plus"),  # A1
    ("", 0, None),                       # empty status -> exception
    ("רווק", 1, None),                   # not in mapping -> exception
    ("הורה יחיד", 0, None),
    ("נשוי", "", None),
])
def test_category(status, kids, expected):
    assert category(status, kids) == expected


def test_table_matches_acceptance_spot_checks():
    # PRD §11: net - protected == expected deduction (case B, no other garnishments).
    t = load_protected_table()
    emp = {r["שם_מלא"]: r for r in load_csv(DATA / "עובדים.csv")}
    for name, expected in [("מיכל אהרוני", 6524), ("יוסי בן דוד", 437)]:
        e = emp[name]
        protected = t["amounts"][category(e["מצב_משפחתי"], e["מספר_ילדים"])]
        assert parse_amount(e["שכר_נטו_חודש_אחרון"]) - protected == expected
    assert category(emp["יעל שגיא"]["מצב_משפחתי"], emp["יעל שגיא"]["מספר_ילדים"]) is None
