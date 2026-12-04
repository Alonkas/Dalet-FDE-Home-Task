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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .cli import PERIOD_RE
from .extract import REVIEW_COLUMNS, load_review, read_review, write_review

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
PAGE = Path(__file__).resolve().parent / "static" / "app.html"
PORT = 8765
STATUSES = {"", "approved", "corrected", "unclear", "re_extract"}
EDITABLE = set(REVIEW_COLUMNS) - {"row_id", "source_file", "page", "scan_path", "check_first",
                                  "confidence", "supersedes", "period"}  # scan_path fixed: /file serves it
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


def safe_output_path(name: str, out=OUT) -> Path | None:
    """A report file under output/ (.md / .csv); anything outside output/ -> None."""
    base = Path(out).resolve()
    p = (base / name).resolve()
    if p.is_relative_to(base) and p.is_file() and p.suffix in (".md", ".csv"):
        return p
    return None


def list_outputs(out=OUT) -> list[str]:
    out = Path(out)
    names = [n for n in ("summary.md", "exceptions.md") if (out / n).is_file()]
    return names + sorted(f"emails/{p.name}" for p in (out / "emails").glob("*.md"))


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

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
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
        if url.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api/review":
            rows = read_review(review) if review.exists() else []
            errors = ({r["row_id"]: r["reason"] for r in load_review(review)["exceptions"]}
                      if rows else {})
            return self._send(200, {"rows": rows, "errors": errors})
        if url.path == "/api/job":
            return self._send(200, JOB.state())
        if url.path == "/api/outputs":
            return self._send(200, list_outputs())
        if url.path == "/file":
            return self._file(scan_for_row(q.get("row", ""), review) if review.exists() else None)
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
    url = f"http://127.0.0.1:{PORT}/"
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
