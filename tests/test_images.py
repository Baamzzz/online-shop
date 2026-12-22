"""Tests for product image uploads to (a fake) Google Cloud Storage."""

# The 8-byte PNG signature followed by filler: enough to pass the magic-bytes check
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


def upload(client, product_id, data, filename="photo.png"):
    """Helper: upload a file to a product as a multipart form."""
    return client.post(
        f"/api/v1/admin/products/{product_id}/image",
        files={"file": (filename, data, "image/png")},
    )


def test_admin_uploads_image(admin_client, latte, fake_bucket):
    """A real image is stored with a random name and its URL saved on the product."""
    response = upload(admin_client, latte.id, PNG)
    assert response.status_code == 200
    url = response.json()["image_url"]
    assert url.startswith("https://storage.googleapis.com/test-bucket/products/")
    assert "photo" not in url  # the uploader's filename is never used

    [(data, content_type)] = fake_bucket.files.values()
    assert data == PNG
    assert content_type == "image/png"


def test_fake_image_is_rejected(admin_client, latte, fake_bucket):
    """A script renamed to .png is caught by its real content and never uploaded."""
    response = upload(admin_client, latte.id, b"<script>alert(1)</script>", "evil.png")
    assert response.status_code == 400
    assert fake_bucket.files == {}


def test_oversized_image_is_rejected(admin_client, latte):
    """Images over 5 MB are refused."""
    too_big = PNG + b"0" * (5 * 1024 * 1024)
    assert upload(admin_client, latte.id, too_big).status_code == 400


def test_customers_cannot_upload_images(customer, latte):
    """Only admins can upload product images."""
    assert upload(customer, latte.id, PNG).status_code == 403


def test_uploaded_image_appears_in_shop(admin_client, latte):
    """Once uploaded, the image is shown on the shop home page."""
    upload(admin_client, latte.id, PNG)
    assert 'class="product-image"' in admin_client.get("/").text
