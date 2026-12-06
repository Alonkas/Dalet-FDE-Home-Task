"""Phase 5-6 outputs: updated CSV copies, email drafts, exceptions report, run summary.
Everything goes to output/. The source files are never written (BR-14, A8)."""
import csv
from datetime import date, timedelta
from decimal import Decimal

from .common import normalize_case_number, parse_date
from .rules import LABELS, NET_SANITY_MAX, category, parse_net

ACTIVE_COLUMNS = ["מספר_עובד", "שם_מלא", "מספר_תיק", "זוכה", "יתרת_חוב", "ניכוי_בחודש_האחרון", "התקבל_בתאריך"]
ACTIVE_EXTRA = ["סטטוס", "הערות", "תאריך_עדכון"]
MONTHLY = "ניכוי_עיקול_חודשי"
STATUS_HE = {"active": "פעיל", "active_disputed": "פעיל + הערה", "awaiting_bureau": "ממתין לאישור הלשכה",
             "closed": "סגור"}

# Generic policy questions (PRD §13, 8-16). Case-specific questions come from the exceptions themselves.
POLICY_QUESTIONS = [
    "גרוש/ה עם ילדים: לסווג כהורה יחיד? (הנחה A1)",
    "כשהניכויים שלנו מכסים את כל היתרה שבצו: עוצרים, או ממשיכים עד הודעת ביטול כי ייתכן שנוספו ריבית והוצאות?",
    "ב-עיקולים_פעילים.csv: האם יתרת_חוב היא לפני או אחרי ניכוי_בחודש_האחרון? (הנחה A6. איתי בלום: יתרה 3,600 "
    "וניכוי 3,600)",
    "עובד יומי: לחשב לפי הנטו של החודש האחרון, או לפי ממוצע של כמה חודשים? (הנחה A10)",
    "איך יודעים שעובד כבר משלם מזונות מצו קודם? ב-עיקולים_פעילים.csv אין עמודת סוג תיק (A11)",
    "לעובד יש גם צו מזונות וגם צו רגיל: מי קודם, והאם הסכום המוגן משתנה?",
    "צו בלי חתימה בכתב יד ובלי חותמת, רק עם 'רשם ההוצאה לפועל' מודפס: האם הוא תקף? (A12)",
    "מאיפה לוקחים את כתובת הלשכה לתשובה? בצווים מופיע רק שם הלשכה והעיר",
    "הודעת ביטול בלי חתימה או חותמת: להפסיק לנכות, או קודם לאמת מול הלשכה?",
]


def money(value) -> str:
    if value is None:
        return "–"
    q = Decimal(value).quantize(Decimal("0.01"))
    return f"{q:,.2f}".removesuffix(".00")


def plain(value) -> str:
    """CSV amount like the source files: '39650', '1150.50'."""
    return f"{Decimal(value).quantize(Decimal('0.01'))}".removesuffix(".00")


def ddmm(d) -> str:
    return d.strftime("%d.%m.%Y") if isinstance(d, date) else (d or "")


def cell(text) -> str:
    """Markdown table cell: no pipes, no line breaks."""
    return str(text if text is not None else "").replace("|", "/").replace("\n", " ") or "–"


# --- dates: urgent / overdue (A5) --------------------------------------------------------

def work_days_until(today: date, deadline: date) -> int:
    """Israeli work days (Sun-Thu) after today, up to and including the deadline."""
    days, d = 0, today
    while d < deadline:
        d += timedelta(days=1)
        days += d.weekday() not in (4, 5)  # Fri, Sat
    return days


def timing(deadline, today: date, urgent=False) -> str:
    if deadline and deadline < today:
        return "באיחור"
    if urgent or (deadline and work_days_until(today, deadline) < 3):
        return "דחוף"
    return ""


def _deadline(rec) -> date | None:
    value = (rec or {}).get("reply_deadline")
    if isinstance(value, str):
        try:
            return parse_date(value)
        except ValueError:
            return None
    return value


# --- Phase 5: CSV copies -----------------------------------------------------------------

