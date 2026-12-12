# Deployment guide

How the Bean & Bake online shop is deployed to Google Cloud, and how to rebuild it from scratch.

## Architecture

- **Web app* (FastAPI + Jinja2) runs on **Google Cloud Run** (`europe-west2`), as a container built from `Dockerfile`
- **Postgres** (users, products, orders, promo codes) on **Neon**
- **MongoDB** (carts, reviews, events, recommendations) on **MongoDB Atlas**
- **Product Images** in a **Google Cloud Storage** bucket
- **Pub/Sub** topic `order-placed`: the app announces each new order
- **Cloud functions** (2nd gen):
  - `send-order-email`: triggered by `order-placed`, sends the order confirmation
  - `send-cart-reminders`: run hourly by **Cloud Scheduler**, emails abandoned-cart reminders with a single-use promo code
- **Secrets** in **Secret manager**, never in code or images
- **CI/CD** with GitHub Actions: tests on every push; merges to `main` are build and deployed automatically

## Prerequisites

- Google Cloud project `online-shop-511815` with billing enabled and a budget alert
- Google Cloud CLI installed and signed in (`gcloud auth login`)
- Neon and MongoDB Atlas Accounts
- Python 3.14 (for running migrations and tests locally)

## 1. Enable Google Cloud services

```bash
gcloud config set project online-shop-511815
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com pubsub.googleapis.com cloudfunctions.googleapis.com \
  eventarc.googleapis.com cloudscheduler.googleapis.com storage.googleapis.com
```

## 2. Databses

**Neon (Postgres):** create a project in the London region, then apply the schema:
```bash
alembic upgrade head
```
Always run migrations **before** deploying a version that changes the tables.

**MongoDB Atlas:** a least-privilege database user `shop_app` with `readWrite` on `online_shop` only. Network access allows `0.0.0.0/0`, because Cloud Run and CLoud Functions have no fixed IP (see *Security notes*). Create the indexes:
```bash
python -m app.cli init-mongo
```

## 3. Storage bucket and Pub/Sub topic

```bash
gcloud storage buckets create gs://online-shop-511815-product-images --location=europe-west2 --uniform-bucket-level-access
gcloud storage buckets add-iam-policy-binding gs://online-shop-511815-product-images --member=allUsers --role=roles/storage.objectViewer
gcloud pubsub topics create order-placed
```

## 4. Secrets


| Secret | Used by |
|---|---|
| `database-url` | web app, cart reminders |
| `mongo-uri` | web app, cart reminders |
| `jwt-secret-key` | web app |
| `session-secret-key` | web app |
| `google-client-secret` | web app |

Create each one, e.g. (generating random keys so they are never displayed):
```bash
python -c "import secrets; print(secrets.token_urlsafe(64))" | gcloud secrets create jwt-secret-key --data-file=-
```

## 5. Service accounts (least privilege)

| Service account | Permissions | Purpose |
|---|---|---|
| `shop-app` | read its 5 secrets; `storage.objectCreator` on the bucket; `pubsub.publisher` on `order-placed` | identity of the web app |
| `cart-reminders` | read `database-url` and `mongo-uri` | identity of the reminder function |
| `scheduler-invoker` | invoke `send-cart-reminders` only | Cloud Scheduler's identity |
| `github-deployer` | `artifactregistry.writer` on `shop`; `run.developer` on `online-shop`; `serviceAccountUser` on `shop-app` | used by GitHub Actions to deploy |

**Web app (`shop-app`)**: its five secrets, image uploads and publishing order events:
```bash
gcloud iam service-accounts create shop-app --display-name="Online shop (Cloud Run)"

gcloud secrets add-iam-policy-binding database-url \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding mongo-uri \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding jwt-secret-key \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding session-secret-key \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding google-client-secret \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor

gcloud storage buckets add-iam-policy-binding gs://online-shop-511815-product-images \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/storage.objectCreator
gcloud pubsub topics add-iam-policy-binding order-placed \
  --member="serviceAccount:shop-app@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/pubsub.publisher
```

