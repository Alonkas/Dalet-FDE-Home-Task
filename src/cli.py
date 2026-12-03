"""Entry point: python -m src.cli extract --inbox "<folder>" | python -m src.cli process"""
import argparse
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="read the inbox, write output/extracted.json + output/review.csv")
    ex.add_argument("--inbox", required=True, help="folder with the month's incoming documents")
    ex.add_argument("--redo", action="store_true", help="re-extract only rows marked re_extract")
    sub.add_parser("process", help="read the approved output/review.csv and produce all outputs")
    args = parser.parse_args(argv)

    # ponytail: commands are wired but empty until Phase 2 (extract) and Phases 3-6 (process).
    print(f"'{args.command}' is not implemented yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
