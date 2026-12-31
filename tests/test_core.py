"""Unit tests for the PromiseLoop core: extractor, AMP maths, Stripe slot, Wizard."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from promiseloop import amp as amp_mod
from promiseloop.amp import invoice_total, meeting_amp_cost, roi_recovered
from promiseloop.extractor import auto_notes, extract_promises
from promiseloop.stripe_slot import build_invoice_payload, build_payment_link_payload

TRANSCRIPT = open(os.path.join(os.path.dirname(__file__), "..", "demo_data",
                               "vale-kickoff-transcript.txt")).read()


def test_extractor_finds_all_six_promises():
    found = extract_promises(TRANSCRIPT, "2026-12-31", ["Ana", "Denny"])
    assert len(found) == 6, [p["text"] for p in found]
    texts = " ".join(p["text"] for p in found)
    assert "VAT codes" in texts
    assert "revised proposal" in texts
    assert "checkout page" in texts
    assert "homepage mockups" in texts
    assert "rate card" in texts
    assert "brand guide" in texts


def test_extractor_quotes_source_and_never_invents():
    found = extract_promises(TRANSCRIPT, "2026-12-31", ["Ana", "Denny"])
    for p in found:
        assert p["source_sentence"] in TRANSCRIPT
        assert p["text"]  # non-empty


def test_extractor_due_dates():
    found = extract_promises(TRANSCRIPT, "2026-12-31", ["Ana", "Denny"])
    by_text = {p["text"]: p for p in found}
    proposal = [p for p in found if "proposal" in p["text"]][0]
    assert proposal["due_date"] == "2027-01-01"  # Friday after Thu 31 Dec 2026
    checkout = [p for p in found if "checkout" in p["text"]][0]
    assert checkout["due_date"] == "2027-01-07"  # "by Thursday" spoken on a Thursday = next Thursday
    mockups = [p for p in found if "mockups" in p["text"]][0]
    assert mockups["due_date"] == "2027-01-03"  # in 3 days
    rate_card = [p for p in found if "rate card" in p["text"]][0]
    assert rate_card["due_date"] == "2027-01-01"  # tomorrow


def test_extractor_ignores_questions_and_past_tense():
    found = extract_promises("Ana: How was your weekend?\nDenny: We finished the logo last month.\n")
    assert found == []


def test_extractor_owners_from_speaker_prefix():
    found = extract_promises(TRANSCRIPT, "2026-12-31", ["Ana", "Denny"])
    proposal = [p for p in found if "proposal" in p["text"]][0]
    assert proposal["owner"] == "Denny"
    vat = [p for p in found if "VAT" in p["text"]][0]
    assert vat["owner"] == "Ana"


def test_meeting_amp_cost_matches_conjuro_rates():
    # 1 hour, 2 people ≈ 3.1 AMPs on Conjuro's pricing page
    assert abs(meeting_amp_cost(60, 2) - 3.1) < 0.05
    assert meeting_amp_cost(0, 2) == 0


def test_invoice_total_with_vat():
    totals = invoice_total([{"hours": 2, "rate": 100}, {"hours": 1, "rate": 90}], 0.19)
    assert totals["subtotal"] == 290
    assert totals["vat"] == 55.1
    assert totals["total"] == 345.1


def test_roi_calculator_matches_homepage_example():
    # Conjuro homepage example: $100/h, 2h/week, 1 person -> $800 per 4 weeks
    r = roi_recovered(100, 2, 1)
    assert r["recovered"] == 800
    assert r["hours"] == 8


def test_stripe_payload_shape_and_no_charge():
    payload = build_invoice_payload("ana@vale.example",
                                    [{"description": "Revised proposal", "hours": 2, "rate": 100}],
                                    "usd", 0.19, "Invoice PL-2026-0001")
    assert payload["currency"] == "usd"
    assert payload["auto_advance"] is False  # approval gate: never auto-send
    assert payload["items"][0]["amount"] == 20000  # cents
    assert payload["tax_percent"] == 19.0
    link = build_payment_link_payload(20000, "usd", "Invoice PL-2026-0001")
    assert link["line_items"][0]["price_data"]["unit_amount"] == 20000


def test_auto_notes_come_only_from_transcript():
    found = extract_promises(TRANSCRIPT, "2026-12-31", ["Ana", "Denny"])
    notes = auto_notes(TRANSCRIPT, found)
    assert len(notes["follow_ups"]) == 6
    assert len(notes["reminders"]) == 6
    assert "6 open promise(s)" in notes["status_update"]
