from tests.conftest import register_customer


def test_register_creates_customer_and_logs_in(client):
    data = register_customer(client)
    assert data["role"] == "customer"
    assert data["contact"] == "customer@test.com"

    # session cookie was set — /users/me works without logging in again
    resp = client.get("/users/me")
    assert resp.status_code == 200
    assert resp.json()["contact"] == "customer@test.com"


def test_register_duplicate_contact_rejected(client):
    register_customer(client)
    resp = client.post(
        "/auth/register",
        data={"name": "Someone Else", "contact": "customer@test.com", "password": "another-password"},
    )
    assert resp.status_code == 400


def test_login_wrong_password_rejected(client):
    register_customer(client)
    client.post("/auth/logout")
    resp = client.post("/auth/login", data={"contact": "customer@test.com", "password": "wrong"})
    assert resp.status_code == 401


def test_login_unknown_contact_rejected(client):
    resp = client.post("/auth/login", data={"contact": "nobody@test.com", "password": "whatever"})
    assert resp.status_code == 401


def test_shop_login_blocked_when_deactivated(client, shop, session_factory):
    db = session_factory()
    db.query(type(shop)).filter_by(id=shop.id).update({"is_active": False})
    db.commit()
    db.close()

    resp = client.post("/auth/login", data={"contact": shop.contact, "password": "shop-password"})
    assert resp.status_code == 403


def test_login_rate_limited_after_five_attempts_per_minute(client):
    for _ in range(5):
        resp = client.post("/auth/login", data={"contact": "nobody@test.com", "password": "wrong"})
        assert resp.status_code == 401

    resp = client.post("/auth/login", data={"contact": "nobody@test.com", "password": "wrong"})
    assert resp.status_code == 429


def test_logout_clears_session(client):
    register_customer(client)
    resp = client.post("/auth/logout")
    assert resp.status_code == 200

    resp = client.get("/users/me")
    assert resp.status_code == 401


def test_forgot_password_same_response_for_unknown_contact(client):
    """No user enumeration — response is identical whether or not the contact exists."""
    register_customer(client)

    known = client.post("/auth/forgot-password", data={"contact": "customer@test.com"})
    unknown = client.post("/auth/forgot-password", data={"contact": "nobody@test.com"})

    assert known.status_code == 200
    assert unknown.status_code == 200
    assert known.json() == unknown.json()


def test_reset_password_with_invalid_token_rejected(client):
    resp = client.post("/auth/reset-password", data={"token": "not-a-real-token", "password": "newpassword123"})
    assert resp.status_code == 400


def test_google_signin_creates_new_customer(client, monkeypatch):
    monkeypatch.setattr(
        "routers.auth.verify_google_id_token",
        lambda token: {"email": "newgoogle@test.com", "name": "New Googler"},
    )
    resp = client.post("/auth/google", data={"id_token": "fake-token"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["contact"] == "newgoogle@test.com"
    assert data["name"] == "New Googler"
    assert data["role"] == "customer"
    # random, unknown password under the hood — flagged so the UI can prompt
    # the user to set a real one rather than claiming the account is protected
    assert data["has_password"] is False

    # session cookie was set, same as password login
    resp = client.get("/users/me")
    assert resp.status_code == 200
    assert resp.json()["contact"] == "newgoogle@test.com"


def test_google_signin_logs_into_existing_account(client, monkeypatch):
    register_customer(client, contact="existing@test.com", name="Existing Person")
    client.post("/auth/logout")

    monkeypatch.setattr(
        "routers.auth.verify_google_id_token",
        lambda token: {"email": "existing@test.com", "name": "Different Name From Google"},
    )
    resp = client.post("/auth/google", data={"id_token": "fake-token"})
    assert resp.status_code == 200
    # matched the existing row by email — didn't overwrite the stored name
    assert resp.json()["name"] == "Existing Person"


def test_google_signin_rejects_shop_contact(client, shop, monkeypatch):
    monkeypatch.setattr(
        "routers.auth.verify_google_id_token",
        lambda token: {"email": shop.contact, "name": "Shop Person"},
    )
    resp = client.post("/auth/google", data={"id_token": "fake-token"})
    assert resp.status_code == 400


def test_google_signin_invalid_token_rejected(client, monkeypatch):
    def _raise(token):
        raise ValueError("bad token")

    monkeypatch.setattr("routers.auth.verify_google_id_token", _raise)
    resp = client.post("/auth/google", data={"id_token": "garbage"})
    assert resp.status_code == 401


def test_google_signin_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(
        "routers.auth.verify_google_id_token",
        lambda token: {"email": "ratelimited@test.com", "name": "Someone"},
    )
    for _ in range(10):
        client.post("/auth/google", data={"id_token": "fake-token"})
    resp = client.post("/auth/google", data={"id_token": "fake-token"})
    assert resp.status_code == 429


def test_reset_password_end_to_end(client, session_factory, capsys):
    register_customer(client)
    client.post("/auth/forgot-password", data={"contact": "customer@test.com"})

    # Demo-only delivery: the token is printed to the console instead of emailed.
    captured = capsys.readouterr()
    token = [line for line in captured.out.splitlines() if "token=" in line][0].split("token=")[1].split(" ")[0]

    resp = client.post("/auth/reset-password", data={"token": token, "password": "brand-new-password"})
    assert resp.status_code == 200

    # old password no longer works, new one does
    client.post("/auth/logout")
    resp = client.post("/auth/login", data={"contact": "customer@test.com", "password": "customer-password"})
    assert resp.status_code == 401
    resp = client.post("/auth/login", data={"contact": "customer@test.com", "password": "brand-new-password"})
    assert resp.status_code == 200

    # token is single-use
    resp = client.post("/auth/reset-password", data={"token": token, "password": "yet-another-password"})
    assert resp.status_code == 400


def test_set_password_requires_current_password_when_already_set(client):
    register_customer(client)
    resp = client.put("/users/me", data={"password": "a-new-password"})
    assert resp.status_code == 400

    resp = client.put(
        "/users/me", data={"password": "a-new-password", "current_password": "wrong-password"}
    )
    assert resp.status_code == 400

    resp = client.put(
        "/users/me", data={"password": "a-new-password", "current_password": "customer-password"}
    )
    assert resp.status_code == 200
    assert resp.json()["has_password"] is True


def test_set_password_without_current_password_when_google_only(client, monkeypatch):
    monkeypatch.setattr(
        "routers.auth.verify_google_id_token",
        lambda token: {"email": "passwordless@test.com", "name": "No Password Yet"},
    )
    resp = client.post("/auth/google", data={"id_token": "fake-token"})
    assert resp.json()["has_password"] is False

    # no current_password needed — there's no real one to prove knowledge of
    resp = client.put("/users/me", data={"password": "brand-new-password"})
    assert resp.status_code == 200
    assert resp.json()["has_password"] is True

    client.post("/auth/logout")
    resp = client.post(
        "/auth/login", data={"contact": "passwordless@test.com", "password": "brand-new-password"}
    )
    assert resp.status_code == 200
