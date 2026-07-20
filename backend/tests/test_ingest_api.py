import uuid

from tests.conftest import make_persona, register_and_login

CORE_TEXT = (
    "I believe integrity matters more than any promotion.\n\n"
    "Had a decent sandwich today, then fixed the fence.\n\n"
    "Looking back, I realize the fence taught me patience."
)


class TestTextIngestion:
    def test_ingest_runs_background_job_and_indexes(self, client, clean_state):
        register_and_login(client)
        p = make_persona(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": CORE_TEXT, "title": "journal-1974",
                  "source_type": "journal", "memory_tier": "auto",
                  "authored_on": "1974-06-01"},
        )
        assert r.status_code == 202
        assert r.json()["document"]["status"] == "indexing"

        # TestClient executes BackgroundTasks before returning control,
        # so by now the document must be indexed.
        docs = client.get(f"/api/v1/personas/{p['id']}/documents").json()
        assert len(docs) == 1
        assert docs[0]["status"] == "indexed"
        assert docs[0]["chunk_count"] == len(clean_state.qdrant.points) > 0

    def test_payload_carries_persona_scope_and_tiers(self, client, clean_state):
        register_and_login(client)
        p = make_persona(client)
        client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": CORE_TEXT, "title": "j", "memory_tier": "auto"},
        )
        payloads = [pt.payload for pt in clean_state.qdrant.points]
        assert all(pl["persona_id"] == p["id"] for pl in payloads)
        tiers = {pl["memory_tier"] for pl in payloads}
        assert "core_value" in tiers  # the belief sentence was promoted

    def test_explicit_tier_overrides_classifier(self, client, clean_state):
        register_and_login(client)
        p = make_persona(client)
        client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": "Sandwich notes.", "title": "j", "memory_tier": "core_value"},
        )
        assert all(
            pt.payload["memory_tier"] == "core_value"
            for pt in clean_state.qdrant.points
        )

    def test_empty_text_422(self, client):
        register_and_login(client)
        p = make_persona(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": "   ", "title": "j"},
        )
        assert r.status_code == 422

    def test_oversize_text_422(self, client):
        register_and_login(client)
        p = make_persona(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": "x" * 20_000, "title": "j"},  # cap is 10k in test env
        )
        assert r.status_code == 422


class TestFileIngestion:
    def test_file_upload_indexes(self, client, clean_state):
        register_and_login(client)
        p = make_persona(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/ingest/file",
            files={"file": ("diary.txt", CORE_TEXT.encode(), "text/plain")},
            data={"source_type": "journal", "memory_tier": "auto"},
        )
        assert r.status_code == 202
        docs = client.get(f"/api/v1/personas/{p['id']}/documents").json()
        assert docs[0]["status"] == "indexed"
        assert docs[0]["filename"] == "diary.txt"

    def test_oversize_file_413(self, client, monkeypatch):
        from app.core.config import settings as live_settings

        monkeypatch.setattr(live_settings, "MAX_UPLOAD_BYTES", 1024)
        register_and_login(client)
        p = make_persona(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/ingest/file",
            files={"file": ("big.txt", b"x" * 4096, "text/plain")},
        )
        assert r.status_code == 413

    def test_binary_garbage_does_not_500(self, client):
        register_and_login(client)
        p = make_persona(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/ingest/file",
            files={"file": ("blob.bin", bytes(range(256)) * 4, "application/octet-stream")},
        )
        assert r.status_code in (202, 422)  # decoded via latin-1 or rejected; never 500


class TestDocumentDeletion:
    def test_delete_document_removes_vectors(self, client, clean_state):
        register_and_login(client)
        p = make_persona(client)
        client.post(
            f"/api/v1/personas/{p['id']}/ingest/text",
            json={"text": CORE_TEXT, "title": "j"},
        )
        doc_id = client.get(f"/api/v1/personas/{p['id']}/documents").json()[0]["id"]
        assert len(clean_state.qdrant.points) > 0
        r = client.delete(f"/api/v1/personas/{p['id']}/documents/{doc_id}")
        assert r.status_code == 204
        assert clean_state.qdrant.points == []

    def test_malformed_document_id_422_not_500(self, client):
        register_and_login(client)
        p = make_persona(client)
        r = client.delete(f"/api/v1/personas/{p['id']}/documents/not-a-uuid")
        assert r.status_code == 422

    def test_unknown_document_404(self, client):
        register_and_login(client)
        p = make_persona(client)
        r = client.delete(f"/api/v1/personas/{p['id']}/documents/{uuid.uuid4()}")
        assert r.status_code == 404
