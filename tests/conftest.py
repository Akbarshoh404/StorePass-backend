import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from database import Base, get_db
from main import app
from rate_limit import limiter
from security import hash_password


@pytest.fixture()
def session_factory(tmp_path):
    """A fresh SQLite file per test — isolated from the real storepass.db,
    schema built directly from models (tests don't go through Alembic)."""
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield factory
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture()
def client(session_factory):
    limiter.reset()
    # Deliberately not used as a context manager — that would trigger
    # @app.on_event("startup") (seed_demo_data), which writes to the real
    # storepass.db via database.SessionLocal, not this test's session_factory.
    yield TestClient(app)
    limiter.reset()


@pytest.fixture()
def shop(session_factory):
    db = session_factory()
    shop = models.Shop(
        name="Test Shop",
        category="Test",
        contact="shop@test.com",
        hashed_password=hash_password("shop-password"),
        cashback_rate=0.05,
    )
    db.add(shop)
    db.commit()
    db.refresh(shop)
    db.close()
    return shop


@pytest.fixture()
def admin(session_factory):
    db = session_factory()
    admin = models.User(
        name="Test Admin",
        contact="admin@test.com",
        hashed_password=hash_password("admin-password"),
        role=models.UserRole.admin,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    db.close()
    return admin


def register_customer(client, contact="customer@test.com", password="customer-password", name="Test Customer"):
    resp = client.post("/auth/register", data={"name": name, "contact": contact, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()
