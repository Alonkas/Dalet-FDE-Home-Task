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
