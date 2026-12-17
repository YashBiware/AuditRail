import http.server
import json
import os
import re
import socketserver
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, timezone

PORT = 5055
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "sql_sandbox.db")

AUDITRAIL_INGEST_URL = os.environ.get("AUDITRAIL_INGEST_URL", "http://localhost:8080/api/v1/events")
AUDITRAIL_API_KEY = os.environ.get("AUDITRAIL_API_KEY", "ar_live_admin-__IWkYasdhUhhYtU18jD3zVci2H6oZ7fJ")


def init_db(reset=False):
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            holder_name TEXT NOT NULL,
            account_type TEXT NOT NULL,
            balance REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'ACTIVE'
        )
    """)
    cur = conn.execute("SELECT COUNT(*) FROM accounts")
    if cur.fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO accounts (id, holder_name, account_type, balance, status) VALUES (?, ?, ?, ?, ?)",
            [
                ("ACC-101", "Sandbox Treasury Reserve", "TREASURY", 2500000.00, "ACTIVE"),
                ("ACC-102", "Apex Retail Escrow", "COMMERCIAL", 1420000.00, "ACTIVE"),
                ("ACC-103", "Vanguard Settlement Corp", "SETTLEMENT", 885000.00, "ACTIVE"),
                ("ACC-104", "Operations Float", "OPERATIONAL", 650000.00, "ACTIVE"),
            ],
        )
    conn.commit()
    conn.close()


def extract_action_and_target(sql):
    cleaned = sql.strip()
    upper = cleaned.upper()
    action = "SQL_QUERY"
    for verb in ("SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "REPLACE", "PRAGMA"):
        if upper.startswith(verb):
            action = f"SQL_{verb}"
            break

    target = cleaned.splitlines()[0].strip()
    match = re.search(r"(?:FROM|INTO|UPDATE|TABLE)\s+[`\"'\[]?([A-Za-z0-9_]+)", cleaned, re.IGNORECASE)
    if match:
        target = f"{match.group(1)} | {target}"
    return action[:128], target[:250]


def dispatch_to_auditrail(sql, ok, rows_affected, error_msg=None, api_key=None):
    key_to_use = AUDITRAIL_API_KEY if api_key is None else api_key.strip()
    if not key_to_use:
        return False, "Missing API key"

    action, target = extract_action_and_target(sql)
    if not ok:
        action = f"{action}_ERR"[:128]

    payload = {
        "actorReference": "sql_query_runner",
        "action": action,
        "resourceReference": target or "sql_sandbox",
        "eventTimestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "metadataJson": json.dumps({
            "sql": sql,
            "ok": ok,
            "rowsAffected": rows_affected,
            "error": error_msg,
        }),
    }
    req = urllib.request.Request(
        AUDITRAIL_INGEST_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-AuditRail-API-Key": key_to_use,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            if 200 <= resp.status < 300:
                return True, "Reflected to AuditRail"
            return False, f"AuditRail HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return False, f"Invalid API key (HTTP {exc.code})"
        return False, f"AuditRail HTTP {exc.code}"
    except Exception:
        return False, "AuditRail offline"


def get_tables(conn):
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    return [row[0] for row in cur.fetchall()]


def execute_sql(sql, api_key=None):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        stripped = sql.strip()
        if not stripped:
            return {
                "ok": False,
                "error": "SQL query is empty.",
                "reflected": False,
                "reflectMessage": "Not sent",
                "tables": get_tables(conn),
            }

        # Split statements safely using sqlite3.complete_statement
        statements = []
        buf = ""
        for line in stripped.splitlines(keepends=True):
            buf += line
            if sqlite3.complete_statement(buf):
                s = buf.strip()
                if s:
                    statements.append(s)
                buf = ""
        if buf.strip():
            statements.append(buf.strip())

        columns = []
        rows = []
        rows_affected = 0
        last_table = None

        cur = conn.cursor()
        for stmt in statements:
            cur.execute(stmt)
            if cur.description:
                columns = [desc[0] for desc in cur.description]
                rows = [list(r) for r in cur.fetchall()]
            else:
                if cur.rowcount and cur.rowcount > 0:
                    rows_affected += cur.rowcount
                m = re.search(r"(?:INTO|UPDATE|FROM|TABLE)\s+[`\"'\[]?([A-Za-z0-9_]+)", stmt, re.IGNORECASE)
                if m:
                    last_table = m.group(1)

        conn.commit()

        # For non-SELECT mutations, auto-fetch the affected table so changes are visible immediately
        if not columns and last_table and last_table in get_tables(conn):
            preview = conn.execute(f'SELECT * FROM "{last_table}" LIMIT 100')
            if preview.description:
                columns = [desc[0] for desc in preview.description]
                rows = [list(r) for r in preview.fetchall()]

        tables = get_tables(conn)
        reflected, reflect_msg = dispatch_to_auditrail(
            stripped, True, rows_affected if rows_affected else len(rows), api_key=api_key
        )
        return {
            "ok": True,
            "columns": columns,
            "rows": rows,
            "rowsAffected": rows_affected,
            "rowCount": len(rows),
            "tables": tables,
            "reflected": reflected,
            "reflectMessage": reflect_msg,
        }
    except Exception as exc:
        conn.rollback()
        err_msg = str(exc)
        tables = get_tables(conn)
        reflected, reflect_msg = dispatch_to_auditrail(sql.strip(), False, 0, err_msg, api_key=api_key)
        return {
            "ok": False,
            "error": err_msg,
            "tables": tables,
            "reflected": reflected,
            "reflectMessage": reflect_msg,
        }
    finally:
        conn.close()


class SqlRunnerHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def send_json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tables":
            conn = sqlite3.connect(DB_PATH)
            tables = get_tables(conn)
            columns, rows = [], []
            if tables:
                target = "accounts" if "accounts" in tables else tables[0]
                cur = conn.execute(f'SELECT * FROM "{target}" LIMIT 100')
                columns = [d[0] for d in cur.description]
                rows = [list(r) for r in cur.fetchall()]
            conn.close()
            self.send_json(200, {"tables": tables, "columns": columns, "rows": rows})
            return

        if self.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}

        if self.path == "/api/sql":
            result = execute_sql(body.get("sql", ""), body.get("apiKey"))
            self.send_json(200, result)
            return

        if self.path == "/api/reset":
            init_db(reset=True)
            conn = sqlite3.connect(DB_PATH)
            tables = get_tables(conn)
            cur = conn.execute("SELECT * FROM accounts")
            columns = [d[0] for d in cur.description]
            rows = [list(r) for r in cur.fetchall()]
            conn.close()
            self.send_json(200, {"ok": True, "tables": tables, "columns": columns, "rows": rows})
            return

        self.send_json(404, {"error": "Not found"})


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    init_db(reset=False)
    print(f"SQL Query Runner serving at http://localhost:{PORT}")
    print(f"Forwarding executed SQL queries to {AUDITRAIL_INGEST_URL}")
    with ReusableTCPServer(("0.0.0.0", PORT), SqlRunnerHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            httpd.server_close()
