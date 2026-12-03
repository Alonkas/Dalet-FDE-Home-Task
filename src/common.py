"""CSV loading and field normalization shared by extract and rules."""
import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def load_csv(path) -> list[dict]:
    """Read a CSV in UTF-8 (with/without BOM) or Windows-1255, with ',' or ';'.

    Free-text preamble lines (like in the bureau summary list) are skipped:
    the header is the first row with the most columns.
    """
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1255")
    delimiter = ";" if text.count(";") > text.count(",") else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]
    width = max(len(r) for r in rows)
    start = next(i for i, r in enumerate(rows) if len(r) == width)
    header = [h.strip() for h in rows[start]]
    return [dict(zip(header, (c.strip() for c in r))) for r in rows[start + 1:]]


def normalize_id(value: str) -> str:
    """Israeli ID: digits only, left-padded to 9 (the summary CSV drops leading zeros)."""
    digits = re.sub(r"\D", "", value or "")
    if not 1 <= len(digits) <= 9:
        raise ValueError(f"invalid ID: {value!r}")
    return digits.zfill(9)


def normalize_case_number(value: str) -> str:
    """Remove whitespace and unify dash variants (OCR often returns en/em dashes)."""
    return re.sub(r"[‐-―]", "-", re.sub(r"\s", "", value or ""))


_DATE = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")


def parse_date(value: str) -> date | None:
    """DD.MM.YYYY or DD/MM/YYYY. Empty -> None (e.g. no end-of-employment date)."""
    if not (value or "").strip():
        return None
    m = _DATE.fullmatch(value.strip())
    if not m:
        raise ValueError(f"invalid date: {value!r}")
    d, mth, y = map(int, m.groups())
    return date(y, mth, d)


def parse_amount(value: str) -> Decimal | None:
    """'18,900.00' / '₪ 4,200' -> Decimal. Empty -> None."""
    cleaned = re.sub(r"[₪,\s]", "", value or "")
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"invalid amount: {value!r}") from None


EMPLOYER = 'חברת הדוגמה בע"מ'


def same_employer(name) -> bool:
    """BR-19: is the document addressed to us? Ignores spaces, quotes and gershayim."""
    squash = lambda s: re.sub(r"[\s\"'״׳.]", "", s or "")
    return bool(name) and squash(name) == squash(EMPLOYER)
