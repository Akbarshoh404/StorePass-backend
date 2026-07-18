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
- **Passlib (bcrypt)** for password hashing
- Cookie-based sessions (`SessionMiddleware`) for auth — **no JWT**
- **qrcode** for generating QR code images on the fly

## Setup

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env` (or just export the variables) if you need to
change the defaults:

| Variable          | Default                                  | Purpose                                                              |
| ------------------ | ------------------------------------------ | --------------------------------------------------------------------- |
| `FRONTEND_ORIGINS` | `http://localhost:5173`                  | Comma-separated origins allowed to call the API with cookies (CORS). |
| `SESSION_SECRET`   | `storepass-demo-secret-key-change-me`    | Key used to sign the session cookie.                                 |

`config.DEFAULT_CASHBACK_RATE` (1%) is only the rate a new shop starts with —
each shop sets its own actual rate (`Shop.cashback_rate`), editable by the
admin at any time via `PATCH /admin/shops/{id}`.

## Run

```bash
uvicorn main:app --reload
```

The API serves on `http://127.0.0.1:8000`. On first run it creates
`storepass.db` and seeds demo accounts, printed to the console every time the
server starts:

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
Starlette's `SessionMiddleware` storing `{kind: "user"|"shop", id}`. Fine for
a local demo where frontend and backend both run on `localhost`, not
hardened for production (fixed default secret, no cookie rotation, no CSRF
protection beyond same-site cookies).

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
bodies (plain HTML forms or `URLSearchParams` both work).

| Method | Path                        | Auth      | Description                                                         |
| ------ | ----------------------------- | ----------- | ----------------------------------------------------------------------- |
| POST   | `/auth/register`             | —         | Customer self-registration. Logs in on success.                     |
| POST   | `/auth/login`                 | —         | Checks `User` then `Shop` tables by contact.                        |
| POST   | `/auth/logout`                | any       | Clear the session.                                                  |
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

## Project layout

```
backend/
  main.py             FastAPI app, CORS/session middleware, seeding + credential printout
  config.py           DEFAULT_CASHBACK_RATE, env-driven CORS origins / session secret
  database.py         SQLAlchemy engine/session
  models.py            User, Shop, Wallet, Transaction, Review
  security.py          Principal (User | Shop), session helpers, role guards
  serializers.py        shared response shaping (principal_out, shop_out, transaction_out, review_out)
  routers/
    auth.py             register / login / logout
    admin.py             shop CRUD, platform-wide visibility, review moderation
    shops.py             public directory, shop detail, shop reviews
    transactions.py       create / claim / mine / shop-mine / QR image
    reviews.py            submit a review
    wallets.py             /wallets/mine
    users.py               /users/me
```
