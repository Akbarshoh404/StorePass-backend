from tests.conftest import register_customer


def test_my_wallets_empty_for_new_customer(client):
    register_customer(client)
    resp = client.get("/wallets/mine")
    assert resp.status_code == 200
    assert resp.json() == []


def test_my_wallets_shows_balance_after_claim(client, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})

    resp = client.get("/wallets/mine")
    assert resp.status_code == 200
    wallets = resp.json()
    assert len(wallets) == 1
    assert wallets[0]["shop_id"] == shop.id
    assert wallets[0]["shop_name"] == shop.name
    assert wallets[0]["balance"] == 5.0


def test_my_wallets_requires_customer_role(client, shop):
    resp = client.get("/wallets/mine")
    assert resp.status_code == 401

    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    resp = client.get("/wallets/mine")
    assert resp.status_code == 403
