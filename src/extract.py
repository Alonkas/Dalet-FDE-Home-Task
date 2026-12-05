"""Phase 2: intake, extraction and the human-review file (PRD §9, Phase 2).

Flow: scan inbox -> split each file into units (one per PDF page / image / text) ->
Claude extracts the §7 fields -> code cross-checks amounts -> output/extracted.json +
output/review.csv. Claude only reads documents; every decision is made later in code.
"""
import base64
import csv
import difflib
import json
import os
import re
import shutil
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pymupdf

from .common import EMPLOYER, normalize_case_number, normalize_id, parse_amount, parse_date, same_employer
from .rules import _squash_name

DOC_TYPES = ["order", "cancellation", "general_notice", "internal_note", "summary_list", "unreadable"]
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
LOW_CONFIDENCE = 0.8
RENDER_DPI = 150

# --- intake ---------------------------------------------------------------------------

def scan_inbox(inbox) -> list[dict]:
    """BR-01: every file in the inbox is logged on the day it is processed."""
    inbox = Path(inbox)
    if not inbox.is_dir():
        raise FileNotFoundError(f"inbox folder not found: {inbox}")
    today = date.today().strftime("%d.%m.%Y")
    return [{"file": p.name, "path": str(p.resolve()), "logged_on": today}
            for p in sorted(inbox.iterdir()) if p.is_file()]


def split_units(path) -> list[dict]:
    """One file -> units to extract. A unit is one PDF page, one image or one text file.
    Unreadable files (encrypted / empty / unsupported) come back as a single unit with
    `unreadable` set, so they become an exception and never crash the run."""
    path = Path(path)
    base = {"source_file": path.name, "path": str(path), "page": 1,
            "text_layer": None, "image_b64": None, "media_type": None, "unreadable": None}
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            doc = pymupdf.open(path)
        except Exception as e:  # corrupt file: exception for Ronit, not a crash
            return [{**base, "unreadable": f"PDF לא נפתח: {e}"}]
        with doc:
            if doc.needs_pass:
                return [{**base, "unreadable": "PDF מוצפן (נדרשת סיסמה)"}]
            pages = [(pg.get_text().strip(), bool(pg.get_images())) for pg in doc]
            if not any(text or imgs for text, imgs in pages):
                return [{**base, "unreadable": "PDF ריק (אין טקסט ואין תמונה)"}]
            return [{**base, "page": i + 1, "text_layer": text or None, "media_type": "image/png",
                     "image_b64": base64.b64encode(pg.get_pixmap(dpi=RENDER_DPI).tobytes("png")).decode()}
                    for i, (pg, (text, _)) in enumerate(zip(doc, pages))]
    if ext in IMAGE_TYPES:
        return [{**base, "media_type": IMAGE_TYPES[ext],
                 "image_b64": base64.b64encode(path.read_bytes()).decode()}]
    if ext == ".txt":
        return [{**base, "text_layer": path.read_text(encoding="utf-8-sig")}]
    return [{**base, "unreadable": f"סוג קובץ לא נתמך: {ext}"}]

# --- Claude extraction ----------------------------------------------------------------

_STR = {"type": ["string", "null"]}
FIELDS = {
    "doc_type": {"type": "string", "enum": DOC_TYPES},
    "case_number": _STR, "debtor_name": _STR, "debtor_id": _STR, "creditor": _STR,
    "case_type": _STR, "debt_amount": _STR, "debt_amount_words_text": _STR, "monthly_alimony": _STR,
    "doc_date": _STR, "received_stamp_date": _STR, "reply_deadline": _STR,
    "is_resend": {"type": "boolean"}, "is_handwritten": {"type": "boolean"}, "addressee": _STR,
    "has_signature_or_stamp": {"type": ["boolean", "null"]}, "has_registrar_signoff": {"type": ["boolean", "null"]},
    "bureau_address": _STR, "confidence": {"type": "number"},
    "warnings": {"type": "array", "items": {"type": "string"}},
    "boxes": {"type": "object", "additionalProperties": False, "required": ["debtor_id", "debt_amount"],
              # plain arrays, not nullable: the API allows at most 16 union-typed parameters
              "properties": {f: {"type": "array", "items": {"type": "number"}}
                             for f in ("debtor_id", "debt_amount")}},
}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["documents"],
    "properties": {"documents": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": list(FIELDS), "properties": FIELDS}}},
}

