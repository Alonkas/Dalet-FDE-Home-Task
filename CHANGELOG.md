# Changelog

All notable changes. The version shows in the app (top right, `VERSION` in `src/static/shared.js`).
Format: newest first. Versions 1.0–1.1.1 were reconstructed from the plans in `docs/` and the file dates.

## [2.0.11] – 2026-12-07
### Changed
- `README.md`: new section "מתחילים כאן" – start with `The-Wizard.bat`, read `docs/flowchart.html` to understand the process.

## [2.0.10] – 2026-12-07
### Fixed
- Moved the 5 November inbox files back from `data/דואר נכנס - נובמבר 2026/1/` to the inbox root; the tests read only the root (24 tests failed in 2.0.9).

## [2.0.9] – 2026-12-07
### Changed
- `docs/flowchart.html`: header renamed to "אוטומציה לטיפול בצווי עיקול שכר", REVIEW.md subtitle removed, first tab renamed to "האתגר, הנחות עבודה ודרכי מדידה", "תהליך העבודה שלי" merged into the bottom of the first tab (2 tabs now). Page `<title>` renamed to match.

## [2.0.8] – 2026-12-06
### Added
- `docs/flowchart.html`: new tab "תהליך העבודה שלי" (my 10-stage working process with the prompts).

## [2.0.7] – 2026-12-06
### Added
- Cancellation rows show an impact box in the wizard and the table view (`cancellation_info` in `src/gui.py`, `infoBox` in `shared.js`): green "approving closes case X of <name>, deduction N → 0", or amber with the reason it would go to exceptions (case not active, ID mismatch, not addressed to us). Unsigned notices are noted (open question 16).
- On cancellations the wizard's approve button reads "אשר ביטול – סגור תיק" (status key unchanged: `approved`).
- The wizard requires a note before a row can be marked "דרוש בדיקה ידנית" (`unclear`).
### Changed
- An exception for a cancellation marked unclear asks "האם לסגור את התיק לפי הודעת הביטול?" and quotes the note.

## [2.0.6] – 2026-12-06
### Changed
- The "unclear" status button/label now reads "דרוש בדיקה ידנית" (was "לא ברור"), in the wizard and the table view. The stored status key is still `unclear`.
- `docs/PLAN_GUI.md` button list updated to match.

## [2.0.4] – 2026-12-05
### Removed
- `RUN1.bat` (Step 1 only). `run.bat` and `The-Wizard.bat` cover it. README line removed.

## [2.0.3] – 2026-12-05
### Changed
- The November demo output moved from `output/` to `docs/demo_output/` (`git mv`, history kept). `output/` is no longer in git (`.gitignore`: `output/*`, `!output/.gitkeep`), so runs never show up as changes.
- `clean.bat` no longer restores anything from git: it empties `output/` (everything except `.gitkeep`) after a Y/N prompt. Before, it copied the demo `review.csv` back after cleaning.
- README and `questions_for_ronit.md` point to `docs/demo_output/`.

## [2.0.2] – 2026-12-05
### Added
- `clean.bat`: removes the run outputs and the review backups (`review_YYYYMMDD_HHMMSS.csv`) from `output/` – everything except `.gitkeep` – then restores the committed November demo output from git, so `git status` ends clean. Lists the files and asks Y/N first; `data/` (the inputs) is never touched.

## [2.0.1] – 2026-12-05
### Release
- **Wizard release.** Two ways to run the month: the classic tabbed page (`run.bat`, `/`) and the new wizard (`The-Wizard.bat`, `/wizard`) – one screen at a time, every decision saved at once, re-extraction and processing start by themselves. Same rules, same files, same `review.csv`. Collects 1.3.0–1.3.2 below; no functional change beyond them.

## [1.3.2] – 2026-12-05
### Changed
- Wizard review screen: the debtor's name is shown large on top with the ID and the amount (name, ID, amount), not under "שדות נוספים". Classic page unchanged.

## [1.3.1] – 2026-12-05
### Added
- `The-Wizard.bat`: the same checks as `run.bat` (Python 3.13, `.venv`, packages, `.env`, API key; asks before each install), then opens the wizard. It calls `run.bat --wizard`, so the checks live in one place.
- `python -m src.gui --wizard` opens `/wizard` instead of the classic page; `run.bat` passes its arguments to the GUI.

## [1.3.0] – 2026-12-05
### Added
- **Wizard mode** (`/wizard`, link "מצב אשף" in the classic page). The same run, one screen at a time, with no Next or Save buttons: reviewer name (once) → month + folder → live extraction progress → one document per screen (scan + ID and amount on top, flagged fields shown, the rest under "שדות נוספים"; "check first" rows first; "הקודם" goes back) → re-extraction of `re_extract` rows and review of only the new rows → processing → results (counts, exceptions with reasons, outputs viewer).
- Every decision and field edit is saved to `review.csv` at once (fields after 0.8 s). If the save fails (e.g. the file is open in Excel), the wizard stays on the document.
- Processing starts by itself after the last document, with today's date. Rows that will be exceptions do not stop it; they are listed on the results screen.
- No resume: the wizard always starts at month + folder. A half-reviewed month continues in the classic page (all decisions are already saved).
### Changed
- Shared page code (API helper, scan view, outputs viewer, markdown/CSV render, field lists, `VERSION`) moved from `app.html` to `src/static/shared.js`; both pages load it. The classic page behaves as before.
- `gui.py` serves pages from a fixed map (`PAGES`: `/`, `/wizard`, `/static/shared.js`); no URL path reaches the disk.

