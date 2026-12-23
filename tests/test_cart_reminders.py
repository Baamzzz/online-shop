"""Tests for the abandoned-cart reminder cloud function."""

from datetime import datetime, timedelta

import mongomock
import pytest

from functions.cart_reminders import main

NOW = datetime(2026, 12, 10, 12, 0)  # noqa: DTZ001 (naive UTC, matching how MongoDB returns dates)


@pytest.fixture
def mongo():
    """A fresh fake MongoDB for each test."""
    return mongomock.MongoClient()["test_shop"]


@pytest.fixture
def outbox(monkeypatch):
    """Capture emails, and fake the two Postgres calls, so no real database is needed."""
    sent = []
    monkeypatch.setattr(main, "send_email", lambda to, subject, body: sent.append((to, body)))
    monkeypatch.setattr(
        main, "get_customer", lambda conn, user_id: (f"user{user_id}@example.com", "Alice")
    )
    monkeypatch.setattr(main, "create_promo", lambda conn, code, now: None)
    return sent


def add_cart(mongo, user_id, hours_ago, item_count=1):
    """Helper: a cart last touched `hours_ago` hours before NOW."""
    mongo.carts.insert_one(
        {
            "_id": user_id,
            "items": [{"product_id": 1, "quantity": 1}] * item_count,
            "updated_at": NOW - timedelta(hours=hours_ago),
            "reminder_sent": False,
        }
    )


def test_old_cart_gets_a_reminder_with_a_code(mongo, outbox):
    """A cart untouched for over 24 hours gets one email with a promo code."""
    add_cart(mongo, 7, hours_ago=30)
    assert main.send_reminders(mongo, None, NOW, after_hours=24) == 1

    [(to, body)] = outbox
    assert to == "user7@example.com"
    assert "COMEBACK" in body
    assert mongo.carts.find_one({"_id": 7})["reminder_sent"] is True


def test_recent_cart_is_left_alone(mongo, outbox):
    """Customers still shopping aren't nagged."""
    add_cart(mongo, 7, hours_ago=2)
    assert main.send_reminders(mongo, None, NOW, after_hours=24) == 0
    assert outbox == []


def test_reminder_is_only_sent_once(mongo, outbox):
    """Running again an hour later doesn't email the same customer twice."""
    add_cart(mongo, 7, hours_ago=30)
    main.send_reminders(mongo, None, NOW, after_hours=24)
    main.send_reminders(mongo, None, NOW + timedelta(hours=1), after_hours=24)
    assert len(outbox) == 1


def test_empty_cart_is_ignored(mongo, outbox):
    """A cart the customer emptied isn't 'abandoned'."""
    add_cart(mongo, 7, hours_ago=30, item_count=0)
    assert main.send_reminders(mongo, None, NOW, after_hours=24) == 0


def test_promo_codes_are_unique_and_alphanumeric():
    """Codes are random enough not to repeat, and fit the shop's code format."""
    codes = {main.new_promo_code() for _ in range(200)}
    assert len(codes) == 200
    assert all(code.startswith("COMEBACK") and code.isalnum() for code in codes)
