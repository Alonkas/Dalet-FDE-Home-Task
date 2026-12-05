# Activity Log

## 2026-12-04
- **Goal:** GUI round – changelog, version 1.2, extract progress bar, right sidebar menu, auto-advance in review, clearer Process tab.
- **Decisions:** menu = vertical right sidebar; one patch bump per change (1.2.1–1.2.4); CHANGELOG.md in project root.
- **Files:** CHANGELOG.md (new), ACTIVITY_LOG.md (new), src/static/app.html, src/cli.py.
- **Done:** 1.2 (changelog + version badge), 1.2.1 (extract progress bar, chime, done banner; `unit` event gets `file`), 1.2.2 (right sidebar menu), 1.2.3 (auto-jump to next row after a status click).
- **Cancelled by user:** item 7 (clearer Process tab).
- **Verified:** browser pane – sidebar + v1.2.3, auto-advance row 0→1, progress 1/3 → 3/3 with fake events, banner, chime no error. Unsaved test change discarded.
- **Tests:** 91 pass, 16 fail. All 16 are fixture/data-state tests (output/ now holds a 2-row run; baseline was 15 on 2026-12-03). None touch the GUI.
- **Next:** real extract run to hear the chime live; commit when asked.

## 2026-12-04 (later)
- **Goal:** make step 3 (process) clear and user-friendly.
- **Done:** 1.2.4 – numbered sections 3.1–3.4, pre-run counts + per-row exception reasons, run-date explanation, done banner, collapsed log, grouped outputs with descriptions, markdown/CSV rendered as tables. `list_outputs()` now includes the two CSVs. Also logged the step-2 stale-banner fix.
- **Files:** src/static/app.html, src/gui.py, CHANGELOG.md.
- **Verified:** browser pane on a test server (port 8766): 3.1 counts, summary render, CSV tables. Did NOT click "הפעל עיבוד" (would overwrite output/).
- **Tests:** 91 pass, 16 fail – same data-state failures as before, none GUI.
- **Next:** restart the GUI (port 8765) to pick up the gui.py change; commit when asked.

## 2026-12-05
- **Goal:** app opens on step 1; ת.ז + יתרת החוב first in step 2 and highlighted on the scan.
- **Decision:** highlight source = PDF text layer (exact) first, else Claude box from extraction (approximate). User chose this over text-layer-only / Claude-only.
- **Done:** 1.2.5 – `show("extract")` at start; KEY fields first; `/scan` PNG endpoint (`gui.highlight_page`); `boxes` in extraction schema/prompt and new last column of review.csv.
- **Files:** src/static/app.html, src/gui.py, src/extract.py, tests/test_gui.py, CHANGELOG.md, README.md, docs/PLAN_GUI.md.
- **Verified:** browser pane – opens on step 1, v1.2.5, fields order, note "מיקום מדויק" for both rows; rendered PNGs checked (text-layer boxes on rows 001/002, Claude box on a PNG input).
- **Tests:** on clean HEAD data 108/108 pass (incl. new highlight test). In this working copy 16 fail – the same data-state failures (data moved to `1/`), none from this change.
- **Not verified:** a live Claude extraction returning `boxes` (needs an API run). Current rows have no `boxes`; they use the text layer.

## 2026-12-05 (later)
- **Problem:** after 1.2.5 every page came back "unreadable". Warning held API 400: "too many parameters with union types (17 … limit: 16)".
- **Root cause:** `boxes.debtor_id` / `boxes.debt_amount` were `["array","null"]` → 15 + 2 = 17 unions.
- **Fix (1.2.6):** plain arrays, `[]` when not visible. New `test_schema_within_api_union_limit`.
- **Verified:** one live `claude_extract` on scan_20261102_0931.pdf → order, ID + amount + boxes; Claude boxes rendered on the page land on the right values (slightly off). Nothing written to output/.
- **Note:** the failed run replaced review.csv; the previous one is `output/review_20261205_092502.csv`. Re-run step 1.

## 2026-12-05 (open buttons)
- **Done:** 1.2.7 – open buttons in step 1.5 and step 3.4; `POST /api/open` + `open_target()` guard (os.startfile, Windows only).
- **Verified:** browser pane – buttons render in 1.5 (fake events) and 3.4; `../README.md` → 404; real open of output/ worked in Explorer. Test `test_open_target_only_inside_output` passes.

## 2026-12-05 (save button)
- **Done:** 1.2.8 – save button under the step menu, green (`button.save`), counter + reviewer below it; unused `.spacer` removed.
- **Verified:** browser pane – order and color OK, enabled state shown.

## 2026-12-05 (final check)
- **Checked (browser pane, 127.0.0.1:8765):** step 1 validation (no month / no folder), status buttons + auto-next, field edit -> "corrected", step 3.1 status, all 7 output buttons render, "הפעל עיבוד" end to end (exit 0, outputs reloaded).
- **Done (1.2.9):** clarity only – step 1 existing-table note, step 2 guide + next-step button, counter "נבדקו", step 3 CSV-exceptions note, done banner with counts.
- **Not clicked:** "התחל חילוץ" with a real folder (Claude API cost), "בחר תיקייה" (native dialog), open-file buttons (open Explorer; verified in 1.2.7).

