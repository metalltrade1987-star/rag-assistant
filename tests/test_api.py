"""Тесты API без реальных LLM/эмбеддингов (всё мокается).

Запуск: pytest tests/test_api.py -v
"""
import pytest
from unittest.mock import MagicMock

# Если зависимости ещё не установлены — тесты пропускаются, а не падают
pytest.importorskip("fastapi")
pytest.importorskip("openai")

from app.main import app
from app.pipeline import AskResult
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    """Подменяем пайплайн на мок, чтобы не грузить модели."""
    mock_pipe = MagicMock()
    mock_pipe.ask.return_value = AskResult(
        answer="Ответ по документам [1]",
        sources=[{"source": "doc.txt", "chunk": 0, "score": 0.91}],
    )
    mock_pipe.indexed_chunks.return_value = 42
    mock_pipe.list_documents.return_value = [{"source": "doc.txt", "chunks": 3}]

    import app.main as m
    monkeypatch.setattr(m, "_pipeline", mock_pipe)
    monkeypatch.setattr(m, "get_pipeline", lambda: mock_pipe)
    return TestClient(app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["indexed_chunks"] == 42


def test_ask(client):
    r = client.post("/ask", json={"question": "О чём документ?"})
    assert r.status_code == 200
    data = r.json()
    assert "Ответ" in data["answer"]
    assert data["sources"][0]["source"] == "doc.txt"


def test_status(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    data = r.json()
    assert data["indexed_chunks"] == 42
    assert data["documents"] == [{"source": "doc.txt", "chunks": 3}]
    assert "llm_api_key" not in data   # никаких секретов в статусе


def test_settings_roundtrip(client, tmp_path, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "SETTINGS_FILE", tmp_path / "settings.json")

    r = client.post("/api/settings", json={"llm_model": "my-model", "top_k": 3})
    assert r.status_code == 200
    assert r.json()["llm_model"] == "my-model"

    r = client.get("/api/settings")
    assert r.json()["top_k"] == 3
    assert "llm_api_key" not in r.json()


def test_ask_validation(client):
    r = client.post("/ask", json={"question": ""})              # пустой вопрос — ошибка валидации
    assert r.status_code == 422
    r = client.post("/ask", json={"question": "ок", "top_k": 999})  # top_k за лимитом
    assert r.status_code == 422