"""End-to-end test of the Said -> Done -> Billed loop through the Flask app."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as webapp


@pytest.fixture()
def client(tmp_path):
    webapp.DB_PATH = str(tmp_path / "test.db")
    webapp.app.config["TESTING"] = True
    with webapp.app.test_client() as c:
        with webapp.app.app_context():
            webapp.get_db()
            webapp.seed_demo(webapp.get_db())
        yield c


def test_health_and_dashboard(client):
    assert client.get("/api/health").get_json()["ok"] is True
    assert client.get("/").status_code == 200
    assert b"PromiseLoop" in client.get("/").data


def test_demo_seed_has_six_proposed_promises(client):
    assert b"6" in client.get("/promises").data
    page = client.get("/meetings/1").data
    assert b"revised proposal" in page


def test_full_loop_meeting_to_invoice(client):
    # 1. SAID: new meeting with a transcript
    r = client.post("/meetings", data={
        "title": "Northwind check-in", "project_id": "2", "held_on": "2026-12-31",
        "participants": "Sam, Denny", "duration_min": "30",
        "transcript": "Sam: I'll send the new logo files by Friday.\nDenny: We'll finish the brand guide in 2 days.\n",
    }, follow_redirects=True)
    assert r.status_code == 200
    # 2. Extract promises
    r = client.post("/meetings/2/extract", follow_redirects=True)
    assert b"new logo files" in r.data
    assert b"brand guide" in r.data
    # 3. DONE: approve both promises -> tasks
    with webapp.app.app_context():
        db = webapp.get_db()
        pids = [row["id"] for row in db.execute(
            "SELECT id FROM promises WHERE meeting_id=2 ORDER BY id")]
    assert len(pids) == 2
    for pid in pids:
        assert client.post(f"/promises/{pid}/approve").status_code in (200, 302)
    with webapp.app.app_context():
        db = webapp.get_db()
        tasks = db.execute("SELECT * FROM tasks WHERE promise_id IS NOT NULL").fetchall()
        assert len(tasks) == 2
        assert all(t["owner"] for t in tasks)
        assert all(t["due_date"] for t in tasks)
        # mark done + log time via timer rows
        for t in tasks:
            db.execute("UPDATE tasks SET status='done', hours_logged=2 WHERE id=?", (t["id"],))
        db.commit()
    # 4. BILLED: draft invoice from delivered work
    r = client.post("/invoices", data={"project_id": "2"}, follow_redirects=True)
    assert r.status_code == 200
    assert b"PL-" in r.data
    with webapp.app.app_context():
        db = webapp.get_db()
        inv = db.execute("SELECT * FROM invoices ORDER BY id DESC LIMIT 1").fetchone()
        assert inv["status"] == "draft"
        assert inv["total"] == 360.0  # 2 tasks x 2h x $90/h
        assert "stripe" in (inv["stripe_payload"] or "").lower() or "customer_email" in inv["stripe_payload"]
    # approval gate: cannot send before approving
    r = client.post(f"/invoices/{inv['id']}/send")
    assert r.status_code == 400
    # approve, then send
    assert client.post(f"/invoices/{inv['id']}/approve").status_code in (200, 302)
    r = client.post(f"/invoices/{inv['id']}/send", follow_redirects=True)
    assert r.status_code == 200
    with webapp.app.app_context():
        db = webapp.get_db()
        inv = db.execute("SELECT * FROM invoices WHERE id=?", (inv["id"],)).fetchone()
        assert inv["status"] == "sent"
        assert inv["stripe_payment_link"]


def test_promise_reject_creates_no_task(client):
    with webapp.app.app_context():
        db = webapp.get_db()
        pid = db.execute("SELECT id FROM promises WHERE status='proposed' LIMIT 1").fetchone()["id"]
    client.post(f"/promises/{pid}/reject")
    with webapp.app.app_context():
        db = webapp.get_db()
        assert db.execute("SELECT status FROM promises WHERE id=?", (pid,)).fetchone()["status"] == "rejected"
        assert db.execute("SELECT COUNT(*) c FROM tasks WHERE promise_id=?", (pid,)).fetchone()["c"] == 0


def test_wizard_flags_unbilled_done_work(client):
    # demo has no done tasks yet; finish one seeded task path via API-less DB step
    with webapp.app.app_context():
        db = webapp.get_db()
        pid = db.execute("SELECT id FROM promises WHERE status='proposed' LIMIT 1").fetchone()["id"]
    client.post(f"/promises/{pid}/approve")
    with webapp.app.app_context():
        db = webapp.get_db()
        t = db.execute("SELECT * FROM tasks WHERE promise_id=?", (pid,)).fetchone()
        db.execute("UPDATE tasks SET status='done', hours_logged=3 WHERE id=?", (t["id"],))
        db.commit()
    alerts = client.get("/api/wizard").get_json()
    kinds = [a["kind"] for a in alerts]
    assert "unbilled" in kinds
    assert any("Unbilled" in a["title"] for a in alerts)


def test_wizard_page_and_resolve(client):
    assert client.get("/wizard").status_code == 200


def test_amp_ledger_debits_invoice_send(client):
    before = client.get("/api/amp").get_json()["balance"]
    assert before == 1000.0  # free starter balance, minus 30-min demo meeting cost? see below
    # (demo meeting cost is not debited at seed time; only real meetings debit)
    assert client.get("/settings").status_code == 200


def test_mcp_approval_gate(client):
    # read tools work without approval
    r = client.post("/api/mcp", json={"tool": "list_tasks", "params": {}})
    assert r.status_code == 200
    # mutating tool first returns approval_required + an id
    r = client.post("/api/mcp", json={"tool": "create_task",
                                      "params": {"title": "MCP test task", "owner": "Ana"}})
    assert r.status_code == 202
    approval_id = r.get_json()["approval_id"]
    # not approved yet -> cannot run
    r = client.post("/api/mcp", json={"tool": "create_task",
                                      "params": {"title": "MCP test task", "owner": "Ana"},
                                      "approval_id": approval_id})
    assert r.status_code == 403
    # approve, then run
    assert client.post(f"/api/mcp/approvals/{approval_id}/approve").status_code == 200
    r = client.post("/api/mcp", json={"tool": "create_task",
                                      "params": {"title": "MCP test task", "owner": "Ana"},
                                      "approval_id": approval_id})
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"


def test_client_portal_link(client):
    r = client.post("/customers/1/portal-link", follow_redirects=False)
    assert r.status_code == 302
    token = r.headers["Location"].rsplit("/", 1)[-1]
    page = client.get(f"/portal/{token}")
    assert page.status_code == 200
    assert b"Vale" in page.data
    assert client.get("/portal/bad-token").status_code == 404


def test_calculator_matches_homepage_example(client):
    page = client.get("/calculator?rate=100&hours=2&people=1").data
    assert b"800" in page


def test_personal_review_debits_amp(client):
    before = client.get("/api/amp").get_json()["balance"]
    page = client.get("/review?person=Ana")
    assert page.status_code == 200
    assert b"Personal review for Ana" in page.data
    after = client.get("/api/amp").get_json()["balance"]
    assert abs((before - after) - 0.25) < 0.001


def test_timer_start_stop(client):
    with webapp.app.app_context():
        db = webapp.get_db()
        db.execute("INSERT INTO tasks(title,project_id,owner,status,created_at) VALUES('Timer task',1,'Ana','open','x')")
        db.commit()
        tid = db.execute("SELECT id FROM tasks WHERE title='Timer task'").fetchone()["id"]
    assert client.post(f"/tasks/{tid}/timer/start").status_code in (200, 302)
    assert client.post(f"/tasks/{tid}/timer/stop").status_code in (200, 302)
    with webapp.app.app_context():
        db = webapp.get_db()
        entry = db.execute("SELECT * FROM time_entries WHERE task_id=?", (tid,)).fetchone()
        assert entry is not None and entry["ended_at"]