def write_active(calc: dict, active_rows: list[dict], path, today: date):
    """Updated copy of עיקולים_פעילים.csv: same columns + סטטוס, הערות, תאריך_עדכון.
    Rows are rolled to this month under A6: יתרת_חוב = balance before this month's deduction,
    ניכוי_בחודש_האחרון = this month's deduction. New orders are appended in received order."""
    by_case = {g["case"]: g for g in calc["garnishments"]}
    rows = []
    for r in active_rows:
        g = by_case[normalize_case_number(r["מספר_תיק"])]
        rows.append({**r, "יתרת_חוב": plain(g["balance"]), "ניכוי_בחודש_האחרון": plain(g["deduction"]),
                     **_extra(g, today)})
    new = sorted((g for g in calc["garnishments"] if g["kind"] == "new"), key=lambda g: (g["received"], g["case"]))
    for g in new:
        rows.append({"מספר_עובד": g["number"], "שם_מלא": g["employee"]["שם_מלא"], "מספר_תיק": g["case"],
                     "זוכה": g["creditor"] or "", "יתרת_חוב": plain(g["balance"]),
                     "ניכוי_בחודש_האחרון": plain(g["deduction"]), "התקבל_בתאריך": ddmm(g["received"]),
                     **_extra(g, today)})
    _write_csv(path, ACTIVE_COLUMNS + ACTIVE_EXTRA, rows)


def _extra(g, today):
    return {"סטטוס": g["status"], "הערות": " | ".join(g["notes"]), "תאריך_עדכון": ddmm(today)}


def write_employees(employees: list[dict], monthly: dict, path):
    """Copy of עובדים.csv with one new column, ניכוי_עיקול_חודשי (BR-18). Other columns unchanged (BR-14)."""
    columns = list(employees[0].keys()) + [MONTHLY]
    _write_csv(path, columns, [{**e, MONTHLY: plain(monthly.get(e["מספר_עובד"], 0))} for e in employees])


