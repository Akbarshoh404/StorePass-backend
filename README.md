# StorePass — Backend

FastAPI JSON API for **StorePass**, a multi-shop cashback and loyalty
platform. Independent shops sign up (added by the platform admin), generate
QR codes at checkout, and customers earn cashback into a **separate wallet
per shop** by scanning them — plus a quick star rating + optional comment
after every visit.

This is a demo/MVP: no real payments, no redeeming/spending the cashback
balance (earn-only), no individual staff logins under a shop (a shop is one
shared account — see the note in [`models.py`](models.py)).

## Tech stack

- **FastAPI** + **Uvicorn**
- **SQLite**, via **SQLAlchemy** ORM — stored as a local file, `storepass.db`
- **Alembic** for schema migrations
- **Passlib (bcrypt)** for password hashing
- Cookie-based sessions (`SessionMiddleware`) for auth — **no JWT**
- **slowapi** for login/register/reset rate limiting
- **google-auth** to verify Firebase "Sign in with Google" ID tokens server-side
- **qrcode** for generating QR code images on the fly
- **pytest** + **httpx** for the test suite

## Setup

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt        # runtime deps
pip install -r requirements-dev.txt    # + pytest/httpx, for running tests

alembic upgrade head                   # creates/updates storepass.db's schema
```

`alembic upgrade head` is required before the first run on a fresh checkout —
schema is Alembic-managed now, not `Base.metadata.create_all()`. Safe to
re-run any time; it's a no-op once you're already at `head`.

## Configuration

Real values live in `backend/.env` (gitignored, never committed). This is a
single-owner project, not a template — there's no `.env.example` to copy;
just edit `.env` directly:

| Variable            | Default                                  | Purpose                                                                          |
| -------------------- | ------------------------------------------ | ----------------------------------------------------------------------------------- |
| `FRONTEND_ORIGINS`  | `http://localhost:5173`                  | Comma-separated origins allowed to call the API with cookies (CORS).             |
| `SESSION_SECRET`    | `storepass-demo-secret-key-change-me`    | Key used to sign the session cookie. **Required** (startup fails) when `DEBUG=false`. |
| `DEBUG`             | `true`                                    | Gates the fallback `SESSION_SECRET` and the cookie's default `Secure` flag.       |
| `SECURE_COOKIES`    | `not DEBUG`                              | Force the session cookie's `Secure` flag on/off explicitly.                       |
| `FIREBASE_PROJECT_ID` | `storepass-e4a43`                       | Firebase project whose ID tokens `/auth/google` accepts.                          |

`config.DEFAULT_CASHBACK_RATE` (1%) is only the rate a new shop starts with —
each shop sets its own actual rate (`Shop.cashback_rate`), editable by the
admin at any time via `PATCH /admin/shops/{id}`.

## Run

```bash
uvicorn main:app --reload
```

The API serves on `http://127.0.0.1:8000`. On first run it seeds demo
accounts (tables must already exist — see `alembic upgrade head` above),
printed to the console every time the server starts:

| Role     | Contact                    | Password       | Notes                        |
| -------- | ---------------------------- | -------------- | ----------------------------- |
| Admin    | `admin@storepass.demo`      | `admin123`     | Full platform visibility      |
| Shop     | `shop1@storepass.demo`      | `shop123`      | Northside Sneakers, 2% rate   |
| Shop     | `shop2@storepass.demo`      | `shop123`      | Cedar & Co. Clothing, 1% rate |
| Customer | `customer@storepass.demo`   | `customer123`  | —                             |

## Roles and auth model (demo-only)

Three roles: **admin** (platform owner, seeded — not self-registered),
**customer** (self-registers via `POST /auth/register`), and **shop** (a
business account created only by the admin — `POST /admin/shops`, with a
name/contact/temporary password the admin sets).

Admin and customer are both rows in the `User` table (distinguished by
`role`). A shop is **not** a `User` row — it's a separate `Shop` table with
its own `contact`/`hashed_password`, since it's a business account rather
than a person. `POST /auth/login` checks both tables by `contact` and logs
in as whichever matches. See `security.Principal` — a logged-in identity is
either a `User` or a `Shop`, normalized into one shape by
`serializers.principal_out()` so the frontend can treat "the current
identity" uniformly regardless of which table it came from.

