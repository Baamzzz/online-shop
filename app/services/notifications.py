"""Publishes business events to Google Pub/Sub, so cloud functions can react to them."""

import json
import logging
from functools import lru_cache

from google.cloud import pubsub_v1

from app.core.config import settings
from app.models import Order, User

logger = logging.getLogger(__name__)


@lru_cache
def _publisher() -> pubsub_v1.PublisherClient:
    """One Pub/Sub client for the whole app (uses the same automatic credentials as storage)."""
    return pubsub_v1.PublisherClient()


def order_placed_message(order: Order, user: User) -> dict:
    """The event's contents: only what the email needs (data minimisation)."""
    return {
        "order_id": order.id,
        "email": user.email,
        "name": user.full_name,
        "total": str(order.total),
        "items": [
            {
                "name": item.product.name,
                "quantity": item.quantity,
                "unit_price": str(item.unit_price),
            }
            for item in order.items
        ],
    }


def publish_order_placed(order: Order, user: User) -> None:
    """Announce a new order. Skipped when not conifgured; a failure never blocks the sale."""
    if not (settings.gcp_project_id and settings.pubsub_order_topic):
        return
    data = json.dumps(order_placed_message(order, user)).encode()
    try:
        publisher = _publisher()
        topic = publisher.topic_path(settings.gcp_project_id, settings.pubsub_order_topic)
        publisher.publish(topic, data).result(timeout=10)
    except Exception:
        logger.warning("Could not publish order %s", order.id, exc_info=True)
