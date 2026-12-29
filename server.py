"""Local audit desk: python server.py  (standard library only, listens on this PC only)."""
import json, sqlite3, pathlib, datetime, webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
ROOT = pathlib.Path(__file__).parent
DB = ROOT / "storage" / "audit_finance.db"
PORT = 8765

def connect():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA foreign_keys=ON")
    return c

def setup():
    (ROOT / "storage" / "backups").mkdir(parents=True, exist_ok=True)
    c = connect()
    c.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
    if not c.execute("SELECT 1 FROM meta").fetchone():
        c.execute("INSERT INTO meta VALUES(0)")
    c.commit()
    copy = sqlite3.connect(ROOT / "storage" / "backups" / f"{datetime.datetime.now():%Y%m%d-%H%M%S}.db")
    c.backup(copy); copy.close(); c.close()

def read():
    c = connect()
    s = {"version": c.execute("SELECT version FROM meta").fetchone()[0],
         "devices": [{"code": a, "name": b, "active": bool(d)} for a, b, d in c.execute("SELECT * FROM devices")],
         "records": [json.loads(r[0]) for r in c.execute("SELECT data FROM records")]}
    c.close()
    return s

def write(s):
    c = connect()
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            v = c.execute("SELECT version FROM meta").fetchone()[0]
            if s["version"] != v:
                raise ValueError("اطلاعات در پنجره دیگری تغییر کرده است.")
            old = dict(c.execute("SELECT id,data FROM records"))
            new = {r["id"]: json.dumps(r, ensure_ascii=False, sort_keys=True) for r in s["records"]}
            for k in old.keys() | new.keys():
                if old.get(k) != new.get(k):
                    c.execute("INSERT INTO history(record_id,old,new) VALUES(?,?,?)", (k, old.get(k), new.get(k)))
            c.execute("DELETE FROM records"); c.execute("DELETE FROM devices")
            c.executemany("INSERT INTO devices VALUES(?,?,?)", [(d["code"], d["name"], int(d["active"])) for d in s["devices"]])
            c.executemany("INSERT INTO records VALUES(?,?,?,?,?,?)",
                          [(r["id"], r["section"], r["device"], r["year"], r["period"], new[r["id"]]) for r in s["records"]])
            c.execute("UPDATE meta SET version=?", (v + 1,))
        return v + 1
    finally:
        c.close()

class App(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT / "web"), **k)
    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def allowed(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
    def do_GET(self):
        if not self.allowed(): return self.reply(403, {"error": "forbidden"})
        return self.reply(200, read()) if self.path == "/api/state" else super().do_GET()
    def do_PUT(self):
        if not self.allowed() or self.headers.get("Content-Type") != "application/json":
            return self.reply(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.reply(200, {"version": write(body)})
        except (ValueError, KeyError, sqlite3.Error) as e:
            self.reply(409, {"error": str(e)})

if __name__ == "__main__":
    setup()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), App)
    webbrowser.open(f"http://127.0.0.1:{PORT}/")
    srv.serve_forever()
