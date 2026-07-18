from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

import models
from config import FRONTEND_ORIGINS, SESSION_SECRET
from database import Base, SessionLocal, engine
from routers import admin, auth, reviews, shops, transactions, users, wallets
from security import hash_password

Base.metadata.create_all(bind=engine)

app = FastAPI(title="StorePass API")

# Demo-only: fixed secret + cookie sessions instead of JWT. Not production practice —
# fine for a local demo where backend and frontend run on localhost.
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET)

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(shops.router)
app.include_router(transactions.router)
app.include_router(reviews.router)
app.include_router(wallets.router)
app.include_router(users.router)

ADMIN_CONTACT = "admin@storepass.demo"
ADMIN_PASSWORD = "admin123"

SEED_SHOPS = [
    {
        "name": "Northside Sneakers",
        "category": "Sneakers",
        "contact": "shop1@storepass.demo",
        "password": "shop123",
        "description": "Curated sneaker drops and classics, new and consigned.",
        "cashback_rate": 0.02,
    },
    {
        "name": "Cedar & Co. Clothing",
        "category": "Clothing",
        "contact": "shop2@storepass.demo",
        "password": "shop123",
        "description": "Everyday essentials with a focus on natural fabrics.",
        "cashback_rate": 0.01,
    },
]

CUSTOMER_CONTACT = "customer@storepass.demo"
CUSTOMER_PASSWORD = "customer123"


def seed_demo_data():
    db: Session = SessionLocal()
    try:
        if db.query(models.User).count() == 0:
            db.add(
                models.User(
                    name="Platform Admin",
                    contact=ADMIN_CONTACT,
                    hashed_password=hash_password(ADMIN_PASSWORD),
                    role=models.UserRole.admin,
                )
            )
            db.add(
                models.User(
                    name="Demo Customer",
                    contact=CUSTOMER_CONTACT,
                    hashed_password=hash_password(CUSTOMER_PASSWORD),
                    role=models.UserRole.customer,
                )
            )
            db.commit()

        if db.query(models.Shop).count() == 0:
            for shop_data in SEED_SHOPS:
                db.add(
                    models.Shop(
                        name=shop_data["name"],
                        category=shop_data["category"],
                        contact=shop_data["contact"],
                        hashed_password=hash_password(shop_data["password"]),
                        description=shop_data["description"],
                        cashback_rate=shop_data["cashback_rate"],
                    )
                )
            db.commit()
    finally:
        db.close()

    lines = ["", "=" * 56, "StorePass demo accounts", "=" * 56, f"  Admin     {ADMIN_CONTACT} / {ADMIN_PASSWORD}"]
    for shop_data in SEED_SHOPS:
        lines.append(f"  Shop      {shop_data['contact']} / {shop_data['password']}  ({shop_data['name']})")
    lines.append(f"  Customer  {CUSTOMER_CONTACT} / {CUSTOMER_PASSWORD}")
    lines.append("=" * 56 + "\n")
    # flush explicitly — plain print() is block-buffered when stdout isn't a
    # TTY (e.g. redirected to a file or piped through a process manager), so
    # without this the credentials can be invisible until the process exits.
    print("\n".join(lines), flush=True)


@app.on_event("startup")
def on_startup():
    seed_demo_data()