def _write_csv(path, columns, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # same encoding as the sources
        w = csv.DictWriter(f, columns)
        w.writeheader()
        w.writerows(rows)


# --- Phase 6: email drafts ---------------------------------------------------------------

def drafts(routing: dict, calc: dict) -> list[dict]:
    """One draft per valid order and per 'not employed' order. None for alimony or exceptions."""
    new = {g["case"]: g for g in calc["garnishments"] if g["kind"] == "new"}
    out = [{"record": m["record"], "urgent": m["urgent"], "employee": m["employee"], "employed": True,
            "garnishment": new[m["record"]["case_number"]], "left_on": None} for m in routing["matched"]]
    out += [{"record": n["record"], "urgent": n["urgent"], "employee": n["employee"], "employed": False,
             "garnishment": None, "left_on": n["left_on"]} for n in routing["not_employed"]]
    return sorted(out, key=lambda d: (d["record"]["reply_deadline"] or date.max, d["record"]["case_number"]))


def email(d: dict, warning: str | None, today: date) -> str:
    rec, g = d["record"], d["garnishment"]
    deadline = rec["reply_deadline"]
    flag = timing(deadline, today, d["urgent"])
    if not d["employed"]:
        employed = "לא" + (f". עזב/ה ב-{ddmm(d['left_on'])}" if d["left_on"] else "")
        body = ("החייב/ת אינו/ה מועסק/ת אצלנו" + (f" מאז {ddmm(d['left_on'])}" if d["left_on"] else "")
                + ". לכן לא יבוצע ניכוי משכר.")
    elif g["deduction"] == 0:
        employed = "כן"
        body = "החייב/ת מועסק/ת אצלנו. השכר נמוך מהסכום המוגן, ולכן הניכוי החודשי הוא 0 ₪ (מועסק, ניכוי 0)."
    else:
        employed = "כן"
        body = (f"החייב/ת מועסק/ת אצלנו. ננכה {money(g['deduction'])} ₪ בחודש, החל ממשכורת {today:%m/%Y}, "
                f"עד לסילוק יתרת החוב או עד הודעה אחרת מהלשכה.")
    lines = [f"# טיוטת תשובה ללשכה – תיק {rec['case_number']}", ""]
    if warning:
        lines += [f"> ⚠ {warning}", ""]
    lines += [
        f"**אל:** {rec.get('bureau_address') or 'לשכת ההוצאה לפועל (כתובת חסרה – שאלה פתוחה 15)'}  ",
        f"**מועד לתשובה:** {ddmm(deadline) or 'לא צוין'}" + (f" – **{flag}**" if flag else "") + "  ",
        f"**נושא:** תשובת המחזיק לצו עיקול שכר – תיק {rec['case_number']}",
        "",
        "| שדה | ערך |",
        "|---|---|",
        f"| מספר תיק | {cell(rec['case_number'])} |",
        f"| החייב | {cell(rec['debtor_name'])}, ת.ז {cell(rec['debtor_id'])} |",
        f"| הזוכה | {cell(rec.get('creditor'))} |",
        f"| מועסק | {employed} |",
    ]
    if g:
        lines.append(f"| ניכוי חודשי | {money(g['deduction'])} ₪ |")
        lines.append(f"| חודש התחלה | {today:%m/%Y} |")
    lines += ["", "שלום רב,", "", f"בהמשך לצו העיקול בתיק {rec['case_number']}, {body}", ""]
    if g and g["notes"]:
        lines += ["**הערות פנימיות (למחוק לפני שליחה):**", ""] + [f"- {n}" for n in g["notes"]] + [""]
    lines += ["בכבוד רב,", "מחלקת השכר, חברת הדוגמה בע\"מ", "", "---",
              "_טיוטה. רונית בודקת ושולחת ידנית (לא נשלח אוטומטית)._", ""]
    return "\n".join(lines)


# --- Phase 6: exceptions report ----------------------------------------------------------

def question(exc: dict) -> str:
    """The open question Ronit must answer for this exception."""
    rule, reason = exc.get("rule", ""), exc.get("reason", "")
    rec = exc.get("record") or {}
    name = rec.get("debtor_name") or rec.get("שם_מלא") or ""
    if "מוצפן" in reason:
        return f"מה הסיסמה ל-{rec.get('source_file')}?"
    if "ריק" in reason and "PDF" in reason:
        return f"{rec.get('source_file')} ריק. יש מקור?"
    if rule == "BR-04":
        return "תיק מזונות: לא מחשבים (נוהל סעיף 4). איך לטפל?"
    if rule == "BR-02":
        return f"{name}: הת.ז בצו שונה מהת.ז בקובץ. לפנות ללשכה?"
    if rule == "BR-19":
        return "הצו תקף? לאמת מול הלשכה (נמען / חתימה)"
    if rule == "BR-13":
        return "עוצרים, או ממשיכים עד הודעת ביטול? (שאלה פתוחה 9)"
    if rule == "BR-09":
        if "ממוענת" in reason:
            return "הודעת הביטול נשלחה אלינו בטעות? לאמת מול הלשכה"
        if "ת.ז" in reason:
            return "הת.ז בהודעת הביטול לא מתאימה לתיק. לאמת מול הלשכה לפני שמפסיקים לנכות"
        return "לאיזה תיק שייכת הודעת הביטול?"
    if rule == "BR-06":
        return "לאיזה עובד / תיק שייך הפתק?"
    if rule == "BR-20":
        return "פתק בכתב יד: על איזה עובד מדובר, ומה עושים עם הטענה בו?"
    if "סכום" in reason:
        return f"{name}: מה סכום החוב הנכון?"
    if rule == "BR-17":
        if rec.get("doc_type") == "cancellation":
            return f"האם לסגור את התיק לפי הודעת הביטול? {rec.get('note') or ''}".strip()
        return f"מה הנתון הנכון? {rec.get('note') or ''}".strip()
    return "להחלטת רונית"


def exception_rows(routing: dict, calc: dict, employees: list[dict], today: date) -> list[dict]:
    rows = []
    for exc in routing["exceptions"] + calc["exceptions"]:
        rec = exc.get("record") or {}
        emp = exc.get("employee")
        deadline = _deadline(rec)
        page = str(rec.get("page") or "1")
        rows.append({"deadline": deadline, "timing": timing(deadline, today, exc.get("urgent", False)),
                     "file": rec.get("source_file", "עיקולים_פעילים.csv") + (f" עמ' {page}" if page != "1" else ""),
                     "case": rec.get("case_number") or rec.get("מספר_תיק"),
                     "who": (emp or {}).get("שם_מלא") or rec.get("debtor_name") or rec.get("שם_מלא"),
                     "rule": exc.get("rule"), "problem": exc.get("reason"), "question": question(exc)})
    for p in routing["summary_pending"]:
        rows.append({"deadline": None, "timing": "", "file": "ריכוז צווים (CSV)", "case": p["case_number"],
                     "who": p["debtor_name"], "rule": "BR-05", "problem": p["reason"],
                     "question": "לבקש מהלשכה את הצו החתום?"})
    # Employee data that will block a calculation when an order arrives (open questions 6-7).
    for e in employees:
        if parse_date(e["סיום_עבודה"]):
            continue
        if category(e["מצב_משפחתי"], e["מספר_ילדים"]) is None:
            rows.append(_employee_row(e, f"מצב משפחתי '{e['מצב_משפחתי'] or 'ריק'}', ילדים '{e['מספר_ילדים']}'",
                                      f"מה המצב המשפחתי של {e['שם_מלא']}?"))
        net = e["שכר_נטו_חודש_אחרון"]
        if parse_net(net) is None:
            rows.append(_employee_row(e, f"נטו לא סביר: {net or 'חסר'} (סף {NET_SANITY_MAX:,})",
                                      f"{e['שם_מלא']}: הנטו {net or 'חסר'} נכון?"))
    return sorted(rows, key=lambda r: (r["deadline"] or date.max, r["rule"] or "", str(r["case"])))


def _employee_row(e, problem, q):
    return {"deadline": None, "timing": "", "file": "עובדים.csv", "case": None, "who": e["שם_מלא"],
            "rule": "BR-15", "problem": problem, "question": q}


def exceptions_md(rows: list[dict], redo: list[dict], warning: str | None, today: date) -> str:
    lines = ["# דוח חריגים", "", f"תאריך ריצה: {ddmm(today)}. ממוין לפי מועד התשובה. "
             "'באיחור' = המועד עבר. 'דחוף' = פחות מ-3 ימי עבודה (א'-ה'), או משלוח חוזר.", ""]
    if warning:
        lines += [f"> ⚠ {warning}", ""]
    lines += ["| # | מועד | זמן | קובץ | תיק | עובד | כלל | הבעיה | שאלה פתוחה |",
              "|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        lines.append(f"| {i} | {cell(ddmm(r['deadline']))} | {cell(r['timing'])} | {cell(r['file'])} | "
                     f"{cell(r['case'])} | {cell(r['who'])} | {cell(r['rule'])} | {cell(r['problem'])} | "
                     f"{cell(r['question'])} |")
    if redo:
        lines += ["", "## לחילוץ מחדש (`extract --redo`)", ""]
        lines += [f"- {r['source_file']} עמ' {r['page']}: {r['note'] or '–'}" for r in redo]
    lines += ["", "## שאלות מדיניות פתוחות", ""] + [f"{i}. {q}" for i, q in enumerate(POLICY_QUESTIONS, 1)]
    return "\n".join(lines) + "\n"


# --- Phase 6: run summary ----------------------------------------------------------------

def summary_md(routing, calc, draft_list, exc_rows, documents, orders, warning, today, table, period="") -> str:
    total = sum(calc["monthly"].values(), Decimal(0))
    counts = [
        ("מסמכים (שורות ב-review.csv)", documents),
        ("צווים שאושרו", orders),
        ("צווים תקינים (ניכוי חושב)", len(routing["matched"])),
        ("לא מועסקים", len(routing["not_employed"])),
        ("כפילויות (BR-07)", len(routing["duplicates"])),
        ("הודעות ביטול", len(routing["cancellations"])),
        ("פתקים פנימיים", len(routing["notes"])),
        ("הודעות כלליות", len(routing["notices"])),
        ("ממתינים לצו מהריכוז", len(routing["summary_pending"])),
        ("שורות בדוח החריגים", len(exc_rows)),
        ("טיוטות מייל", len(draft_list)),
        ("סכום ניכויים חודשי כולל", f"{money(total)} ₪"),
    ]
    lines = ["# סיכום ריצה" + (f" – {period}" if period else ""), "",
             f"תאריך ריצה: {ddmm(today)}. טבלה מוגנת: `{table['source']}`.", ""]
    if warning:
        lines += [f"> ⚠ {warning}", ""]
    lines += ["| מדד | ערך |", "|---|---|"] + [f"| {k} | {v} |" for k, v in counts]
    lines += ["", "## טיוטות תשובה (לפי מועד)", "", "| מועד | זמן | תיק | עובד | החלטה | ניכוי | קובץ |",
              "|---|---|---|---|---|---|---|"]
    for d in draft_list:
        rec, g = d["record"], d["garnishment"]
        if g:
            decision = f"תקין, מקרה {g['case_letter']}"
        else:
            decision = "לא מועסק" + (f" (עזב {ddmm(d['left_on'])})" if d["left_on"] else "")
        lines.append(f"| {ddmm(rec['reply_deadline'])} | {cell(timing(rec['reply_deadline'], today, d['urgent']))} | "
                     f"{rec['case_number']} | {cell(rec['debtor_name'])} | {decision} | "
                     f"{money(g['deduction']) if g else '–'} | `emails/{rec['case_number']}.md` |")
    lines += ["", "## עיקולים אחרי הריצה (`output/עיקולים_פעילים.csv`)", "",
              "| תיק | עובד | סטטוס | יתרה לפני | ניכוי | יתרה חדשה | מקרה | נטו לתשלום |",
              "|---|---|---|---|---|---|---|---|"]
    for g in sorted(calc["garnishments"], key=lambda g: (g["number"], g["received"] or date.max)):
        name = (g["employee"] or {}).get("שם_מלא") or (g["row"] or {}).get("שם_מלא")
        lines.append(f"| {g['case']} | {cell(name)} | {STATUS_HE[g['status']]} | {money(g['balance'])} | "
                     f"{money(g['deduction'])} | {money(g['new_balance'])} | {g['case_letter'] or '–'} | "
                     f"{money(g['net_to_pay'])} |")
    lines += ["", "## מסמכים שתועדו בלי ניכוי חדש", ""]
    for n in calc["notes"]:
        lines.append(f"- פתק {n['record']['source_file']} ({n['record'].get('debtor_name')}): מקושר לתיק "
                     f"{', '.join(n['cases'])} → פעיל + הערה. ממשיכים לנכות (BR-06)")
    for c in routing["cancellations"]:
        lines.append(f"- ביטול {c['record']['source_file']}: תיק {c['active_row']['מספר_תיק']} → סגור, ניכוי 0 (BR-09)")
    for d in routing["duplicates"]:
        lines.append(f"- כפילות {d['record']['source_file']}: תיק {d['record']['case_number']}. {d['reason']}")
    for n in routing["notices"]:
        lines.append(f"- {n['record']['source_file']}: {n['reason']}")
    for k in routing["summary_known"]:
        lines.append(f"- ריכוז: תיק {k['case_number']} ({k['debtor_name']}): {k['reason']}")
    lines += ["", "## הנחות שסומנו", "",
              "- A6: `יתרת_חוב` ב-`עיקולים_פעילים.csv` היא לפני `ניכוי_בחודש_האחרון` (שאלה פתוחה 10). "
              "בעותק ב-`output/` היתרה מגולגלת לחודש הזה.",
              "- A3: חודש ההתחלה של ניכוי חדש = חודש הריצה.",
              f"- הסכומים המוגנים: {', '.join(f'{LABELS[k]} {money(v)}' for k, v in table['amounts'].items())}.",
              "", "## קבצים", "", "- `output/עיקולים_פעילים.csv`, `output/עובדים.csv` (עותקים. המקור לא השתנה)",
              "- `output/emails/*.md`, `output/exceptions.md`, `output/summary.md`", ""]
    return "\n".join(lines)


def write_outputs(out, routing, calc, active_rows, employees, table, today, documents, orders, period=""):
    warning = table["warning"]
    # Build every text first, write only after: an error here must not leave new CSVs and
    # drafts next to an old summary/exceptions report.
    draft_list = drafts(routing, calc)
    draft_texts = {f"{d['record']['case_number']}.md": email(d, warning, today) for d in draft_list}
    exc_rows = exception_rows(routing, calc, employees, today)
    exc_text = exceptions_md(exc_rows, routing["redo"], warning, today)
    summary_text = summary_md(routing, calc, draft_list, exc_rows, documents, orders, warning, today, table, period)

    write_active(calc, active_rows, out / "עיקולים_פעילים.csv", today)
    write_employees(employees, calc["monthly"], out / "עובדים.csv")
    emails = out / "emails"
    emails.mkdir(exist_ok=True)
    for old in emails.glob("*.md"):  # only our own drafts from an earlier run
        old.unlink()
    for name, text in draft_texts.items():
        (emails / name).write_text(text, encoding="utf-8")
    (out / "exceptions.md").write_text(exc_text, encoding="utf-8")
    (out / "summary.md").write_text(summary_text, encoding="utf-8")
    return {"drafts": len(draft_list), "exceptions": len(exc_rows),
            "total": sum(calc["monthly"].values(), Decimal(0))}
