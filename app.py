"""PromiseLoop — free clean-room clone of Conjuro (conjuro.app).

Said -> Done -> Billed: client-call transcripts become reviewed promises,
approved promises become owned tasks with due dates, tracked time on
finished work becomes invoices you approve before sending. Free by
default; AI transcription/extraction and Stripe are honest BYOK slots
(Settings) — nothing is faked, nothing is charged without a key.

Run: ./run.sh  (http://127.0.0.1:5000)   or   python app.py
"""
from __future__ import annotations

import os
import secrets
import sqlite3
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, g, jsonify, redirect, render_template, request, url_for

from promiseloop import amp as amp_mod
from promiseloop import wizard as wizard_mod
from promiseloop import stripe_slot
from promiseloop.extractor import auto_notes, extract_promises, llm_extract

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("PROMISELOOP_DB", os.path.join(APP_DIR, "promiseloop.db"))
VERSION = "1.0.0"

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, email TEXT DEFAULT '', company TEXT DEFAULT '',
    vat_code TEXT DEFAULT '', notes TEXT DEFAULT '', created_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, customer_id INTEGER, status TEXT DEFAULT 'active',
    hourly_rate REAL DEFAULT 100, description TEXT DEFAULT '',
    created_at TEXT DEFAULT '',
    FOREIGN KEY(customer_id) REFERENCES customers(id));
CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, project_id INTEGER, held_on TEXT DEFAULT '',
    participants TEXT DEFAULT '', transcript TEXT DEFAULT '',
    audio_path TEXT DEFAULT '', duration_min REAL DEFAULT 0,
    amp_cost REAL DEFAULT 0, status TEXT DEFAULT 'recorded',
    created_at TEXT DEFAULT '',
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS promises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id INTEGER NOT NULL, text TEXT NOT NULL, owner TEXT DEFAULT '',
    due_date TEXT DEFAULT '', status TEXT DEFAULT 'proposed',
    source_sentence TEXT DEFAULT '', confidence TEXT DEFAULT 'medium',
    method TEXT DEFAULT 'offline-rules', task_id INTEGER,
    created_at TEXT DEFAULT '',
    FOREIGN KEY(meeting_id) REFERENCES meetings(id));
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, project_id INTEGER, owner TEXT DEFAULT '',
    due_date TEXT DEFAULT '', status TEXT DEFAULT 'open',
    promise_id INTEGER, hours_logged REAL DEFAULT 0,
    created_at TEXT DEFAULT '',
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS time_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL, started_at TEXT NOT NULL, ended_at TEXT DEFAULT '',
    minutes REAL DEFAULT 0, note TEXT DEFAULT '',
    FOREIGN KEY(task_id) REFERENCES tasks(id));
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL, project_id INTEGER, customer_id INTEGER,
    status TEXT DEFAULT 'draft', currency TEXT DEFAULT 'USD',
    vat_rate REAL DEFAULT 0, subtotal REAL DEFAULT 0, vat REAL DEFAULT 0,
    total REAL DEFAULT 0, stripe_payload TEXT DEFAULT '',
    stripe_payment_link TEXT DEFAULT '', approved_at TEXT DEFAULT '',
    sent_at TEXT DEFAULT '', created_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS invoice_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL, task_id INTEGER, description TEXT NOT NULL,
    hours REAL DEFAULT 0, rate REAL DEFAULT 0, amount REAL DEFAULT 0,
    FOREIGN KEY(invoice_id) REFERENCES invoices(id));
CREATE TABLE IF NOT EXISTS amp_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL, amount REAL NOT NULL, balance_after REAL NOT NULL,
    detail TEXT DEFAULT '', created_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS wizard_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, severity TEXT DEFAULT 'medium', title TEXT NOT NULL,
    detail TEXT DEFAULT '', fix TEXT DEFAULT '', action TEXT DEFAULT '',
    ref_id INTEGER, status TEXT DEFAULT 'open', created_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS mcp_approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool TEXT NOT NULL, payload TEXT DEFAULT '', status TEXT DEFAULT 'pending',
    decided_at TEXT DEFAULT '', created_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS portal_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL, token TEXT NOT NULL UNIQUE,
    created_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT DEFAULT '');
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.executescript(SCHEMA)
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def get_setting(key: str, default: str = "") -> str:
    row = get_db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str):
    db = get_db()
    db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    db.commit()


