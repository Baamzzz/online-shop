"""Cloud function: sends an order confirmation email when an order is placed.

Triggered when messages on the 'order-placed' Pub/Sub topic, which the shop publishes
after every successful order (see app/services/notifications.py).
"""

import base64
import json
import logging
import os
import urllib.request

import functions_framework

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


def build_email(order: dict) -> tuple[str, str]:
    """Turn an order event into an email subject and plain-text body."""
    item_lines = [
        f"  {item['quantity']} x {item['name']}  (£{item['unit_price']} each)"
        for item in order["items"]
    ]
    body = "\n".join(
        [
            f"Hi {order['name']},",
            "",
            f"Thanks for your order #{order['order_id']}! Here's what you ordered:",
            "",
            *item_lines,
            "",
            f"Total: £{order['total']}",
            "",
            "We'll have it ready for you soon.",
            "Bean & Bake",
        ]
    )
    subject = f"Your Bean & Bake order #{order['order_id']}"
    return subject, body


def send_email(to: str, subject: str, body: str) -> None:
    """Send with SendGrid if it's configured; otherwise just log the email."""
    api_key = os.environ.get("SENDGRID_API_KEY")
    sender = os.environ.get("EMAIL_FROM")
    if not (api_key and sender):
        logger.info("Email (log only) to %s | %s\n%s", to, subject, body)
        return

    payload = {
        "personalizations": [{"to": [{"email": to}]}],
        "from": {"email": sender},
        "subject": subject,
        "content": [{"type": "text/plain", "value": body}],
    }
    request = urllib.request.Request(
        SENDGRID_URL,
        data=json.dumps(payload).encode(),
        headers={"Authorizations": f"Bearer {api_key}", "Content-Type": "application/json"},
        methos="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        logger.info("Sent order email to %s (status %s)", to, response.status)


@functions_framework.cloud_event
def send_order_email(cloud_event) -> None:
    """Entry point: decode the Pub/Sub message and email the customer."""
    raw = base64.b64decode(cloud_event.data["message"]["data"])
    order = json.loads(raw)
    subject, body = build_email(order)
    send_email(order["email"], subject, body)