PROMPT = f"""You extract data from Israeli enforcement-office (הוצאה לפועל) documents sent to the
employer {EMPLOYER}. Return one entry in `documents` for every separate document you see
(a page can hold more than one order). Copy values exactly as written; never guess.

doc_type: order (salary garnishment order / notice of garnishment; both "צו עיקול משכורת: הודעה
למחזיק" and "הודעה על עיקול שכר עבודה" are orders), cancellation (notice that a
garnishment is cancelled), general_notice (bureau notice with no case action), internal_note
(a note written inside the company, e.g. handwritten), summary_list (a list/table of several
cases - not an order), unreadable (you cannot read it).

Rules:
- Read every value from the IMAGE when there is one. A text layer may be given only as a
  reference; it can differ from the image. Do not copy it over what the image shows.
- Amounts: digits only, no ₪ and no thousands separators, e.g. "15300.00".
  debt_amount = the amount in digits. debt_amount_words_text = if the amount is ALSO written in
  words, copy those Hebrew words exactly, letter by letter (do NOT convert them to digits; code
  does that), otherwise null. monthly_alimony = the monthly
  alimony amount in alimony (מזונות) cases, otherwise null. In alimony cases debt_amount is the
  past debt (חוב עבר).
- Dates: DD.MM.YYYY (convert 9.11.26 -> 09.11.2026). doc_date = the date of the document.
  received_stamp_date = the date on a "received" (התקבל / קבלתי) stamp, or null if no stamp.
  reply_deadline = the date by which the holder must reply.
- debtor_id: digits only, as written. case_number: as written (e.g. 612077-02-26).
- case_type: the case type as written (e.g. ביצוע שטר, מזונות, חוב ארנונה).
- is_resend: true only if the document says it is a repeat/resend (e.g. "משלוח חוזר").
- is_handwritten: true if the main text of the document is written by hand (not printed or typed).
  A handwritten signature or date on a printed document does not count.
- addressee: the holder/employer the document is addressed to.
- Report what you SEE; code decides validity. has_signature_or_stamp: a handwritten signature
  or an official bureau stamp is visible (a "received" stamp of the employer does not count).
  has_registrar_signoff: a printed sign-off of the registrar/bureau (e.g. "רשם ההוצאה לפועל")
  is present. Use null for either when you cannot tell (e.g. a typed transcription of a fax
  whose original is elsewhere).
- bureau_address: the bureau name as in the header (e.g. "לשכת ההוצאה לפועל חיפה"), plus a street
  address only if one is printed. Not the department (e.g. "מחלקת עיקולים אצל צד שלישי").
- For internal notes: debtor_name = the employee the note is about. That name is in the body
  text, usually in the first sentence (e.g. "<name> from the warehouse says..."). Never use the
  greeting (e.g. "רונית"), the writer's sign-off, or a word standing alone on the page (e.g.
  "תרגיל"). Put the case number if written.
- warnings: one short Hebrew sentence per problem: a field hidden or covered (e.g. a stamp over
  the amount), hard to read, anything unusual. Every document here carries the banner
  "מסמך בדוי לצורכי תרגיל..." - ignore it and never warn about it. Do not warn that a
  signature/stamp is missing: the two fields above already record that. Do not warn about
  doc_type: choose one. Do not warn when the amount in digits differs from the words or from
  the text layer: code checks those (do warn when the amount is hidden or unreadable).
- boxes: where debtor_id and debt_amount (the digits) are written on the image, as
  [x0, y0, x1, y1] fractions of the image width/height (0..1, top-left origin). [] if the
  value is not on the image or there is no image. Used only to highlight it for the reviewer.
- confidence: 0..1 for the whole entry. Use null for any field that is not present."""


def _load_dotenv(path=".env"):
    """Minimal .env reader (stdlib only): KEY=VALUE lines, existing env vars win."""
    p = Path(path)
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and not k.strip().startswith("#") and v.strip():
                os.environ.setdefault(k.strip(), v.strip())


