"""Business rules: protected table, category mapping (later: classify, dedupe, match, calculate)."""
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf

PROCEDURE_DIR = Path(__file__).resolve().parent.parent / "data"
PROCEDURE_GLOB = "נוהל עיקולי שכר (עודכן *).pdf"

LABELS = {
    "single": "יחיד",
    "couple": "בני זוג",
    "couple_1": "בני זוג + ילד",
    "couple_2plus": "בני זוג + 2 ילדים ומעלה",
    "single_parent_1": "הורה יחיד + ילד",
    "single_parent_2plus": "הורה יחיד + 2 ילדים ומעלה",
}


def find_procedure(folder=PROCEDURE_DIR) -> tuple[Path, int, int]:
    """Newest procedure PDF by the MM-YYYY in its file name -> (path, month, year)."""
    found = []
    for p in Path(folder).glob(PROCEDURE_GLOB):
        m = re.search(r"\(עודכן (\d{2})-(\d{4})\)", p.name)
        if m:
            found.append((int(m[2]), int(m[1]), p))
    if not found:
        raise FileNotFoundError(f"no '{PROCEDURE_GLOB}' in {folder}")
    year, month, path = max(found)
    return path, month, year


def _label_to_key(label: str) -> str:
    """Map a PDF label to a key by its words, not their order (the PDF text layer is RTL-scrambled)."""
    kids = "2plus" if "2" in label else "1" if "ילד" in label else None
    if "הורה יחיד" in label:
        return f"single_parent_{kids}"
    if "בני זוג" in label:
        return f"couple_{kids}" if kids else "couple"
    if "יחיד" in label and not kids:
        return "single"
    raise ValueError(f"unknown protected-table label: {label!r}")


def parse_protected_amounts(text: str) -> dict[str, Decimal]:
    """Section 3 of the procedure: '<label> ₪ <amount>' rows between the table intro and
    'מעדכנים כל ינואר'. Any surprise raises: a wrong protected amount means over-deduction."""
    m = re.search(r"הסכומים המוגנים(.*?)את הטבלה מעדכנים", text, re.S)
    if not m:
        raise ValueError("protected-amounts table not found in the procedure")
    amounts = {}
    for label, amount in re.findall(r"([^₪]*)₪\s*([\d,]+)", m[1]):
        key = _label_to_key(label.split("לחודש")[-1])  # drop the intro sentence before the 1st row
        if key in amounts:
            raise ValueError(f"protected-table category appears twice: {LABELS[key]}")
        amounts[key] = Decimal(amount.replace(",", ""))
    if amounts.keys() != LABELS.keys():
        missing = ", ".join(LABELS[k] for k in LABELS.keys() - amounts.keys())
        raise ValueError(f"protected table is missing categories: {missing}")
    return amounts


def load_protected_table(folder=PROCEDURE_DIR, today: date | None = None) -> dict:
    """Read the protected-amounts table from the newest procedure PDF, on every run.
    The procedure says the table is updated every January, so it is valid to the end of
    its update year. If that year is past, `warning` holds the BR-16 text; otherwise None."""
    path, month, year = find_procedure(folder)
    with pymupdf.open(path) as doc:
        text = "".join(page.get_text() for page in doc)
    version = f"{month:02d}-{year}"
    valid_to = date(year, 12, 31)
    warning = (
        f"חושב לפי טבלה מ-{version} – לא מאושר לשימוש"
        if valid_to.year < (today or date.today()).year
        else None
    )
    return {
        "source": path.name,
        "valid_to": valid_to,
        "amounts": parse_protected_amounts(text),
        "labels": LABELS,
        "warning": warning,
    }


MARRIED = {"נשוי", "נשואה"}
SINGLE = {"רווק", "רווקה", "גרוש", "גרושה"}
DIVORCED = {"גרוש", "גרושה"}
SINGLE_PARENT = "הורה יחיד"


def category(status: str, kids) -> str | None:
    """Map marital status + number of kids to a protected-table key (PRD §5).
    Returns None when the case must go to Ronit as an exception (BR-15):
    empty/unknown status, missing kids, or a combination not in the mapping."""
    status = (status or "").strip()
    try:
        kids = int(kids)
    except (TypeError, ValueError):
        return None
    if kids < 0:
        return None
    if status in MARRIED:
        return ("couple", "couple_1", "couple_2plus")[min(kids, 2)]
    if status in SINGLE and kids == 0:
        return "single"
    # A1 assumption: divorced with kids is treated as single parent (open question 8).
    if (status == SINGLE_PARENT or status in DIVORCED) and kids >= 1:
        return "single_parent_1" if kids == 1 else "single_parent_2plus"
    return None
