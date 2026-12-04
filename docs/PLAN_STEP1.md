# Plan – Step 1 (Extract) shows its sub-steps

Decisions (2026-12-03): month/year is a label only · GUI and CLI · live results table in the GUI · 1.4 = existing code checks, unchanged.

| Sub-step | What the user sees |
|---|---|
| 1.0 | Question: which month and year (MM/YYYY). Then the folder. |
| 1.1 | Number of files found in the folder, with their names. |
| 1.2 | Units (pages) per file; unreadable files marked. |
| 1.3 | One result row per unit as Claude returns it: type, case, debtor, amount, confidence, flags. |
| 1.4 | Count of rows and of rows flagged "check first" (existing checks). |
| 1.5 | Full path of `output/review.csv` (and `extracted.json`). |

Month/year is stored in `extracted.json` (`period`), in a new read-only `period` column of `review.csv`, and in the `summary.md` header.

## Phase 1 – Backend (extract.py, cli.py)
- [x] `run_extract(period=, on_unit=)`; `period` in JSON + review.csv; redo keeps it
- [x] CLI asks month/year first (`--period MM/YYYY` skips the question)
- [x] CLI prints [1.1]…[1.5] headings; richer per-unit line
- [x] Hidden `--events` flag: `@{json}` lines for the GUI
- [x] `summary.md` shows the month
- [x] Testing: pytest – no new failures vs. the 15 that failed before this change

## Phase 2 – GUI (gui.py, app.html)
- [x] Month field (required), sent as `period`
- [x] 1.1 / 1.2 / 1.3 / 1.5 panels built from the `@` events; raw log folded
- [x] No auto-jump to Review at the end: path + "go to review" button
- [x] Testing: browser check with a fake extract run (month required, 1.1–1.5 panels, button, period=11/2026 in rows, no console errors). Server-side 400 for a bad period: not covered by a test

## Phase 3 – Docs
- [x] README + RUN1.bat text
