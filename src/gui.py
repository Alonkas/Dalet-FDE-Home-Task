"""Local web GUI for the whole run: python -m src.gui -> http://127.0.0.1:8765
Extract and process run as subprocesses of src.cli (same code, same output); the page only
edits review.csv, through the same read_review / write_review / load_review as the CLI."""
import json
import os
import subprocess
import sys
import threading
import webbrowser
from datetime import date
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pymupdf

from .cli import PERIOD_RE
from .common import load_csv, normalize_case_number, normalize_id, same_employer
from .extract import REVIEW_COLUMNS, load_review, read_review, write_review

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
STATIC = Path(__file__).resolve().parent / "static"
PAGES = {"/": (STATIC / "app.html", "text/html; charset=utf-8"),  # fixed map: no path from the URL reaches disk
         "/wizard": (STATIC / "wizard.html", "text/html; charset=utf-8"),
         "/static/shared.js": (STATIC / "shared.js", "text/javascript; charset=utf-8")}
PORT = 8765
STATUSES = {"", "approved", "corrected", "unclear", "re_extract"}
EDITABLE = set(REVIEW_COLUMNS) - {"row_id", "source_file", "page", "scan_path", "check_first",
                                  "confidence", "supersedes", "period", "boxes"}  # scan_path fixed: /file serves it
TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8",
         ".csv": "text/plain; charset=utf-8"}


# --- pure helpers (tested without HTTP) ---------------------------------------------------

def save_rows(rows: list[dict], path) -> dict:
    """Edited rows -> review.csv. Only EDITABLE columns change; the row set must stay the same.
    Returns {row_id: reason} for rows that process would turn into exceptions."""
    path = Path(path)
    current = {r["row_id"]: r for r in read_review(path)}
    if sorted(r.get("row_id", "") for r in rows) != sorted(current):
        raise ValueError("rows do not match review.csv (reload the page)")
    merged = []
    for row in rows:
        status = str(row.get("status", "")).strip().lower()
        if status not in STATUSES:
            raise ValueError(f"row {row['row_id']}: unknown status {status!r}")
        new = dict(current[row["row_id"]])
        new.update({c: str(row[c]) for c in EDITABLE if c in row})
        new["status"] = status
        merged.append(new)
    tmp = path.with_suffix(".tmp")
    write_review(merged, tmp)
    os.replace(tmp, path)  # PermissionError here = file open in Excel; the old file stays whole
    result = load_review(path)
    return {r["row_id"]: r["reason"] for r in result["exceptions"]}


def scan_for_row(row_id: str, path) -> Path | None:
    """The scan of one review row. Only paths written by extract are served."""
    row = next((r for r in read_review(path) if r["row_id"] == row_id), None)
    if row and row["scan_path"] and Path(row["scan_path"]).is_file():
        return Path(row["scan_path"])
    return None


def cancellation_info(row: dict, active_rows: list[dict], employees: list[dict]) -> dict | None:
    """What approving a cancellation row will do, for the reviewer (same checks as rules.classify, BR-09).
    {"level": "ok"|"warn", "text": ...}, or None for other document types."""
    if row.get("doc_type") != "cancellation":
        return None
    case = normalize_case_number(row.get("case_number") or "")
    act = next((r for r in active_rows if normalize_case_number(r["מספר_תיק"]) == case), None) if case else None
    if not act:
        return {"level": "warn", "text": f"תיק {case or 'חסר'} לא מופיע ב-עיקולים_פעילים.csv: אישור יעביר את ההודעה לחריגים"}
    owner = next((e for e in employees if e["מספר_עובד"] == act["מספר_עובד"]), None)
    try:
        same_id = bool(owner and row.get("debtor_id") and normalize_id(row["debtor_id"]) == normalize_id(owner["תעודת_זהות"]))
    except ValueError:
        same_id = False
    problems = []
    if not same_employer(row.get("addressee")):
        problems.append(f"ההודעה לא ממוענת למעסיק (נמען: {row.get('addressee') or 'חסר'})")
    if not same_id:
        problems.append(f"ת.ז בהודעה ({row.get('debtor_id') or 'חסרה'}) לא תואמת לבעל התיק {act['שם_מלא']}")
    if problems:
        return {"level": "warn", "text": "אישור יעביר לחריגים: " + "; ".join(problems) + ". לבדוק מול הלשכה"}
    text = (f"אישור יסגור את תיק {case} של {act['שם_מלא']} (ת.ז תואמת): "
            f"הניכוי החודשי {act['ניכוי_בחודש_האחרון']} ₪ יהפוך ל-0")
    if row.get("is_signed") != "true":
        text += ". ההודעה ללא חתימה/חותמת: הניכוי יופסק בכל זאת (שאלה פתוחה 16)"
    return {"level": "ok", "text": text}


