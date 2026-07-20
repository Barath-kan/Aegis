import json

from tests.conftest import make_persona, register_and_login

SEED_TEXT = (
    "I believe honest work is the only wealth that lasts.\n\n"
    "Had soup for lunch and mended the gate."
)


def parse_sse(body: str) -> list[tuple[str, str]]:
    events = []
    for frame in body.split("\n\n"):
        event, data = "message", ""
        for line in frame.split("\n"):
            if line.startswith("event: "):
                event = line[7:].strip()
            elif line.startswith("data: "):
                data += line[6:]
        if data:
            events.append((event, data))
    return events


def seed(client):
    p = make_persona(client)
    client.post(
        f"/api/v1/personas/{p['id']}/ingest/text",
        json={"text": SEED_TEXT, "title": "journal", "authored_on": "1980-01-01"},
    )
    return p


class TestChatStream:
    def test_event_order_and_content(self, client):
        register_and_login(client)
        p = seed(client)

        with client.stream(
            "POST",
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "What did you value most?", "history": []},
        ) as r:
            assert r.status_code == 200
            assert r.headers["content-type"].startswith("text/event-stream")
            body = "".join(r.iter_text())

        events = parse_sse(body)
        kinds = [k for k, _ in events]
        assert kinds[0] == "sources"
        assert kinds[-1] == "done"
        assert all(k == "token" for k in kinds[1:-1]) and kinds.count("token") == 3

        sources = json.loads(events[0][1])
        assert len(sources) > 0
        assert {"memory_tier", "semantic_score", "final_score"} <= set(sources[0])

        text = "".join(json.loads(d)["t"] for k, d in events if k == "token")
        assert text == "Hello from the archive."

    def test_prompt_contains_persona_and_weighted_memories(self, client, clean_state):
        register_and_login(client)
        p = seed(client)
        with client.stream(
            "POST",
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "What matters?", "history": []},
        ) as r:
            "".join(r.iter_text())

        system = clean_state.llm.last_messages[0].content
        assert p["name"] in system
        assert "CORE VALUE" in system  # the belief chunk made it into context
        assert "<<<MEMORY" in system  # injection delimiters present

    def test_history_is_forwarded(self, client, clean_state):
        register_and_login(client)
        p = seed(client)
        history = [
            {"role": "user", "content": "Earlier question"},
            {"role": "assistant", "content": "Earlier answer"},
        ]
        with client.stream(
            "POST",
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "Follow-up", "history": history},
        ) as r:
            "".join(r.iter_text())
        contents = [m.content for m in clean_state.llm.last_messages]
        assert "Earlier question" in contents and "Earlier answer" in contents

    def test_unauthenticated_401(self, client):
        p_id = "00000000-0000-0000-0000-000000000000"
        r = client.post(f"/api/v1/personas/{p_id}/chat", json={"message": "hi"})
        assert r.status_code == 401

    def test_oversize_message_422(self, client):
        register_and_login(client)
        p = seed(client)
        r = client.post(
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "x" * 5000, "history": []},
        )
        assert r.status_code == 422

    def test_oversize_history_422(self, client):
        register_and_login(client)
        p = seed(client)
        history = [{"role": "user", "content": "x"}] * 41
        r = client.post(
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "hi", "history": history},
        )
        assert r.status_code == 422

    def test_llm_failure_streams_error_event(self, client, monkeypatch):
        from app.services import chat as chat_service

        class ExplodingLLM:
            async def astream(self, messages):
                raise RuntimeError("ollama unreachable")
                yield  # pragma: no cover

        monkeypatch.setattr(chat_service, "get_llm", lambda: ExplodingLLM())
        register_and_login(client)
        p = seed(client)
        with client.stream(
            "POST",
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "hi", "history": []},
        ) as r:
            body = "".join(r.iter_text())
        kinds = [k for k, _ in parse_sse(body)]
        assert "error" in kinds and "done" not in kinds

    def test_llm_failure_does_not_leak_internals(self, client, monkeypatch):
        """Raw exception text can carry base URLs, model names, and library
        internals — the client must get a generic message instead."""
        from app.services import chat as chat_service

        secret = "http://internal-ollama:11434 model=llama3.1:8b TRACE"

        class LeakyLLM:
            async def astream(self, messages):
                raise RuntimeError(secret)
                yield  # pragma: no cover

        monkeypatch.setattr(chat_service, "get_llm", lambda: LeakyLLM())
        register_and_login(client)
        p = seed(client)
        with client.stream(
            "POST",
            f"/api/v1/personas/{p['id']}/chat",
            json={"message": "hi", "history": []},
        ) as r:
            body = "".join(r.iter_text())

        assert secret not in body
        assert "internal-ollama" not in body and "llama3.1" not in body
        detail = next(json.loads(d)["detail"] for k, d in parse_sse(body) if k == "error")
        assert detail == "The persona is temporarily unavailable."
