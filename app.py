#!/usr/bin/env python3
"""FEFO morning triage: a local web page for the Retail Sourcing Coordinator.

    python3 app.py            # opens http://127.0.0.1:8765 in the browser

Staff save the morning exports into inbox/, press Run, and the results land in
results/<date>_<time>/. The page runs triage.py unchanged (as a separate process),
so the rules, counts and error messages are exactly the command-line ones.

Plain Python standard library. Listens on this computer only (127.0.0.1).
Read-only toward MCFB systems: exports in, files out. Nothing is sent.
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

import triage

HERE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(HERE, "inbox")
RESULTS = os.path.join(HERE, "results")
SAMPLE_DATA = os.path.join(HERE, "data")
SAMPLE_FIELD = os.path.join(HERE, "field")
SAMPLE_AS_OF = "2026-12-11"
PORT = 8765
RUN_LOCK = threading.Lock()
RUN_ID = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")

# What staff save into inbox/. Names must match exactly (triage.py reads these).
EXPECTED = [
    {"name": "p1_inventory_on_hand.csv", "label": "Warehouse inventory", "icon": "📦",
     "desc": "Pallets on hand with dates, weight and rack location", "required": True},
    {"name": "shared_partners.csv", "label": "Partner pantries", "icon": "🏠",
     "desc": "Storage, cooler/freezer, same-day yes/no", "required": True},
    {"name": "shared_distribution_calendar.csv", "label": "Distribution calendar", "icon": "📅",
     "desc": "When each pantry hands out food", "required": True},
    {"name": "p3_delivery_sheets.csv", "label": "Today's truck stops", "icon": "🚚",
     "desc": "Optional: 'truck already going' bonus", "required": False},
    {"name": "p1_store_pickups_week.csv", "label": "Store pickups, last week", "icon": "🏪",
     "desc": "Optional: store-direct suggestions", "required": False},
    {"name": "shared_zip_codes.csv", "label": "ZIP codes", "icon": "📍",
     "desc": "Optional: towns for store-direct", "required": False},
    {"name": "field_pickups.csv", "label": "In-field pickups", "icon": "📞",
     "desc": "Optional: loads partners reported", "required": False, "field": True},
    {"name": "first_call.csv", "label": "First-call list", "icon": "⭐",
     "desc": "Optional: standing-yes partners", "required": False, "field": True},
]


# ---------------------------------------------------------------- folder checks

def file_status(spec):
    path = os.path.join(INBOX, spec["name"])
    st = {k: spec[k] for k in ("name", "label", "icon", "desc", "required")}
    if not os.path.exists(path):
        st["state"] = "missing"
        return st
    st["modified"] = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%a %b %-d, %-I:%M %p") \
        if os.name != "nt" else datetime.fromtimestamp(os.path.getmtime(path)).strftime("%a %b %d, %I:%M %p")
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            header = [h.strip() for h in next(reader, [])]
            rows = sum(1 for r in reader if any(c.strip() for c in r))
    except (UnicodeDecodeError, csv.Error) as e:
        st.update(state="problem", problem=f"Can't read this file as CSV ({e.__class__.__name__}). Save it as CSV UTF-8 from Excel.")
        return st
    missing = [c for c in triage.REQUIRED_COLUMNS.get(spec["name"], []) if c not in header]
    st["rows"] = rows
    if not header:
        st.update(state="problem", problem="The file is empty.")
    elif missing:
        st.update(state="problem", problem="Missing column(s): " + ", ".join(missing))
    else:
        st["state"] = "ready"
    return st


def is_sample_inbox():
    a, b = os.path.join(INBOX, EXPECTED[0]["name"]), os.path.join(SAMPLE_DATA, EXPECTED[0]["name"])
    if not (os.path.exists(a) and os.path.exists(b)):
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        return fa.read() == fb.read()


def field_source():
    """In-field files come from inbox/ if staff put either one there, else from the field/ sample."""
    if any(os.path.exists(os.path.join(INBOX, s["name"])) for s in EXPECTED if s.get("field")):
        return INBOX
    return SAMPLE_FIELD


# ---------------------------------------------------------------- run + summary

def read_rows(path):
    if not os.path.exists(path):
        return None
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(s):
    try:
        return float(s or 0)
    except ValueError:
        return 0.0


def summarize(run_id):
    rd = os.path.join(RESULTS, run_id)
    meta = {}
    if os.path.exists(os.path.join(rd, "run.json")):
        with open(os.path.join(rd, "run.json"), encoding="utf-8") as f:
            meta = json.load(f)
    log = meta.get("log", "")
    s = {"id": run_id, "folder": rd, "as_of": meta.get("as_of"), "reply_by": meta.get("reply_by"),
         "created": meta.get("created"), "ok": meta.get("ok", False), "log": log,
         "error": meta.get("error"), "sample": meta.get("sample", False)}
    t = read_rows(os.path.join(rd, "triage.csv"))
    if t is not None:
        by = lambda k, v: sum(1 for r in t if r[k] == v)
        s["warehouse"] = {
            "urgent": len(t), "matched": by("status", "Matched"), "covered": by("status", "Covered by orders"),
            "no_match": by("status", "No match"), "inspect": by("status", "Inspect"),
            "same_day": by("group", "Same-day"), "soon": by("group", "Soon"),
            "lbs_matched": round(sum(num(r["lbs_to_place"]) for r in t if r["status"] == "Matched")),
            "date_trap": sum(1 for r in t if "Sorted" in r["flags"] or "ldest" in r["flags"]),
            "top": [{"id": r["pallet_id"], "item": r["item_description"], "cat": r["category"],
                     "storage": r["storage"], "days": r["days_left"], "lbs": round(num(r["lbs_to_place"])),
                     "partner": r["choice1_partner"], "status": r["status"], "loc": r["location"],
                     "when": r.get("choice1_when", "")}
                    for r in t if r["status"] != "Inspect"][:10],
        }
        m = re.search(r"reconciliation: (.+?) == (\d+)\s+OK", log)
        s["warehouse"]["recon"] = m.group(1) if m else None
    sd = read_rows(os.path.join(rd, "store_direct.csv"))
    if sd is not None:
        mt = [r for r in sd if r["status"] == "Matched"]
        s["store"] = {"stores": len(sd), "matched": len(mt), "lbs": round(sum(num(r["expected_lbs"]) for r in mt)),
                      "check": sum(1 for r in sd if r["status"].startswith("Check"))}
    fp = read_rows(os.path.join(rd, "field_pickups.csv"))
    if fp is not None:
        m = re.search(r"field reconciliation: (.+?)\s+OK", log)
        s["field"] = {"loads": len({r["load_id"] for r in fp}), "lines": len(fp),
                      "lbs": round(sum(num(r["reported_lbs"]) for r in fp)),
                      "matched": sum(1 for r in fp if r["status"] in ("Matched", "Assigned (first call)")),
                      "recon": m.group(1) if m else None}
    count = lambda sub: len(os.listdir(os.path.join(rd, sub))) if os.path.isdir(os.path.join(rd, sub)) else 0
    s["offers"] = count("offers")
    s["store_offers"] = count("store_offers")
    appr = read_rows(os.path.join(rd, "approved_actions.csv"))
    s["approved"] = None if appr is None else {"rows": len(appr), "log": meta.get("approve_log", "")}
    s["files"] = sorted(n for n in os.listdir(rd) if not n.startswith(".") and n != "run.json") if os.path.isdir(rd) else []
    return s


def do_run(as_of, reply_by):
    stamp = datetime.now().strftime("%H%M%S")
    run_id = f"{as_of}_{stamp}"
    rd = os.path.join(RESULTS, run_id)
    os.makedirs(rd, exist_ok=True)
    cmd = [sys.executable, os.path.join(HERE, "triage.py"), "--as-of", as_of, "--data", INBOX,
           "--out", rd, "--field", field_source(), "--reply-by", reply_by]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=HERE, timeout=300)
    log = (p.stdout or "") + (p.stderr or "")
    meta = {"as_of": as_of, "reply_by": reply_by, "created": datetime.now().strftime("%a %b %d, %I:%M %p"),
            "ok": p.returncode == 0, "log": log.strip(), "sample": is_sample_inbox(),
            "error": None if p.returncode == 0 else (p.stderr or p.stdout).strip()}
    with open(os.path.join(rd, "run.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    return summarize(run_id)


def do_approve(run_id):
    rd = os.path.join(RESULTS, run_id)
    cmd = [sys.executable, os.path.join(HERE, "triage.py"), "--print-approved", os.path.join(rd, "triage.csv")]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=HERE, timeout=120)
    path = os.path.join(rd, "run.json")
    with open(path, encoding="utf-8") as f:
        meta = json.load(f)
    meta["approve_log"] = ((p.stdout or "") + (p.stderr or "")).strip()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    s = summarize(run_id)
    s["approve_ok"] = p.returncode == 0
    return s


def list_runs():
    if not os.path.isdir(RESULTS):
        return []
    out = []
    for n in sorted(os.listdir(RESULTS), reverse=True):
        if RUN_ID.match(n) and os.path.exists(os.path.join(RESULTS, n, "run.json")):
            s = summarize(n)
            w = s.get("warehouse") or {}
            out.append({"id": n, "as_of": s["as_of"], "created": s["created"], "ok": s["ok"],
                        "urgent": w.get("urgent"), "matched": w.get("matched"), "approved": bool(s["approved"]),
                        "sample": s["sample"]})
    return out[:12]


def open_path(path):
    if sys.platform == "darwin":
        subprocess.Popen(["open", path])
    elif os.name == "nt":
        os.startfile(path)  # noqa: (Windows only)
    else:
        subprocess.Popen(["xdg-open", path])


def safe_result_path(run_id, rel=""):
    if not RUN_ID.match(run_id or ""):
        return None
    base = os.path.realpath(os.path.join(RESULTS, run_id))
    p = os.path.realpath(os.path.join(base, rel))
    return p if (p == base or p.startswith(base + os.sep)) and os.path.exists(p) else None


# ---------------------------------------------------------------- web server

TYPES = {".html": "text/html; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".txt": "text/plain; charset=utf-8",
         ".png": "image/png", ".json": "application/json"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def local_only(self):
        # Refuse requests that a web page on another site could send through this browser.
        origin = self.headers.get("Origin")
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost") or (origin and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin)):
            self.send(403, {"error": "local use only"})
            return False
        return True

    def do_GET(self):
        if not self.local_only():
            return
        u = urlparse(self.path)
        path = unquote(u.path)
        if path == "/":
            return self.send(200, PAGE, "text/html; charset=utf-8")
        if path == "/api/status":
            return self.send(200, {
                "inbox": INBOX, "results": RESULTS, "today": date.today().isoformat(),
                "files": [file_status(s) for s in EXPECTED], "sample": is_sample_inbox(),
                "sample_as_of": SAMPLE_AS_OF,
                "field_from_sample": field_source() == SAMPLE_FIELD, "runs": list_runs()})
        m = re.match(r"^/api/run/([^/]+)$", path)
        if m:
            if not safe_result_path(m.group(1)):
                return self.send(404, {"error": "no such run"})
            return self.send(200, summarize(m.group(1)))
        m = re.match(r"^/results/([^/]+)/(.+)$", path)
        if m:
            p = safe_result_path(m.group(1), m.group(2))
            if not p or os.path.isdir(p):
                return self.send(404, "Not found", "text/plain")
            ext = os.path.splitext(p)[1].lower()
            with open(p, "rb") as f:
                data = f.read()
            extra = {"Content-Disposition": f'attachment; filename="{os.path.basename(p)}"'} if ext == ".csv" else None
            return self.send(200, data, TYPES.get(ext, "application/octet-stream"), extra)
        self.send(404, "Not found", "text/plain")

    def do_POST(self):
        if not self.local_only():
            return
        path = urlparse(self.path).path
        b = self.body()
        if path == "/api/run":
            as_of = str(b.get("as_of", ""))
            reply_by = str(b.get("reply_by", "11:00 AM"))
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", as_of):
                return self.send(400, {"error": "Pick the morning's date."})
            if not re.match(r"^[0-9: APM]{4,9}$", reply_by):
                return self.send(400, {"error": "Pick a reply-by time."})
            if not RUN_LOCK.acquire(blocking=False):
                return self.send(409, {"error": "A run is already going."})
            try:
                return self.send(200, do_run(as_of, reply_by))
            finally:
                RUN_LOCK.release()
        if path == "/api/approve":
            rid = str(b.get("id", ""))
            if not safe_result_path(rid, "triage.csv"):
                return self.send(404, {"error": "no such run"})
            return self.send(200, do_approve(rid))
        if path == "/api/load-sample":
            os.makedirs(INBOX, exist_ok=True)
            copied, kept = [], []
            for s in EXPECTED:
                src = os.path.join(SAMPLE_FIELD if s.get("field") else SAMPLE_DATA, s["name"])
                dst = os.path.join(INBOX, s["name"])
                if os.path.exists(dst):
                    kept.append(s["name"])
                elif os.path.exists(src):
                    shutil.copyfile(src, dst)
                    copied.append(s["name"])
            return self.send(200, {"copied": copied, "kept": kept})
        if path == "/api/open":
            what = str(b.get("what", ""))
            if what == "inbox":
                os.makedirs(INBOX, exist_ok=True)
                open_path(INBOX)
            elif what == "results":
                os.makedirs(RESULTS, exist_ok=True)
                open_path(RESULTS)
            else:
                p = safe_result_path(str(b.get("id", "")), str(b.get("file", "")))
                if not p:
                    return self.send(404, {"error": "not found"})
                open_path(p)
            return self.send(200, {"ok": True})
        self.send(404, {"error": "unknown"})


def main():
    os.makedirs(INBOX, exist_ok=True)
    os.makedirs(RESULTS, exist_ok=True)
    port = PORT
    for port in range(PORT, PORT + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("STOPPED: no free port between 8765 and 8784.")
    url = f"http://127.0.0.1:{port}/"
    print(f"FEFO morning triage is open at {url}\n"
          f"  Save the morning exports in: {INBOX}\n"
          f"  Results go to:               {RESULTS}\n"
          f"  This window must stay open while you use the page. Close it (or Ctrl+C) to stop.")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


with open(os.path.join(HERE, "app_page.html"), encoding="utf-8") as _f:
    PAGE = _f.read()

if __name__ == "__main__":
    main()