There's no JWT. Login/register set a signed, `httpOnly` session cookie via
Starlette's `SessionMiddleware` storing `{kind: "user"|"shop", id}`.
`security.set_session_principal()` clears any prior session content before
setting the new principal — since this is a stateless signed cookie (no
server-side session store), that's the equivalent of session-ID rotation,
closing the session-fixation gap. `SESSION_SECRET` is required (startup
fails otherwise) once `DEBUG=false`, and the cookie's `Secure` flag follows
the same switch — see [Configuration](#configuration).

### Sign in with Google

`POST /auth/google` accepts a Firebase Authentication ID token (`id_token`
form field) instead of a password. `google_auth.verify_google_id_token()`
checks the token's signature, expiry, and audience against Google's public
certs directly — **no Firebase Admin SDK / service-account key needed**.
The verified email finds-or-creates a `customer` row in the same `users`
table password login uses, then sets the same session cookie. An email
matching an existing **shop's** contact is rejected (shops are
admin-provisioned, not self-service) rather than silently logged in.

### Forgot / reset password

`POST /auth/forgot-password` (contact) always returns the same generic
response whether or not the contact matches an account — a differing
response would let callers enumerate registered phone numbers/emails. No
email/SMS provider is configured, so on a match the reset token is **printed
to the console**, the same demo-only pattern as the seeded credentials.
`POST /auth/reset-password` (token, password) consumes it — single-use,
30-minute expiry (`routers/auth.py#RESET_TOKEN_TTL`).

### Rate limiting

`slowapi` throttles by client IP: 5/minute on `/auth/login`, 10/minute on
`/auth/register`, `/auth/google`, and `/auth/reset-password`,
5/minute on `/auth/forgot-password`. A limit hit returns `429`.

## Data model

- **User** — `id, name, contact, hashed_password, role (admin/customer), created_at`
- **Shop** — `id, name, category, contact, hashed_password, description, cashback_rate, is_active, created_at`
- **Wallet** — one row per `(customer_id, shop_id)` pair, created lazily on
  first claim at that shop. `balance` is specific to that shop — there is no
  platform-wide balance.
- **Transaction** — `id, shop_id, customer_id (nullable until claimed), amount, cashback_amount, qr_token, status (pending/claimed), created_at, claimed_at`
- **Review** — `id, shop_id, customer_id, transaction_id (unique — one review per visit), rating (1-5), comment, created_at`

## API endpoints

All `POST`/`PATCH`/`PUT` endpoints accept `application/x-www-form-urlencoded`
bodies (plain HTML forms or `URLSearchParams` both work). Every `GET` list
endpoint accepts `?skip=&limit=` (default `limit=100`, capped at 200) —
non-breaking pagination; omit both to get the first page at the default size.