**Cart reminder function (`cart-reminders`)**: only the two database secrets:
```bash
gcloud iam service-accounts create cart-reminders --display-name="Cart reminders function"

gcloud secrets add-iam-policy-binding database-url \
  --member="serviceAccount:cart-reminders@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding mongo-uri \
  --member="serviceAccount:cart-reminders@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
```

**Cloud Scheduler (`scheduler-invoker`)**: no permissions of its own; it is allowed to call
the reminder function in section 7 (`gcloud functions add-invoker-policy-binding`):
```bash
gcloud iam service-accounts create scheduler-invoker --display-name="Cloud Scheduler invoker"
```

The GitHub deployer account (`github-deployer`) is set up in section 8.

## 6. Build and deploy the web app (manual)

```bash
gcloud artifacts repositories create shop --repository-format=docker --location=europe-west2
gcloud builds submit --tag europe-west2-docker.pkg.dev/online-shop-511815/shop/online-shop
gcloud run deploy online-shop --image=europe-west2-docker.pkg.dev/online-shop-511815/shop/online-shop \
  --region=europe-west2 --allow-unauthenticated \
  --service-account=shop-app@online-shop-511815.iam.gserviceaccount.com \
  --set-secrets="DATABASE_URL=database-url:latest,MONGO_URI=mongo-uri:latest,JWT_SECRET_KEY=jwt-secret-key:latest,SESSION_SECRET_KEY=session-secret-key:latest,GOOGLE_CLIENT_SECRET=google-client-secret:latest" \
  --set-env-vars="ENVIRONMENT=production,COOKIE_SECURE=true,MONGO_DB_NAME=online_shop,GCS_BUCKET_NAME=online-shop-511815-product-images,GCP_PROJECT_ID=online-shop-511815,PUBSUB_ORDER_TOPIC=order-placed,GOOGLE_CLIENT_ID=<client id>"
```
Then add `https://<service-url>/api/v1/auth/google/callback` to the OAuth client's authorised redirect URIs.

## 7. Cloud functions

**Order confirmation email**
```bash
gcloud functions deploy send-order-email --gen2 --runtime=python312 --region=europe-west2 \
  --source=functions/order_email --entry-point=send_order_email --trigger-topic=order-placed
```

**Abandoned-cart reminders** (private; called hourly by Cloud Scheduler with a signed OIDC token)
```bash
gcloud functions deploy send-cart-reminders --gen2 --runtime=python312 --region=europe-west2 \
  --source=functions/cart_reminders --entry-point=send_cart_reminders --trigger-http \
  --no-allow-unauthenticated --service-account=cart-reminders@online-shop-511815.iam.gserviceaccount.com \
  --set-secrets="DATABASE_URL=database-url:latest,MONGO_URI=mongo-uri:latest" \
  --set-env-vars="MONGO_DB_NAME=online_shop,REMINDER_AFTER_HOURS=24"
gcloud functions add-invoker-policy-binding send-cart-reminders --region=europe-west2 \
  --member="serviceAccount:scheduler-invoker@online-shop-511815.iam.gserviceaccount.com"
gcloud scheduler jobs create http cart-reminders --location=europe-west2 --schedule="0 * * * *" \
  --uri=<function url> --http-method=POST \
  --oidc-service-account-email=scheduler-invoker@online-shop-511815.iam.gserviceaccount.com \
  --oidc-token-audience=<function url>
```
Emails are logged by default; set `SENDGRID_API_KEY` and `EMAIL_FROM` (via Secret Manager) to send real emails.

## 8. Continuous deployment

`.github/workflows/deploy.yml` runs on every push to `main`:
1. Runs the CI workflow (ruff + pytest). The deploy only starts if it passes.
2. Signs in to Google Cloud with **Workload Identity Federation** (no stored keys). Only tokens from `Baamzzz/online-shop` on `main` are accepted.
3. Builds the image, tagged with the commit SHA, and pushes it to Artifact Registry.
4. Deploys it to Cloud Run (all other settings are kept).

