# ✦ PromiseLoop — free Conjuro clone

**Said. Done. Billed.** A free, clean-room clone of [Conjuro](https://conjuro.app)
(Ratio.dev) — the AI workspace for freelancers and agencies that records client
calls, turns promises into tasks, and puts finished work on the invoice.

Conjuro costs $15 every 4 weeks for 2 active projects (no free plan, 13-day
trial) plus $1 AMP credits for AI/recording/transcription. **PromiseLoop is
free, forever, with no seat or project limits** — and its paid features are
honest bring-your-own-key slots, never skipped features.

## The loop
1. **Said** — Record a call in the browser, or paste/upload its transcript (Meetings).
   Promises are extracted offline with no key (or with your LLM key, Settings).
2. **Done** — Review each promise; approve it and it becomes a task with an
   owner and a due date. Track time on it with the start/stop timer.
3. **Billed** — Finished work lands on a draft invoice. Approve it, then send
   it. A Stripe-shaped invoice payload is built from the same lines.

The **Project Wizard** walks every project, client and commitment on its own,
flags slipping work and unbilled work, and proposes the fix — you approve it
before anything changes. **MCP** lets Claude/Codex see projects, tasks,
customers and Wizard context and create/complete tasks — again only with your
allow/deny approval first.

## Quick start
```bash
./run.sh
# open http://127.0.0.1:5000
```
Needs only Python 3.10+ and Flask. First run seeds a demo workspace (Vale &
Co. + Northwind Studio, one kickoff call with a real transcript, 6 proposed
promises) so the whole loop works offline immediately.

## MCP server
```bash
python mcp_server.py   # stdio JSON-RPC; tools: list_projects, list_tasks,
                       # list_customers, wizard_context, create_task, complete_task
```
Mutating tools first return `approval_required` with an approval id — approve
it in the web app before the change runs, exactly like Conjuro's allow/deny gate.

## BYOK slots (Settings — all optional, nothing is faked)
- **LLM key** (OpenAI-compatible) — second-opinion promise extraction. Without
  it, the offline rule extractor runs; without a key the LLM path is skipped,
  never pretended.
- **Local Whisper** — transcription of recorded audio. Needs Whisper installed.
- **Stripe secret key** — real invoice sync. Without it, Stripe payloads are
  built and shown for review and nothing is sent or charged.
- **SMTP** — Wizard emails. Without it, Wizard alerts stay in-app.

## AMP credits (Conjuro's meter, free here)
Conjuro rates, implemented exactly: invoice send 0.25 AMP, Wizard email 0.10,
personal review 0.25, 1-hour 2-person recorded+transcribed meeting ≈3.1 AMP.
The workspace starts with a free 1000 AMP balance; every debit is in the
auditable ledger on the Settings page. No real money moves.

## Not yet tested — you can test it yourself
- **Real-microphone recording on a live call.** The browser recorder
  (MediaRecorder) is built and the UI is in place, but no live call was
  recorded in this run.
- **Local Whisper transcription.** The slot exists in Settings; it needs
  Whisper installed on your machine.
- **A real Stripe key / real invoice payment.** Payloads are built and tested;
  no live Stripe account was used.
- **A real LLM key for promise extraction.** The BYOK path is implemented and
  its error path is tested (a failed key surfaces an error, never a fake result).

## Deep comparison
See [COMPARISON.md](COMPARISON.md): **35 done + 4 partial + 0 missing + 11
out-of-scope ("coming next" on Conjuro) = 50 total. Self-score 9/10.**

## License
MIT — see [LICENSE](LICENSE). Clean-room code; no Conjuro branding, code, or assets.
