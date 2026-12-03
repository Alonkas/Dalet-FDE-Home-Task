"""Entry point: python -m src.cli extract --inbox "<folder>" | python -m src.cli process"""
import argparse
import sys
from datetime import date
from pathlib import Path

from .common import load_csv

DATA = Path(__file__).resolve().parent.parent / "data"


def _extract(args) -> int:
    from .extract import run_extract

    if not args.redo and not args.inbox:
        print("extract needs --inbox (or --redo)", file=sys.stderr)
        return 1
    if args.redo and not (Path(args.out) / "review.csv").exists():
        print(f"no {Path(args.out) / 'review.csv'} to redo from", file=sys.stderr)
        return 1
    try:
        records = run_extract(args.inbox, args.out, redo=args.redo)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    flagged = sum(1 for r in records if r["check_first"])
    print(f"{len(records)} rows written to {Path(args.out) / 'review.csv'} ({flagged} to check first). "
          "Fill in status + reviewed_by, then run: python -m src.cli process")
    return 0


def _process(args) -> int:
    from .extract import load_review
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
    routing = classify(hitl["approved"], active, summary)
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
    result = write_outputs(Path(args.out), routing, calc, active, employees, table, today, documents, orders)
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
    ex.add_argument("--inbox", help="folder with the month's incoming documents")
    ex.add_argument("--redo", action="store_true", help="re-extract only rows marked re_extract")
    ex.add_argument("--out", default="output")
    pr = sub.add_parser("process", help="read the approved output/review.csv and produce all outputs")
    pr.add_argument("--out", default="output")
    pr.add_argument("--data", default=str(DATA))
    pr.add_argument("--today", help="run date YYYY-MM-DD (default: today), for urgent/overdue and the start month")
    args = parser.parse_args(argv)
    return _extract(args) if args.command == "extract" else _process(args)


if __name__ == "__main__":
    sys.exit(main())
