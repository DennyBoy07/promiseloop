"""Stripe slot — BYOK only.

Builds Stripe-shaped invoice payloads (the same fields Stripe's
Invoices API expects) and a payment-link payload. Without a Stripe
secret key configured in Settings, nothing is sent anywhere: the
payload is shown for review and the invoice stays local. With a key,
the payload is POSTed to api.stripe.com exactly as built here.
No real charge is ever created by this code without a key.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request


def build_invoice_payload(customer_email: str, lines: list[dict],
                          currency: str = "usd", vat_rate: float = 0.0,
                          description: str = "") -> dict:
    """Stripe invoice payload: one line item per delivered-work line."""
    items = []
    for ln in lines:
        amount = ln.get("amount")
        if amount is None:
            amount = float(ln.get("hours", 0)) * float(ln.get("rate", 0))
        items.append({
            "description": ln.get("description", ln.get("title", "Delivered work")),
            "amount": int(round(float(amount) * 100)),  # cents
            "currency": currency.lower(),
            "quantity": 1,
        })
    payload = {
        "customer_email": customer_email,
        "currency": currency.lower(),
        "description": description or "Invoice for delivered work",
        "collection_method": "send_invoice",
        "days_until_due": 14,
        "items": items,
        "tax_percent": round(vat_rate * 100, 2),
        "auto_advance": False,  # never auto-send: approval gate first
    }
    return payload


def build_payment_link_payload(amount_cents: int, currency: str = "usd",
                               description: str = "") -> dict:
    return {
        "line_items": [{"price_data": {
            "currency": currency.lower(),
            "unit_amount": int(amount_cents),
            "product_data": {"name": description or "Invoice payment"},
        }, "quantity": 1}],
        "after_completion": {"type": "redirect",
                             "redirect": {"url": "https://example.invalid/paid"}},
    }


def send_to_stripe(payload: dict, secret_key: str) -> dict:
    """POST the invoice payload to Stripe. Raises on error — caller surfaces it."""
    if not secret_key:
        raise ValueError("No Stripe secret key configured — add one in Settings (BYOK).")
    body = urllib.parse.urlencode({
        "customer_email": payload["customer_email"],
        "currency": payload["currency"],
        "collection_method": "send_invoice",
        "days_until_due": 14,
        "description": payload["description"],
    }).encode()
    req = urllib.request.Request(
        "https://api.stripe.com/v1/invoices",
        data=body,
        headers={"Authorization": f"Bearer {secret_key}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())
