from tests.conftest import register_customer


def _login_shop(client, shop):
    resp = client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    assert resp.status_code == 200


def test_only_shop_can_create_transaction(client):
    register_customer(client)
    resp = client.post("/transactions/create", data={"amount": 50})
    assert resp.status_code == 403


def test_create_transaction_computes_cashback_from_shop_rate(client, shop):
    _login_shop(client, shop)
    resp = client.post("/transactions/create", data={"amount": 100})
    assert resp.status_code == 200
    data = resp.json()
    assert data["amount"] == 100
    assert data["cashback_amount"] == 5.0  # 100 * 0.05
    assert data["status"] == "pending"
    assert "qr_token" in data


def test_create_transaction_rejects_non_positive_amount(client, shop):
    _login_shop(client, shop)
    resp = client.post("/transactions/create", data={"amount": 0})
    assert resp.status_code == 400


def test_customer_can_claim_pending_transaction(client, shop):
    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    resp = client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    assert resp.status_code == 200
    claim = resp.json()
    assert claim["shop_name"] == shop.name
    assert claim["wallet_balance"] == 5.0


def test_claiming_twice_fails(client, shop):
    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    resp = client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    assert resp.status_code == 400


def test_claiming_unknown_token_404s(client):
    register_customer(client)
    resp = client.post("/transactions/claim", data={"qr_token": "does-not-exist"})
    assert resp.status_code == 404


def test_only_customer_can_claim(client, shop):
    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()

    # still logged in as shop, not customer
    resp = client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    assert resp.status_code == 403


def test_second_claim_adds_to_existing_wallet_balance(client, shop):
    _login_shop(client, shop)
    txn1 = client.post("/transactions/create", data={"amount": 100}).json()
    txn2 = client.post("/transactions/create", data={"amount": 200}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn1["qr_token"]})
    resp = client.post("/transactions/claim", data={"qr_token": txn2["qr_token"]})
    assert resp.json()["wallet_balance"] == 15.0  # 5.0 + 10.0


def test_my_transactions_scoped_to_customer(client, shop):
    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})

    resp = client.get("/transactions/mine")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["shop_name"] == shop.name


def test_shop_mine_shows_pending_and_claimed(client, shop):
    _login_shop(client, shop)
    client.post("/transactions/create", data={"amount": 100})
    resp = client.get("/transactions/shop-mine")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["status"] == "pending"


def test_redeem_deducts_from_wallet_balance(client, shop):
    _login_shop(client, shop)
    earn_txn = client.post("/transactions/create", data={"amount": 100}).json()  # +5.0 cashback
    client.post("/auth/logout")

    register_customer(client)
    claim = client.post("/transactions/claim", data={"qr_token": earn_txn["qr_token"]}).json()
    assert claim["wallet_balance"] == 5.0
    client.post("/auth/logout")

    _login_shop(client, shop)
    redeem_txn = client.post("/transactions/redeem", data={"amount": 2}).json()
    assert redeem_txn["kind"] == "redeem"
    client.post("/auth/logout")

    client.post("/auth/login", data={"contact": "customer@test.com", "password": "customer-password"})
    resp = client.post("/transactions/claim", data={"qr_token": redeem_txn["qr_token"]})
    assert resp.status_code == 200
    assert resp.json()["wallet_balance"] == 3.0


def test_redeem_rejected_when_balance_insufficient(client, shop):
    _login_shop(client, shop)
    redeem_txn = client.post("/transactions/redeem", data={"amount": 50}).json()
    client.post("/auth/logout")

    register_customer(client)
    resp = client.post("/transactions/claim", data={"qr_token": redeem_txn["qr_token"]})
    assert resp.status_code == 400


def test_expired_transaction_cannot_be_claimed(client, shop, session_factory):
    import datetime

    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    db = session_factory()
    import models

    row = db.query(models.Transaction).filter(models.Transaction.id == txn["id"]).first()
    row.expires_at = datetime.datetime.utcnow() - datetime.timedelta(minutes=1)
    db.commit()
    db.close()

    register_customer(client)
    resp = client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    assert resp.status_code == 400


def test_shop_can_void_pending_transaction(client, shop):
    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()

    resp = client.post(f"/transactions/{txn['id']}/void")
    assert resp.status_code == 200
    assert resp.json()["status"] == "voided"

    client.post("/auth/logout")
    register_customer(client)
    resp = client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    assert resp.status_code == 400


def test_cannot_void_already_claimed_transaction(client, shop):
    _login_shop(client, shop)
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    client.post("/auth/logout")

    _login_shop(client, shop)
    resp = client.post(f"/transactions/{txn['id']}/void")
    assert resp.status_code == 400


def test_shop_analytics_reflects_claimed_transactions(client, shop):
    _login_shop(client, shop)
    txn1 = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/transactions/create", data={"amount": 50})  # left pending
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn1["qr_token"]})
    client.post("/auth/logout")

    _login_shop(client, shop)
    resp = client.get("/transactions/shop-mine/analytics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["generated_count"] == 2
    assert data["claimed_count"] == 1
    assert data["claim_rate"] == 0.5


def test_shop_export_returns_csv(client, shop):
    _login_shop(client, shop)
    client.post("/transactions/create", data={"amount": 100})
    resp = client.get("/transactions/shop-mine/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "id,kind,amount" in resp.text
