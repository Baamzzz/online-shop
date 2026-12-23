# Start from a small official Python image (Same version as CI and Your PC)
FROM python:3.14-slim

# Don't write .pyc cache files, and show log lines straight away
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Installs packages first, so Docker can reuse this step when only the code changes
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt

# Copy in the application code
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .

# Run as a normal user, not root
RUN useradd --create-home appuser
USER appuser

# Cloud Run says which port to use in $PORT (8080 by default)
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips="*"