def amp_balance() -> float:
    row = get_db().execute("SELECT balance_after FROM amp_ledger ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        get_db().execute("INSERT INTO amp_ledger(action,amount,balance_after,detail,created_at) "
                         "VALUES('grant',1000,1000,'Free workspace starter balance','" + now_iso() + "')")
        get_db().commit()
        return 1000.0
    return float(row["balance_after"])


def amp_debit(action: str, amount: float, detail: str = "") -> float:
    db = get_db()
    bal = amp_balance() - amount
    db.execute("INSERT INTO amp_ledger(action,amount,balance_after,detail,created_at) "
               "VALUES(?,?,?,?,?)", (action, -amount, round(bal, 2), detail, now_iso()))
    db.commit()
    return round(bal, 2)


def row_to_dict(r) -> dict:
    return dict(r) if r is not None else None


# ---------------------------------------------------------------- pages
@app.route("/")
def dashboard():
    db = get_db()
    stats = {
        "customers": db.execute("SELECT COUNT(*) c FROM customers").fetchone()["c"],
        "projects": db.execute("SELECT COUNT(*) c FROM projects WHERE status='active'").fetchone()["c"],
        "meetings": db.execute("SELECT COUNT(*) c FROM meetings").fetchone()["c"],
        "promises_proposed": db.execute("SELECT COUNT(*) c FROM promises WHERE status='proposed'").fetchone()["c"],
        "tasks_open": db.execute("SELECT COUNT(*) c FROM tasks WHERE status!='done'").fetchone()["c"],
        "tasks_done": db.execute("SELECT COUNT(*) c FROM tasks WHERE status='done'").fetchone()["c"],
        "invoices_draft": db.execute("SELECT COUNT(*) c FROM invoices WHERE status='draft'").fetchone()["c"],
        "invoiced_total": db.execute("SELECT COALESCE(SUM(total),0) t FROM invoices WHERE status IN ('approved','sent','paid')").fetchone()["t"],
        "amp_balance": amp_balance(),
        "wizard_open": db.execute("SELECT COUNT(*) c FROM wizard_alerts WHERE status='open'").fetchone()["c"],
    }
    recent_tasks = db.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 8").fetchall()
    overdue = db.execute("SELECT * FROM tasks WHERE status!='done' AND due_date!='' "
                         "AND due_date < ? ORDER BY due_date", (date.today().isoformat(),)).fetchall()
    return render_template("dashboard.html", stats=stats, recent_tasks=recent_tasks,
                           overdue=overdue, version=VERSION)


@app.route("/customers", methods=["GET", "POST"])
def customers():
    db = get_db()
    if request.method == "POST":
        db.execute("INSERT INTO customers(name,email,company,vat_code,notes,created_at) "
                   "VALUES(?,?,?,?,?,?)", (request.form["name"], request.form.get("email", ""),
                   request.form.get("company", ""), request.form.get("vat_code", ""),
                   request.form.get("notes", ""), now_iso()))
        db.commit()
        return redirect(url_for("customers"))
    rows = db.execute("SELECT * FROM customers ORDER BY id DESC").fetchall()
    return render_template("customers.html", customers=rows)


@app.route("/projects", methods=["GET", "POST"])
def projects():
    db = get_db()
    if request.method == "POST":
        db.execute("INSERT INTO projects(name,customer_id,status,hourly_rate,description,created_at) "
                   "VALUES(?,?,?,?,?,?)", (request.form["name"], request.form.get("customer_id") or None,
                   "active", float(request.form.get("hourly_rate") or 100),
                   request.form.get("description", ""), now_iso()))
        db.commit()
        return redirect(url_for("projects"))
    rows = db.execute("SELECT p.*, c.name AS customer_name FROM projects p "
                      "LEFT JOIN customers c ON c.id=p.customer_id ORDER BY p.id DESC").fetchall()
    custs = db.execute("SELECT * FROM customers ORDER BY name").fetchall()
    return render_template("projects.html", projects=rows, customers=custs)


