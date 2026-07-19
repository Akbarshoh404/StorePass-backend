from tests.conftest import register_customer


def _login_admin(client, admin):
    resp = client.post("/auth/login", data={"contact": admin.contact, "password": "admin-password"})
    assert resp.status_code == 200


def test_non_admin_cannot_access_admin_routes(client):
    register_customer(client)
    resp = client.get("/admin/shops")
    assert resp.status_code == 403


def test_admin_create_shop(client, admin):
    _login_admin(client, admin)
    resp = client.post(
        "/admin/shops",
        data={
            "name": "New Shop",
            "category": "Books",
            "contact": "newshop@test.com",
            "password": "newshop-password",
            "cashback_rate": 0.03,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "New Shop"
    assert data["total_transactions"] == 0
    assert data["average_rating"] is None


def test_admin_list_shops_reflects_stats(client, admin, shop):
    _login_admin(client, admin)
    client.post("/auth/logout")
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    client.post("/reviews", data={"transaction_id": txn["id"], "rating": 5})
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.get("/admin/shops")
    assert resp.status_code == 200
    shops = {s["id"]: s for s in resp.json()}
    assert shops[shop.id]["total_transactions"] == 1
    assert shops[shop.id]["total_cashback_issued"] == 5.0
    assert shops[shop.id]["average_rating"] == 5.0


def test_admin_deactivate_shop(client, admin, shop):
    _login_admin(client, admin)
    resp = client.patch(f"/admin/shops/{shop.id}", data={"is_active": False})
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False

    client.post("/auth/logout")
    resp = client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    assert resp.status_code == 403


def test_admin_list_customers(client, admin):
    _login_admin(client, admin)
    client.post("/auth/logout")
    register_customer(client)
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.get("/admin/customers")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["contact"] == "customer@test.com"
    assert resp.json()[0]["wallet_count"] == 0


def test_admin_transactions_filter_by_shop(client, admin, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    client.post("/transactions/create", data={"amount": 100})
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.get(f"/admin/transactions?shop_id={shop.id}")
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    resp = client.get("/admin/transactions?shop_id=999999")
    assert resp.status_code == 200
    assert resp.json() == []


def test_admin_delete_review(client, admin, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    review = client.post("/reviews", data={"transaction_id": txn["id"], "rating": 3}).json()
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.delete(f"/admin/reviews/{review['id']}")
    assert resp.status_code == 200

    resp = client.get("/admin/reviews")
    assert resp.json() == []


def test_pagination_limit_is_honored(client, admin):
    _login_admin(client, admin)
    for i in range(3):
        client.post(
            "/admin/shops",
            data={
                "name": f"Shop {i}",
                "category": "Test",
                "contact": f"shop{i}@test.com",
                "password": "shop-password",
                "cashback_rate": 0.01,
            },
        )

    resp = client.get("/admin/shops?limit=2")
    assert resp.status_code == 200
    assert len(resp.json()) == 2

    resp = client.get("/admin/shops?limit=2&skip=2")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
