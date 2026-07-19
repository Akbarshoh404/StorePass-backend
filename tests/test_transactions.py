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
