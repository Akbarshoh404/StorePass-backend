from tests.conftest import register_customer


def _earn_and_claim(client, shop, amount=100):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": amount}).json()
    client.post("/auth/logout")

    register_customer(client)
    claim = client.post("/transactions/claim", data={"qr_token": txn["qr_token"]}).json()
    return claim["transaction_id"]


def test_review_requires_claimed_transaction(client, shop):
    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    txn = client.post("/transactions/create", data={"amount": 100}).json()
    client.post("/auth/logout")

    register_customer(client)
    # never claimed — customer_id is still null, so it isn't "this customer's"
    # transaction yet and 404s before the claimed-status check ever runs.
    resp = client.post("/reviews", data={"transaction_id": txn["id"], "rating": 5})
    assert resp.status_code == 404


def test_submit_review_on_claimed_transaction(client, shop):
    txn_id = _earn_and_claim(client, shop)
    resp = client.post("/reviews", data={"transaction_id": txn_id, "rating": 4, "comment": "Pretty good"})
    assert resp.status_code == 200
    review = resp.json()
    assert review["rating"] == 4
    assert review["comment"] == "Pretty good"


def test_rating_out_of_range_rejected(client, shop):
    txn_id = _earn_and_claim(client, shop)
    resp = client.post("/reviews", data={"transaction_id": txn_id, "rating": 6})
    assert resp.status_code == 400


def test_cannot_review_same_transaction_twice(client, shop):
    txn_id = _earn_and_claim(client, shop)
    client.post("/reviews", data={"transaction_id": txn_id, "rating": 5})
    resp = client.post("/reviews", data={"transaction_id": txn_id, "rating": 1})
    assert resp.status_code == 400


def test_cannot_review_someone_elses_transaction(client, shop):
    txn_id = _earn_and_claim(client, shop)
    client.post("/auth/logout")
    register_customer(client, contact="other@test.com", name="Other Customer")

    resp = client.post("/reviews", data={"transaction_id": txn_id, "rating": 5})
    assert resp.status_code == 404


def test_shop_reviews_endpoint_is_public(client, shop):
    txn_id = _earn_and_claim(client, shop)
    client.post("/reviews", data={"transaction_id": txn_id, "rating": 5, "comment": "Great!"})
    client.post("/auth/logout")

    resp = client.get(f"/shops/{shop.id}/reviews")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["comment"] == "Great!"


def test_shop_can_reply_to_its_own_review(client, shop):
    txn_id = _earn_and_claim(client, shop)
    review = client.post("/reviews", data={"transaction_id": txn_id, "rating": 5, "comment": "Great!"}).json()
    client.post("/auth/logout")

    client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    resp = client.post(f"/reviews/{review['id']}/reply", data={"reply": "Thanks for visiting!"})
    assert resp.status_code == 200
    assert resp.json()["shop_reply"] == "Thanks for visiting!"
    assert resp.json()["shop_reply_at"] is not None


def test_shop_cannot_reply_to_another_shops_review(client, shop, session_factory):
    import models
    from security import hash_password

    db = session_factory()
    other_shop = models.Shop(
        name="Other Shop",
        category="Test",
        contact="other-shop@test.com",
        hashed_password=hash_password("other-password"),
        cashback_rate=0.02,
    )
    db.add(other_shop)
    db.commit()
    db.refresh(other_shop)
    db.close()

    txn_id = _earn_and_claim(client, shop)
    review = client.post("/reviews", data={"transaction_id": txn_id, "rating": 5}).json()
    client.post("/auth/logout")

    client.post("/auth/login", data={"contact": other_shop.contact, "password": "other-password"})
    resp = client.post(f"/reviews/{review['id']}/reply", data={"reply": "Not mine"})
    assert resp.status_code == 404
