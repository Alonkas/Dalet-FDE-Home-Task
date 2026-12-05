# Plan – Wizard mode for the garnishment GUI (branch `The-Wizard`)

## Context
The GUI (`src/static/app.html`, served by `src/gui.py`) is a 3-tab page: the user clicks between tabs, presses "Save", and starts each stage manually. The user wants a second way to work: a **wizard** that moves them through the process one screen at a time, with no Next/Save clicks. Functionality stays exactly the same (same API, same Python, same outputs). Only the experience changes.

## Decisions (from Q&A)
| Topic | Decision |
|---|---|
| Placement | New page `wizard.html` at `/wizard`. The tabbed GUI stays. One link in each page switches to the other. |
| Automation | Fully automatic. Only extraction needs a start click. Processing starts by itself after the last document. |
| Exceptions | Do not stop. The results screen shows "N rows went to the exceptions report" with a link. |
| Re-extract | After the last document, the wizard runs re-extraction on the `re_extract` rows by itself, then shows only the new rows, then processes. |
| Start point | Always step 1 (month + folder). No resume. |
| Review screen | One document per screen: large scan, key fields (ID, amount) and flagged fields shown; other fields folded under "more fields". Flagged (`check_first`) rows first. Progress "7 of 22". |
| Extras | Back button per document · reviewer name as the first screen · live extraction progress screen. |
| Look | Use `ecc:frontend-design-direction` first to choose the visual direction (RTL, Hebrew). |

## Wizard flow
```
[0 Name] → [1 Month+folder → Start] → [2 Extracting… live progress]
   → [3 Doc 1..N: status click = auto-save + slide to next; Back allowed]
   → any re_extract? ──yes→ [2' Re-extracting…] → [3' only new rows] ─┐
   └─no──────────────────────────────────────────────────────────────┘
   → [4 Processing… (today's date)] → [5 Results: counts, exceptions, outputs viewer, open buttons]
```
Field edits auto-save (debounced ~800 ms and on status click). The reviewer name is skipped when it is already in localStorage (same key `reviewer` as the classic GUI).

## Approach
- **Reuse, don't copy:** move the shared JS out of `app.html` into `src/static/shared.js` and load it in both pages: `api`, `el`, `msg`, `chime`, `progress`, `table`, `md`/`inline`, `csv`, `openFile`, `renderScan` (takes a target element), `excReason`, constants `STATUS`, `FIELDS`, `KEY`, `BOOL`, `DOC_TYPES`, `VERSION`.
- `app.html` changes are only: remove the moved code, add `<script src="/static/shared.js">`, add a "Wizard mode" link. Behaviour unchanged.
- `src/static/wizard.html`: new page, the screen state machine (one `go(screen)` function plus one render function per screen), polling of `/api/job` like `poll()` today.
- `src/gui.py`: two GET routes: `/wizard` → `wizard.html`, `/static/shared.js` → that file (fixed paths only, no path joining from the URL).
- No new endpoints and no Python logic changes. Processing uses `today` = browser date (same default as the classic GUI).

## Phase 1 – Design direction
- [x] Run `ecc:frontend-design-direction`; pick a direction that fits RTL Hebrew and the current CSS variables
- [x] Write the plan to `docs/PLAN_WIZARD.md` (matches the existing docs/PLAN_*.md)
- [x] **Test:** the user approves the chosen direction (a static mock of the review screen)

## Phase 2 – Shared code + server routes
- [x] Create `src/static/shared.js` with the moved helpers and constants; `app.html` loads it
- [x] Add `/wizard` and `/static/shared.js` routes in `src/gui.py`
- [x] Add a "Wizard mode" link in the app.html header
- [x] **Test:** `pytest` (all pass, plus a new `test_gui.py` case for the two routes); the classic GUI in the browser pane still works end to end (tabs, status, save, step 3 outputs)

## Phase 3 – Wizard screens 0–2 (name, month+folder, extraction progress)
- [x] Screen 0 name, screen 1 month + folder (`/api/pick-folder`) + Start
- [x] Screen 2 live progress from the `@` events (reuse `progress()`); the wizard moves to screen 3 by itself when the job ends with code 0; an error screen with the log when it fails
- [x] **Test:** browser pane against a temp `OUT` copy (never the user's `output/`); a fake job feeds events; the wizard advances by itself

## Phase 4 – Review screens (3, 3')
- [x] Queue = rows with no status, `check_first` first; one document per screen, scan + key/flagged fields + "more fields"
- [x] Status click → save `/api/review` → slide to next; field edits auto-save; Back button; counter "X of N"
- [x] When the save shows the row will become an exception, show a short notice and continue
- [x] **Test:** browser pane with a copy of a real review.csv: statuses saved to disk, Back changes a decision, flagged rows come first

## Phase 5 – Auto re-extract + auto process + results (screens 2', 4, 5)
- [x] After the last row: if `re_extract` rows exist → `/api/extract {redo:true}` → review only the new rows; else → `/api/process`
- [x] Results screen: drafts / exceptions counts, exceptions list, outputs viewer and open buttons (reuse `md`, `csv`, `table`, `openFile`), link to the classic GUI
- [x] **Test:** `process` on a temp copy; outputs show; a re_extract row starts the redo job (stubbed, no API cost) and the wizard returns to review

## Phase 6 – Wrap-up
- [x] Bump `VERSION` (in `shared.js`) to 1.3.0, update CHANGELOG.md, README (wizard section), project CLAUDE.md (version now in `shared.js`), ACTIVITY_LOG.md
- [x] **Test:** full `pytest`; one end-to-end click-through in the browser pane on temp data; ask the user before any live Claude extraction (API cost)
- [ ] Commit locally only when the user asks; never push without "push"

## Assumptions to confirm on review
- Because there is no resume, a half-reviewed month continues in the classic GUI (all decisions are already saved).
- Starting a new extraction from screen 1 replaces review.csv (the old one is backed up, as today); the wizard shows this as a note, not a confirm dialog.
- The run date for processing is always today; no date screen.

## Critical files
- `src/static/app.html` (move code out, add link) · `src/static/shared.js` (new) · `src/static/wizard.html` (new) · `src/gui.py` (2 routes) · `tests/test_gui.py`
