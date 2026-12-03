"""Business rules: protected table, category mapping, classify + dedupe, employee match (later: calculate)."""
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf

from .common import normalize_case_number, normalize_id, parse_amount, parse_date, same_employer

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


# --- Phase 3: classification & dedupe ----------------------------------------------------

ALIMONY = "מזונות"


def classify(records: list[dict], active_rows: list[dict], summary_rows: list[dict] = ()) -> dict:
    """Route every human-approved record (BR-17) by doc_type and handle each case once (BR-07).

    Returns lists: orders (go on to Phase 4), cancellations (case -> closed), notes,
    notices, summary_lists, duplicates, exceptions (to Ronit, with rule + reason), and
    summary_pending / summary_known from the bureau's summary CSV (BR-05: never an order).
    Records are handled in received-date order, so the first copy of a case is kept and a
    later resend only marks it urgent."""
    active = {normalize_case_number(r["מספר_תיק"]): r for r in active_rows}
    out = {k: [] for k in ("orders", "cancellations", "notes", "notices", "summary_lists",
                           "duplicates", "exceptions", "summary_pending", "summary_known")}
    kept = {}  # case number -> order entry, for in-run duplicates

    def exception(rec, rule, reason):
        out["exceptions"].append({"record": rec, "rule": rule, "reason": reason})

    for rec in sorted(records, key=lambda r: (r["received_date"] or date.max, r["source_file"], r["page"])):
        doc_type, case = rec["doc_type"], rec["case_number"]
        if doc_type == "order":
            if ALIMONY in (rec.get("case_type") or ""):
                exception(rec, "BR-04", "תיק מזונות: לא מחשבים. להחלטת רונית")
            elif not same_employer(rec.get("addressee")):
                exception(rec, "BR-19", f"הצו לא ממוען למעסיק (נמען: {rec.get('addressee') or 'חסר'})")
            elif rec.get("is_signed") is not True:
                exception(rec, "BR-19", "אין חתימה או חותמת של הלשכה (או שלא אושרה)")
            elif not case:
                exception(rec, "BR-15", "חסר מספר תיק")
            elif case in kept:
                kept[case]["urgent"] |= rec["is_resend"]
                out["duplicates"].append({"record": rec, "rule": "BR-07",
                                          "reason": f"כפילות: התיק כבר התקבל ב-{kept[case]['record']['source_file']}"})
            elif case in active:
                out["duplicates"].append({"record": rec, "rule": "BR-07",
                                          "reason": "התיק כבר פעיל ב-עיקולים_פעילים.csv. לא נוסף ניכוי שני"})
            else:
                kept[case] = {"record": rec, "urgent": rec["is_resend"]}
                out["orders"].append(kept[case])
        elif doc_type == "cancellation":
            if case in active:
                out["cancellations"].append({"record": rec, "active_row": active[case], "status": "closed",
                                             "deduction": 0, "rule": "BR-09"})
            else:
                exception(rec, "BR-09", f"הודעת ביטול לתיק שלא מופיע ב-עיקולים_פעילים.csv ({case or 'חסר'})")
        elif doc_type == "internal_note":
            out["notes"].append({"record": rec, "rule": "BR-06", "reason": "פתק פנימי: מתעדים. הניכוי לא משתנה"})
        elif doc_type == "general_notice":
            out["notices"].append({"record": rec, "reason": "הודעה כללית: מתעדים בלבד"})
        elif doc_type == "summary_list":
            out["summary_lists"].append({"record": rec, "rule": "BR-05", "reason": "רשימת ריכוז: אינה צו"})
        elif doc_type == "unreadable":
            exception(rec, "BR-15", "מסמך לא קריא")
        else:
            exception(rec, "BR-15", f"סוג מסמך לא מוכר: {doc_type}")

    # BR-05: the summary list is not an order. Report cases still waiting for a signed order.
    # No dedupe against it (PRD Phase 3): it only reports.
    for row in summary_rows:
        case = normalize_case_number(row["מס' תיק"])
        entry = {"case_number": case, "debtor_name": row["שם החייב"], "row": row}
        if case in active:
            out["summary_known"].append({**entry, "reason": "כבר פעיל ב-עיקולים_פעילים.csv"})
        elif case in kept:
            out["summary_known"].append({**entry, "reason": "התקבל צו חתום בריצה זו"})
        else:
            out["summary_pending"].append({**entry, "reason": "ממתין לצו חתום. לא מנכים לפי הרשימה"})
    return out