HIGHLIGHT = ("debtor_id", "debt_amount")  # the two values the reviewer must check first


def _needles(field: str, value: str) -> list[str]:
    """How a stored value may be written on the page, longest first."""
    if not value:
        return []
    if field == "debtor_id":
        return list(dict.fromkeys([value, f"{value[:-1]}-{value[-1]}", value.lstrip("0")]))
    try:
        d = Decimal(value)
    except InvalidOperation:
        return [value]
    forms = [f"{d:,.2f}", f"{d:.2f}"] + ([f"{d:,.0f}", f"{d:.0f}"] if d == d.to_integral() else [])
    return sorted(dict.fromkeys(forms), key=len, reverse=True)


def highlight_page(row: dict) -> tuple[bytes, dict]:
    """The row's page as PNG with ת.ז and the debt amount boxed in yellow.
    Box source per field: exact match in the PDF text layer, else Claude's rough box, else none."""
    doc = pymupdf.open(row["scan_path"])
    if not doc.is_pdf:  # image -> 1-page PDF, so drawing works the same way
        doc = pymupdf.open("pdf", doc.convert_to_pdf())
    page = doc[min(int(row["page"] or 1), len(doc)) - 1]
    claude = json.loads(row.get("boxes") or "{}")
    found = {}
    for field in HIGHLIGHT:
        rects = next((r for n in _needles(field, row[field]) if (r := page.search_for(n))), [])
        found[field] = "text" if rects else None
        if not rects and claude.get(field) and len(claude[field]) == 4:
            x0, y0, x1, y1 = claude[field]
            w, h = page.rect.width, page.rect.height
            rects, found[field] = [pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h)], "claude"
        for r in rects:
            page.draw_rect(r + (-3, -3, 3, 3), color=(0.95, 0.6, 0), fill=(1, 0.9, 0), fill_opacity=0.35, width=2)
    return page.get_pixmap(dpi=150).tobytes("png"), found


def safe_output_path(name: str, out=OUT) -> Path | None:
    """A report file under output/ (.md / .csv); anything outside output/ -> None."""
    base = Path(out).resolve()
    p = (base / name).resolve()
    if p.is_relative_to(base) and p.is_file() and p.suffix in (".md", ".csv"):
        return p
    return None


def open_target(name: str, out=OUT) -> Path | None:
    """What the "open" buttons may open: output/ itself, output/emails/, or one report file."""
    out = Path(out)
    if name in ("", "emails"):
        p = out / name
        return p if p.is_dir() else None
    return safe_output_path(name, out)


def list_outputs(out=OUT) -> list[str]:
    out = Path(out)
    names = [n for n in ("summary.md", "exceptions.md") if (out / n).is_file()]
    csvs = [n for n in ("עיקולים_פעילים.csv", "עובדים.csv") if (out / n).is_file()]
    return names + sorted(f"emails/{p.name}" for p in (out / "emails").glob("*.md")) + csvs


# --- one background job at a time (extract / redo / process) ------------------------------

