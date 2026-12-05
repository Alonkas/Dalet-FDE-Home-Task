"""Phase 2 checks (PRD §9): intake, splitting, cross-checks, review.csv and HITL routing.
The model is replaced by tests/conftest.py:fake_extract; see the note there."""
from datetime import date
from decimal import Decimal

import pytest

from src.extract import (check_record, hebrew_words_to_number, load_review, read_review, run_extract,
                         split_units, write_review)

from tests.conftest import FAKE, INBOX, fake_extract


def by_file(records, name, page=1):
    return next(r for r in records if r["source_file"] == name and r["page"] == page)


def set_status(out, changes: dict):
    """Simulate Ronit: {row_id or (file, page): {column: value}} applied to review.csv."""
    rows = read_review(out / "review.csv")
    for row in rows:
        for key, values in changes.items():
            if key in (row["row_id"], (row["source_file"], int(row["page"]))):
                row.update(values)
    write_review(rows, out / "review.csv")


def test_all_november_files_processed_without_crash(extracted):
    _, records = extracted
    files = {p.name for p in INBOX.iterdir() if p.is_file()}  # subfolders are skipped by design
    assert len(files) == 21
    assert {r["source_file"] for r in records} == files
    assert len(records) == 22  # scan_20261127 holds 2 orders


def test_pdf_split_into_pages():
    units = split_units(INBOX / "scan_20261127_0905.pdf")
    assert [u["page"] for u in units] == [1, 2]
    assert all(u["image_b64"] and u["text_layer"] for u in units)


def test_two_orders_from_one_pdf(extracted):
    _, records = extracted
    assert [by_file(records, "scan_20261127_0905.pdf", p)["case_number"] for p in (1, 2)] == \
        ["771035-11-26", "771036-11-26"]


def test_encrypted_and_empty_pdfs():
    enc, = split_units(INBOX / "scan_20261120_1458.pdf")
    empty, = split_units(INBOX / "scan_20261124_1602.pdf")
    assert "מוצפן" in enc["unreadable"]
    assert "ריק" in empty["unreadable"]


def test_unreadable_become_records_not_crashes(extracted):
    _, records = extracted
    for name in ("scan_20261120_1458.pdf", "scan_20261124_1602.pdf"):
        r = by_file(records, name)
        assert r["doc_type"] == "unreadable" and r["warnings"]


def test_amount_mismatch_warnings(extracted):
    _, records = extracted
    nadav = by_file(records, "scan_20261119_1010.pdf")
    assert nadav["debt_amount"] == Decimal("4200.00")
    assert nadav["debt_amount_text_layer"] == Decimal("42000.00")
    assert "debt_amount" in nadav["check_first"] and any("שכבת הטקסט" in w for w in nadav["warnings"])
    ido = by_file(records, "scan_20261126_1345.pdf")
    assert ido["debt_amount_words"] == Decimal("1890.00")
    assert "debt_amount" in ido["check_first"] and any("במילים" in w for w in ido["warnings"])


def test_matching_text_layer_gives_no_warning(extracted):
    _, records = extracted
    noa = by_file(records, "doc03112026.pdf")
    assert noa["debt_amount_text_layer"] == Decimal("15300.00")
    assert noa["check_first"] == [] and noa["warnings"] == []


def test_received_stamp_and_hidden_amount(extracted):
    _, records = extracted
    hila = by_file(records, "IMG_4533.png")
    assert hila["received_date"] == date(2026, 11, 26)  # stamp wins over doc date 25.11 (A4)
    assert hila["warnings"]
    assert {"debt_amount", "confidence", "warnings"} <= set(hila["check_first"])


def test_received_date_falls_back_to_doc_date(extracted):
    _, records = extracted
    assert by_file(records, "IMG_4471.png")["received_date"] == date(2026, 11, 3)


def test_unsigned_or_unknown_signature_is_flagged(extracted):
    _, records = extracted
    assert "is_signed" in by_file(records, "FW פקס מההוצאה לפועל.txt")["check_first"]


