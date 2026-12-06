# Plan: Local web GUI, extract → review → process in one page

## Context
Today the flow is CLI + Excel. `run.bat` runs extract, then the reviewer edits `output/review.csv` in Excel and has no view of the scan. Then the reviewer runs `process` from a text menu. This is the weak point (README line 120 already lists "מסך אישור" as future work).
Goal: one local web page (stdlib only, Hebrew RTL) that covers the whole run: choose folder → extract (live progress) → review each row next to its scan → save → process → see the summary, the exceptions and the email drafts.
The CLI, `review.csv` format, rules and tests stay the same. The GUI is a thin layer that calls the existing functions and commands.

## Design (short)
```
run.bat (preflight: python, .venv, packages, .env, API key)  →  python -m src.gui
  └─ http.server on 127.0.0.1:8765, opens browser
     GET  /                          src/static/app.html
     POST /api/pick-folder           tkinter dialog (reuse cli._ask_inbox) → path
     POST /api/extract {inbox|redo}  subprocess "python -u -m src.cli extract ..." → job
     GET  /api/job                   {running, lines[], exit_code}   (page polls 1 s)
     GET  /api/review                rows from read_review()
     POST /api/review                validate → write_review() → load_review() → per-row errors
     GET  /file?row=ID               the scan of that row only (path from review.csv)
     GET  /scan?row=ID               that page as PNG, ת.ז + יתרת החוב boxed (v1.2.5)
     POST /api/open {name}           open output/, output/emails/ or one output .md/.csv in its Windows app (v1.2.7)
     POST /api/process {today}       subprocess "python -m src.cli process --today X" → stdout
     GET  /output?name=...           summary.md, exceptions.md, emails/*.md (under output/ only)
```
- Extract and process run as **subprocesses of the existing CLI**. Progress lines come from the CLI as now. No logic is copied.
- One server thread + one reader thread for the job output. A second extract while one runs → 409.
- **Security:** bind to 127.0.0.1 only. `/file` serves only `scan_path` values in review.csv. `/output` resolves the path and rejects anything outside `output/`. Every POST needs header `X-Requested-With: gui` (this blocks cross-site form posts).

