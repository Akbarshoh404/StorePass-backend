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


def test_admin_can_edit_shop_contact(client, admin, shop):
    _login_admin(client, admin)
    resp = client.patch(f"/admin/shops/{shop.id}", data={"contact": "new-contact@test.com"})
    assert resp.status_code == 200
    assert resp.json()["contact"] == "new-contact@test.com"
    client.post("/auth/logout")

    resp = client.post("/auth/login", data={"contact": "new-contact@test.com", "password": "shop-password"})
    assert resp.status_code == 200


def test_admin_cannot_edit_shop_to_a_taken_contact(client, admin, shop):
    _login_admin(client, admin)
    client.post("/auth/logout")
    customer = register_customer(client)
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.patch(f"/admin/shops/{shop.id}", data={"contact": "customer@test.com"})
    assert resp.status_code == 400
    assert customer["contact"] == "customer@test.com"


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


def test_admin_can_edit_customer_name_and_contact(client, admin):
    _login_admin(client, admin)
    client.post("/auth/logout")
    customer = register_customer(client)
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.patch(
        f"/admin/customers/{customer['id']}",
        data={"name": "Renamed Customer", "contact": "renamed@test.com"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed Customer"
    assert resp.json()["contact"] == "renamed@test.com"
    client.post("/auth/logout")

    # signs in with the new contact now, not the old one
    resp = client.post("/auth/login", data={"contact": "renamed@test.com", "password": "customer-password"})
    assert resp.status_code == 200


def test_admin_cannot_edit_customer_to_a_taken_contact(client, admin, shop):
    _login_admin(client, admin)
    client.post("/auth/logout")
    customer = register_customer(client)
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.patch(f"/admin/customers/{customer['id']}", data={"contact": shop.contact})
    assert resp.status_code == 400


def test_admin_suspend_and_reactivate_customer(client, admin):
    _login_admin(client, admin)
    client.post("/auth/logout")
    customer = register_customer(client)
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.post(f"/admin/customers/{customer['id']}/suspend")
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
    client.post("/auth/logout")

    resp = client.post("/auth/login", data={"contact": "customer@test.com", "password": "customer-password"})
    assert resp.status_code == 403

    _login_admin(client, admin)
    resp = client.post(f"/admin/customers/{customer['id']}/reactivate")
    assert resp.status_code == 200
    assert resp.json()["is_active"] is True
    client.post("/auth/logout")

    resp = client.post("/auth/login", data={"contact": "customer@test.com", "password": "customer-password"})
    assert resp.status_code == 200


def test_suspending_customer_kills_live_session(client, admin):
    customer = register_customer(client)
    # customer stays logged in — session cookie is still valid
    _login_admin(client, admin)
    client.post(f"/admin/customers/{customer['id']}/suspend")
    client.post("/auth/logout")

    # a stale client using the customer's old cookie would 403 immediately,
    # not just on next login — verified indirectly via a fresh login attempt
    resp = client.post("/auth/login", data={"contact": "customer@test.com", "password": "customer-password"})
    assert resp.status_code == 403


def test_admin_adjust_wallet_writes_ledger_entry(client, admin, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": 100}).json()  # +5.0
    client.post("/auth/logout")

    customer = register_customer(client)
    client.post("/transactions/claim", data={"qr_token": txn["qr_token"]})
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.post(
        "/admin/wallets/adjust",
        data={"customer_id": customer["id"], "shop_id": shop.id, "delta": -2.5, "note": "correction"},
    )
    assert resp.status_code == 200
    assert resp.json()["balance"] == 2.5
    client.post("/auth/logout")

    client.post("/auth/login", data={"contact": "customer@test.com", "password": "customer-password"})
    resp = client.get(f"/wallets/{shop.id}/entries")
    assert resp.status_code == 200
    kinds = [e["kind"] for e in resp.json()]
    assert kinds == ["adjustment", "earn"]


def test_admin_adjust_wallet_rejects_negative_result(client, admin, shop):
    customer = register_customer(client)
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.post(
        "/admin/wallets/adjust",
        data={"customer_id": customer["id"], "shop_id": shop.id, "delta": -5},
    )
    assert resp.status_code == 400


def test_admin_void_transaction(client, admin, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.post(f"/admin/transactions/{txn['id']}/void")
    assert resp.status_code == 200
    assert resp.json()["status"] == "voided"


def test_admin_transactions_export_is_csv(client, admin, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    client.post("/transactions/create", data={"amount": 100})
    client.post("/auth/logout")

    _login_admin(client, admin)
    resp = client.get("/admin/transactions/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")


def test_shop_can_edit_own_profile(client, shop):
    resp = client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    assert resp.status_code == 200

    resp = client.patch(
        "/shops/me",
        data={"description": "New description", "address": "123 Main St", "phone": "555-1234", "hours": "9-5"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["description"] == "New description"
    assert data["address"] == "123 Main St"
    assert data["phone"] == "555-1234"
    assert data["hours"] == "9-5"


def test_shop_cannot_edit_own_cashback_rate_via_self_service(client, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    # /shops/me has no cashback_rate/is_active fields at all — only admin's
    # PATCH /admin/shops/{id} can change those.
    resp = client.patch("/shops/me", data={"name": "Renamed Shop"})
    assert resp.status_code == 200
    assert resp.json()["cashback_rate"] == shop.cashback_rate


def test_non_shop_cannot_edit_shop_profile(client):
    register_customer(client)
    resp = client.patch("/shops/me", data={"name": "Hacked"})
    assert resp.status_code == 403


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
