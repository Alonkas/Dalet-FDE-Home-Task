"""Entry point: python -m src.cli extract --inbox "<folder>" | python -m src.cli process"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from .common import load_csv

DATA = Path(__file__).resolve().parent.parent / "data"


INBOX_QUESTION = "היכן קבצי צווי עיקול המשכורת של החודש?"


def _ask_inbox() -> str | None:
    """Folder-select window (tkinter, stdlib). Cancel -> None."""
    import tkinter as tk
    from tkinter import filedialog

    print("Select the inbox folder in the window that opened...")
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)  # the window must not open hidden behind the console
    folder = filedialog.askdirectory(parent=root, title=INBOX_QUESTION, mustexist=True,
                                     initialdir=str(DATA) if DATA.is_dir() else None)
    root.destroy()
    return folder or None


PERIOD_RE = re.compile(r"(0[1-9]|1[0-2])/\d{4}")
EVENTS = False  # --events: the GUI reads "@{json}" lines to draw the Step 1 panels


def _event(kind: str, **data):
    if EVENTS:
        print("@" + json.dumps({"event": kind, **data}, ensure_ascii=False, default=str), flush=True)


def _ask_period() -> str | None:
    """Step 1.0: month and year of the run (a label: shown on screen, in review.csv and summary.md)."""
    default = f"{date.today():%m/%Y}"
    while True:
        try:
            answer = input(f"[1.0] Which month and year are we working on? (MM/YYYY) [{default}]: ").strip() or default
        except EOFError:  # no console to answer from (NUL counts as a tty on Windows)
            print()
            return None
        if PERIOD_RE.fullmatch(answer):
            return answer
        print("     Please type it as MM/YYYY, for example 11/2026.")


def _list_files(intake, units) -> bool:
    """Steps 1.1 + 1.2: show the files and their units, then start (selecting the folder is the go-ahead)."""
    pages = Counter(u["source_file"] for u in units)
    unreadable = {u["source_file"]: u["unreadable"] for u in units if u["unreadable"]}
    kinds = Counter(Path(f["file"]).suffix.lower() or "(none)" for f in intake)
    print(f"\n[1.1] {len(intake)} files found ({', '.join(f'{k}: {n}' for k, n in sorted(kinds.items()))})")
    print(f"\n[1.2] Split into {len(units)} units (one per PDF page, image or text file):")
    for f in intake:
        name = f["file"]
        note = f"[X] {unreadable[name]}" if name in unreadable else f"{pages[name]} unit(s)"
        print(f"  {name:<40} {note}")
    _event("files", files=[{"file": f["file"], "units": pages[f["file"]], "unreadable": unreadable.get(f["file"])}
                           for f in intake], total_units=len(units))
    print(f"\n[1.3] Sending {len(units) - len(unreadable)} units to Claude...")
    return True


def _on_unit(i, total, unit, new):
    """Step 1.3: one line per unit as soon as Claude answers."""
    from .extract import _print_progress
    _print_progress(i, total, unit, new)
    _event("unit", i=i, total=total, file=unit["source_file"], rows=[
        {k: r[k] for k in ("source_file", "page", "doc_type", "case_number", "debtor_name", "debt_amount",
                           "confidence", "check_first")} for r in new])


def _extract(args) -> int:
    from .extract import run_extract

    global EVENTS
    EVENTS = args.events
    interactive = sys.stdin.isatty()
    if args.period and not PERIOD_RE.fullmatch(args.period):
        print(f"--period must be MM/YYYY, got {args.period!r}", file=sys.stderr)
        return 1
    if not args.redo and not args.period and interactive:
        args.period = _ask_period()
    if not args.redo and not args.period:
        print("extract needs --period MM/YYYY", file=sys.stderr)
        return 1
    if not args.redo and not args.inbox and interactive:
        args.inbox = _ask_inbox()
        if not args.inbox:
            print("No folder selected. Stopped. Nothing was sent and output/ was not changed.")
            return 1
    if not args.redo and not args.inbox:
        print("extract needs --inbox (or --redo)", file=sys.stderr)
        return 1
    if args.redo and not (Path(args.out) / "review.csv").exists():
        print(f"no {Path(args.out) / 'review.csv'} to redo from", file=sys.stderr)
        return 1
    if not args.redo and Path(args.inbox).is_dir():  # the scan reads top-level files only
        for d in sorted(p for p in Path(args.inbox).iterdir() if p.is_dir()):
            n = sum(1 for p in d.rglob("*") if p.is_file())
            print(f'[!] subfolder "{d.name}" skipped ({n} files). Move them up to include them.')
    if not args.redo:
        print(f"\nMonth: {args.period} | Folder: {args.inbox}")
    employees_csv = DATA / "עובדים.csv"
    employees = load_csv(employees_csv) if employees_csv.exists() else None  # flags unknown names in notes
    try:
        records = run_extract(args.inbox, args.out, redo=args.redo, confirm=_list_files,
                              period=args.period, on_unit=_on_unit, employees=employees)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    flagged = sum(1 for r in records if r["check_first"])
    review = (Path(args.out) / "review.csv").resolve()
    print(f"\n[1.4] Checks done: {len(records)} rows, {flagged} flagged to check first.")
    print(f"\n[1.5] Saved: {review}")
    print(f"      Raw data: {review.with_name('extracted.json')}")
    print("Next (Step 2): fill in status + reviewed_by for each row, then run: python -m src.cli process")
    _event("done", review=str(review), rows=len(records), flagged=flagged)
    return 0


def _process(args) -> int:
    from .extract import load_review, read_review
    from .outputs import write_outputs
    from .rules import calculate, classify, load_protected_table, match_employees

    review = Path(args.out) / "review.csv"
    if not review.exists():
        print(f"{review} not found. Run extract first.", file=sys.stderr)
        return 1
    today = date.fromisoformat(args.today) if args.today else date.today()
    hitl = load_review(review)
    data = Path(args.data)
    active, employees = load_csv(data / "עיקולים_פעילים.csv"), load_csv(data / "עובדים.csv")
    summary = [row for p in sorted(data.glob("ריכוז צווים *.csv")) for row in load_csv(p)]
    routing = classify(hitl["approved"], active, summary, employees)
    routing["exceptions"] = [{"record": r, "rule": "BR-17", "reason": r["reason"]}
                             for r in hitl["exceptions"]] + routing["exceptions"]
    match = match_employees(routing.pop("orders"), employees)
    routing["matched"], routing["not_employed"] = match["matched"], match["not_employed"]
    routing["exceptions"] += match["exceptions"]
    routing["redo"] = [{"row_id": r["row_id"], "source_file": r["source_file"], "page": r["page"],
                        "note": r["note"]} for r in hitl["redo"]]
    table = load_protected_table(data, today)
    calc = calculate(routing["matched"], active, routing["cancellations"], routing["notes"], employees, table)
    documents = len(hitl["approved"]) + len(hitl["exceptions"]) + len(hitl["redo"])
    orders = sum(r["doc_type"] == "order" for r in hitl["approved"])
    period = next((r["period"] for r in read_review(review) if r["period"]), "")
    result = write_outputs(Path(args.out), routing, calc, active, employees, table, today, documents, orders, period)
    print(f"matched: {len(routing['matched'])}, not_employed: {len(routing['not_employed'])}, "
          f"drafts: {result['drafts']}, exceptions: {result['exceptions']}, total deduction: {result['total']}")
    print(f"Written to {Path(args.out)}: summary.md, exceptions.md, emails/, two CSV copies")
    if routing["redo"]:
        print("Files to re-extract: python -m src.cli extract --redo")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="read the inbox, write output/extracted.json + output/review.csv")
    ex.add_argument("--inbox", help="folder with the month's incoming documents (asked for if omitted)")
    ex.add_argument("--redo", action="store_true", help="re-extract only rows marked re_extract")
    ex.add_argument("--period", help="month and year of the run, MM/YYYY (asked for if omitted)")
    ex.add_argument("--events", action="store_true", help=argparse.SUPPRESS)  # GUI only
    ex.add_argument("--out", default="output")
    pr = sub.add_parser("process", help="read the approved output/review.csv and produce all outputs")
    pr.add_argument("--out", default="output")
    pr.add_argument("--data", default=str(DATA))
    pr.add_argument("--today", help="run date YYYY-MM-DD (default: today), for urgent/overdue and the start month")
    args = parser.parse_args(argv)
    return _extract(args) if args.command == "extract" else _process(args)


if __name__ == "__main__":
    sys.exit(main())