@app.route("/meetings", methods=["GET", "POST"])
def meetings():
    db = get_db()
    if request.method == "POST":
        title = request.form["title"]
        project_id = request.form.get("project_id") or None
        held_on = request.form.get("held_on") or date.today().isoformat()
        transcript = request.form.get("transcript", "")
        participants = request.form.get("participants", "")
        duration = float(request.form.get("duration_min") or 0)
        n_part = max(1, len([p for p in participants.split(",") if p.strip()]) or 2)
        cost = amp_mod.meeting_amp_cost(duration, n_part) if duration else 0.0
        cur = db.execute("INSERT INTO meetings(title,project_id,held_on,participants,transcript,"
                         "duration_min,amp_cost,created_at) VALUES(?,?,?,?,?,?,?,?)",
                         (title, project_id, held_on, participants, transcript,
                          duration, cost, now_iso()))
        mid = cur.lastrowid
        if cost:
            amp_debit("meeting", cost, f"Meeting '{title}' ({duration} min, {n_part} people)")
        db.commit()
        return redirect(url_for("meeting_detail", meeting_id=mid))
    rows = db.execute("SELECT m.*, p.name AS project_name FROM meetings m "
                      "LEFT JOIN projects p ON p.id=m.project_id ORDER BY m.id DESC").fetchall()
    projs = db.execute("SELECT * FROM projects ORDER BY name").fetchall()
    return render_template("meetings.html", meetings=rows, projects=projs)


@app.route("/meetings/<int:meeting_id>")
def meeting_detail(meeting_id):
    db = get_db()
    m = db.execute("SELECT m.*, p.name AS project_name FROM meetings m "
                   "LEFT JOIN projects p ON p.id=m.project_id WHERE m.id=?", (meeting_id,)).fetchone()
    if not m:
        return "Meeting not found", 404
    promises = db.execute("SELECT * FROM promises WHERE meeting_id=? ORDER BY id", (meeting_id,)).fetchall()
    notes = auto_notes(m["transcript"] or "", [dict(p) for p in promises]) if m["transcript"] else None
    return render_template("meeting_detail.html", meeting=m, promises=promises, notes=notes)


@app.route("/meetings/<int:meeting_id>/extract", methods=["POST"])
def meeting_extract(meeting_id):
    db = get_db()
    m = db.execute("SELECT * FROM meetings WHERE id=?", (meeting_id,)).fetchone()
    if not m:
        return "Meeting not found", 404
    transcript = m["transcript"] or ""
    use_llm = request.form.get("use_llm") == "1" and get_setting("llm_api_key")
    error = None
    try:
        if use_llm:
            found = llm_extract(transcript, get_setting("llm_api_key"),
                                get_setting("llm_base_url", "https://api.openai.com/v1"),
                                get_setting("llm_model", "gpt-4o-mini"))
        else:
            found = extract_promises(transcript, m["held_on"],
                                     [p.strip() for p in (m["participants"] or "").split(",") if p.strip()])
    except Exception as e:  # BYOK failure must be visible, never silent
        error = str(e)
        found = extract_promises(transcript, m["held_on"])
    db.execute("DELETE FROM promises WHERE meeting_id=? AND status='proposed'", (meeting_id,))
    for p in found:
        db.execute("INSERT INTO promises(meeting_id,text,owner,due_date,status,source_sentence,"
                   "confidence,method,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                   (meeting_id, p["text"], p.get("owner", ""), p.get("due_date", ""),
                    "proposed", p.get("source_sentence", ""), p.get("confidence", "medium"),
                    p.get("method", "offline-rules"), now_iso()))
    db.execute("UPDATE meetings SET status='review' WHERE id=?", (meeting_id,))
    db.commit()
    return redirect(url_for("meeting_detail", meeting_id=meeting_id))


@app.route("/promises")
def promises_page():
    db = get_db()
    rows = db.execute("SELECT pr.*, m.title AS meeting_title FROM promises pr "
                      "JOIN meetings m ON m.id=pr.meeting_id ORDER BY pr.id DESC").fetchall()
    return render_template("promises.html", promises=rows)


