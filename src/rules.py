"""Business rules: protected table, category mapping, classify + dedupe, employee match, calculate."""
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


def classify(records: list[dict], active_rows: list[dict], summary_rows: list[dict] = (),
             employees: list[dict] = ()) -> dict:
    """Route every human-approved record (BR-17) by doc_type and handle each case once (BR-07).
    employees: rows of עובדים.csv. A cancellation closes a case only if its ת.ז is the ID of the
    employee who owns that case; without employees every cancellation is an exception (fail safe).

    Returns lists: orders (go on to Phase 4), cancellations (case -> closed), notes,
    notices, summary_lists, duplicates, exceptions (to Ronit, with rule + reason), and
    summary_pending / summary_known from the bureau's summary CSV (BR-05: never an order).
    Records are handled in received-date order, so the first copy of a case is kept and a
    later resend only marks it urgent."""
    active = {normalize_case_number(r["מספר_תיק"]): r for r in active_rows}
    id_by_number = {e["מספר_עובד"]: normalize_id(e["תעודת_זהות"]) for e in employees}
    out ={k: [] for k in ("orders", "cancellations", "notes", "notices", "summary_lists",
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
            # BR-09: a wrong match stops a deduction we must make, so the notice must fit the case.
            row = active.get(case)
            owner_id = id_by_number.get(row["מספר_עובד"]) if row else None
            if row is None:
                exception(rec, "BR-09", f"הודעת ביטול לתיק שלא מופיע ב-עיקולים_פעילים.csv ({case or 'חסר'})")
            elif not same_employer(rec.get("addressee")):
                exception(rec, "BR-09", f"הודעת הביטול לא ממוענת למעסיק (נמען: {rec.get('addressee') or 'חסר'})")
            elif not rec.get("debtor_id"):
                exception(rec, "BR-09", f"אין ת.ז בהודעת הביטול: אי אפשר לוודא שהיא שייכת לתיק {case}")
            elif rec["debtor_id"] != owner_id:
                exception(rec, "BR-09", f"ת.ז בהודעה ({rec['debtor_id']}) שונה מת.ז של בעל התיק {case} "
                                        f"({owner_id or 'לא נמצא ב-עובדים.csv'})")
            else:
                # Open question 16, decided 05.12.2026: an unsigned notice still stops the deduction.
                warnings = [] if rec.get("is_signed") is True else \
                    ["הודעת ביטול לא חתומה: הניכוי הופסק בכל זאת (שאלה פתוחה 16)"]
                out["cancellations"].append({"record": rec, "active_row": row, "status": "closed",
                                             "deduction": 0, "rule": "BR-09", "warnings": warnings})
        elif doc_type == "internal_note" and rec.get("is_handwritten"):
            # BR-20: a name read from handwriting is not reliable (3 live runs, 3 wrong names).
            # Never link it to a garnishment; Ronit decides. The extract-side suggestion goes along.
            hint = next((w.split("אולי: ", 1)[1] for w in rec.get("warnings") or [] if "אולי: " in w), None)
            exception(rec, "BR-20", f"פתק בכתב יד: לא מעובד אוטומטית. השם שנקרא: {rec.get('debtor_name') or 'חסר'}"
                                    + (f". אולי: {hint}" if hint else ""))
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


def parse_net(value) -> Decimal | None:
    """Monthly net from עובדים.csv ('9200' or '9,200'). None if missing, not a number, or
    outside 0..NET_SANITY_MAX: every caller turns None into an exception, never a crash."""
    try:
        net = parse_amount(value)
    except ValueError:
        return None
    return net if net is not None and 0 <= net <= NET_SANITY_MAX else None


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
        net = parse_net(emp["שכר_נטו_חודש_אחרון"])
        if net is None:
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


# --- Phase 5: calculation ----------------------------------------------------------------

ZERO = Decimal(0)


def deduction_for(net: Decimal, protected: Decimal, existing: Decimal, debt: Decimal) -> tuple[Decimal, Decimal]:
    """PRD §6: available = max(0, net - protected - existing); deduction = min(available, debt)."""
    available = max(ZERO, net - protected - existing)
    return available, min(available, debt)


def _note_cases(notes, active_rows, employees) -> tuple[list, list]:
    """BR-06: link each internal note to the employee's active garnishments, by ID, else by name.
    Returns (linked notes with their case numbers, unlinked notes as exceptions)."""
    by_id = {normalize_id(e["תעודת_זהות"]): e["מספר_עובד"] for e in employees}
    linked, unlinked = [], []
    for n in notes:
        rec = n["record"]
        number = by_id.get(rec["debtor_id"]) if rec.get("debtor_id") else None
        name = _squash_name(rec.get("debtor_name"))
        rows = [r for r in active_rows
                if (number and r["מספר_עובד"] == number) or (not number and name and _squash_name(r["שם_מלא"]) == name)]
        if rows:
            linked.append({**n, "cases": [normalize_case_number(r["מספר_תיק"]) for r in rows]})
        else:
            unlinked.append({"record": rec, "rule": "BR-06", "urgent": False,
                             "reason": f"פתק פנימי שלא שויך לעיקול פעיל (שם: {rec.get('debtor_name') or 'חסר'})"})
    return linked, unlinked


def calculate(matched: list[dict], active_rows: list[dict], cancellations: list[dict], notes: list[dict],
              employees: list[dict], table: dict) -> dict:
    """Deduction for every garnishment of every employee: the existing ones in עיקולים_פעילים.csv
    and the new valid orders from match_employees().

    Per employee, garnishments are taken in received-date order (BR-11): the protected amount counts
    once, and each one gets what the earlier ones left. Existing rows: under A6 the balance is
    יתרת_חוב minus ניכוי_בחודש_האחרון, and the existing monthly amount is kept as a ceiling.
    Returns garnishments (one per case), monthly (employee number -> total, BR-18), notes (linked),
    exceptions (BR-13 balance reached 0, unlinked notes, cannot compute)."""
    by_number = {e["מספר_עובד"]: e for e in employees}
    closed = {normalize_case_number(c["active_row"]["מספר_תיק"]): c.get("warnings", []) for c in cancellations}
    linked, exceptions = _note_cases(notes, active_rows, employees)
    disputed = {case for n in linked for case in n["cases"]}

    items = []
    for r in active_rows:
        case = normalize_case_number(r["מספר_תיק"])
        debt, last = parse_amount(r["יתרת_חוב"]) or ZERO, parse_amount(r["ניכוי_בחודש_האחרון"]) or ZERO
        status = "closed" if case in closed else "active_disputed" if case in disputed else "active"
        items.append({"kind": "existing", "row": r, "record": None, "urgent": False, "number": r["מספר_עובד"],
                      "case": case, "creditor": r["זוכה"], "received": parse_date(r["התקבל_בתאריך"]),
                      "balance": max(ZERO, debt - last), "cap": last, "status": status,
                      "notes": [f"הנחה A6: יתרת_חוב {debt:,} היא לפני הניכוי האחרון ({last:,}). "
                                f"יתרה מעודכנת {max(ZERO, debt - last):,} (שאלה פתוחה 10)"]})
    for m in matched:
        rec = m["record"]
        items.append({"kind": "new", "row": None, "record": rec, "urgent": m["urgent"],
                      "number": m["employee"]["מספר_עובד"], "case": rec["case_number"], "creditor": rec["creditor"],
                      "received": rec["received_date"], "balance": rec["debt_amount"], "cap": None,
                      "status": "active", "notes": list(m["warnings"])})
    items.sort(key=lambda i: (i["number"], i["received"] or date.max))

    monthly = {e["מספר_עובד"]: ZERO for e in employees}
    for it in items:
        emp = by_number.get(it["number"])
        it.update(employee=emp, net=None, protected=None, category=None, available=None, case_letter=None,
                  deduction=ZERO)
        if emp and emp["סוג_שכר"] == DAILY and "שכר יומי – הסכום ישתנה מחודש לחודש" not in it["notes"]:
            it["notes"].append("שכר יומי – הסכום ישתנה מחודש לחודש")  # A10
        if it["status"] == "closed":
            it["notes"] += ["בוטל בהודעת ביטול (BR-09). ניכוי 0"] + closed[it["case"]]
        elif it["balance"] <= 0:
            it["status"] = "awaiting_bureau"
            it["notes"].append("היתרה 0: ניכוי 0, ממתין לאישור הלשכה (BR-13)")
            exceptions.append({"record": it["record"] or it["row"], "rule": "BR-13", "urgent": it["urgent"],
                               "employee": emp, "reason": f"תיק {it['case']}: היתרה 0. עוצרים ניכוי, לא סוגרים"})
        else:
            cat = category(emp["מצב_משפחתי"], emp["מספר_ילדים"]) if emp else None
            net = parse_net(emp["שכר_נטו_חודש_אחרון"]) if emp else None
            if cat is None or net is None:
                it["notes"].append("לא חושב: חסר נתון עובד. ניכוי 0 עד החלטה")
                exceptions.append({"record": it["record"] or it["row"], "rule": "BR-15", "urgent": it["urgent"],
                                   "employee": emp, "reason": f"תיק {it['case']}: אי אפשר לחשב ניכוי "
                                                             "(עובד לא נמצא, מצב משפחתי או נטו חסר/לא סביר)"})
                continue
            protected = table["amounts"][cat]
            available, ded = deduction_for(net, protected, monthly[it["number"]], it["balance"])
            if it["cap"] is not None and it["cap"] < ded:
                ded = it["cap"]
                it["notes"].append(f"הניכוי הקיים {it['cap']:,} נשאר: בתוך הפנוי ({available:,})")
            elif it["cap"] is not None and it["cap"] > ded:
                it["notes"].append(f"הניכוי ירד מ-{it['cap']:,} ל-{ded:,}: הפנוי השתנה")
            if available == 0:
                it["notes"].append("נטו קטן מהמוגן: מועסק, ניכוי 0 (BR-12)")
            it.update(net=net, protected=protected, category=cat, available=available, deduction=ded,
                      case_letter="א" if available == 0 else "ב" if available <= it["balance"] else "ג")
            monthly[it["number"]] += ded
            if it["balance"] - ded == 0:
                it["status"] = "awaiting_bureau"
                it["notes"].append("היתרה תגיע ל-0 אחרי הניכוי: ממתין לאישור הלשכה (BR-13)")
                exceptions.append({"record": it["record"] or it["row"], "rule": "BR-13", "urgent": it["urgent"],
                                   "employee": emp, "reason": f"תיק {it['case']}: היתרה תגיע ל-0 אחרי ניכוי "
                                                             f"{ded:,}. עוצרים ניכוי מהחודש הבא, לא סוגרים"})
    for it in items:
        it["new_balance"] = it["balance"] - it["deduction"]
        it["net_to_pay"] = it["net"] - monthly[it["number"]] if it["net"] is not None else None
    return {"garnishments": items, "monthly": monthly, "notes": linked, "exceptions": exceptions}