def claude_extract(unit: dict, hint: str | None = None) -> list[dict]:
    """Send one unit to Claude (Vision + structured output). Returns raw `documents`."""
    import anthropic

    _load_dotenv()
    client = anthropic.Anthropic()
    content = []
    if unit["image_b64"]:
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": unit["media_type"], "data": unit["image_b64"]}})
    text = f"File: {unit['source_file']}, page {unit['page']}."
    if unit["text_layer"]:
        label = "Text layer of this PDF page (reference only)" if unit["image_b64"] else "Document text"
        text += f"\n\n{label}:\n{unit['text_layer']}"
    if hint:
        text += f"\n\nA reviewer rejected the previous extraction of this page. Reviewer note: {hint}"
    content.append({"type": "text", "text": text})

    response = client.beta.messages.create(
        model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": os.environ.get("CLAUDE_EFFORT", "medium"),
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        system=PROMPT,
        messages=[{"role": "user", "content": content}],
    )
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"extraction stopped: {response.stop_reason}")
    return json.loads(next(b.text for b in response.content if b.type == "text"))["documents"]

# --- cross-checks (code, not the model) -----------------------------------------------

# "₪ 15,300.00" or "15,300.00 ₪" on one line. Not \s: a date on the line above must not match.
_NUM = r"(?<![\d.,])(\d+(?:,\d{3})*(?:\.\d{2})?)(?![\d.,]*\d)"
_TEXT_AMOUNT = re.compile(rf"₪[ \t]*{_NUM}|{_NUM}[ \t]*₪")


