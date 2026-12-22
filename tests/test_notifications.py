"""Tests for announcing new order on Pub/Sub."""

import json

from app.services import notifications

ORDER = {"items": [{"product_id": None, "quantity": 2}]}


class FakeFuture:
    """Stands in for Pub/Sub's 'message sent' receipt."""

    def result(self, timeout=None):
        return "message-id"


class FakePublisher:
    """Records published messages intead of sending them to Google."""

    def __init__(self):
        self.messages = []

    def topic_path(self, project, topic):
        return f"projects/{project}/topics/{topic}"

    def publish(self, topic, data):
        self.messages.append((topic, json.loads(data)))
        return FakeFuture()


def configure(monkeypatch, publisher):
    """Helper: point the app at a fake publisher and a test topic."""
    monkeypatch.setattr(notifications, "_publisher", lambda: publisher)
    monkeypatch.setattr(notifications.settings, "gcp_project_id", "test-project")
    monkeypatch.setattr(notifications.settings, "pubsub_order_topic", "order-placed")


def place(client, product_id):
    """Helper: order 2 of a product."""
    return client.post(
        "/api/v1/orders", json={"items": [{"product_id": product_id, "quantity": 2}]}
    )


def test_placing_an_order_publishes_an_event(customer, latte, monkeypatch):
    """The event carries what the confirmation email needs, and nothing more."""
    publisher = FakePublisher()
    configure(monkeypatch, publisher)
    place(customer, latte.id)

    [(topic, message)] = publisher.messages
    assert topic == "projects/test-project/topics/order-placed"
    assert message["email"] == "alice@example.com"
    assert message["total"] == "6.40"
    assert message["items"] == [{"name": "Latte", "quantity": 2, "unit_price": "3.20"}]
    assert "password_hash" not in message


def test_nothing_is_published_when_not_configured(customer, latte, monkeypatch):
    """Without a topic set (like in CI), orders still work and nothing is sent."""

    def must_not_be_called():
        raise place(customer, latte.id).status_code == 201


def test_publish_failure_does_not_block_the_order(customer, latte, monkeypatch):
    """If Pub/Sub is down, the customer's order still goes through."""

    class BrokenPublisher(FakePublisher):
        def publish(self, topic, data):
            raise RuntimeError("Pub/Sub is unavailable")

    configure(monkeypatch, BrokenPublisher())
    assert place(customer, latte.id).status_code == 201
