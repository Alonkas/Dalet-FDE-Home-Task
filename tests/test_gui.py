"""GUI helpers: saving review.csv from the page, and the path guards. No HTTP, no API calls."""
import pytest

from src.extract import load_review, read_review, write_review
from src.gui import safe_output_path, save_rows, scan_for_row


def row(row_id, scan_path="", **values):
    base = {"row_id": row_id, "source_file": "a.pdf", "page": "1", "scan_path": scan_path,
            "doc_type": "order", "case_number": "655902-10-26", "debtor_id": "031396925",
            "debt_amount": "1980.00", "doc_date": "26.11.2026", "is_resend": "false", "is_signed": "true"}
    return {**base, **values}


@pytest.fixture
def review(tmp_path):
    scan = tmp_path / "a.pdf"
    scan.write_bytes(b"%PDF-1.4")
    path = tmp_path / "review.csv"
    write_review([row("001", str(scan)), row("002", str(scan))], path)
    return path


def test_round_trip_changes_only_edited_fields(review):
    rows = read_review(review)
    rows[0].update(status="corrected", reviewed_by="רונית", debt_amount="1890.00")
    rows[1].update(status="approved", reviewed_by="רונית")
    assert save_rows(rows, review) == {}
    saved = {r["row_id"]: r for r in read_review(review)}
    assert saved["001"]["debt_amount"] == "1890.00" and saved["001"]["status"] == "corrected"
    assert saved["002"]["debt_amount"] == "1980.00"
    assert len(load_review(review)["approved"]) == 2


def test_unknown_status_rejected_and_file_untouched(review):
    before = review.read_bytes()
    rows = read_review(review)
    rows[0]["status"] = "ok"
    with pytest.raises(ValueError):
        save_rows(rows, review)
    assert review.read_bytes() == before


def test_rows_must_match_the_file(review):
    rows = read_review(review)
    with pytest.raises(ValueError):
        save_rows(rows[:1], review)  # a lost row
    with pytest.raises(ValueError):
        save_rows(rows + [row("999")], review)  # an added row


def test_scan_path_cannot_be_changed_from_the_page(review, tmp_path):
    rows = read_review(review)
    rows[0]["scan_path"] = r"C:\Windows\win.ini"
    save_rows(rows, review)
    assert scan_for_row("001", review) == tmp_path / "a.pdf"


def test_bad_value_in_corrected_row_comes_back_as_error(review):
    rows = read_review(review)
    rows[0].update(status="corrected", is_signed="maybe")
    errors = save_rows(rows, review)
    assert "001" in errors and "is_signed" in errors["001"]


def test_scan_for_unknown_row_is_none(review):
    assert scan_for_row("777", review) is None


def test_output_path_guard(tmp_path):
    (tmp_path / "out" / "emails").mkdir(parents=True)
    (tmp_path / "out" / "summary.md").write_text("x", encoding="utf-8")
    (tmp_path / "out" / "emails" / "a.md").write_text("x", encoding="utf-8")
    (tmp_path / "secret.md").write_text("x", encoding="utf-8")
    out = tmp_path / "out"
    assert safe_output_path("summary.md", out) == (out / "summary.md").resolve()
    assert safe_output_path("emails/a.md", out) is not None
    assert safe_output_path("../secret.md", out) is None
    assert safe_output_path(str(tmp_path / "secret.md"), out) is None


def test_highlight_text_layer_first_then_claude_box(tmp_path):
    import json
    import pymupdf
    from src.gui import highlight_page
    pdf = tmp_path / "a.pdf"
    doc = pymupdf.open(); page = doc.new_page()
    page.insert_text((72, 100), "ID 063154143  sum 15,300.00")
    doc.save(pdf)
    row = {"scan_path": str(pdf), "page": "1", "debtor_id": "063154143", "debt_amount": "15300.00", "boxes": ""}
    png, found = highlight_page(row)
    assert png.startswith(b"\x89PNG") and found == {"debtor_id": "text", "debt_amount": "text"}
    row |= {"debt_amount": "99.00", "boxes": json.dumps({"debtor_id": None, "debt_amount": [.1, .1, .3, .2]})}
    assert highlight_page(row)[1] == {"debtor_id": "text", "debt_amount": "claude"}
    row["boxes"] = ""
    assert highlight_page(row)[1]["debt_amount"] is None


def test_open_target_only_inside_output(tmp_path):
    from src.gui import open_target
    (tmp_path / "emails").mkdir()
    (tmp_path / "review.csv").write_text("x")
    (tmp_path.parent / "secret.csv").write_text("x")
    assert open_target("", tmp_path) == tmp_path
    assert open_target("emails", tmp_path) == tmp_path / "emails"
    assert open_target("review.csv", tmp_path) == (tmp_path / "review.csv").resolve()
    assert open_target("../secret.csv", tmp_path) is None
    assert open_target("missing.csv", tmp_path) is None


def test_pages_are_fixed_files_in_static():
    from src.gui import PAGES, STATIC
    assert set(PAGES) == {"/", "/wizard", "/static/shared.js"}
    for url, (path, _) in PAGES.items():
        assert path.parent == STATIC and path.is_file(), url


# --- cancellation_info: what approving a cancellation does ---------------------------------
from src.common import EMPLOYER
from src.gui import cancellation_info

ACTIVE = [{"מספר_עובד": "1046", "שם_מלא": "גלית רוזן", "מספר_תיק": "204417-03-26", "ניכוי_בחודש_האחרון": "1450"}]
EMPS = [{"מספר_עובד": "1046", "תעודת_זהות": "097155322"}]


def cancel(**v):
    return {"doc_type": "cancellation", "case_number": "204417-03-26", "debtor_id": "097155322",
            "addressee": EMPLOYER, "is_signed": "true", **v}


def test_cancellation_info_ok_closes_case():
    info = cancellation_info(cancel(), ACTIVE, EMPS)
    assert info["level"] == "ok" and "1450" in info["text"]


def test_cancellation_info_warns_on_unknown_case_and_id_mismatch():
    assert cancellation_info(cancel(case_number="111111-01-26"), ACTIVE, EMPS)["level"] == "warn"
    assert cancellation_info(cancel(debtor_id="123456782"), ACTIVE, EMPS)["level"] == "warn"


def test_cancellation_info_none_for_orders():
    assert cancellation_info({"doc_type": "order"}, ACTIVE, EMPS) is None
