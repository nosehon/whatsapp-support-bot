from fastapi.testclient import TestClient

from app import main


def test_health_does_not_require_shared_secret(monkeypatch):
    monkeypatch.delenv("RAG_SHARED_SECRET", raising=False)
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "configured": False}


def test_query_requires_shared_secret(monkeypatch):
    monkeypatch.setenv("RAG_SHARED_SECRET", "expected-secret")
    client = TestClient(main.app)
    response = client.post(
        "/query",
        json={"request_id": "test-id", "question": "question"},
    )
    assert response.status_code == 401

    response = client.post(
        "/query",
        headers={"X-RAG-Shared-Secret": "wrong-secret"},
        json={"request_id": "test-id", "question": "question"},
    )
    assert response.status_code == 401


def test_query_validates_bounds_and_returns_typed_result(monkeypatch):
    monkeypatch.setenv("RAG_SHARED_SECRET", "expected-secret")
    monkeypatch.setattr(main, "answer_question", lambda *_args: {
        "status": "answered",
        "answer": "Open until 5 PM. [hours.txt]",
        "sources": [{"source": "hours.txt", "page": None}],
    })
    monkeypatch.setattr(main, "_models", lambda: (object(), object()))
    client = TestClient(main.app)
    headers = {"X-RAG-Shared-Secret": "expected-secret"}

    invalid = client.post(
        "/query",
        headers=headers,
        json={"request_id": "test-id", "question": "question", "top_k": 99},
    )
    assert invalid.status_code == 422

    response = client.post(
        "/query",
        headers=headers,
        json={"request_id": "test-id", "question": "question", "history": []},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "answered"
    assert response.json()["sources"] == [{"source": "hours.txt", "page": None}]
