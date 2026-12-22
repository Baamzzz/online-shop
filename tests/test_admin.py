"""Tests for admin-only access control."""

from sqlalchemy import select

from app.models import User
from tests.test_auth import login, register

USERS_URL = "/api/v1/admin/users"


def test_admin_route_requires_login(client):
    """Anonymous users get 401."""
    assert client.get(USERS_URL).status_code == 401


def test_admin_route_rejects_customers(client):
    """Logged-in customers get 403."""
    register(client)
    login(client)
    assert client.get(USERS_URL).status_code == 403


def test_admin_can_list_users(client, db_session):
    """A user promoted to admin can access admin routes."""
    register(client)
    user = db_session.scalar(select(User))
    user.role = "admin"
    db_session.commit()

    login(client)
    response = client.get(USERS_URL)
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_admin_creates_promo_code_in_uppercase(admin_client):
    """Codes are stored in uppercase, so customers can type them in any case."""
    response = admin_client.post(
        "/api/v1/admin/promo-codes", json={"code": "summer20", "discount_percent": 20}
    )
    assert response.status_code == 201
    assert response.json()["code"] == "SUMMER20"


def test_duplicate_promo_code_is_rejected(admin_client):
    """The same code can't be created twice."""
    payload = {"code": "SUMMER20", "discount_percent": 20}
    admin_client.post("/api/v1/admin/promo-codes", json=payload)
    assert admin_client.post("/api/v1/admin/promo-codes", json=payload).status_code == 409


def test_admin_can_update_order_status(admin_client, latte):
    """Admins can move an order alond, e.g. to completed."""
    order = admin_client.post(
        "/api/v1/orders", json={"items": [{"product_id": latte.id, "quantity": 1}]}
    ).json()
    response = admin_client.patch(
        f"/api/v1/admin/orders/{order['id']}/status", json={"status": "completed"}
    )
    assert response.json()["status"] == "completed"
    assert admin_client.get("/api/v1/admin/orders").json()[0]["status"] == "completed"