## [1.2.14] – 2026-12-05
### Changed
- **BR-09 (cancellation) safety checks.** A cancellation notice closes a case only if the case is active, the notice is addressed to the employer, and its ת.ז equals the ID of the employee who owns that case (via `עובדים.csv`). Otherwise it is a BR-09 exception and the deduction continues. Before, a case number alone was enough, so a misread number could close the wrong garnishment.
- Open question 16 decided: an **unsigned** cancellation still stops the deduction; the case gets the note "הודעת ביטול לא חתומה".
- `classify()` takes `employees` (without it every cancellation is an exception). Exceptions report: BR-09 questions now say what to verify.
### Added
- Review step: cancellation rows flag `case_number`, `debtor_id`, `addressee`, `is_signed` when missing, like orders.

## [1.2.13] – 2026-12-05
### Added
- Rule **BR-20**: a handwritten internal note is never processed automatically. It goes to the exceptions report for Ronit, with the name as read and the "אולי: ..." suggestion; it is not linked to any garnishment, so no case becomes "פעיל + הערה". Typed notes keep BR-06.
- New extraction field `is_handwritten` (plain boolean, so the schema stays within the API's 16 union-typed parameters), a new `review.csv` column after `is_resend`, and a "כתב יד" yes/no field in step 2. An older `review.csv` without the column reads as "not handwritten".

## [1.2.12] – 2026-12-05
### Added
- An internal note whose name is not in `עובדים.csv` now suggests employees with a close last name in its warning: "השם בפתק (פוך פרנץ) לא נמצא ב-עובדים.csv. אולי: דוד פרץ". Last name only, similarity ≥ 0.8 (`similar_employees()`, stdlib `difflib`). Finds דוד פרץ for all 3 misreads seen in live runs; no suggestion for stray words like "תרגיל".

## [1.2.11] – 2026-12-05
### Fixed (test run issues 4–6)
- Amount mismatch was reported twice (model + code). When code flags `debt_amount`, the model's own amount remarks are dropped; the prompt also tells the model not to report those mismatches. A hidden amount is still reported by the model.
- `IMG_4471.png` got a false "check the document type" warning. The prompt names both Hebrew order titles as `order` and asks for no doc_type warnings.
- `test_all_november_files_processed_without_crash` counted folders; it now counts files only. Removed the empty `1/` folder from the November inbox.

## [1.2.10] – 2026-12-05
### Fixed (from the test run, `docs/TEST_RUN_2026-12-05.md`, issues 1–3)
- Process step crashed on a net salary written with a comma ("9,200") in `עובדים.csv`, and left new CSVs and drafts next to an old summary. New `rules.parse_net()` is used by matching, calculation and the exceptions report; a bad net is now an exception. `write_outputs()` builds every text first and writes files only at the end.
- Handwritten note read with a wrong name ("תרגיל", earlier "נועם פרץ"). The prompt now says where the name is in a note. Extract loads `data/עובדים.csv` and flags `debtor_name` (with a warning) when a note's name matches no employee.
- Bureau address came out different on every run, so the "אל:" line of email drafts changed. New `normalize_bureau()` keeps the bureau name and any street address, drops the department text and "(תרגיל)". The prompt asks for the header name only.

## [1.2.9] – 2026-12-05
### Changed
- Step 1: if a review table exists, says so with a "continue to step 2" button.
- Step 2: guide line on top of the list (rows left, what to do); "continue to step 3" when all rows are reviewed.
- Counter says "נבדקו" (reviewed) – it counts every status, not only approvals.
- Step 3: note that the exceptions report also holds CSV issues; done banner shows draft and exception counts.
## [1.2.8] – 2026-12-05
### Changed
- Sidebar: the save button ("💾 שמור אישורים") moved up, right under the three step buttons, in green so it is not mixed up with them. The approval counter and the reviewer name follow it.

## [1.2.7] – 2026-12-05
### Added
- "Open" buttons for saved files, in the default Windows app (Excel / editor / Explorer):
  - Step 1.5: 📂 פתח את הקובץ (review.csv) and 📁 פתח את התיקייה (output/).
  - Step 3.4: 📂 פתח את הקובץ above the file being viewed (reports, email drafts, CSVs), 📁 פתח את תיקיית הפלט, and 📁 פתח את תיקיית הטיוטות under the drafts.
- `POST /api/open {name}`: opens only output/, output/emails/ or a .md/.csv under output/ (same guard as `/output`).

## [1.2.6] – 2026-12-05
### Fixed
- Extraction failed on every page (all rows "unreadable", API error 400) since 1.2.5: the two new `boxes` fields were nullable, which took the schema to 17 union-typed parameters; the API allows 16. They are now plain arrays (`[]` = not on the page). New test keeps the schema within the limit.

## [1.2.5] – 2026-12-05
### Changed
- The app always opens on step 1 (חילוץ), also when a review table already exists.
- Step 2: ת.ז and יתרת החוב are the first two fields, on a yellow background.
- Step 2: the scan pane shows the page with ת.ז and יתרת החוב boxed in yellow. A line above it says per field: מיקום מדויק (found in the PDF text layer), מיקום משוער (box Claude gave at extraction) or לא נמצא בעמוד. Click the page to open the original file.
### Added
- Extraction: Claude also returns `boxes` (rough position of debtor_id and debt_amount, 0..1 fractions). (Broke extraction – fixed in 1.2.6.) New last column `boxes` in `review.csv` (not editable). Old review files without it still load.
- `GET /scan?row=ID`: the row's page as PNG with the boxes drawn (pymupdf); header `X-Highlight` says the source per field.

## [1.2.4] – 2026-12-04
### Changed
- Step 3 (process) redesigned in numbered sections like step 1:
  - 3.1 shows, before the run, how many rows will be calculated and how many go to the exceptions report, with the reason per row and a "back to step 2" button.
  - 3.2 explains what the run date controls (urgent/overdue, start month).
  - 3.3 run button; a green done banner and sound at the end; the raw log moved into a collapsed "יומן מלא".
  - 3.4 outputs grouped (reports / reply drafts / data files) with a one-line description each. Markdown reports render as formatted tables, CSVs as tables.
- `/api/outputs` now also lists `עיקולים_פעילים.csv` and `עובדים.csv`.
### Fixed
- Step 2: the red "will become an exception" banner no longer stays on a row after you set its status or edit a field (it came from the last saved file; Save rechecks).

## [1.2.3] – 2026-12-04
### Changed
- Step 2 (review): after you click a status button (מאושר / תוקן / לא ברור / חילוץ מחדש), the page jumps to the next row below. On the last row it stays. Editing a field does not jump.

## [1.2.2] – 2026-12-04
### Changed
- The top menu is now a vertical sidebar on the right: title + version, the three stage tabs, then the counter, reviewer name and Save. The content area uses the full page height.

## [1.2.1] – 2026-12-04
### Added
- Step 1 (extract): progress bar with "X of N files done · pages". A file counts as done when all its pages came back from Claude. Redo runs count pages only.
- At the end of extract: a two-note sound and a green "✓ החילוץ הסתיים" banner; the bar turns green.
### Changed
- CLI `--events`: the `unit` event now has a `file` field.

## [1.2] – 2026-12-04
### Added
- `CHANGELOG.md` (this file).
- Version number shows at the top right of the page.

## [1.1.1] – 2026-12-04
### Fixed
- Step 2 (review): a stale red banner "יהפוך לחריג בעיבוד: not approved in human review" stayed on a row after you set its status. The page now clears the old reason when you set a status or edit a field. Save still re-checks every row on the server.

## [1.1] – 2026-12-03
### Added
- Local web GUI (`python -m src.gui`, `http://127.0.0.1:8765`), opened by `run.bat`. Three tabs: 1 · חילוץ, 2 · אישור, 3 · עיבוד (`docs/PLAN_GUI.md`).
  - Extract: folder dialog or path, live log, "חלץ מחדש" for `re_extract` rows.
  - Review: row list, field form, scan beside it (PDF page / image / text), status buttons, Save (Ctrl+S), red marks for rows that will become exceptions, ↑/↓ keys.
  - Process: run date, run, then view `summary.md`, `exceptions.md` and email drafts.
- Step 1 sub-steps 1.0–1.5 in the CLI and the GUI (`docs/PLAN_STEP1.md`): month/year question, files found, units per file, live results table, check counts, saved path.
- Month/year (`period`) in `extracted.json`, a read-only `period` column in `review.csv`, and the `summary.md` header.
- Hidden CLI flag `--events` (`@{json}` lines for the GUI).
- `tests/test_gui.py`: save round-trip, status validation, path guards.
### Security
- Server binds to 127.0.0.1 only, checks the `Host` header, needs `X-Requested-With: gui` on every POST, and serves only scans listed in `review.csv` and files under `output/`.

## [1.0] – 2026-12-03
### Added
- CLI POC: `extract` (Claude reads each page → `review.csv`), human review in Excel, `process` (classify, match employee, calculate, write outputs).
- Outputs: `summary.md`, `exceptions.md`, `emails/*.md` reply drafts, updated `עובדים.csv` and `עיקולים_פעילים.csv` copies.
- Docs: PRD, flowchart, calculator, presentation, questions for Ronit.
