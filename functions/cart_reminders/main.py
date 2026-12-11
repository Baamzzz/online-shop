"""CLoud function: emails customers who left items in their cart, with a one-off discount.

Run every hour by Cloud Scheduler. Finds abandoned carts (MongoDB), looks up the customer
(Postgres), creates a single-use promo code (Postgres) and emails it to them."""

import json
import logging
import os
import secrets
import urllib.request
from datetime import UTC, datetime, timedelta

import functions_framework
import psycopg
from pymongo import MongoClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DISCOUNT_PERCENT = 10
CODE_VALID_DAYS = 7
BATCH_SIZE = 100 # Cap each run, so one slow run can't go on forever
SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


def _env(name: str) -> str:
    """Read a setting, trimming any stray spaces or newlines (they can sneak into secrets)."""
    return os.environ.get(name, "").strip()

def find_abandoned_carts(mongo, now: datetime, after_hours: float) -> list[dict]:
    """Carts that still have items, untouched for `after_hours`, with no reminder sent yet."""
    cutoff = now - timedelta(hours=after_hours)
    query = {
        "updated_at": {"$lte": cutoff},
        "reminder_sent": False,
        "items.0": {"$exists": True}, # "has a first item", i.e. the cart isn't empty
    }
    return list(mongo.carts.find(query).limit(BATCH_SIZE))

def new_promo_code() -> str:
    """A random, hard-to-guess code like COMEBACK3F1031C4."""
    return "COMEBACK" + secrets.token_hex(4).upper()

def get_customer(conn, user_id: int) -> tuple[str, str] | None:
    """The customer's (email, name), or None if the account no longer exists."""
    return conn.execute(
        "SELECT email, full_name FROM users WHERE id = %s", (user_id,)
    ).fetchone()


def create_promo(conn, code: str, now: datetime) -> None:
    """Save a single-use promo code that expires in a week."""
    conn.execute(
        "INSERT INTO promo_codes"
        " (code, discount_percent, expires_at, usage_limit, times_used, is_active)" 
        " VALUES (%s, %s, %s, 1, 0, true)",
        (code, DISCOUNT_PERCENT, now + timedelta(days=CODE_VALID_DAYS)),
    )
    conn.commit()

def build_reminder_email(name: str, code: str) -> tuple[str, str]:
    """The reminder's subject and plain-text body."""
    body = "\n".join(
        [
            f"Hi {name},",
            "",
            "You left some goodies in your basket at Bean & Bake!",
            f"Here's {DISCOUNT_PERCENT}% off to finish your order: {code}",
            f"The code works once and expires in {CODE_VALID_DAYS} days.",
            "",
            "Bean & Bake",
        ]
    )
    return "You left something in your basket", body


def send_email(to: str, subject: str, body: str) -> None:
    """Send with SendGrid if it's configured; otherwise just log the email."""
    api_key = _env("SENDGRID_API_KEY")
    sender = _env("EMAIL_FROM")
    if not (api_key and sender):
        logger.info("Email (log only) to %s | %s\n%s", to, subject, body)
        return
    payload = {
        "personalizations": [{"to": [{"email": to}]}],
        "from": {"email": sender},
        "subject": subject,
        "content": {{"type": "text/plain", "value": body}},
    }
    request = urllib.request.Request(
        SENDGRID_URL,
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        logger.info("Send reminder to %s (status %)", to, response.status)


def send_reminders(mongo, conn, now: datetime, after_hours: float) -> int:
    """Email every abandoned cart's owner once. returns how many reminders were sent."""
    sent = 0
    for cart in find_abandoned_carts(mongo, now, after_hours):
        customer = get_customer(conn, cart["_id"])
        if customer is not None:
            email, name = customer
            code = new_promo_code()
            create_promo(conn, code, now)
            subject, body = build_reminder_email(name, code)
            send_email(email, subject, body)
            sent += 1
        # Mark every cart we looked at, so none is retried every hour forever
        mongo.carts.update_one({"_id": cart["_id"]}, {"$set": {"reminder_sent": True}})
    return sent

@functions_framework.http
def send_cart_reminders(request):
    """Entry point, called by Cloud Scheduler. Google blocks callers without permission."""
    # Naive UTC time, matching how MongoDB hands dates back
    now = datetime.now(UTC).replace(tzinfo=None)
    after_hours = float(_env("REMINDER_AFTER_HOURS") or 24)
    mongo = MongoClient(_env("MONGO_URI"))[_env("MONGO_DB_NAME") or "online_shop"]
    # The app's URL says "postgresql+psycopg://" for SQLAlchemy; psycopg wants "postgresql://"
    database_url = _env("DATABASE_URL").replace("postgresql+psycopg://", "postgresql://")

    with psycopg.connect(database_url) as conn:
        count = send_reminders(mongo, conn, now, after_hours)
    logger.info("Sent %s cart reminders", count)
    return f"Sent {count} cart reminders", 200