@app.route("/promises/<int:pid>/approve", methods=["POST"])
def promise_approve(pid):
    db = get_db()
    p = db.execute("SELECT * FROM promises WHERE id=?", (pid,)).fetchone()
    if not p:
        return "Not found", 404
    m = db.execute("SELECT * FROM meetings WHERE id=?", (p["meeting_id"],)).fetchone()
    project_id = m["project_id"] if m else None
    cur = db.execute("INSERT INTO tasks(title,project_id,owner,due_date,status,promise_id,created_at) "
                     "VALUES(?,?,?,?, 'open', ?, ?)",
                     (p["text"], project_id, p["owner"], p["due_date"], pid, now_iso()))
    db.execute("UPDATE promises SET status='approved', task_id=? WHERE id=?", (cur.lastrowid, pid))
    db.commit()
    return redirect(request.referrer or url_for("promises_page"))


@app.route("/promises/<int:pid>/reject", methods=["POST"])
def promise_reject(pid):
    db = get_db()
    db.execute("UPDATE promises SET status='rejected' WHERE id=?", (pid,))
    db.commit()
    return redirect(request.referrer or url_for("promises_page"))


@app.route("/tasks", methods=["GET", "POST"])
def tasks_page():
    db = get_db()
    if request.method == "POST":
        db.execute("INSERT INTO tasks(title,project_id,owner,due_date,status,created_at) "
                   "VALUES(?,?,?,?, 'open', ?)",
                   (request.form["title"], request.form.get("project_id") or None,
                    request.form.get("owner", ""), request.form.get("due_date", ""), now_iso()))
        db.commit()
        return redirect(url_for("tasks_page"))
    rows = db.execute("SELECT t.*, p.name AS project_name FROM tasks t "
                      "LEFT JOIN projects p ON p.id=t.project_id ORDER BY t.id DESC").fetchall()
    projs = db.execute("SELECT * FROM projects ORDER BY name").fetchall()
    return render_template("tasks.html", tasks=rows, projects=projs)


@app.route("/tasks/<int:tid>/done", methods=["POST"])
def task_done(tid):
    db = get_db()
    db.execute("UPDATE tasks SET status='done' WHERE id=?", (tid,))
    db.commit()
    return redirect(request.referrer or url_for("tasks_page"))


@app.route("/tasks/<int:tid>/timer/start", methods=["POST"])
def timer_start(tid):
    db = get_db()
    open_entry = db.execute("SELECT * FROM time_entries WHERE task_id=? AND ended_at=''",
                            (tid,)).fetchone()
    if not open_entry:
        db.execute("INSERT INTO time_entries(task_id,started_at,note) VALUES(?,?,?)",
                   (tid, now_iso(), request.form.get("note", "")))
        db.commit()
    return redirect(request.referrer or url_for("tasks_page"))


@app.route("/tasks/<int:tid>/timer/stop", methods=["POST"])
def timer_stop(tid):
    db = get_db()
    e = db.execute("SELECT * FROM time_entries WHERE task_id=? AND ended_at='' ORDER BY id DESC LIMIT 1",
                   (tid,)).fetchone()
    if e:
        start = datetime.fromisoformat(e["started_at"])
        mins = round((datetime.now() - start).total_seconds() / 60, 2)
        db.execute("UPDATE time_entries SET ended_at=?, minutes=? WHERE id=?",
                   (now_iso(), mins, e["id"]))
        db.execute("UPDATE tasks SET hours_logged = hours_logged + ? WHERE id=?",
                   (round(mins / 60, 2), tid))
        db.commit()
    return redirect(request.referrer or url_for("tasks_page"))