## 2026-12-05 (full test run)
- **Goal:** full run on the November inbox; check calculation and file writes; report only, no fixes.
- **Commands:** live `extract --out test_run_20261205 --period 11/2026`; simulated review (README decisions); `process --today 2026-12-03`; diff vs `git HEAD:output/`; pytest.
- **Result:** 9 valid / 2 not employed / 11 drafts / 14 exceptions / 32,604 – matches PRD §11. All 12 deductions hand-checked. CSV copies byte-identical to baseline.
- **Issues (report: docs/TEST_RUN_2026-12-05.md):** note IMG_8671 name read as "תרגיל"; bureau_address unstable (6/11 email "אל:" lines differ); latent crash `outputs.py:226` Decimal("9,200") → partial outputs; duplicate amount warning; false classification warning on IMG_4471; 1 test fails on empty inbox subfolder `1/`.
- **Files:** docs/TEST_RUN_2026-12-05.md (new), test_run_20261205/ (new). output/ untouched. No code changed.

## 2026-12-05 (fix top 3 from test run) – v1.2.10
- **Done:** `rules.parse_net()` (comma-safe net, used by match/calc/report); `write_outputs()` writes only after all text is built; prompt: where a note's name is + header-only bureau; `normalize_bureau()`; extract loads `data/עובדים.csv` and flags unknown note names (`run_extract(employees=)`, `check_record(known_names=)`).
- **Files:** src/rules.py, src/outputs.py, src/extract.py, src/cli.py, tests/test_extract.py, tests/test_outputs.py, src/static/app.html (1.2.10), CHANGELOG.md, docs/TEST_RUN_2026-12-05.md §7.
- **Verified:** pytest 117 pass / 1 known fail (empty inbox subfolder `1/`). Live re-run `test_run_20261205_fix/`: bureau clean on all rows; note read "פוד פרץ" → flagged debtor_name; totals unchanged 32,604.
- **Open:** issues 4–6; note name still misread (flag catches it). Not committed.

## 2026-12-05 (issues 4–6) – v1.2.11
- **Committed:** v1.2.10 as 11fdda7 (README: test count + note-name flag).
- **Done (1.2.11):** drop model amount remarks when code flags debt_amount; prompt: Hebrew order titles, no doc_type/amount-mismatch warnings; test counts files only; removed empty inbox folder `1/`.
- **Verified:** pytest 119/119. Live re-run `test_run_20261205_fix2/`: single amount warnings, IMG_4471 clean, 9/2/11/14/32,604, CSVs identical to run A.
- **Open:** note name still misread ("פוך פרנץ"), flagged. test_run_* folders not committed. Nothing pushed.

## 2026-12-05 (note-name suggestion) – v1.2.12
- **Committed:** v1.2.11 as a2ee88f.
- **Done:** `similar_employees()` (difflib, last name ≥ 0.8) adds "אולי: <name>" to the unknown-note-name warning; `check_record(known_names=)` now takes full names.
- **Decision:** last name only; full-name match gave false hits (תרגיל → תומר גבאי).
- **Verified:** pytest 126/126 (7 new cases from the live misreads). No live re-run needed (no prompt change). Committed as 1154cbd.

## 2026-12-05 (clean-up for manual testing)
- **Removed:** test_run_20261205*/ (3), output/ run files + emails + 9 review backups, .pytest_cache, __pycache__, session scratchpad.
- **Kept:** data/ (inputs, 21 inbox files), src/, tests/, docs/, .venv, .env, output/.gitkeep, parent-folder task originals.
- **Verified:** pytest 126/126 (run without caches). output/ = .gitkeep only.
- **Note:** the committed November demo files in output/ show as deleted in git; restore them from git if needed. Do not commit all changes blindly, or the demo output leaves the repo.

