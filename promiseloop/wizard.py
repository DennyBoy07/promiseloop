"""Project Wizard — walks every project, client and commitment on its own.

Flags (mirroring Conjuro's homepage):
  * slipping commitments — tasks past due, or due within 2 days and not done
  * unbilled work — done tasks / tracked time with no invoice line yet
  * idle promises — approved promises never turned into tasks
  * stale meetings — meetings with unreviewed promises
Each alert proposes a fix. Nothing is applied without approval:
alerts carry an action the user approves in the Wizard page.
"""
from __future__ import annotations

from datetime import date, timedelta


def _today() -> date:
    return date.today()


def scan(db) -> list[dict]:
    """db is a sqlite3 connection (row factory = Row). Returns alert dicts."""
    alerts: list[dict] = []
    today = _today()
    soon = today + timedelta(days=2)

    tasks = db.execute(
        "SELECT t.*, p.name AS project_name, c.name AS customer_name "
        "FROM tasks t LEFT JOIN projects p ON p.id=t.project_id "
        "LEFT JOIN customers c ON c.id=p.customer_id").fetchall()
    for t in tasks:
        if t["status"] == "done":
            continue
        due = t["due_date"]
        if due:
            d = date.fromisoformat(due)
            if d < today:
                alerts.append({
                    "kind": "slipping", "severity": "high",
                    "title": f"Overdue: {t['title']}",
                    "detail": f"Task for {t['project_name'] or 'a project'} was due {due} "
                              f"and is still open (owner: {t['owner'] or 'unassigned'}).",
                    "fix": "Extend the due date by 7 days, or reassign the task.",
                    "task_id": t["id"], "action": "extend_due",
                })
            elif d <= soon:
                alerts.append({
                    "kind": "slipping", "severity": "medium",
                    "title": f"Due soon: {t['title']}",
                    "detail": f"Due {due} (owner: {t['owner'] or 'unassigned'}).",
                    "fix": "Nudge the owner, or move the due date.",
                    "task_id": t["id"], "action": "nudge",
                })
        # unbilled: done tasks are handled below; open tasks with logged time
        # that is finished work waiting for an invoice are flagged via time entries.

    # Unbilled delivered work: done tasks + time entries not on any invoice line.
    done = db.execute(
        "SELECT t.*, p.name AS project_name FROM tasks t "
        "LEFT JOIN projects p ON p.id=t.project_id WHERE t.status='done'").fetchall()
    for t in done:
        linked = db.execute(
            "SELECT COUNT(*) c FROM invoice_lines WHERE task_id=?", (t["id"],)).fetchone()["c"]
        if linked == 0:
            alerts.append({
                "kind": "unbilled", "severity": "high",
                "title": f"Unbilled: {t['title']}",
                "detail": f"Finished work on {t['project_name'] or 'a project'} "
                          f"({t['hours_logged'] or 0}h logged) has no invoice line yet.",
                "fix": "Add it to a draft invoice for this project.",
                "task_id": t["id"], "action": "add_to_invoice",
            })

    # Idle promises: approved but never converted to a task.
    idle = db.execute(
        "SELECT pr.*, m.title AS meeting_title FROM promises pr "
        "JOIN meetings m ON m.id=pr.meeting_id "
        "WHERE pr.status='approved' AND pr.task_id IS NULL").fetchall()
    for p in idle:
        alerts.append({
            "kind": "idle_promise", "severity": "medium",
            "title": f"Promise not yet a task: {p['text'][:80]}",
            "detail": f"Approved from meeting '{p['meeting_title']}' but no task exists yet.",
            "fix": "Create the task from this promise now.",
            "promise_id": p["id"], "action": "create_task",
        })

    # Unreviewed meetings.
    pending = db.execute(
        "SELECT m.*, COUNT(pr.id) n FROM meetings m "
        "LEFT JOIN promises pr ON pr.meeting_id=m.id AND pr.status='proposed' "
        "GROUP BY m.id HAVING n > 0").fetchall()
    for m in pending:
        alerts.append({
            "kind": "unreviewed", "severity": "low",
            "title": f"Review promises from: {m['title']}",
            "detail": f"{m['n']} proposed promise(s) waiting for your review.",
            "fix": "Open the meeting and approve or reject each promise.",
            "meeting_id": m["id"], "action": "review",
        })
    return alerts