def _amount(value):
    try:
        return parse_amount(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


def _date(value):
    try:
        return parse_date(value) if value else None
    except ValueError:
        return None


_UNITS = {
    "אחד": 1, "אחת": 1, "שניים": 2, "שנים": 2, "שתיים": 2, "שתים": 2, "שני": 2, "שתי": 2,
    "שלוש": 3, "שלושה": 3, "שלושת": 3, "ארבע": 4, "ארבעה": 4, "ארבעת": 4, "חמש": 5, "חמישה": 5,
    "חמשת": 5, "שש": 6, "שישה": 6, "ששת": 6, "שבע": 7, "שבעה": 7, "שבעת": 7, "שמונה": 8, "שמונת": 8,
    "תשע": 9, "תשעה": 9, "תשעת": 9, "עשר": 10, "עשרה": 10, "עשרת": 10,
    "עשרים": 20, "שלושים": 30, "ארבעים": 40, "חמישים": 50, "שישים": 60, "שבעים": 70,
    "שמונים": 80, "תשעים": 90, "מאה": 100, "מאתיים": 200, "אלפיים": 2000,
}
_SKIP = {"שקלים", "שקל", "חדשים", "חדש", "ש\"ח", "שח", "בלבד", "סך", "₪"}


def hebrew_words_to_number(text: str) -> Decimal | None:
    """'אלף שמונה מאות ותשעים שקלים חדשים' -> 1890. None if any word is not understood
    (then the row is flagged): a wrong amount must never pass silently."""
    total = current = 0
    words = re.sub(r"[(),.\-־]", " ", text or "").split()
    if not words:
        return None
    for w in words:
        if w not in _UNITS and w not in _SKIP and w not in ("מאות", "אלף", "אלפים") and w.startswith("ו"):
            w = w[1:]
        if w in _SKIP:
            continue
        if w == "מאות":
            current *= 100
        elif w in ("אלף", "אלפים"):
            total += (current or 1) * 1000
            current = 0
        elif w in _UNITS:
            if _UNITS[w] >= 1000:
                total += _UNITS[w]
            else:
                current += _UNITS[w]
        else:
            return None
    return Decimal(total + current) or None


_DEPARTMENT = re.compile(r"מחלק|מזכירות")


def normalize_bureau(value) -> str | None:
    """Same bureau -> same text on every run (the model picks a different span each time):
    keep the bureau name and any street address, drop the department part and '(תרגיל)'.
    Splits on ',' and on a spaced dash only, so a city like 'תל אביב-יפו' stays whole."""
    parts = (re.sub(r"\s*\(תרגיל\)", "", p).strip() for p in re.split(r",|\s[-–]\s", value or ""))
    return ", ".join(p for p in parts if p and not _DEPARTMENT.search(p)) or None


def _last_name(name: str) -> str:
    return name.replace("-", " ").split()[-1] if name and name.split() else ""


def similar_employees(name, known_names) -> list[str]:
    """Employees whose last name is close to the note's last word (handwriting: 'פוך פרנץ' -> דוד פרץ).
    Last name only: a full-name match also hits stray words ('תרגיל' -> תומר גבאי).
    ponytail: 0.8 fits the 3 misreads seen in the November runs; tune if it suggests strangers."""
    last = _last_name(name)
    return [n for n in known_names if last and difflib.SequenceMatcher(None, last, _last_name(n)).ratio() >= 0.8]


def check_record(raw: dict, unit: dict, known_names: list | None = None) -> dict:
    """Normalize one extracted entry and add the code-side checks of Phase 2:
    digits vs words vs PDF text layer, received date (A4), and fields to check first.
    known_names: full names from עובדים.csv; an internal note naming nobody there is flagged,
    with the employees whose last name is close as a suggestion."""
    warnings = list(raw.get("warnings") or [])
    model_warnings = len(warnings)
    flags = []

    case = normalize_case_number(raw.get("case_number") or "") or None
    try:
        debtor_id = normalize_id(raw["debtor_id"]) if raw.get("debtor_id") else None
    except ValueError:
        debtor_id = raw["debtor_id"]
        flags.append("debtor_id")
        warnings.append(f"ת.ז לא תקינה: {raw['debtor_id']}")

    debt = _amount(raw.get("debt_amount"))
    words_text = raw.get("debt_amount_words_text")
    words = hebrew_words_to_number(words_text) if words_text else None
    if words_text and words is None:
        flags.append("debt_amount")
        warnings.append(f"לא הצלחתי לפרש את הסכום במילים: {words_text}")
    if raw.get("debt_amount") and debt is None:
        flags.append("debt_amount")
        warnings.append(f"סכום לא מספרי: {raw['debt_amount']}")
    if words is not None and debt is not None and words != debt:
        flags.append("debt_amount")
        warnings.append(f"סכום בספרות ({debt:,}) שונה מהסכום במילים ({words:,})")

    # PDF pages: the text layer is a second source. A debt amount that is not in it -> flag.
    text_amount = None
    if unit["text_layer"] and unit["image_b64"] and debt is not None:
        found = {parse_amount(a or b) for a, b in _TEXT_AMOUNT.findall(unit["text_layer"])}
        if debt in found:
            text_amount = debt
        elif found:
            text_amount = max(found)
            flags.append("debt_amount")
            warnings.append(f"סכום בתמונה ({debt:,}) שונה משכבת הטקסט "
                            f"({', '.join(f'{a:,}' for a in sorted(found))})")
    if "debt_amount" in flags:  # code has the exact amount check: drop the model's own amount remarks
        warnings = [w for w in warnings[:model_warnings] if "סכום" not in w] + warnings[model_warnings:]

    for field in ("doc_date", "received_stamp_date", "reply_deadline"):
        if raw.get(field) and _date(raw[field]) is None:
            flags.append(field)
            warnings.append(f"תאריך לא תקין ב-{field}: {raw[field]}")
    doc_date = _date(raw.get("doc_date"))
    received = _date(raw.get("received_stamp_date")) or doc_date  # A4

    # A12: signed = signature/stamp OR printed registrar sign-off. Both unknown -> None (review).
    seen = (raw.get("has_signature_or_stamp"), raw.get("has_registrar_signoff"))
    is_signed = True if True in seen else False if seen == (False, False) else None

    doc_type = raw.get("doc_type") or "unreadable"
    if doc_type == "order":
        if not same_employer(raw.get("addressee")):
            flags.append("addressee")
        if is_signed is not True:
            flags.append("is_signed")
        for field, value in (("case_number", case), ("debtor_id", debtor_id), ("debt_amount", debt),
                             ("reply_deadline", raw.get("reply_deadline"))):
            if not value:
                flags.append(field)
    elif doc_type == "cancellation":  # BR-09: classify() needs these to close the right case
        if not same_employer(raw.get("addressee")):
            flags.append("addressee")
        if is_signed is not True:
            flags.append("is_signed")
        flags += [f for f, v in (("case_number", case), ("debtor_id", debtor_id)) if not v]
    name = raw.get("debtor_name")
    if doc_type == "internal_note" and known_names is not None \
            and _squash_name(name) not in {_squash_name(n) for n in known_names}:
        flags.append("debtor_name")
        hint = similar_employees(name, known_names)
        warnings.append(f"השם בפתק ({name or 'חסר'}) לא נמצא ב-עובדים.csv"
                        + (f". אולי: {', '.join(hint)}" if hint else ""))
    confidence = float(raw.get("confidence") or 0)
    if confidence < LOW_CONFIDENCE:
        flags.append("confidence")
    if warnings:
        flags.append("warnings")

    return {
        "source_file": unit["source_file"], "page": unit["page"], "scan_path": unit["path"],
        "doc_type": doc_type, "case_number": case, "debtor_name": raw.get("debtor_name"),
        "debtor_id": debtor_id, "creditor": raw.get("creditor"), "case_type": raw.get("case_type"),
        "debt_amount": debt, "debt_amount_words_text": words_text, "debt_amount_words": words,
        "debt_amount_text_layer": text_amount,
        "monthly_alimony": _amount(raw.get("monthly_alimony")),
        "doc_date": doc_date, "received_date": received, "reply_deadline": _date(raw.get("reply_deadline")),
        "is_resend": bool(raw.get("is_resend")), "is_handwritten": bool(raw.get("is_handwritten")),
        "addressee": raw.get("addressee"),
        "is_signed": is_signed, "bureau_address": normalize_bureau(raw.get("bureau_address")),
        "confidence": confidence, "warnings": warnings,
        "boxes": json.dumps(raw["boxes"]) if raw.get("boxes") else None,
        "check_first": list(dict.fromkeys(flags)), "review_status": "pending", "reviewed_by": None,
    }


def unreadable_record(unit: dict, reason: str) -> dict:
    return check_record({"doc_type": "unreadable", "confidence": 0, "warnings": [reason]}, unit)

# --- review.csv (HITL, BR-17) -----------------------------------------------------------

REVIEW_COLUMNS = [
    "row_id", "status", "reviewed_by", "note", "check_first", "warnings",
    "source_file", "page", "scan_path", "doc_type", "case_number", "debtor_name", "debtor_id",
    "creditor", "case_type", "debt_amount", "debt_amount_words_text", "debt_amount_words",
    "debt_amount_text_layer",
    "monthly_alimony", "doc_date", "received_date", "reply_deadline", "is_resend", "is_handwritten", "addressee",
    "is_signed", "bureau_address", "confidence", "supersedes", "period", "boxes",
]


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, list):
        return " | ".join(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def write_review(rows: list[dict], path):
    """Flagged rows first, so the reviewer checks them first. utf-8-sig so Excel shows Hebrew."""
    rows = sorted(rows, key=lambda r: (not r.get("check_first"), r["row_id"]))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, REVIEW_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: _cell(r.get(c)) for c in REVIEW_COLUMNS})