| Method | Path                        | Auth      | Description                                                         |
| ------ | ----------------------------- | ----------- | ----------------------------------------------------------------------- |
| POST   | `/auth/register`             | —         | Customer self-registration. Logs in on success.                     |
| POST   | `/auth/login`                 | —         | Checks `User` then `Shop` tables by contact.                        |
| POST   | `/auth/google`                 | —         | `id_token` (Firebase) → find-or-create customer, logs in.           |
| POST   | `/auth/logout`                | any       | Clear the session.                                                  |
| POST   | `/auth/forgot-password`       | —         | `contact` → issues a reset token (printed to console; see below).   |
| POST   | `/auth/reset-password`        | —         | `token, password` → sets a new password, single-use.                 |
| GET    | `/users/me`                    | any       | Current identity (admin, customer, or shop), normalized shape.      |
| PUT    | `/users/me`                    | any       | Update display name and/or password (min 6 chars).                  |
| GET    | `/shops`                       | —         | Directory of active shops. Includes `wallet_balance` per shop if a customer is logged in. |
| GET    | `/shops/{id}`                  | —         | Shop detail + rating. Includes `wallet_balance` and `my_transactions` if a customer is logged in. |
| GET    | `/shops/{id}/reviews`          | —         | Public review list for a shop.                                      |
| POST   | `/transactions/create`        | shop      | `amount` → pending transaction at cashback rate for that shop.      |
| GET    | `/transactions/qr/{token}`    | —         | PNG QR code image encoding the token.                               |
| POST   | `/transactions/claim`         | customer  | `qr_token` → credits the shop-specific wallet (creating it if new). |
| GET    | `/transactions/mine`          | customer  | The customer's claimed transactions, across all shops.              |
| GET    | `/transactions/shop-mine`     | shop      | The shop's own transactions.                                        |
| POST   | `/reviews`                     | customer  | `transaction_id, rating, comment` — must be the customer's own claimed, unreviewed transaction. |
| GET    | `/wallets/mine`                | customer  | All of the customer's non-zero wallets, one row per shop.            |
| POST   | `/admin/shops`                | admin     | Create a shop (name, category, contact, password, description, cashback_rate). |
| PATCH  | `/admin/shops/{id}`           | admin     | Edit any shop field, including `is_active` (deactivate/reactivate). |
| GET    | `/admin/shops`                | admin     | All shops + per-shop stats (transactions, cashback issued, rating). |
| GET    | `/admin/customers`             | admin     | All customers + total balance and wallet count across shops.        |
| GET    | `/admin/transactions`          | admin     | All transactions platform-wide; `?shop_id=` to filter.               |
| GET    | `/admin/reviews`                | admin     | All reviews platform-wide; `?shop_id=` to filter.                    |
| DELETE | `/admin/reviews/{id}`          | admin     | Remove a review (moderation).                                       |

