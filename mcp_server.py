"""PromiseLoop MCP server — stdio JSON-RPC (Model Context Protocol style).

Run:  python mcp_server.py
Speak JSON-RPC 2.0 on stdin, one message per line:
  {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
  {"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
  {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"list_tasks","arguments":{}}}
  {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"create_task","arguments":{"title":"Send proposal","owner":"Ana","due_date":"2027-01-08"}}}

Like Conjuro, the agent sees projects, tasks, customers and Wizard
context, and can create/complete tasks — but every mutation first
creates a pending approval (same allow/deny gate as the web app).
Approve it in the web app (/api/mcp/approvals/<id>/approve) or by
calling tools/call again with {"approval_id": N}.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app as webapp  # noqa: E402
from promiseloop import wizard as wizard_mod  # noqa: E402

TOOLS = [
    {"name": "list_projects", "description": "List projects with customer, status and hourly rate.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_tasks", "description": "List tasks with owner, due date and status.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_customers", "description": "List customers.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "wizard_context", "description": "Project Wizard alerts: slipping commitments and unbilled work.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "create_task", "description": "Create a task (needs approval first).",
     "inputSchema": {"type": "object", "properties": {
         "title": {"type": "string"}, "project_id": {"type": "integer"},
         "owner": {"type": "string"}, "due_date": {"type": "string"},
         "approval_id": {"type": "integer"}}, "required": ["title"]}},
    {"name": "complete_task", "description": "Mark a task done (needs approval first).",
     "inputSchema": {"type": "object", "properties": {
         "task_id": {"type": "integer"}, "approval_id": {"type": "integer"}},
         "required": ["task_id"]}},
]


def db():
    conn = sqlite3.connect(webapp.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(webapp.SCHEMA)
    return conn


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def call_tool(name, args):
    conn = db()
    try:
        if name == "list_projects":
            return [dict(r) for r in conn.execute(
                "SELECT id,name,customer_id,status,hourly_rate FROM projects")]
        if name == "list_tasks":
            return [dict(r) for r in conn.execute(
                "SELECT id,title,project_id,owner,due_date,status FROM tasks")]
        if name == "list_customers":
            return [dict(r) for r in conn.execute(
                "SELECT id,name,email,company FROM customers")]
        if name == "wizard_context":
            return [dict(a) for a in wizard_mod.scan(conn)]
        if name in ("create_task", "complete_task"):
            approval_id = args.get("approval_id")
            if not approval_id:
                cur = conn.execute(
                    "INSERT INTO mcp_approvals(tool,payload,status,created_at) VALUES(?,?, 'pending', ?)",
                    (name, json.dumps(args), now_iso()))
                conn.commit()
                return {"status": "approval_required",
                        "message": "Allow or deny this change in the PromiseLoop app first.",
                        "approval_id": cur.lastrowid}
            appr = conn.execute("SELECT * FROM mcp_approvals WHERE id=?",
                                (approval_id,)).fetchone()
            if not appr or appr["status"] != "approved":
                return {"status": "error", "error": "approval not granted"}
            if name == "create_task":
                cur = conn.execute(
                    "INSERT INTO tasks(title,project_id,owner,due_date,status,created_at) "
                    "VALUES(?,?,?,?, 'open', ?)",
                    (args.get("title"), args.get("project_id"), args.get("owner", ""),
                     args.get("due_date", ""), now_iso()))
                conn.commit()
                return {"status": "ok", "task_id": cur.lastrowid}
            conn.execute("UPDATE tasks SET status='done' WHERE id=?", (args.get("task_id"),))
            conn.commit()
            return {"status": "ok"}
        return {"status": "error", "error": f"unknown tool: {name}"}
    finally:
        conn.close()


def handle(msg):
    mid = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "promiseloop-mcp", "version": webapp.VERSION}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        result = call_tool(params.get("name", ""), params.get("arguments") or {})
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text", "text": json.dumps(result)}]}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as e:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": str(e)}}), flush=True)
            continue
        resp = handle(msg)
        if resp is not None:
            print(json.dumps(resp), flush=True)


if __name__ == "__main__":
    main()