### Page (one HTML file, vanilla JS, `dir="rtl"`, 3 tabs: 1 חילוץ · 2 אישור · 3 עיבוד)
1. **Extract:** "בחר תיקייה" button (dialog), plus an editable path field (fallback). "התחל" button. Live log box. "חלץ מחדש" button (`--redo`) when rows have status `re_extract`. On finish → go to tab 2.
2. **Review:** row list on the right (check_first rows first, red marker, status chip). Scan pane on the left: `<iframe src=/file?row=ID#page=N>` for PDF, `<img>` for PNG/JPG, `<pre>` for TXT. Form with all editable fields, `warnings` shown at the top. (v1.2.5: the scan pane shows `/scan` – PDF/PNG/JPG rendered as PNG with ת.ז and יתרת החוב highlighted, exact from the text layer or approximate from Claude's `boxes`; these two fields are first in the form.)
   Buttons: מאושר (approved) · תוקן (corrected, set by itself when a field changes) · דרוש בדיקה ידנית (unclear) · חילוץ מחדש (re_extract). `note`, `reviewed_by` (kept in localStorage). Keys ↑/↓ move between rows.
   Cancellation rows (v2.0.7): `cancellation_info` (src/gui.py) adds `info` → impact box (green = approving closes the case, amber = goes to exceptions + why); approve button reads "אשר ביטול – סגור תיק"; `unclear` needs a note in the wizard.
   "שמור" → server saves, then runs `load_review` and returns the rows that will be exceptions (for example a bad date in a corrected row). These rows show red in the list. A counter shows "X of Y reviewed".
3. **Process:** date field (default today) → "הפעל עיבוד" → CLI output, then `summary.md`, `exceptions.md` and the list of email drafts (click → view), in `<pre>` with RTL text. No markdown library.

## Files
| File | Change |
|---|---|
| `src/gui.py` | **new**, ~200 lines: server, handlers, job runner, pure helpers `save_rows()`, `scan_for_row()`, `safe_output_path()` (testable without HTTP) |
| `src/static/app.html` | **new**, ~350 lines HTML/CSS/JS |
| `run.bat` | Step 6 + text menu → `"%VPY%" -m src.gui`. Preflight steps 1–5 stay the same |
| `tests/test_gui.py` | **new**: save round-trip, status validation, path guards |
| `README.md` | Run section: GUI flow first, CLI as an alternative. Remove the "מסך אישור" future item |

Reuse, no copies: `extract.read_review`, `write_review`, `load_review`, `REVIEW_COLUMNS` (src/extract.py:313–395), `cli._ask_inbox` (src/cli.py:16), CLI commands `extract` / `extract --redo` / `process --today`.

## Phases

### Phase 0 – Setup
- [x] Copy this plan to `docs/PLAN_GUI.md` (project rule: plan lives in the project)
- [x] **Test:** baseline run: 84 pass, 15 fail (local data state: doc03112026.pdf moved to `1/`, output/ from a later run). Not GUI-related

### Phase 1 – Server + review API
- [x] `src/gui.py`: server on 127.0.0.1, static page, `GET/POST /api/review`, `/file`, `/output`, POST header guard
- [x] `save_rows(rows, path)`: only `REVIEW_COLUMNS` keys; row_ids must match the file (no added or lost rows); status ∈ {"", approved, corrected, unclear, re_extract}; write with `write_review`; return `load_review` exceptions per row_id
- [x] `tests/test_gui.py`: round-trip keeps all rows and columns · bad status rejected · `/file` path not in review.csv rejected · `../` in `/output` rejected · a corrected row with a bad date comes back as an error
- [x] **Test:** `pytest` green; `curl` /api/review on the existing `output/review.csv` returns all rows

### Phase 2 – Review page
- [x] `app.html` review tab: list, scan pane (PDF/IMG/TXT), field form, status buttons, save, error markers, keyboard nav, RTL
- [x] **Test (browser pane):** open the page on the existing output; check a PDF, a PNG and the TXT scan; change a field → status becomes "corrected"; save → `review.csv` changed only in that row (diff); Excel still opens it with Hebrew

### Phase 3 – Extract + process from the page
- [x] Job runner (subprocess + reader thread, `PYTHONUTF8=1`, `-u`), `/api/pick-folder`, `/api/extract`, `/api/job`, `/api/process`
- [x] Extract tab (dialog + path field, live log, redo) and process tab (date, output, summary/exceptions/emails viewer)
- [x] `run.bat`: launch the GUI after preflight; console says "close this window to stop"
- [x] **Test:** (done 2026-12-03: process output identical to committed run; 1-file extract from the page: live log, exit 0, backup made, 2nd job + save refused with 409) process from the page with `--today 2026-12-03` → `output/` matches the committed run (`git diff output/` is empty). Extract on a 1-file test folder (TXT, 1 API call; ask before running) → live log, new review.csv, old one backed up. Second extract while one runs → refused

### Phase 4 – Docs + review
- [x] README run section + remove future item
- [x] Code review of `src/gui.py` (security: path guards, localhost bind)
- [ ] **Test:** full `pytest` done (91 pass, same 15 baseline fails); click-through from `run.bat` + folder dialog + live extract still open

## Verification (end to end)
1. `pytest` – all old tests + `test_gui.py` pass.
2. `run.bat` → browser opens on tab 1.
3. Tab 2 on the committed `output/review.csv`: every row shows its scan.
4. Tab 3 with date 2026-12-03 → same `output/` as the committed run.
5. Extract on a tiny folder (with your OK, it costs 1 API call) → log streams, rows appear in tab 2.

## Assumptions
- Single user, local machine. No login.
- Browser shows PDFs natively (Edge/Chrome do). `#page=N` jumps to the page.
- Skipped: live editing of `data/` CSVs, markdown rendering, multi-user locking. Add these only if Ronit asks.
