"""Test harness.

Environment is pinned BEFORE any app import (get_settings is lru_cached):
SQLite file DB, test secret, tight auth rate limit. Heavy externals
(Qdrant, fastembed, the LLM) are replaced with in-memory fakes that honor
the exact interfaces the services call.
"""
import os
import pathlib
import tempfile
import uuid as _uuid

# Portable temp path: a hardcoded "/tmp/..." resolves to C:\tmp on Windows,
# which does not exist on a fresh checkout, so the whole suite errored out
# before collecting. as_uri() also handles the drive-letter/slash differences
# SQLite's URL form requires.
_TEST_DB = pathlib.Path(tempfile.gettempdir()) / "aegis_test.db"

os.environ["ENV"] = "test"
os.environ["SECRET_KEY"] = "f" * 64
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["RATE_LIMIT_AUTH"] = "5/minute"
os.environ["RATE_LIMIT_CHAT"] = "50/minute"
os.environ["RATE_LIMIT_INGEST"] = "50/minute"
os.environ["MAX_TEXT_CHARS"] = "10000"
# The suite performs ~170 bcrypt operations; at the production cost of 12 that
# alone is minutes of CPU. 4 is bcrypt's minimum and keeps the algorithm (and
# therefore every hash/verify/72-byte code path) identical. Production is
# pinned to >= 12 by the fail-closed validator in core/config.py.
os.environ["BCRYPT_ROUNDS"] = "4"

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.limiter import limiter  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import chat as chat_service  # noqa: E402
from app.services import vector_store  # noqa: E402


# ---------------------------------------------------------------- fakes
class FakeEmbedder:
    DIM = 8

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)

    def _vec(self, text):
        # Deterministic pseudo-embedding; content-sensitive but stable.
        seed = sum(ord(c) for c in text[:64]) or 1
        return [((seed * (i + 3)) % 97) / 97.0 for i in range(self.DIM)]


class FakeQdrant:
    """Stores points in memory; supports the subset of the client API
    the services use: upsert, query_points, delete (by Filter)."""

    def __init__(self):
        self.points: list = []

    # -- helpers
    @staticmethod
    def _filter_conditions(qfilter):
        conds = []
        for cond in qfilter.must or []:
            conds.append((cond.key, cond.match.value))
        return conds

    def _matches(self, payload, qfilter):
        return all(payload.get(k) == v for k, v in self._filter_conditions(qfilter))

    # -- client surface
    def upsert(self, collection_name, points, wait=False):
        self.points.extend(points)

    def query_points(self, collection_name, query, limit, query_filter, with_payload):
        matched = [p for p in self.points if self._matches(p.payload, query_filter)]
        out = [
            SimpleNamespace(score=0.99 - 0.01 * i, payload=p.payload)
            for i, p in enumerate(matched[:limit])
        ]
        return SimpleNamespace(points=out)

    def delete(self, collection_name, points_selector, wait=False):
        self.points = [
            p for p in self.points if not self._matches(p.payload, points_selector)
        ]

    def collection_exists(self, name):
        return True

    def get_collection(self, name):
        return SimpleNamespace(
            payload_schema={"persona_id": {}, "document_id": {}, "memory_tier": {}}
        )


class FakeLLM:
    def __init__(self, chunks=("Hello ", "from ", "the archive.")):
        self._chunks = chunks
        self.last_messages: list | None = None

    async def astream(self, messages):
        # Expose the prompt on the instance for assertions (instance capture:
        # conftest can be imported under two module names by pytest, so
        # class-attribute capture is not reliable).
        self.last_messages = list(messages)
        for c in self._chunks:
            yield SimpleNamespace(content=c)


# ---------------------------------------------------------------- fixtures
@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """Fresh schema, fresh fakes, fresh rate-limit buckets per test."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    limiter.reset()

    fq = FakeQdrant()
    fe = FakeEmbedder()
    fl = FakeLLM()
    monkeypatch.setattr(vector_store, "get_qdrant", lambda: fq)
    monkeypatch.setattr(vector_store, "get_embedder", lambda: fe)
    monkeypatch.setattr(chat_service, "get_llm", lambda: fl)

    yield SimpleNamespace(qdrant=fq, embedder=fe, llm=fl)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- helpers
def unique_email() -> str:
    return f"user-{_uuid.uuid4().hex[:10]}@example.com"


def register_and_login(client, password="correct horse battery") -> dict:
    email = unique_email()
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Test User"},
    )
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/v1/auth/login", data={"username": email, "password": password}
    )
    assert r.status_code == 200, r.text
    return {"email": email, "password": password, "token": r.json()["access_token"]}


def make_persona(client, name="Arthur") -> dict:
    r = client.post(
        "/api/v1/personas",
        json={
            "name": name,
            "relationship_to_owner": "grandfather",
            "birth_year": 1950,
            "biography": "A carpenter who kept fifty years of journals.",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()
