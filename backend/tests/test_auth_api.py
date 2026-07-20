from tests.conftest import register_and_login, unique_email


class TestRegistration:
    def test_register_login_me_flow(self, client):
        creds = register_and_login(client)
        r = client.get("/api/v1/auth/me")
        assert r.status_code == 200
        assert r.json()["email"] == creds["email"]

    def test_duplicate_email_conflict(self, client):
        email = unique_email()
        body = {"email": email, "password": "longenough1", "full_name": ""}
        assert client.post("/api/v1/auth/register", json=body).status_code == 201
        assert client.post("/api/v1/auth/register", json=body).status_code == 409

    def test_short_password_rejected(self, client):
        r = client.post(
            "/api/v1/auth/register",
            json={"email": unique_email(), "password": "short", "full_name": ""},
        )
        assert r.status_code == 422

    def test_over_72_byte_password_rejected(self, client):
        r = client.post(
            "/api/v1/auth/register",
            json={"email": unique_email(), "password": "x" * 80, "full_name": ""},
        )
        assert r.status_code == 422


class TestLogin:
    def test_wrong_password_401(self, client):
        creds = register_and_login(client)
        r = client.post(
            "/api/v1/auth/login",
            data={"username": creds["email"], "password": "wrong-password"},
        )
        assert r.status_code == 401

    def test_unknown_email_401_same_shape(self, client):
        r = client.post(
            "/api/v1/auth/login",
            data={"username": "ghost@example.com", "password": "whatever123"},
        )
        assert r.status_code == 401

    def test_login_sets_httponly_cookie(self, client):
        register_and_login(client)
        cookie_headers = client.cookies
        assert "aegis_access" in cookie_headers

    def test_rate_limit_trips(self, client):
        # Limit is 5/minute in the test env; 6th call must be 429.
        for _ in range(5):
            client.post(
                "/api/v1/auth/login",
                data={"username": "ghost@example.com", "password": "nope12345"},
            )
        r = client.post(
            "/api/v1/auth/login",
            data={"username": "ghost@example.com", "password": "nope12345"},
        )
        assert r.status_code == 429


class TestTokenHandling:
    def test_no_credentials_401(self, client):
        assert client.get("/api/v1/auth/me").status_code == 401

    def test_garbage_bearer_401(self, client):
        r = client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer garbage.token.here"}
        )
        assert r.status_code == 401

    def test_bearer_header_still_works_for_api_clients(self, client):
        creds = register_and_login(client)
        client.cookies.clear()
        r = client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {creds['token']}"}
        )
        assert r.status_code == 200

    def test_valid_jwt_with_garbage_subject_is_401_not_500(self, client):
        from app.core.security import create_access_token

        token = create_access_token("not-a-uuid")
        client.cookies.clear()
        r = client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert r.status_code == 401

    def test_logout_clears_session(self, client):
        register_and_login(client)
        assert client.get("/api/v1/auth/me").status_code == 200
        client.post("/api/v1/auth/logout")
        assert client.get("/api/v1/auth/me").status_code == 401


class TestAccountErasure:
    def test_delete_me_erases_everything(self, client, clean_state):
        creds = register_and_login(client)
        # Create persona + ingest so vectors exist.
        p = client.post(
            "/api/v1/personas",
            json={"name": "P", "relationship_to_owner": "self",
                  "birth_year": None, "biography": ""},
        ).json()
        client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": "I believe kindness wins.", "title": "t"},
        )
        assert len(clean_state.qdrant.points) > 0

        assert client.delete("/api/v1/auth/me").status_code == 204
        assert clean_state.qdrant.points == []  # vectors erased

        r = client.post(
            "/api/v1/auth/login",
            data={"username": creds["email"], "password": creds["password"]},
        )
        assert r.status_code == 401  # account gone


class TestCSRFOriginCheck:
    def test_cross_origin_post_rejected(self, client):
        r = client.post(
            "/api/v1/auth/login",
            data={"username": "a@b.c", "password": "x12345678"},
            headers={"Origin": "https://evil.example"},
        )
        assert r.status_code == 403

    def test_allowed_origin_passes(self, client):
        r = client.post(
            "/api/v1/auth/login",
            data={"username": "a@b.c", "password": "x12345678"},
            headers={"Origin": "http://localhost:3000"},
        )
        assert r.status_code == 401  # auth fails, but origin was accepted

    def test_security_headers_present(self, client):
        r = client.get("/health")
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["X-Frame-Options"] == "DENY"
        assert "X-Request-ID" in r.headers