def test_cancellation_fields_flagged_for_review(extracted):
    """BR-09: the reviewer is pointed at what decides which case gets closed."""
    _, records = extracted
    assert "debtor_id" not in by_file(records, "scan_20261118_1540.pdf")["check_first"]  # Galit: complete
    unit = {"source_file": "c.pdf", "page": 1, "path": "c.pdf", "text_layer": None, "image_b64": None}
    rec = check_record({"doc_type": "cancellation", "case_number": "204417-03-26", "confidence": 0.95}, unit)
    assert {"debtor_id", "addressee", "is_signed"} <= set(rec["check_first"])


def test_review_csv_pending_with_flagged_rows_first(extracted):
    out, records = extracted
    rows = read_review(out / "review.csv")
    assert len(rows) == 22 and all(r["status"] == "" and r["reviewed_by"] == "" for r in rows)
    flagged = [bool(r["check_first"]) for r in rows]
    assert flagged == sorted(flagged, reverse=True)  # all flagged rows come before the clean ones
    assert all(r["scan_path"] for r in rows)
    assert (out / "extracted.json").exists()


def test_rows_without_status_do_not_continue(extracted):
    out, _ = extracted
    hitl = load_review(out / "review.csv")
    assert hitl["approved"] == []
    assert len(hitl["exceptions"]) == 22


def test_hitl_statuses(extracted):
    out, _ = extracted
    set_status(out, {
        ("doc03112026.pdf", 1): {"status": "approved", "reviewed_by": "רונית"},
        ("IMG_4533.png", 1): {"status": "unclear", "reviewed_by": "רונית", "note": "סכום מוסתר"},
        ("scan_20261126_1345.pdf", 1): {"status": "corrected", "reviewed_by": "רונית", "debt_amount": "1890.00"},
        ("scan_20261105_1412.pdf", 1): {"status": "corrected", "reviewed_by": "רונית", "debt_amount": "abc"},
    })
    hitl = load_review(out / "review.csv")
    approved = {r["source_file"]: r for r in hitl["approved"]}
    assert set(approved) == {"doc03112026.pdf", "scan_20261126_1345.pdf"}
    assert approved["scan_20261126_1345.pdf"]["debt_amount"] == Decimal("1890.00")  # the fix is used
    reasons = {r["source_file"]: r["reason"] for r in hitl["exceptions"]}
    assert "לא ברור" in reasons["IMG_4533.png"]  # unclear -> exception, so no email later
    assert "לא תקין" in reasons["scan_20261105_1412.pdf"]  # a bad correction never passes silently


def test_re_extract_flow(tmp_path):
    """scan_20261127 extracted wrong (both orders merged on page 1, nothing on page 2) ->
    re_extract -> extract --redo gives 2 pending rows; the old rows never reach Phase 3."""
    merged = dict(FAKE[("scan_20261127_0905.pdf", 1)][0], debtor_name="קרן לוי / רחל וקנין")

    def wrong(unit, hint=None):
        if unit["source_file"] == "scan_20261127_0905.pdf":
            return [merged] if unit["page"] == 1 else []
        return fake_extract(unit)

    run_extract(INBOX, tmp_path, extract_fn=wrong)
    note = "2 צווים בקובץ"
    set_status(tmp_path, {("scan_20261127_0905.pdf", p): {"status": "re_extract", "note": note} for p in (1, 2)})
    assert len(load_review(tmp_path / "review.csv")["redo"]) == 2

    hints = []
    new = run_extract(None, tmp_path, extract_fn=lambda u, h=None: hints.append(h) or fake_extract(u), redo=True)
    assert [r["debtor_name"] for r in new] == ["קרן לוי", "רחל וקנין"]
    assert hints == [note, note]

    rows = read_review(tmp_path / "review.csv")
    assert len(rows) == 24  # the old rows stay for the record
    assert [r["status"] for r in rows if r["supersedes"]] == ["", ""]  # new rows are pending
    hitl = load_review(tmp_path / "review.csv")
    assert hitl["redo"] == []  # superseded: not asked again
    assert not any(r["source_file"] == "scan_20261127_0905.pdf" for r in hitl["approved"])