# --- Phase 4: employee match & routing ---------------------------------------------------

# ponytail: fixed sanity ceiling for monthly net (Liat Mizrahi: 128,000). Move to config if it varies.
NET_SANITY_MAX = Decimal("50000")
DAILY = "יומי"


def _squash_name(name) -> str:
    """Names equal up to spaces, dashes and quotes ('שירה כהן טל' == 'שירה כהן-טל')."""
    return re.sub(r"[\s\-‐-―\"'״׳]", "", name or "")


def match_employees(orders: list[dict], employees: list[dict]) -> dict:
    """Give every order from classify() one decision (BR-02, BR-10, BR-15).

    Returns lists: matched (go on to Phase 5), not_employed (reply 'not employed', with the
    leave date if any), exceptions (to Ronit). Alimony is already routed out by classify(),
    by case_type only (A11): the employee file has no alimony field."""
    by_id = {normalize_id(e["תעודת_זהות"]): e for e in employees}
    by_name = {}
    for e in employees:
        by_name.setdefault(_squash_name(e["שם_מלא"]), []).append(e)
    out = {"matched": [], "not_employed": [], "exceptions": []}

    def exception(entry, rule, reason, employee=None):
        out["exceptions"].append({"record": entry["record"], "rule": rule, "reason": reason,
                                  "employee": employee, "urgent": entry["urgent"]})

    for entry in orders:
        rec = entry["record"]
        emp = by_id.get(rec["debtor_id"]) if rec["debtor_id"] else None  # BR-02: ID only
        if emp is None:
            same_name = by_name.get(_squash_name(rec["debtor_name"]), [])
            if same_name:
                ids = ", ".join(e["תעודת_זהות"] for e in same_name)
                exception(entry, "BR-02", f"ת.ז חשודה: {rec['debtor_id']} לא נמצאה, אבל יש עובד באותו שם "
                                          f"({ids})", same_name[0])
            else:
                out["not_employed"].append({**entry, "employee": None, "left_on": None, "rule": "BR-10",
                                            "reason": "לא נמצא עובד עם ת.ז זו"})
            continue
        left_on = parse_date(emp["סיום_עבודה"])
        order_date = rec["doc_date"] or rec["received_date"]
        if left_on and order_date and left_on < order_date:
            out["not_employed"].append({**entry, "employee": emp, "left_on": left_on, "rule": "BR-10",
                                        "reason": f"העובד עזב ב-{left_on:%d.%m.%Y}, לפני תאריך הצו"})
            continue
        if rec["debt_amount"] is None:
            exception(entry, "BR-15", "סכום החוב חסר או לא קריא", emp)
            continue
        flagged = "debt_amount" in (rec.get("check_first") or "")
        if flagged and (rec.get("status") or "").strip().lower() != "corrected":
            amount_warnings = [w for w in rec["warnings"] if "סכום" in w] or rec["warnings"]
            exception(entry, "BR-15", "סכום לא ברור: " + " | ".join(amount_warnings), emp)
            continue
        cat = category(emp["מצב_משפחתי"], emp["מספר_ילדים"])
        if cat is None:
            exception(entry, "BR-15", f"חסר נתון לחישוב: מצב משפחתי '{emp['מצב_משפחתי'] or 'ריק'}', "
                                      f"ילדים '{emp['מספר_ילדים']}'", emp)
            continue
        net = parse_amount(emp["שכר_נטו_חודש_אחרון"])
        if net is None or net < 0 or net > NET_SANITY_MAX:
            exception(entry, "BR-15", f"נטו לא סביר: {emp['שכר_נטו_חודש_אחרון'] or 'חסר'} "
                                      f"(סף: {NET_SANITY_MAX:,})", emp)
            continue
        warnings = []
        if _squash_name(rec["debtor_name"]) != _squash_name(emp["שם_מלא"]):
            warnings.append(f"השם בצו ({rec['debtor_name']}) שונה מהשם בקובץ ({emp['שם_מלא']})")
        daily = emp["סוג_שכר"] == DAILY
        if daily:
            warnings.append("שכר יומי – הסכום ישתנה מחודש לחודש")  # A10: not an exception
        out["matched"].append({**entry, "employee": emp, "category": cat, "net": net, "daily": daily,
                               "warnings": warnings})
    return out