def read_review(path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{c: row.get(c) or "" for c in REVIEW_COLUMNS} for row in csv.DictReader(f)]


def row_to_record(row: dict) -> dict:
    """A reviewed CSV row (possibly corrected by hand) -> typed record for Phase 3+.
    A bad value in a corrected row raises ValueError; the caller makes it an exception."""
    boolean = {"true": True, "false": False, "": None}
    rec = dict(row)
    rec["page"] = int(row["page"] or 1)
    rec["case_number"] = normalize_case_number(row["case_number"]) or None
    rec["debtor_id"] = normalize_id(row["debtor_id"]) if row["debtor_id"] else None
    for f in ("debt_amount", "debt_amount_words", "debt_amount_text_layer", "monthly_alimony"):
        rec[f] = parse_amount(row[f])
    for f in ("doc_date", "received_date", "reply_deadline"):
        rec[f] = parse_date(row[f])
    for f in ("is_resend", "is_signed", "is_handwritten"):
        value = row[f].strip().lower()
        if value not in boolean:
            raise ValueError(f"{f} must be true/false, got {row[f]!r}")
        rec[f] = boolean[value]
    rec["warnings"] = [w for w in row["warnings"].split(" | ") if w]
    return rec


def load_review(path) -> dict:
    """process side of HITL (BR-17): approved/corrected -> continue; unclear/empty/unknown ->
    exception; re_extract -> redo list unless a newer row supersedes it; unreadable -> exception."""
    rows = read_review(path)
    superseded = {r["supersedes"] for r in rows if r["supersedes"]}
    out = {"approved": [], "exceptions": [], "redo": []}
    for row in rows:
        status = row["status"].strip().lower()
        if status == "re_extract":
            if row["row_id"] not in superseded:
                out["redo"].append(row)
        elif row["doc_type"] == "unreadable":
            out["exceptions"].append({**row, "reason": "קובץ לא קריא: " + row["warnings"]})
        elif status in ("approved", "corrected"):
            try:
                out["approved"].append(row_to_record(row))
            except ValueError as e:
                out["exceptions"].append({**row, "reason": f"ערך לא תקין בשורה שאושרה: {e}"})
        elif status == "unclear":
            out["exceptions"].append({**row, "reason": "סומן 'לא ברור' באישור האנושי. " + row["note"]})
        else:
            out["exceptions"].append({**row, "reason": "לא אושר באישור האנושי (status ריק או לא מוכר)"})
    return out