def test_extractor_failure_becomes_exception(tmp_path):
    def boom(unit, hint=None):
        raise RuntimeError("refusal")
    records = run_extract(INBOX, tmp_path, extract_fn=boom)
    readable = [r for r in records if r["source_file"] not in ("scan_20261120_1458.pdf", "scan_20261124_1602.pdf")]
    assert all(r["doc_type"] == "unreadable" and "נכשל" in r["warnings"][0] for r in readable)


@pytest.mark.parametrize("text, expected", [
    ("אלף שמונה מאות ותשעים שקלים חדשים", 1890),  # עידו שחר: the live model misread this as 1,980
    ("ארבעת אלפים ומאתיים", 4200), ("שנים עשר אלף", 12000), ("ארבעים ושניים אלף", 42000),
    ("חמישה עשר אלף ושש מאות ש\"ח", 15600), ("מאה", 100),
    ("שלושה מיליון", None), ("", None),  # unknown word / empty -> None, so the row is flagged
])
def test_hebrew_words_to_number(text, expected):
    assert hebrew_words_to_number(text) == (Decimal(expected) if expected else None)


def test_unparsable_words_are_flagged():
    unit = {"source_file": "x", "page": 1, "path": "x", "text_layer": None, "image_b64": None}
    rec = check_record({"doc_type": "order", "debt_amount": "100", "debt_amount_words_text": "מאה וחצי",
                        "confidence": 1}, unit)
    assert "debt_amount" in rec["check_first"]


@pytest.mark.parametrize("stamp, signoff, expected", [
    (True, False, True), (False, True, True), (False, False, False), (None, None, None), (None, False, None)])
def test_is_signed_rule_a12(stamp, signoff, expected):
    unit = {"source_file": "x", "page": 1, "path": "x", "text_layer": None, "image_b64": None}
    rec = check_record({"doc_type": "order", "has_signature_or_stamp": stamp, "has_registrar_signoff": signoff,
                        "confidence": 1}, unit)
    assert rec["is_signed"] is expected


def test_period_label_and_cli_events(tmp_path, capsys, monkeypatch):
    """Step 1.0-1.5: the month label reaches extracted.json + every review row; --events emits the GUI panels."""
    import json
    from src.cli import main
    inbox = tmp_path / "in"
    inbox.mkdir()
    (inbox / "a.txt").write_text("x", encoding="utf-8")
    one = lambda u, h=None: [{"doc_type": "general_notice", "confidence": 0.9}]
    run_extract(inbox, tmp_path / "out", extract_fn=one, period="11/2026", on_unit=lambda *a: None)
    assert json.loads((tmp_path / "out" / "extracted.json").read_text(encoding="utf-8"))["period"] == "11/2026"
    assert [r["period"] for r in read_review(tmp_path / "out" / "review.csv")] == ["11/2026"]

    assert main(["extract", "--inbox", str(inbox), "--period", "13/2026"]) == 1  # bad month
    defaults = run_extract.__defaults__  # (out_dir, extract_fn, ...): swap the model for the fake
    monkeypatch.setattr(run_extract, "__defaults__", (defaults[0], one) + defaults[2:])
    assert main(["extract", "--inbox", str(inbox), "--period", "11/2026", "--events",
                 "--out", str(tmp_path / "o2")]) == 0
    events = [json.loads(l[1:]) for l in capsys.readouterr().out.splitlines() if l.startswith("@")]
    assert [e["event"] for e in events] == ["files", "unit", "done"]
    assert events[0]["files"] == [{"file": "a.txt", "units": 1, "unreadable": None}]
    assert events[2]["review"].endswith("review.csv") and events[2]["rows"] == 1


def test_schema_within_api_union_limit():
    """The API rejects a schema with more than 16 union-typed (e.g. nullable) parameters."""
    from src.extract import SCHEMA

    def unions(node):
        if isinstance(node, dict):
            return (isinstance(node.get("type"), list) or "anyOf" in node) + sum(map(unions, node.values()))
        return sum(map(unions, node)) if isinstance(node, list) else 0
    assert unions(SCHEMA) <= 16


