"""Tests for the order confirmation email cloud function."""

import base64
import json
import urllib.request
from types import SimpleNamespace

from functions.order_email import main

ORDER = {
    "order_id": 12,
    "email": "alice@example.com",
    "name": "Alice",
    "total": "6.40",
    "items": [{"name": "Latte", "quantity": 2, "unit_price": "3.20"}],
}


def pubsub_event(payload):
    """Helper: wrap a payload the way Pub/Sub delivers it (base64 inside a message)."""
    data = base64.b64encode(json.dumps(payload).encode()).decode()
    return SimpleNamespace(data={"message": {"data": data}})


def test_email_lists_items_and_total():
    """The email shows the order number, each item and the total."""
    subject, body = main.build_email(ORDER)
    assert subject == "Your Bean & Bake order #12"
    assert "Hi Alice," in body
    assert "2 x Latte" in body
    assert "Total: £6.40" in body


def test_function_decodes_message_and_emails_customer(monkeypatch):
    """The entry point decodes the Pub/Sub message and emails the right person."""
    sent = []
    monkeypatch.setattr(main, "send_email", lambda to, subject, body: sent.append((to, subject)))
    main.send_order_email(pubsub_event(ORDER))
    assert sent == [("alice@example.com", "Your Bean & Bake order #12")]


def test_without_sendgrid_the_email_is_only_logged(monkeypatch, caplog):
    """With no API key configured, nothing is sent over the network."""
    monkeypatch.delenv("SENDGRID_API_KEY", raising=False)

    def no_network(*args, **kwargs):
        raise AssertionError("should not contact SendGrid")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    with caplog.at_level("INFO"):
        main.send_email("alice@example.com", "Subject", "Body")
    assert "Email (log only)" in caplog.text