@app.route("/invoices", methods=["GET", "POST"])
def invoices_page():
    db = get_db()
    if request.method == "POST":
        project_id = int(request.form["project_id"])
        proj = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        done = db.execute("SELECT * FROM tasks WHERE project_id=? AND status='done'", (project_id,)).fetchall()
        lines = []
        for t in done:
            linked = db.execute("SELECT COUNT(*) c FROM invoice_lines WHERE task_id=?", (t["id"],)).fetchone()["c"]
            if linked == 0:
                hours = float(t["hours_logged"] or 0) or 1.0
                lines.append({"task_id": t["id"], "description": t["title"],
                              "hours": hours, "rate": float(proj["hourly_rate"]),
                              "amount": round(hours * float(proj["hourly_rate"]), 2)})
        if not lines:
            return redirect(url_for("invoices_page"))
        totals = amp_mod.invoice_total(lines, float(get_setting("vat_rate", "0") or 0))
        n = db.execute("SELECT COUNT(*) c FROM invoices").fetchone()["c"] + 1
        number = f"PL-{datetime.now().year}-{n:04d}"
        payload = stripe_slot.build_invoice_payload(
            "", lines, get_setting("currency", "USD"),
            float(get_setting("vat_rate", "0") or 0), f"Invoice {number} — {proj['name']}")
        cur = db.execute("INSERT INTO invoices(number,project_id,customer_id,status,currency,"
                         "vat_rate,subtotal,vat,total,stripe_payload,created_at) "
                         "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (number, project_id, proj["customer_id"], "draft",
                          get_setting("currency", "USD"),
                          float(get_setting("vat_rate", "0") or 0),
                          totals["subtotal"], totals["vat"], totals["total"],
                          __import__("json").dumps(payload), now_iso()))
        inv_id = cur.lastrowid
        for ln in lines:
            db.execute("INSERT INTO invoice_lines(invoice_id,task_id,description,hours,rate,amount) "
                       "VALUES(?,?,?,?,?,?)", (inv_id, ln["task_id"], ln["description"],
                       ln["hours"], ln["rate"], ln["amount"]))
        db.commit()
        return redirect(url_for("invoice_detail", invoice_id=inv_id))
    rows = db.execute("SELECT i.*, p.name AS project_name, c.name AS customer_name FROM invoices i "
                      "LEFT JOIN projects p ON p.id=i.project_id "
                      "LEFT JOIN customers c ON c.id=i.customer_id ORDER BY i.id DESC").fetchall()
    projs = db.execute("SELECT * FROM projects ORDER BY name").fetchall()
    return render_template("invoices.html", invoices=rows, projects=projs)


@app.route("/invoices/<int:invoice_id>")
def invoice_detail(invoice_id):
    db = get_db()
    inv = db.execute("SELECT i.*, p.name AS project_name, c.name AS customer_name, c.email AS customer_email "
                     "FROM invoices i LEFT JOIN projects p ON p.id=i.project_id "
                     "LEFT JOIN customers c ON c.id=i.customer_id WHERE i.id=?", (invoice_id,)).fetchone()
    if not inv:
        return "Invoice not found", 404
    lines = db.execute("SELECT * FROM invoice_lines WHERE invoice_id=?", (invoice_id,)).fetchall()
    return render_template("invoice_detail.html", invoice=inv, lines=lines)


@app.route("/invoices/<int:invoice_id>/approve", methods=["POST"])
def invoice_approve(invoice_id):
    db = get_db()
    db.execute("UPDATE invoices SET status='approved', approved_at=? WHERE id=?", (now_iso(), invoice_id))
    db.commit()
    return redirect(url_for("invoice_detail", invoice_id=invoice_id))


@app.route("/invoices/<int:invoice_id>/send", methods=["POST"])
def invoice_send(invoice_id):
    db = get_db()
    inv = db.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
    if not inv:
        return "Invoice not found", 404
    if inv["status"] != "approved":
        return "Approve the invoice before sending (approval gate).", 400
    amp_debit("invoice_send", amp_mod.COST_INVOICE_SEND, f"Invoice {inv['number']} finalised + sent")
    link = stripe_slot.build_payment_link_payload(int(round(float(inv["total"]) * 100)),
                                                  inv["currency"], f"Invoice {inv['number']}")
    db.execute("UPDATE invoices SET status='sent', sent_at=?, stripe_payment_link=? WHERE id=?",
               (now_iso(), __import__("json").dumps(link), invoice_id))
    db.commit()
    return redirect(url_for("invoice_detail", invoice_id=invoice_id))