Role checks are enforced via `security.require_role("admin"|"customer"|"shop")`
on every endpoint above marked with a role — a customer hitting a shop- or
admin-only route gets a 403, and a shop only ever sees its own transactions
(queries are always scoped by the session's own `shop.id`).

## Testing

```bash
pip install -r requirements-dev.txt
pytest
```

42 tests across `tests/` cover auth (register/login/logout, Google sign-in,
rate limiting, forgot/reset password), transactions (create/claim/double-claim),
reviews, wallets, and the admin endpoints (including the aggregate-query
rewrites below). Each test gets its own throwaway SQLite file
(`tests/conftest.py`) — nothing touches the real `storepass.db`.

## Migrations

Schema changes go through Alembic now, not `Base.metadata.create_all()`:

```bash
# after changing models.py
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

Always read the autogenerated migration before running it — SQLite's
`ALTER TABLE` support is limited, so some changes need a manual
batch-migration (`with op.batch_alter_table(...)`).

## Performance notes

Every admin/shop list endpoint (`/admin/shops`, `/admin/customers`,
`/admin/transactions`, `/admin/reviews`, `/shops`, `/wallets/mine`) used to
run 2-3 extra queries **per row** via lazy-loaded relationships — an N+1
pattern that's fine at demo scale and falls over at real scale. They're now
either grouped aggregate queries (one query covering the whole page,
results merged in Python by ID) or `joinedload()` where a single related
row is needed. `Wallet`/`Transaction`/`Review`'s foreign key columns
(`customer_id`, `shop_id`) are indexed for the same reason.

## Deploying — full tutorial (Neon + Vercel, $0)

**Neon** hosts the Postgres database, **Vercel** hosts the API as a Python
serverless function (`api/index.py` re-exports the FastAPI `app`;
`vercel.json` routes every path to it). Everything involving an
account/login is yours to do — I can't create accounts or log into web
consoles for you — but once you're logged into the `vercel` CLI, I can run
the deploy commands for you instead of you typing them.

One real tradeoff of serverless: `slowapi`'s rate limiting (see
[Rate limiting](#rate-limiting)) stores counters in memory. On Vercel, each
invocation can land on a different, short-lived instance, so the limiter
resets far more often than "5 per minute" implies — it still helps, but
don't treat it as a hard guarantee the way it is when running as a single
long-lived process (e.g. `uvicorn --reload` locally).

### Part 1 — Database (Neon)

1. Go to [neon.tech](https://neon.tech), sign up (free), create a project.
2. On the project dashboard, click **Connect** (or "Connection Details").
   There's a **Role** dropdown — make sure it's set to the default owner
   role (usually named like `neondb_owner`), **not** `authenticator`.
   Neon projects with "Data API"/RLS features enabled also show an
   `authenticator` role in that same dropdown — that role is scoped for
   REST/RLS access only and **cannot** `CREATE TABLE`, so migrations fail
   with `permission denied for schema public` if you copy that one by
   mistake. The owner-role string looks like:
   ```
   postgresql://neondb_owner:<password>@<host>/<dbname>?sslmode=require&channel_binding=require
   ```
3. Put that string in `backend/.env` (already gitignored — never commit it):
   ```
   DATABASE_URL=postgresql://neondb_owner:...
   ```
4. Create the schema:
   ```bash
   pip install -r requirements-dev.txt   # if you haven't already — pulls in psycopg2-binary, python-dotenv
   alembic upgrade head
   ```
   This should finish silently. If it 400s/permission-denies again, you
   still have the wrong role selected — go back to step 2.
5. Sanity check:
   ```bash
   uvicorn main:app --reload
   ```
   Should boot cleanly and print the seeded demo accounts. If it doesn't,
   the migration in step 4 didn't actually complete against this database.

### Part 2 — Backend compute (Vercel)

1. **Install the CLI** and log in (free account):
   ```bash
   npm install -g vercel
   vercel login
   ```
2. **From `backend/`, link the project**:
   ```bash
   cd backend
   vercel link
   ```
   Follow the prompts (new project, pick a name/scope).
3. **Set environment variables** — never commit these; `vercel env add`
   stores them encrypted per-environment (do this for `production`, and
   again for `preview`/`development` if you want those to work too):
   ```bash
   vercel env add DATABASE_URL production
   vercel env add SESSION_SECRET production
   vercel env add FRONTEND_ORIGINS production
   vercel env add DEBUG production        # value: false
   vercel env add FIREBASE_PROJECT_ID production
   vercel env add FIREBASE_SERVICE_ACCOUNT_JSON production   # if Firebase user sync is enabled — see below
   ```
   `FRONTEND_ORIGINS` is whatever origin(s) will call this API with
   cookies — your deployed frontend's URL. Use the **same** Neon connection
   string from Part 1.
4. **Deploy**:
   ```bash
   vercel deploy --prod
   ```
5. Point clients at the deployed API: the frontend's `VITE_API_URL` and the
   mobile app's Server settings both need to change from `localhost` to
   the printed `https://your-project.vercel.app` URL.

`DEBUG=false` is what makes `SESSION_SECRET` required (startup fails
without it) and turns on the cookie's `Secure` flag, both of which only
make sense once you're actually serving over HTTPS (which Vercel provides
automatically).

### Costs

Neon's and Vercel's free tiers both exist as of this writing, but
pricing/free allowances change over time on every hosting platform — double
check current terms on each site before relying on this staying $0
indefinitely.

## Project layout

```
backend/
  main.py             FastAPI app, CORS/session/rate-limit middleware, seeding + credential printout
  config.py           DEFAULT_CASHBACK_RATE, DEBUG, env-driven CORS/session-secret/cookie/Firebase settings
  database.py         SQLAlchemy engine/session
  models.py            User, Shop, Wallet, Transaction, Review, PasswordResetToken
  security.py          Principal (User | Shop), session helpers, role guards
  serializers.py        shared response shaping (principal_out, shop_out, transaction_out, review_out)
  rate_limit.py          shared slowapi Limiter instance
  google_auth.py         Firebase ID token verification (no service-account key needed)
  alembic/                migrations (env.py wired to models.py's metadata + database.DATABASE_URL)
  tests/                  pytest suite, one throwaway SQLite db per test
  routers/
    auth.py             register / login / google / logout / forgot-password / reset-password
    admin.py             shop CRUD, platform-wide visibility, review moderation
    shops.py             public directory, shop detail, shop reviews
    transactions.py       create / claim / mine / shop-mine / QR image
    reviews.py            submit a review
    wallets.py             /wallets/mine
    users.py               /users/me
```