@pytest.mark.parametrize("raw, expected", [  # the variants one live run returned for the same bureaus
    ("לשכת ההוצאה לפועל חיפה (תרגיל), מחלקת עיקולים אצל צד שלישי", "לשכת ההוצאה לפועל חיפה"),
    ("לשכת ההוצאה לפועל חיפה (תרגיל) - מזכירות הלשכה", "לשכת ההוצאה לפועל חיפה"),
    ("לשכת ההוצאה לפועל חיפה", "לשכת ההוצאה לפועל חיפה"),
    ("לשכת ההוצאה לפועל תל אביב-יפו, רח' הנמל 5", "לשכת ההוצאה לפועל תל אביב-יפו, רח' הנמל 5"),
    (None, None)])
def test_bureau_address_is_stable(raw, expected):
    from src.extract import normalize_bureau
    assert normalize_bureau(raw) == expected


def test_note_with_unknown_name_is_flagged():
    """A live run read the handwritten note as 'תרגיל' (a word standing alone on the page)."""
    unit = {"source_file": "x", "page": 1, "path": "x", "text_layer": None, "image_b64": None}
    known = ["דוד פרץ", "תומר גבאי", "שירה כהן-טל"]
    note = lambda name: {"doc_type": "internal_note", "debtor_name": name, "confidence": 1}
    assert "debtor_name" in check_record(note("תרגיל"), unit, known)["check_first"]
    assert check_record(note("דוד פרץ"), unit, known)["check_first"] == []
    assert check_record(note("תרגיל"), unit)["check_first"] == []  # no employee list -> no check


def test_extract_with_employees_flags_only_unknown_note_names(tmp_path):
    from src.common import load_csv
    from tests.conftest import DATA
    records = run_extract(INBOX, tmp_path, extract_fn=fake_extract, on_unit=lambda *a: None,
                          employees=load_csv(DATA / "עובדים.csv"))
    assert "debtor_name" not in by_file(records, "IMG_8671.JPG")["check_first"]  # דוד פרץ is an employee


def test_model_amount_remarks_dropped_when_code_flags_amount():
    """The exceptions report said the same mismatch twice: once from the model, once from code."""
    unit = {"source_file": "x", "page": 1, "path": "x", "text_layer": None, "image_b64": None}
    raw = {"doc_type": "order", "debt_amount": "1980", "debt_amount_words_text": "אלף שמונה מאות ותשעים",
           "confidence": 1, "warnings": ["הסכום בספרות שונה מהמילים", "כתב היד לא ברור"]}
    assert check_record(raw, unit)["warnings"] == ["כתב היד לא ברור", "סכום בספרות (1,980) שונה מהסכום במילים (1,890)"]
    hidden = {"doc_type": "order", "confidence": 1, "warnings": ["חותמת מכסה את סכום החוב"]}
    assert check_record(hidden, unit)["warnings"] == ["חותמת מכסה את סכום החוב"]  # no code check -> kept


@pytest.mark.parametrize("read, expected", [  # what the live runs read for "דוד פרץ", plus stray words
    ("פוד פרץ", ["דוד פרץ"]), ("פוך פרנץ", ["דוד פרץ"]), ("נועם פרץ", ["דוד פרץ"]),
    ("תרגיל", []), ("רונית", []), ("דנה", []), (None, [])])
def test_unknown_note_name_suggests_close_last_name(read, expected):
    from src.common import load_csv
    from src.extract import similar_employees
    from tests.conftest import DATA
    names = [e["שם_מלא"] for e in load_csv(DATA / "עובדים.csv")]
    assert similar_employees(read, names) == expected
    unit = {"source_file": "x", "page": 1, "path": "x", "text_layer": None, "image_b64": None}
    warning = check_record({"doc_type": "internal_note", "debtor_name": read, "confidence": 1}, unit, names)["warnings"][-1]
    assert ("אולי: דוד פרץ" in warning) == bool(expected)