## 2026-12-05 (rule BR-20, handwritten notes) – v1.2.13
- **Decision (user):** handwritten notes only; always an exception for Ronit, never linked by name. Typed notes keep BR-06.
- **Done:** extraction field `is_handwritten` (plain boolean) + prompt line; review.csv column; step 2 "כתב יד" field; `classify()` BR-20 exception with the read name + "אולי" hint; question in exceptions report; PRD BR-20 row; README.
- **Verified:** pytest 129/129. Live extract of 3 pages: note → true (name read "פרץ"), 2 printed orders → false. GUI (user's running server, read only): field shows in step 2.
- **Incident:** while checking the GUI, a fake extract overwrote the user's own output/review.csv + extracted.json (user was testing at 15:06). review.csv restored from its automatic backup (7 rows); the user's extracted.json is lost (not used by process; redo works without it). Lesson: never write to output/ while the user may be testing — use a temp copy.
- **Not committed.**

## 2026-12-05 (wizard mode, branch The-Wizard) – v1.3.0
- **Goal (user):** a second way to use the app – a wizard that moves the user one step at a time, no Next/Save clicks; same functionality.
- **Decisions (Q&A):** separate page `/wizard` + links both ways · fully automatic (only "Start" for extraction; processing starts by itself) · exceptions do not stop it · auto re-extract of `re_extract` rows, then review only the new rows · always start at month + folder (no resume) · one document per screen, flagged first, Back button, reviewer name screen, live extraction progress · look chosen with `ecc:frontend-design-direction` (mock approved).
- **Done:** `src/static/shared.js` (code moved out of app.html, incl. `VERSION`, `isError`, outputs viewer); `src/static/wizard.html` (new); `gui.py` fixed `PAGES` map; wizard link in app.html; test `test_pages_are_fixed_files_in_static`; CHANGELOG 1.3.0, README, project CLAUDE.md (version now in shared.js); plan `docs/PLAN_WIZARD.md`.
- **Verified:** pytest 136/136. Browser pane on a test server (port 8766, OUT = scratch copy; extract/redo faked with the same @events, process = real CLI with `--out` copy): classic page unchanged (tabs, status, save, step 3); wizard end to end – name (Enter), validation, live progress → auto review, flagged first, decision saved to disk at once, Back + change, field edit auto-save, re_extract → auto redo → only the new row → auto process → results (counts, exceptions, outputs). Failed job shows retry. Tracked output/ and data/ untouched.
- **Bug found + fixed:** Enter on the name screen also clicked the auto-focused folder button (opened the native dialog). Fix: preventDefault, no auto-focus.
- **Not verified:** a live Claude extraction from the wizard (API cost – ask first); the real folder dialog from the wizard.
- **Not committed.** `.claude/launch.json` is local only (test server config).

## 2026-12-05 (The-Wizard.bat) – v1.3.1
- **Pushed:** v1.3.0 (a80d973) as new remote branch origin/The-Wizard (user said "push").
- **Done:** `The-Wizard.bat` = `call run.bat --wizard` (reuses all checks + install prompts); `gui.main()` opens `/wizard` with `--wizard`; `run.bat` passes `%*` to `src.gui`. CHANGELOG 1.3.1, README.
- **Verified:** URL with/without `--wizard` (port-busy path, nothing started); `The-Wizard.bat` in this worktree: Python 3.13 found → ".venv missing, create?" → N → "Stopped", nothing installed.
- **Not verified:** the Y path (creating .venv + pip install) and the real launch – the worktree has no .venv/.env yet.
- **Not committed.**

## 2026-12-05 (wizard: name on top) – v1.3.2
- **Done:** wizard review shows `debtor_name` with ID and amount in the top yellow section (`TOP` list in wizard.html; shared `KEY` unchanged, so the classic page and the scan highlights stay the same).
- **Verified:** browser pane, test server + fake extract: top = שם החייב / ת.ז / יתרת החוב; name no longer under "שדות נוספים".
- **Not committed.**

## 2026-12-05 (release) – v2.0.1
- **Done:** version 2.0.1 (wizard release, collects 1.3.0–1.3.2); CHANGELOG entry.
- **Commit scope:** code + docs only. Not committed: `.env` (git-ignored, API key), `.claude/launch.json` (local test config), and the user's own test-run changes in `output/` and `data/.../1/`.
- **Pushed:** origin/The-Wizard (user said "push").

## 2026-12-05 (clean.bat) – v2.0.2
- **Context:** PR #1 merged into main (bc8b545); main checkout moved to main; The-Wizard worktree + local branch deleted (origin/The-Wizard kept by choice).
- **Decision (user):** remove run outputs + review backups; then restore the committed demo output; list files and ask Y/N. Caches and inbox subfolders not touched.
- **Done:** `clean.bat` (everything in output/ except .gitkeep, then `git checkout HEAD -- output`); CHANGELOG 2.0.2, README file list.
- **Verified:** on a throwaway clone with fake leftovers (backup, extra email, changed review.csv, deleted summary.md): N → nothing changed; Y → output/ equals the last commit (18/18 tracked files, git status clean).
- **Not run on the real output/.** Not committed.

## 2026-12-05 (demo out of output/) – v2.0.3
- **Pushed:** v2.0.2 (7148f09) to origin/main.
- **Why:** the user ran clean.bat and review.csv came back – it was a committed demo file and clean.bat ran `git checkout HEAD -- output`.
- **Decision (user):** move the demo out, so clean.bat leaves output/ empty.
- **Done:** `git mv` 17 demo files → `docs/demo_output/`; `.gitignore` `output/*` + `!output/.gitkeep`; clean.bat restore step removed; README + questions_for_ronit point to docs/demo_output/. CHANGELOG 2.0.3.
- **Verified:** pytest 136/136; `git check-ignore` covers run files, emails, backups, Hebrew CSVs, not .gitkeep; clean.bat in a scratch folder: N → kept 9 files, Y → only .gitkeep, re-run → "already clean".
- **Note:** the user's output/ now holds only .gitkeep (the demo moved; it was identical to the commit). Not committed.
