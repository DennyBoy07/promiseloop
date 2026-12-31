"""MCP server smoke test over stdio JSON-RPC."""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as webapp


@pytest.fixture()
def mcp_env(tmp_path):
    db = str(tmp_path / "mcp.db")
    env = dict(os.environ, PROMISELOOP_DB=db)
    # seed via the web app first
    webapp.DB_PATH = db
    webapp.app.config["TESTING"] = True
    with webapp.app.app_context():
        webapp.get_db()
        webapp.seed_demo(webapp.get_db())
    return env


def run_mcp(env, messages):
    proc = subprocess.run(
        [sys.executable, "mcp_server.py"],
        input="\n".join(json.dumps(m) for m in messages) + "\n",
        capture_output=True, text=True, cwd=os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))), env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


def test_mcp_initialize_and_list(mcp_env):
    out = run_mcp(mcp_env, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ])
    assert out[0]["result"]["serverInfo"]["name"] == "promiseloop-mcp"
    names = [t["name"] for t in out[1]["result"]["tools"]]
    for expected in ("list_projects", "list_tasks", "list_customers",
                     "wizard_context", "create_task", "complete_task"):
        assert expected in names


def test_mcp_read_tools_and_approval_gate(mcp_env):
    out = run_mcp(mcp_env, [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
         "params": {"name": "list_projects", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "wizard_context", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "create_task", "arguments": {"title": "MCP stdio task"}}},
    ])
    projects = json.loads(out[0]["result"]["content"][0]["text"])
    assert len(projects) == 2
    alerts = json.loads(out[1]["result"]["content"][0]["text"])
    assert isinstance(alerts, list)
    gate = json.loads(out[2]["result"]["content"][0]["text"])
    assert gate["status"] == "approval_required"
    assert gate["approval_id"]