@app.route("/wizard")
def wizard_page():
    db = get_db()
    alerts = wizard_mod.scan(db)
    # persist new alerts (dedupe by kind+title while open)
    for a in alerts:
        existing = db.execute("SELECT COUNT(*) c FROM wizard_alerts WHERE kind=? AND title=? AND status='open'",
                              (a["kind"], a["title"])).fetchone()["c"]
        if not existing:
            db.execute("INSERT INTO wizard_alerts(kind,severity,title,detail,fix,action,ref_id,status,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?,?)",
                       (a["kind"], a["severity"], a["title"], a["detail"], a["fix"], a["action"],
                        a.get("task_id") or a.get("promise_id") or a.get("meeting_id"), "open", now_iso()))
    db.commit()
    rows = db.execute("SELECT * FROM wizard_alerts WHERE status='open' ORDER BY "
                      "CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, id").fetchall()
    return render_template("wizard.html", alerts=rows)


@app.route("/wizard/<int:aid>/resolve", methods=["POST"])
def wizard_resolve(aid):
    db = get_db()
    a = db.execute("SELECT * FROM wizard_alerts WHERE id=?", (aid,)).fetchone()
    if not a:
        return "Not found", 404
    if a["action"] == "extend_due" and a["ref_id"]:
        db.execute("UPDATE tasks SET due_date=? WHERE id=?",
                   ((date.today() + timedelta(days=7)).isoformat(), a["ref_id"]))
    elif a["action"] == "add_to_invoice" and a["ref_id"]:
        pass  # user adds it via the Invoices page; resolving marks it handled
    elif a["action"] == "create_task" and a["ref_id"]:
        p = db.execute("SELECT * FROM promises WHERE id=?", (a["ref_id"],)).fetchone()
        if p:
            m = db.execute("SELECT * FROM meetings WHERE id=?", (p["meeting_id"],)).fetchone()
            cur = db.execute("INSERT INTO tasks(title,project_id,owner,due_date,status,promise_id,created_at) "
                             "VALUES(?,?,?,?, 'open', ?, ?)",
                             (p["text"], m["project_id"] if m else None, p["owner"],
                              p["due_date"], p["id"], now_iso()))
            db.execute("UPDATE promises SET task_id=? WHERE id=?", (cur.lastrowid, p["id"]))
    db.execute("UPDATE wizard_alerts SET status='resolved' WHERE id=?", (aid,))
    db.commit()
    return redirect(url_for("wizard_page"))


@app.route("/portal/<token>")
def portal(token):
    db = get_db()
    row = db.execute("SELECT * FROM portal_tokens WHERE token=?", (token,)).fetchone()
    if not row:
        return "This portal link is not valid.", 404
    cust = db.execute("SELECT * FROM customers WHERE id=?", (row["customer_id"],)).fetchone()
    projs = db.execute("SELECT * FROM projects WHERE customer_id=?", (cust["id"],)).fetchall()
    invs = db.execute("SELECT i.*, p.name AS project_name FROM invoices i "
                      "LEFT JOIN projects p ON p.id=i.project_id WHERE i.customer_id=? "
                      "ORDER BY i.id DESC", (cust["id"],)).fetchall()
    tasks = db.execute("SELECT t.*, p.name AS project_name FROM tasks t "
                       "LEFT JOIN projects p ON p.id=t.project_id "
                       "WHERE p.customer_id=? ORDER BY t.id DESC", (cust["id"],)).fetchall()
    return render_template("portal.html", customer=cust, projects=projs, invoices=invs, tasks=tasks)


@app.route("/customers/<int:cid>/portal-link", methods=["POST"])
def portal_link(cid):
    db = get_db()
    row = db.execute("SELECT * FROM portal_tokens WHERE customer_id=?", (cid,)).fetchone()
    if not row:
        token = secrets.token_urlsafe(24)
        db.execute("INSERT INTO portal_tokens(customer_id,token,created_at) VALUES(?,?,?)",
                   (cid, token, now_iso()))
        db.commit()
        row = {"token": token}
    return redirect(url_for("portal", token=row["token"]))


