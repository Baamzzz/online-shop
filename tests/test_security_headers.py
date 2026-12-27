"""Tests for the security headers added to every response."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_security_headers_are_set():
    """Every response should carry the main security headers."""
    response = client.get("/health")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]