# --- the extract command ----------------------------------------------------------------

def _json_default(value):
    if isinstance(value, (date, Decimal)):
        return str(value)
    raise TypeError(type(value))


def _progress_line(i, total, unit, new) -> str:
    """'[ 3/22] scan_x.pdf p1 ... order 612077-02-26 Name 62,000.00 conf 0.95 (!) check: debt_amount'"""
    head = f"[{i:>{len(str(total))}}/{total}] {unit['source_file']} p{unit['page']} ..."
    parts = [" ".join(str(v) for v in (r["doc_type"], r["case_number"], r["debtor_name"],
                                        f"{r['debt_amount']:,}" if r["debt_amount"] is not None else None) if v)
             + f" conf {r['confidence']:.2f}"
             + (f" (!) check: {', '.join(r['check_first'])}" if r["check_first"] else "")
             for r in new]
    return f"{head} {' | '.join(parts)}"


def _print_progress(i, total, unit, new):
    print(_progress_line(i, total, unit, new), flush=True)


def _extract_units(units, extract_fn, hint=None, on_unit=_print_progress, known_names=None) -> list[dict]:
    records = []
    for i, unit in enumerate(units, 1):
        start = len(records)
        if unit["unreadable"]:
            records.append(unreadable_record(unit, unit["unreadable"]))
        else:
            try:
                raws = extract_fn(unit, hint)
            except Exception as e:  # one bad page must not stop the month: it becomes an exception
                raws, error = None, f"החילוץ נכשל: {e}"
            else:
                error = "לא זוהה מסמך בעמוד"
            if raws:
                records.extend(check_record(raw, unit, known_names) for raw in raws)
            else:
                records.append(unreadable_record(unit, error))
        on_unit(i, len(units), unit, records[start:])
    return records


def _write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=_json_default),
                          encoding="utf-8")


def run_extract(inbox, out_dir="output", extract_fn=claude_extract, redo=False, confirm=None,
                period=None, on_unit=_print_progress, employees=None) -> list[dict] | None:
    """extract: inbox -> extracted.json + review.csv (all rows pending).
    extract --redo: re-extract only rows marked re_extract, append new pending rows.
    The old row stays in review.csv for the record; `supersedes` links the new rows to it.
    confirm(intake, units) -> bool is asked before any extraction; False -> None, nothing written.
    period ("MM/YYYY") is a label only: stored in extracted.json and on every row; redo keeps it.
    on_unit(i, total, unit, new_records) is called after each unit (default: one progress line).
    employees: rows of עובדים.csv; if given, an internal note whose name matches no employee is flagged."""
    out = Path(out_dir)
    known = [e["שם_מלא"] for e in employees] if employees else None
    review_path, json_path = out / "review.csv", out / "extracted.json"

    if not redo:
        intake = scan_inbox(inbox)
        units = [u for f in intake for u in split_units(f["path"])]
        if confirm and not confirm(intake, units):
            return None
        out.mkdir(parents=True, exist_ok=True)
        if review_path.exists():  # keep approvals already made: never overwrite without a copy
            backup = out / f"review_{datetime.now():%Y%m%d_%H%M%S}.csv"
            shutil.copy2(review_path, backup)
            print(f"Old review.csv saved as {backup.name}")
        records = _extract_units(units, extract_fn, on_unit=on_unit, known_names=known)
        for i, r in enumerate(records, 1):
            r["row_id"], r["period"] = f"{i:03d}", period
        _write_json(json_path, {"period": period, "intake": intake, "records": records})
        write_review(records, review_path)
        return records

    rows = read_review(review_path)
    archive = json.loads(json_path.read_text(encoding="utf-8")) if json_path.exists() else {"records": []}
    next_id = max(int(r["row_id"]) for r in rows) + 1
    new = []
    for row in sorted(load_review(review_path)["redo"], key=lambda r: r["row_id"]):
        units = [u for u in split_units(row["scan_path"]) if u["page"] == int(row["page"] or 1)]
        for rec in _extract_units(units, extract_fn, hint=row["note"] or None, on_unit=on_unit, known_names=known):
            rec["row_id"], rec["supersedes"], rec["period"] = f"{next_id:03d}", row["row_id"], row["period"]
            next_id += 1
            new.append(rec)
    archive["records"].extend(new)
    _write_json(json_path, archive)
    write_review(rows + new, review_path)
    return new