class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc, self.kind, self.lines, self.code = None, None, [], None

    def running(self) -> bool:
        return self.proc is not None and self.code is None

    def start(self, kind: str, args: list[str]) -> bool:
        with self.lock:
            if self.running():
                return False
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
            self.kind, self.lines, self.code = kind, [], None
            self.proc = subprocess.Popen(
                [sys.executable, "-u", "-m", "src.cli", *args], cwd=ROOT, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace")
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return True

    def _read(self, proc):
        for line in proc.stdout:
            self.lines.append(line.rstrip("\n"))
        self.code = proc.wait()

    def state(self) -> dict:
        return {"kind": self.kind, "running": self.running(), "lines": list(self.lines), "code": self.code}


JOB = Job()
DIALOG = threading.Lock()  # one tkinter folder dialog at a time


# --- HTTP ----------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console for the job output
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _file(self, p: Path | None):
        if p is None:
            return self._send(404, "הקובץ לא נמצא (הוזז או נמחק?)".encode("utf-8"), "text/plain; charset=utf-8")
        self._send(200, p.read_bytes(), TYPES.get(p.suffix.lower(), "application/octet-stream"))

    def _host_ok(self) -> bool:  # blocks DNS-rebinding pages from reaching this server
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad host"})
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        review = OUT / "review.csv"
        if url.path in PAGES:
            page, ctype = PAGES[url.path]
            return self._send(200, page.read_bytes(), ctype)
        if url.path == "/api/review":
            rows = read_review(review) if review.exists() else []
            errors = ({r["row_id"]: r["reason"] for r in load_review(review)["exceptions"]}
                      if rows else {})
            active, emps = (load_csv(OUT / n) if (OUT / n).is_file() else [] for n in ("עיקולים_פעילים.csv", "עובדים.csv"))
            info = {r["row_id"]: i for r in rows if (i := cancellation_info(r, active, emps))}
            return self._send(200, {"rows": rows, "errors": errors, "info": info})
        if url.path == "/api/job":
            return self._send(200, JOB.state())
        if url.path == "/api/outputs":
            return self._send(200, list_outputs())
        if url.path == "/file":
            return self._file(scan_for_row(q.get("row", ""), review) if review.exists() else None)
        if url.path == "/scan":  # page image with the key fields highlighted
            row = next((r for r in read_review(review) if r["row_id"] == q.get("row")), None) if review.exists() else None
            if not row or not scan_for_row(row["row_id"], review):
                return self._file(None)
            png, found = highlight_page(row)
            return self._send(200, png, "image/png", {"X-Highlight": json.dumps(found)})
        if url.path == "/output":
            return self._file(safe_output_path(q.get("name", "")))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        # a cross-site form cannot set this header, so other pages cannot post here
        if not self._host_ok() or self.headers.get("X-Requested-With") != "gui":
            return self._send(403, {"error": "forbidden"})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "bad json"})
        path = urlparse(self.path).path

        if path == "/api/pick-folder":
            from .cli import _ask_inbox
            if not DIALOG.acquire(blocking=False):
                return self._send(409, {"error": "החלון לבחירת תיקייה כבר פתוח"})
            try:
                return self._send(200, {"folder": _ask_inbox()})
            finally:
                DIALOG.release()

        if path == "/api/open":  # opens in the default Windows app (Excel, editor, Explorer)
            target = open_target(str(body.get("name", "")))
            if target is None:
                return self._send(404, {"error": "הקובץ לא נמצא"})
            os.startfile(target)
            return self._send(200, {"opened": str(target)})

        if path == "/api/review":
            if JOB.running():
                return self._send(409, {"error": "יש פעולה שרצה כעת. המתן לסיומה ונסה שוב."})
            try:
                errors = save_rows(body.get("rows", []), OUT / "review.csv")
            except PermissionError:
                return self._send(409, {"error": "review.csv פתוח בתוכנה אחרת (Excel?). סגור אותו ושמור שוב."})
            except (ValueError, KeyError, TypeError, AttributeError, FileNotFoundError) as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, {"errors": errors})

        if path == "/api/extract":
            if body.get("redo"):
                args, kind = ["extract", "--redo", "--events"], "redo"
            else:
                inbox, period = str(body.get("inbox") or ""), str(body.get("period") or "")
                if not PERIOD_RE.fullmatch(period):
                    return self._send(400, {"error": "בחרו חודש ושנה (MM/YYYY)"})
                if not inbox or not Path(inbox).is_dir():
                    return self._send(400, {"error": "התיקייה לא נמצאה"})
                args, kind = ["extract", "--inbox", inbox, "--period", period, "--events"], "extract"
            return self._start(kind, args)

        if path == "/api/process":
            try:
                today = date.fromisoformat(body.get("today") or date.today().isoformat())
            except ValueError:
                return self._send(400, {"error": "תאריך לא תקין (YYYY-MM-DD)"})
            return self._start("process", ["process", "--today", today.isoformat()])

        self._send(404, {"error": "not found"})

    def _start(self, kind, args):
        if not JOB.start(kind, args):
            return self._send(409, {"error": "יש פעולה שרצה כעת. המתן לסיומה."})
        self._send(200, JOB.state())


def main() -> int:
    url = f"http://127.0.0.1:{PORT}/" + ("wizard" if "--wizard" in sys.argv[1:] else "")  # The-Wizard.bat
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)  # localhost only
    except OSError:
        print(f"Port {PORT} is busy: the GUI is probably already running. Opening {url}")
        webbrowser.open(url)
        return 1
    server.daemon_threads = True
    print(f"GUI running at {url}  (close this window to stop)")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
