# Bean & Bake: online ordering app

![CI](https://github.com/Baamzzz/online-shop/actions/workflows/ci.yml/badge.svg)

**Live site:** https://online-shop-891982509510.europe-west2.run.app

## What It is

Bean & Bake is an online ordering shop website built for a cafe, it was built in Python and it was designed with the intention of increasing sales and being secure.

## Features

- Customer features: browse and search, product pages, reviews (verified buyers only), "customers also bought" section, cart page, promo codes, checkout, order history and Google sign-in option.

- Admins: dashboard with analytics (including most viewed items and top searches), low-stock restocking, product management, image uploads, order status and promo codes.

- Sales features: recommendations, ratings, promo codes, abandoned-cart emails with single-use discounts, analytics on what to promote.

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| CR[Cloud Run<br>FastAPI app]
    CR -->|TLS| PG[(Neon Postgres<br>users, products, orders)]
    CR -->|TLS| MG[(MongoDB Atlas<br>carts, reviews, events)]
    CR -->|upload| GCS[(Cloud Storage<br>product images)]
    CR -->|order-placed| PS[[Pub/Sub]]
    PS --> F1[Cloud Function<br>order email]
    SCH[Cloud Scheduler<br>hourly] -->|signed token| F2[Cloud Function<br>cart reminders]
    F2 --> PG
    F2 --> MG
    CR -->|OAuth 2.0| G[Google Sign-In]
    SM[Secret Manager] -. secrets .-> CR
    SM -. secrets .-> F2
    GH[GitHub Actions] -->|keyless deploy| CR
```

## Why 2 databases?

Postgres was used for data that needs structure and integrity such as: orders and stock change together in one transaction, there are foreign keys and check constraints, and prices are exact decimals.

MongoDB was used for data whose shape varies or changes constantly such as: carts considering they are one document per user, reviews which have optional fields, and each event type has different fields.

Cloud Storage for unstructured files such as the images.

## Tech Stack

| Area | Technology |
| --- | --- |
| Backend | Python, FastAPI |
| SQL database | Neon Postgres, SQLAlchemy, Alembic |
| NoSQL database | MongoDB Atlas, PyMongo |
| File storage | Google Cloud Storage |
| Front End | Jinja2 templates, Pico CSS, JavaScript |
| Authentication | Argon2id, JWT cookies,  Google OAuth 2.0 |
| Cloud | Cloud Run, Cloud Functions, Pub/Sub, Cloud Scheduler, Secret Manager |
| CI/CD | GitHub Actions, Docker |
| Testing and quality | pytest, mongomock, ruff |

## Security features

### Logging in and staying logged in

#### Argon2id password hashing
This was chosen so that the website never stores passwords. Instead it stores a scrambled "fingerprint" of each one. At login it scrambles what was typed and compares the fingerprints. Argon2id is deliberately slow like a lock that takes a second to turn. This is useful because if the database gets leaked attackers would get fingerprints and not passwords and the slowness would make the guessing process too impractical to do considering there are millions of different passwords that could be used.

This is located in `app/core/security.py` and is tested in `test_password_is_stored_as_argon2_hash`

#### Login cookie settings (HttpOnly, Secure, SameSite)
This was chosen to make sure that after login, the browser gets a "wristband" (which is a signed token). HttpOnly means that the page's JavaScript can't take the wristband off. Secure means it's only shown over HTTPS. SameSite means it only works at the venue it was issued. This stops malicious scripts from stealing the login credentials (XSS), the token being read on the network and other websites making requests as you the user (CSRF).

This is located in `app/api/v1/auth.py` and is tested in test_login_sets_httponly_cookie_and_unlocks_me

#### Real Logout (token revocation)
This was chosen in order to make sure that logging out puts the wristband's ID on a "cancelled" list at the door, so even a copy of that same ID stops working. This prevents a stolen token from still being usable after the user logs out.

This is at the revoked_tokens table and is tested at test_logged_out_token_cannot_be_reused

#### The same error for a wrong email or a wrong password
This feature works like a doorman who won't tell you whether someone is on the guest list. It essentially stops attackers from using the login form to find out whether an email has an account.

This can be found in Login in `app/api/v1/auth.py`

#### Rate Limiting
The purpose of rate limiting is so that after five wrong attempts in a minute you have to wait until trying to log in again, this prevents brute-force password guessing attacks and guessing promo codes.

This can be found at `app/core/rate_limit.py` and can be tested on test_login_is_rate_limited

#### Sign in with Google (OAuth 2.0 with PKCE)
The idea behind this is that Google checks who you are, so your Google password never reaches the app. PKCE is like a secret handshake, the one-time code Google sends back is useless to anyone who doesn't know the handshake. This lowers password reuse risks and stolen login codes from being replayed.

This can be found in `app/core/oauth.py` and can be tested in test_google_auth.py

### Browser protections

#### Content Security Policy (CSP)
This is like a guest list for the browser. The site tells the browser exactly where scripts, styles and images are allowed to come from, and anything not on the list is refused. Only the site's own JavaScript file is allowed to run, so even if an attacker managed to sneak a script into a page, the browser would refuse to run it (XSS). It also stops other websites from loading the shop invisibly inside their own page to trick users into clicking things (clickjacking).

This can be found in `app/main.py` and is tested in `test_security_headers_are_set`

(The Content Security Policy still allows inline styles, because the product photo background uses one. This could be removed with CSP nonces.)

#### Security headers
Every response comes with a set of instructions for the browser: only ever use HTTPS (HSTS), don't guess what type a file is (nosniff), don't let other sites frame the page, don't tell other sites which page the user came from, and switch off the camera, microphone and location because the shop never needs them.

This can be found in `app/main.py` and is tested in `test_security_headers_are_set`

### Supply chain

#### Pinned dependencies and Dependabot
Every package is locked to an exact version, like a recipe that names the exact brand of each ingredient. This means the version that passed the tests is exactly the version that goes live, and a bad or compromised update can't sneak in on its own. Dependabot checks weekly for updates and opens a pull request for each one, so the tests check it before anything changes.

This can be found in `requirements.txt`, `requirements-dev.txt` and `.github/dependabot.yml`

#### Subresource Integrity (SRI)
The styling file (Pico CSS) is loaded from an outside website, so the page stores a fingerprint of the exact file. If the file is ever changed, for example if the outside website gets hacked, the fingerprint won't match and the browser refuses to use it.

This can be found in `app/templates/base.html`

### Monitoring

#### Logging failed sign-ins
Failed password logins (with the visitor's IP address) and failed Google sign-ins are written to the logs, like a security guard noting every time someone tries the wrong key. This means brute-force attacks can be spotted in Cloud Logging. Emails and passwords are never written to the logs, to keep personal data out of them (GDPR).

This can be found in `app/api/v1/auth.py` and is tested in `test_failed_login_is_logged`

This is what a failed login looks like in Cloud Logging on the live site (My IP address has been scribbled over):

![Failed login attempt recorded in Cloud Logging]
(docs/screenshots/failed-login-log.png)

### Who can do what?

#### Admin Roles
The purpose of having admin roles is so that staff areas need a staff badge and badges are only handed out by the manager in the back office (in this scenario the command line), never from the shop floor (being the website). This prevents customers from reaching admin features and promoting themselves to admin (privilege escalation).

This can be found in require_admin inside `app/core/deps.py` and `app/cli.py` and tested in test_admin.py

#### Only your own data (IDOR protection)
The idea is that you can only open your own locker, and asking for someone else's locker number gives you an error "no such locker" it answers in this way so that you dont know whether the locker exists or not even with the error, this stops customers from being able to view other people's orders or carts just by changing the ID number in the URL.

This can be seen in test_customers_cannot_see_other_customers_orders and in test_carts_are_private_to_each_user

### Handling what users can send us

#### Prices are decided by the server
The till scans the real price itself and ignores any price tag the customer has written in. This stops customers from editing the request and paying £0.01 for the item instead of full price.

This can be found in `app/services/orders.py` and can be tested in test_client_cannot_set_its_own_price

#### Parameterised queries
The idea is that user input always travels in a sealed envelope, and its never read as instructions. This helps to prevent SQL injection attacks.

SQLAlchemy was used throughout, and %s as placeholders in the cart reminder function

#### Escaping output (XSS protection)
Reviews are shown "behind glass", which means that You can see the text but it cant do anything like running code. This prevents people from posting a review containing a script that runs in other people's browsers. 

This was possible with Jinja autoescaping, and textContent in app.js, this can be tested in test_review_comments_are_escaped

#### Safe image Uploads
The idea is that we check what's actually in the box, not the label that it has. Every image type starts with a known byte pattern. Files also get random names and a 5 MB limit. This helps prevent malicious files disguised as images, overwriting files and huge uploads filling memory. 

This can be found in `app/services/storage.py` and tested in test_fake_image_is_rejected

### Cloud and infrastructure

#### Secrets kept in a safe (Secret Manager)
This allows for passwords and keys to live in a locked safe, handed only to named services at the moment they are needed. They're never in the code, container or GitHub. This stops secrets from leaking through the code repository or a copied container image.

This can be found in `DEPLOYMENT.md`, .dockerignore excludes `.env`

#### Least privilege
The idea is that each service has a keycard that only opens its own doors. For example, the shop can add images but it is unable to delete them. This prevents one compromised part from being able to damage everything else.

This can be found in the service accounts table in DEPLOYMENT.md

#### Keyless deployments
Instead of giving GitHub a copy of a master key, GitHub shows a one-time visitor pass that Google checks with the issuer, and only passes from this repo's main branch are accepted. This stops a leaked key from letting someone deploy to the project.

This can be seen in `.github/workflows/deploy.yml`

#### Private cloud function
The idea is, a staff-only door with an ID scanner. Only the scheduler's signed pass gets through. This stops strangers from triggering reminder emails and promo codes manually.

This can be seen when you try to make a request without a token you get error 403.

### Other hardening

1. The container runs as a normal user, not the root user.
2. All connections are encrypted (HTTPS, and TLS to the databases).
3. The app refuses to start in production with default secrets, like a car that won't start until the seatbelt is on.

### Known Limitations

1. Atlas accepts connections from any IP address, because Cloud Run has no fixed address. The database is still protected by a strong password, encryption and a limited user, and a fixed IP would cost money.
2. The rate limiter counts per server instance. With several instances running, a shared store like Redis would be needed.
3. Development and production share one database.

## Testing 

The project has 102 automated tests with about 95% code coverage. They check normal use (placing an order, adding to the cart, writing a review) as well as attacks and mistakes, such as paying with a fake price, viewing someone else's order, or uploading a disguised file.

The tests never touch the real databases or Google Cloud. Instead they use stand-ins: an in-memory SQLite database instead of Neon, mongomock instead of MongoDB Atlas, and fake versions of the storage bucket and Pub/Sub. This makes them fast, safe to run anywhere, and means no passwords are needed to run them.

GitHub Actions runs the linter (ruff) and every test on each push and pull request, and the live site is only updated if they all pass.

`app/cli.py` is left out of the coverage figure because it is a manual admin tool.

Run the tests with:

    pytest --cov=app

This should give you about 95% code coverage, this is because the uncovered lines connect to the real cloud services, which the tests deliberately replace with fakes.

## Running Locally

You need Python 3.14, plus your own Neon, MongoDB Atlas and Google Cloud details.

```bash
git clone https://github.com/Baamzzz/online-shop.git
cd online-shop
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows version, for Mac or Linux use source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env       # Fill this with your own values
alembic upgrade head       # create the database tables
python -m app.cli init-mongo   # create the MongoDB indexes
python -m app.cli seed     # add sample products
python -m app.cli make-admin you@example.com
uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000. The API documentation is at http://127.0.0.1:8000/docs.

## Deployment

The app runs on Google Cloud Run as a Docker container. Every merge to `main` is tested, built and deployed automatically by GitHub Actions, using keyless sign-in to Google Cloud.

See [DEPLOYMENT.md](DEPLOYMENT.md) for every setup step, command and setting, and for how to roll back to an earlier version.

## How the brief is met

| Requirement | How it's met | Where |
| --- | --- | --- |
| SQL database | Neon Postgres: users, products, orders, promo codes; migrations, constraints, transactions | `app/models`, `alembic`, `app/services/orders.py` |
| NoSQL database | MongoDB Atlas: carts, reviews, events, recommendations | `app/services/cart.py`, `reviews.py`, `events.py`, `recommendations.py` |
| Unstructured data | Product images in Cloud Storage | `app/services/storage.py` |
| Own REST APIs | Versioned `/api/v1` endpoints, documented at `/docs` | `app/api/v1` |
| Existing cloud APIs | Google OAuth, Cloud Storage, Pub/Sub, Secret Manager | `app/core/oauth.py`, `app/services/storage.py`, `app/services/notifications.py` |
| Cloud functions | Order confirmation email; hourly abandoned-cart reminders | `functions/` |
| Cloud security | See the Security section | `app/core`, `DEPLOYMENT.md` |
| Deployment | Docker on Cloud Run, auto-deployed by GitHub Actions | `Dockerfile`, `.github/workflows`, `DEPLOYMENT.md` |
| Front End | Shop, product, cart, checkout, orders and admin pages | `app/templates`, `app/web` |
| Code Quality | Docstrings, type hints, ruff, 102 tests, CI, feature branches and pull requests | `tests/`, `.github/workflows/ci.yml` |

## Future Improvements

1. An alert in Cloud Monitoring when failed logins suddenly spike.
2. Multi-factor authentication for admin accounts.
3. A dedicated service account for the order email function.
4. A real email service such as SendGrid.
5. A web application firewall (Cloud Armor) in front of Cloud Run.

## Screenshots

![Shop home page](docs/screenshots/home.png)
![Product page with reviews and recommendations](docs/screenshots/product.png)
![Cart with a promo code applied](docs/screenshots/cart.png)
![My orders](docs/screenshots/orders.png)
![Admin dashboard](docs/screenshots/admin.png)
![Admin dashboard (continued)](docs/screenshots/admin2.png)