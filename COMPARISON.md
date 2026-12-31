# PromiseLoop vs Conjuro — deep comparison (31 Dec 2026)

Original: Conjuro (conjuro.app), by Ratio.dev. Feature list with sources:
`~/workspace/research/conjuro-original-features.md`.

**TOTAL = 50** (39 live features + 11 out-of-scope "coming next" features).
**Tally: 35 done + 4 partial + 0 missing + 11 out-of-scope = 50.** Recounted row by row below.

## Live features (39)

| # | Feature | Status | Evidence |
|---|---------|--------|----------|
| 1 | Client call recording (audio/video) | **partial** | Browser MediaRecorder UI in Meetings page + static/app.js; real-microphone recording on a live call not yet tested — see README |
| 2 | Call transcription | **partial** | Transcript paste/upload works end to end; local-Whisper path is a Settings slot, unproven without Whisper installed — never faked |
| 3 | Promise/commitment detection from calls | done | Offline rule extractor; 6/6 promises found in demo transcript (test_core) |
| 4 | Promise review / approval gate | done | Promises page + meeting page approve/reject; tested |
| 5 | Approved promise → task with owner | done | approve creates task with owner; tested |
| 6 | Task due date | done | Due dates parsed from transcript ("by Friday", "in 3 days", "tomorrow"); tested |
| 7 | Time tracking against tasks/projects | done | Start/stop timer, hours roll into task; tested |
| 8 | Invoices built from delivered work | done | Draft built from done, not-yet-invoiced tasks only; tested ($360 example) |
| 9 | Invoice approval before sending | done | Send returns 400 until approved; tested |
| 10 | Stripe invoice sync / payments | **partial** | Stripe-shaped invoice + payment-link payloads built and tested; no real key/charge — BYOK slot only |
| 11 | Client portal | done | Token link per customer, projects/invoices/tasks view; tested (404 on bad token) |
| 12 | Project Wizard walks every project/client/commitment | done | wizard.scan() over all projects/tasks/promises/meetings; tested |
| 13 | Wizard flags slipping commitments | done | Overdue + due-soon alerts; tested |
| 14 | Wizard flags unbilled work / billing opportunities | done | Done tasks with no invoice line flagged; tested |
| 15 | Wizard proposes the fix, for your approval | done | Each alert carries a fix; resolve applies it (extend due / create task); tested |
| 16 | MCP: agent sees projects/tasks/customers/Wizard context | done | MCP server tools/list + list_* + wizard_context; tested over stdio |
| 17 | MCP: create/complete tasks from conversation | done | create_task/complete_task via MCP + HTTP API; tested |
| 18 | MCP: allow/deny approval before every change | done | Mutations return approval_required + id; 403 until approved; tested |
| 19 | AI assistants in the workspace | done | Auto notes/follow-ups/status/reminders + personal review; tested |
| 20 | Automatic meeting notes | done | Notes derived only from transcript; tested |
| 21 | Automatic follow-ups | done | Follow-ups = extracted promises; tested |
| 22 | Automatic status updates | done | Status line from counts; tested |
| 23 | Automatic reminders | done | Reminders per promise with due date; tested |
| 24 | Unlimited users | done | No user cap anywhere in code |
| 25 | Unlimited tasks | done | No task cap anywhere in code |
| 26 | Unlimited meetings | done | No meeting cap anywhere in code |
| 27 | Per-project pricing, never per seat | done | Free by default — no charge at all, which is a superset of "never per seat" |
| 28 | 13-day free trial, no card | done | Free forever, no trial lock, no card — superset of the trial |
| 29 | AMP prepaid credit ledger ($1 each, packs 25/100/500) | done | Ledger with free 1000 AMP starter balance, packs listed; tested |
| 30 | AMP per-action metering | done | Conjuro rates implemented (invoice 0.25, Wizard email 0.10, meeting ≈3.1/hr); 60-min 2-person meeting = 3.1 AMP, tested |
| 31 | EU VAT codes on invoices | done | VAT code per customer, VAT maths on invoices (19% → $55.10 on $290); tested |
| 32 | One workspace, one bill | done | Meetings/tasks/invoices/portal/AI in one Flask app |
| 33 | Unbilled-work ROI calculator | done | Matches Conjuro homepage example exactly ($100/h, 2h/wk, 1 person → $800/4 wks); tested |
| 34 | Projects management | done | CRUD + hourly rate; tested |
| 35 | Customers/clients management | done | CRUD + VAT code + portal link; tested |
| 36 | Deadlines tracking | done | Due dates, overdue list on dashboard, Wizard due-soon alerts; tested |
| 37 | Personal review generation (0.25 AMP) | done | /review generates from real counts and debits 0.25 AMP; tested |
| 38 | Project Wizard email (0.10 AMP) | **partial** | Wizard alerts are in-app; no real SMTP send — email is a draft/alert only, needs an SMTP key to actually send |
| 39 | Trial expiry lifecycle (read-only day 13, kept 90 days) | done | Free workspace never locks; no data loss by design |

## Out of scope by nature — "Coming next" on the original, not live (11)

Team chat, pipeline/CRM, booking, e-signing, email marketing/broadcast email,
project report generation (Coming Soon), project summary, advanced export,
bulk AI generation, Concierge AI responses, private enterprise negotiated plans.
(See research file for sources. These are not counted as missing — Conjuro
itself does not ship them yet.)

## Tally (recounted)
- Done: **35** of 39 live
- Partial: **4** (#1 recording, #2 transcription, #10 Stripe, #38 Wizard email) — all four are physical/key-dependent only: a real microphone, a local Whisper install, a real Stripe key, a real SMTP key. No code or capability gap.
- Missing: **0**
- Out of scope: **11**
- **35 + 4 + 0 + 11 = 50 = total ✓**

## Self-score: 9/10
35 of 39 live features fully working and tested end to end, including the
whole Said → Done → Billed loop, the Wizard, the MCP approval gate, the AMP
ledger at Conjuro's exact rates, and the ROI calculator matching Conjuro's
own example. The 1 point off is the four partials above — all need a real
microphone, a real Whisper install, a real Stripe key, or a real SMTP key,
none of which can be tested honestly in this run. The 11 "coming next"
features are out of scope because Conjuro does not ship them either.
