"""Entry point: python -m src.cli extract --inbox "<folder>" | python -m src.cli process"""
import argparse
import json
import sys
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
    from .extract import _json_default, load_review
    from .rules import classify, match_employees

    review = Path(args.out) / "review.csv"
    if not review.exists():
        print(f"{review} not found. Run extract first.", file=sys.stderr)
        return 1
    hitl = load_review(review)
    data = Path(args.data)
    summary = [row for p in sorted(data.glob("ריכוז צווים *.csv")) for row in load_csv(p)]
    routing = classify(hitl["approved"], load_csv(data / "עיקולים_פעילים.csv"), summary)
    routing["exceptions"] = [{"record": r, "rule": "BR-17", "reason": r["reason"]}
                             for r in hitl["exceptions"]] + routing["exceptions"]
    match = match_employees(routing.pop("orders"), load_csv(data / "עובדים.csv"))
    routing["matched"], routing["not_employed"] = match["matched"], match["not_employed"]
    routing["exceptions"] += match["exceptions"]
    routing["redo"] = [{"row_id": r["row_id"], "source_file": r["source_file"], "page": r["page"],
                        "note": r["note"]} for r in hitl["redo"]]
    # ponytail: interim Phase 3-4 output; Phase 6 turns it into emails, exceptions.md and summary.md.
    (Path(args.out) / "routing.json").write_text(
        json.dumps(routing, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
    print(", ".join(f"{k}: {len(v)}" for k, v in routing.items()))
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
    args = parser.parse_args(argv)
    return _extract(args) if args.command == "extract" else _process(args)


if __name__ == "__main__":
    sys.exit(main())
