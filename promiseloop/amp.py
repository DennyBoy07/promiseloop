"""AMP credits — Conjuro's metered-usage ledger, free in PromiseLoop.

Conjuro rates (conjuro.app/pricing, verified 31 Dec 2026):
  finalise + send an invoice: 0.25 AMP
  send a Project Wizard email: 0.10 AMP
  1-hour recorded+transcribed 2-person meeting: ~3.1 AMPs
    video/audio 0.008 AMP per participant-minute
    recording   0.02698 AMP per meeting-minute
    transcription 0.0086 AMP per meeting-minute
  personal review: 0.25 AMP
  1 AMP = $1; packs 25 / 100 / 500.
PromiseLoop is free: the workspace starts with a local AMP balance that
never runs out in the demo (balance is shown, debits are recorded, and
the ledger is fully auditable). No real money moves.
"""
from __future__ import annotations

RATE_VIDEO_AUDIO_PER_PARTICIPANT_MIN = 0.008
RATE_RECORDING_PER_MEETING_MIN = 0.02698
RATE_TRANSCRIPTION_PER_MEETING_MIN = 0.0086
COST_INVOICE_SEND = 0.25
COST_WIZARD_EMAIL = 0.10
COST_PERSONAL_REVIEW = 0.25
AMP_PACKS = [25, 100, 500]
AMP_PRICE_USD = 1.0


def meeting_amp_cost(minutes: float, participants: int = 2) -> float:
    """AMP cost of one recorded + transcribed meeting, per Conjuro's rates."""
    per_min = (RATE_VIDEO_AUDIO_PER_PARTICIPANT_MIN * participants
               + RATE_RECORDING_PER_MEETING_MIN
               + RATE_TRANSCRIPTION_PER_MEETING_MIN)
    return round(per_min * minutes, 2)


def invoice_total(lines: list[dict], vat_rate: float = 0.0) -> dict:
    """Invoice maths: lines are {hours, rate} or {amount}. VAT on top."""
    subtotal = 0.0
    for ln in lines:
        if "amount" in ln and ln["amount"] is not None:
            subtotal += float(ln["amount"])
        else:
            subtotal += float(ln.get("hours", 0)) * float(ln.get("rate", 0))
    vat = round(subtotal * vat_rate, 2)
    return {"subtotal": round(subtotal, 2), "vat": vat,
            "total": round(subtotal + vat, 2)}


def roi_recovered(hourly_rate: float, unbilled_hours_per_week: float,
                  people: int, weeks: int = 4) -> dict:
    """Conjuro's homepage calculator: what unbilled hours are worth."""
    recovered = round(hourly_rate * unbilled_hours_per_week * people * weeks, 2)
    return {"recovered": recovered, "hours": round(unbilled_hours_per_week * people * weeks, 1),
            "weeks": weeks}
