import uuid

from tests.conftest import make_persona, register_and_login


class TestPersonaCRUD:
    def test_create_list_get(self, client):
        register_and_login(client)
        p = make_persona(client, "Grandpa Joe")
        listed = client.get("/api/v1/personas").json()
        assert [x["id"] for x in listed] == [p["id"]]
        got = client.get(f"/api/v1/personas/{p['id']}").json()
        assert got["name"] == "Grandpa Joe"

    def test_patch_updates_only_sent_fields(self, client):
        register_and_login(client)
        p = make_persona(client)
        r = client.patch(
            f"/api/v1/personas/{p['id']}", json={"voice_profile": "Dry wit."}
        )
        assert r.status_code == 200
        assert r.json()["voice_profile"] == "Dry wit."
        assert r.json()["name"] == p["name"]  # untouched

    def test_delete_removes_persona_and_vectors(self, client, clean_state):
        register_and_login(client)
        p = make_persona(client)
        client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": "I believe hard work matters.", "title": "t"},
        )
        assert len(clean_state.qdrant.points) > 0
        assert client.delete(f"/api/v1/personas/{p['id']}").status_code == 204
        assert clean_state.qdrant.points == []
        assert client.get(f"/api/v1/personas/{p['id']}").status_code == 404

    def test_nonexistent_persona_404(self, client):
        register_and_login(client)
        assert client.get(f"/api/v1/personas/{uuid.uuid4()}").status_code == 404

    def test_malformed_persona_id_422_not_500(self, client):
        register_and_login(client)
        assert client.get("/api/v1/personas/not-a-uuid").status_code == 422


class TestIsolation:
    def test_user_b_cannot_see_or_touch_user_a_persona(self, client):
        register_and_login(client)
        p = make_persona(client, "Private Grandma")

        client.cookies.clear()
        register_and_login(client)  # user B

        pid = p["id"]
        assert client.get(f"/api/v1/personas/{pid}").status_code == 404
        assert client.patch(f"/api/v1/personas/{pid}", json={"name": "hax"}).status_code == 404
        assert client.delete(f"/api/v1/personas/{pid}").status_code == 404
        assert client.get(f"/api/v1/personas/{pid}/documents").status_code == 404
        r = client.post(
            f"/api/v1/personas/{pid}/chat", json={"message": "hi", "history": []}
        )
        assert r.status_code == 404

    def test_unauthenticated_persona_access_401(self, client):
        r = client.get("/api/v1/personas")
        assert r.status_code == 401
