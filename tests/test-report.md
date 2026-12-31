# PromiseLoop — test report (31 Dec 2026)

## Unit tests — `tests/test_core.py` (10 tests)
- Extractor finds all 6 promises in the demo transcript, each quoting its exact source sentence.
- Due-date parsing verified: "by Friday" (from Thu 31 Dec 2026) → 2027-01-01; "in 3 days" → 2027-01-03; "tomorrow" → 2027-01-01; "next week" → 2027-01-07.
- Owners resolved from the speaker prefix (Ana / Denny).
- Questions and past-tense statements are ignored (no invented promises).
- AMP meeting cost matches Conjuro's pricing page: 60-min 2-person meeting ≈ 3.1 AMP.
- Invoice maths with VAT: $290 subtotal + 19% VAT ($55.10) = $345.10.
- ROI calculator matches Conjuro's homepage example: $100/h × 2h/wk × 1 person = $800 per 4 weeks.
- Stripe payload shape: amounts in cents, `auto_advance: false` (approval gate), 19% tax.
- Auto notes/follow-ups/status/reminders come only from the transcript (6 each).

## End-to-end tests — `tests/test_api.py` (11 tests)
- Full Said → Done → Billed loop through the Flask test client: new meeting →
  extract 2 promises → approve both → tasks with owner + due date → mark done
  with 2h each → draft invoice $360 (2 × 2h × $90/h) → send blocked (400) before
  approval → approve → send → status `sent`, Stripe payment-link payload stored.
- Promise reject creates no task.
- Wizard flags unbilled done work.
- AMP ledger: free 1000 AMP starter balance; personal review debits exactly 0.25 AMP.
- MCP approval gate over HTTP: read tools open; create_task returns 202 +
  approval id; 403 until approved; runs after approval.
- Client portal: token link works, shows customer data; bad token → 404.
- Calculator page returns the $800 example.
- Timer start/stop creates a closed time entry.

## MCP tests — `tests/test_mcp.py` (3 tests)
- stdio JSON-RPC: initialize → serverInfo `promiseloop-mcp`; tools/list exposes all 6 tools.
- list_projects returns the 2 seeded projects; wizard_context returns alerts;
  create_task returns `approval_required` with an id.

## Smoke test (live server, port 5001, 31 Dec 2026)
- `GET /api/health` → `{"app":"PromiseLoop","ok":true,"version":"1.0.0"}`
- `/`, `/wizard`, `/calculator?rate=100&hours=2&people=1`, `/settings` → all HTTP 200.
- Demo workspace seeded on first run (2 customers, 2 projects, 1 meeting, 6 proposed promises).

## Result
**24 passed, 0 failed** (`python -m pytest -q`, 31 Dec 2026, Python 3.12, Flask 3.1.0).

## Fixed during testing
1. Demo transcript file carried header comment lines that the extractor also read (10 "promises" instead of 6) — file reduced to the pure transcript.
2. "Can you also fix the checkout page by Thursday?" was skipped by the question filter — requests ("can you / could you / please") now count as commitments.
3. "tomorrow" without "by" was not parsed as a due date — bare today/tomorrow now parsed.