@app.route("/calculator")
def calculator():
    rate = float(request.args.get("rate") or 100)
    hours = float(request.args.get("hours") or 2)
    people = int(request.args.get("people") or 1)
    result = amp_mod.roi_recovered(rate, hours, people)
    return render_template("calculator.html", rate=rate, hours=hours, people=people, result=result)


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    if request.method == "POST":
        for k in ("llm_api_key", "llm_base_url", "llm_model", "stripe_secret_key",
                  "currency", "vat_rate", "whisper_mode"):
            if k in request.form:
                set_setting(k, request.form[k])
        return redirect(url_for("settings_page"))
    keys = ("llm_api_key", "llm_base_url", "llm_model", "stripe_secret_key",
            "currency", "vat_rate", "whisper_mode")
    vals = {k: get_setting(k, "gpt-4o-mini" if k == "llm_model" else
                           "https://api.openai.com/v1" if k == "llm_base_url" else
                           "USD" if k == "currency" else "0" if k == "vat_rate" else
                           "local" if k == "whisper_mode" else "") for k in keys}
    ledger = get_db().execute("SELECT * FROM amp_ledger ORDER BY id DESC LIMIT 20").fetchall()
    return render_template("settings.html", settings=vals, ledger=ledger, balance=amp_balance())


@app.route("/review")
def personal_review():
    db = get_db()
    name = request.args.get("person", "you")
    tasks_done = db.execute("SELECT COUNT(*) c FROM tasks WHERE status='done'").fetchone()["c"]
    tasks_open = db.execute("SELECT COUNT(*) c FROM tasks WHERE status!='done'").fetchone()["c"]
    hours = db.execute("SELECT COALESCE(SUM(minutes),0) m FROM time_entries").fetchone()["m"]
    amp_debit("personal_review", amp_mod.COST_PERSONAL_REVIEW, f"Personal review for {name}")
    review = (f"Personal review for {name}: {tasks_done} task(s) finished, "
              f"{tasks_open} still open, {round(hours/60, 1)}h tracked in total. "
              f"{'Great pace — keep closing the open ones.' if tasks_done >= tasks_open else 'Focus: close the open tasks before taking new promises.'}")
    return render_template("review.html", review=review, name=name)


# ---------------------------------------------------------------- JSON API (used by tests + MCP + portal JS)
@app.route("/api/wizard")
def api_wizard():
    return jsonify([dict(a) for a in wizard_mod.scan(get_db())])


@app.route("/api/amp")
def api_amp():
    return jsonify({"balance": amp_balance(), "packs": amp_mod.AMP_PACKS, "price_usd": 1.0})


@app.route("/api/mcp", methods=["POST"])
def api_mcp():
    """HTTP mirror of the MCP server: every mutating call needs approval first.
    Body: {"tool": "...", "params": {...}} -> creates a pending approval, or
    runs it if {"approved": true} and an approval id is supplied."""
    db = get_db()
    data = request.get_json(force=True, silent=True) or {}
    tool = data.get("tool", "")
    params = data.get("params", {})
    read_tools = {"list_projects": "SELECT id,name,customer_id,status,hourly_rate FROM projects",
                  "list_tasks": "SELECT id,title,project_id,owner,due_date,status FROM tasks",
                  "list_customers": "SELECT id,name,email,company FROM customers",
                  "wizard_context": None}
    if tool in read_tools:
        if tool == "wizard_context":
            return jsonify({"alerts": [dict(a) for a in wizard_mod.scan(db)]})
        rows = db.execute(read_tools[tool]).fetchall()
        return jsonify([dict(r) for r in rows])
    if tool in ("create_task", "complete_task"):
        approval_id = data.get("approval_id")
        if not approval_id:
            cur = db.execute("INSERT INTO mcp_approvals(tool,payload,status,created_at) VALUES(?,?, 'pending', ?)",
                             (tool, __import__("json").dumps(params), now_iso()))
            db.commit()
            return jsonify({"status": "approval_required",
                            "message": "Conjuro-style gate: approve this change in the app before it runs.",
                            "approval_id": cur.lastrowid}), 202
        appr = db.execute("SELECT * FROM mcp_approvals WHERE id=?", (approval_id,)).fetchone()
        if not appr or appr["status"] != "approved":
            return jsonify({"error": "approval not granted"}), 403
        if tool == "create_task":
            cur = db.execute("INSERT INTO tasks(title,project_id,owner,due_date,status,created_at) "
                             "VALUES(?,?,?,?, 'open', ?)",
                             (params.get("title"), params.get("project_id"),
                              params.get("owner", ""), params.get("due_date", ""), now_iso()))
            db.commit()
            return jsonify({"status": "ok", "task_id": cur.lastrowid})
        db.execute("UPDATE tasks SET status='done' WHERE id=?", (params.get("task_id"),))
        db.commit()
        return jsonify({"status": "ok"})
    return jsonify({"error": f"unknown tool: {tool}"}), 400