Create the deployer identity and give it only what it needs to deploy:
```bash
gcloud iam service-accounts create github-deployer --display-name="GitHub Actions deployer"
gcloud artifacts repositories add-iam-policy-binding shop --location=europe-west2 \
  --member="serviceAccount:github-deployer@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/artifactregistry.writer
gcloud run services add-iam-policy-binding online-shop --region=europe-west2 \
  --member="serviceAccount:github-deployer@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/run.developer
gcloud iam service-accounts add-iam-policy-binding shop-app@online-shop-511815.iam.gserviceaccount.com \
  --member="serviceAccount:github-deployer@online-shop-511815.iam.gserviceaccount.com" \
  --role=roles/iam.serviceAccountUser
```

Trust GitHub's tokens, but only from this repository's `main` branch:
```bash
gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc github-provider \
  --location=global --workload-identity-pool=github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition="assertion.repository=='Baamzzz/online-shop' && assertion.ref=='refs/heads/main'"
```

Allow workflows from this repository to act as the deployer:
```bash
gcloud iam service-accounts add-iam-policy-binding github-deployer@online-shop-511815.iam.gserviceaccount.com \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/891982509510/locations/global/workloadIdentityPools/github/attribute.repository/Baamzzz/online-shop"
```

The workflow signs in with the provider
`projects/891982509510/locations/global/workloadIdentityPools/github/providers/github-provider`
and the service account `github-deployer@online-shop-511815.iam.gserviceaccount.com`.

## 9. Configuration reference

| Variable | Example | Notes |
|---|---|---|
| `ENVIRONMENT` | `production` | the app refuses to start with default secrets in production |
| `COOKIE_SECURE` | `true` | cookies only sent over HTTPS |
| `DATABASE_URL` | secret | Neon connection string (`sslmode=require`) |
| `MONGO_URI` / `MONGO_DB_NAME` | secret / `online_shop` | Atlas connection (TLS) |
| `JWT_SECRET_KEY` / `SESSION_SECRET_KEY` | secret | separate values for dev and production |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | id / secret | Sign in with Google |
| `GCS_BUCKET_NAME` | `online-shop-511815-product-images` | product images |
| `GCP_PROJECT_ID` / `PUBSUB_ORDER_TOPIC` | `online-shop-511815` / `order-placed` | order events |

## 10. Verifying a deployment

```bash
curl https://<service-url>/health          # expect {"status":"ok"}
gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=online-shop" --limit=30
gcloud functions logs read send-order-email --region=europe-west2 --limit=10
```

## 11. Rolling back

Every deploy creates a new **revision**; the old ones are kept. To send all traffic back to an earlier one:
```bash
gcloud run revisions list --service=online-shop --region=europe-west2
gcloud run services update-traffic online-shop --region=europe-west2 --to-revisions=<revision-name>=100
```
Or redeploy an earlier commit's image by its SHA tag:
```bash
gcloud run deploy online-shop --image=europe-west2-docker.pkg.dev/online-shop-511815/shop/online-shop:<commit-sha> --region=europe-west2
```

## Security notes and trade-offs

- No secrets in code, images or GitHub. Secret Manager provides them at runtime, and GitHub uses keyless federation.
- Each component runs as its own least-privilege service account.
- The container runs as a non-root user; `.env` is excluded from the image by `.dockerignore`.
- The cart-reminder function is private; only Cloud Scheduler's signed token can call it (unauthenticated calls get 403).
- **Trade-off:** Atlas allows connections from any IP, because Cloud Run has no fixed IP. It is still protected by a strong password, TLS and a least-privilege user. The fully locked-down alternative (VPC connector + Cloud NAT with a static IP) costs money.
- **Limitation:** development and production share one Neon database. A Neon branch would give production its own copy.