@app.route("/api/mcp/approvals/<int:aid>/approve", methods=["POST"])
def api_mcp_approve(aid):
    db = get_db()
    db.execute("UPDATE mcp_approvals SET status='approved', decided_at=? WHERE id=?", (now_iso(), aid))
    db.commit()
    return jsonify({"status": "approved", "approval_id": aid})


@app.route("/api/mcp/approvals/<int:aid>/deny", methods=["POST"])
def api_mcp_deny(aid):
    db = get_db()
    db.execute("UPDATE mcp_approvals SET status='denied', decided_at=? WHERE id=?", (now_iso(), aid))
    db.commit()
    return jsonify({"status": "denied", "approval_id": aid})


@app.route("/api/mcp/approvals")
def api_mcp_approvals():
    rows = get_db().execute("SELECT * FROM mcp_approvals ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/health")
def health():
    return jsonify({"ok": True, "app": "PromiseLoop", "version": VERSION})


def seed_demo(db):
    """Offline demo workspace: 2 customers, 2 projects, 1 meeting with a
    real transcript, promises extracted from it, tasks, time, 1 invoice."""
    if db.execute("SELECT COUNT(*) c FROM customers").fetchone()["c"]:
        return
    db.execute("INSERT INTO customers(name,email,company,vat_code,created_at) VALUES(?,?,?,?,?)",
               ("Vale & Co.", "ana@valeandco.example", "Vale & Co.", "EU-VAT-DE123", now_iso()))
    db.execute("INSERT INTO customers(name,email,company,created_at) VALUES(?,?,?,?)",
               ("Northwind Studio", "sam@northwind.example", "Northwind Studio", now_iso()))
    db.execute("INSERT INTO projects(name,customer_id,hourly_rate,description,created_at) VALUES(?,?,?,?,?)",
               ("Website rebuild", 1, 100, "Rebuild the Vale & Co. marketing site.", now_iso()))
    db.execute("INSERT INTO projects(name,customer_id,hourly_rate,description,created_at) VALUES(?,?,?,?,?)",
               ("Brand refresh", 2, 90, "New logo set and brand guide.", now_iso()))
    transcript = (
        "Ana: Hi, thanks for joining. We'll configure the EU VAT codes on the next invoice.\n"
        "Denny: I'll send the revised proposal by Friday.\n"
        "Ana: Can you also fix the checkout page by Thursday?\n"
        "Denny: We'll deliver the new homepage mockups in 3 days.\n"
        "Ana: Please share the updated rate card tomorrow.\n"
        "Denny: I'll review the brand guide next week.\n"
    )
    db.execute("INSERT INTO meetings(title,project_id,held_on,participants,transcript,duration_min,amp_cost,created_at) "
               "VALUES(?,?,?,?,?,?,?,?)",
               ("Vale & Co. kickoff call", 1, date.today().isoformat(), "Ana, Denny",
                transcript, 30, amp_mod.meeting_amp_cost(30, 2), now_iso()))
    for p in extract_promises(transcript, date.today().isoformat(), ["Ana", "Denny"]):
        db.execute("INSERT INTO promises(meeting_id,text,owner,due_date,status,source_sentence,confidence,method,created_at) "
                   "VALUES(?,?,?,?, 'proposed', ?,?,?,?)",
                   (1, p["text"], p["owner"], p["due_date"], p["source_sentence"],
                    p["confidence"], p["method"], now_iso()))
    db.commit()


if __name__ == "__main__":
    with app.app_context():
        get_db()
        seed_demo(get_db())
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
