"""Настройки приложения.

Приоритет: storage/settings.json (меняется через веб-интерфейс) > .env > значения по умолчанию.

ВАЖНО про приватность: API-ключи хранятся только в storage/settings.json на твоей машине.
Эта папка в .gitignore — в публичный репозиторий ключи не попадают.
"""
import json
import os
from dataclasses import dataclass, fields
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Файл пользовательских настроек (создаётся через веб-интерфейс)
SETTINGS_FILE = Path(os.getenv("RAG_SETTINGS_FILE", "./storage/settings.json"))

# Ключи, которые разрешено менять через интерфейс/файл
USER_KEYS = {
    "llm_base_url", "llm_api_key", "llm_model", "llm_temperature",
    "top_k", "embedding_provider", "vector_db",
}


@dataclass
class Settings:
    # LLM (OpenAI-совместимый API)
    llm_base_url: str = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
    llm_api_key: str = os.getenv("LLM_API_KEY", "ollama")
    llm_model: str = os.getenv("LLM_MODEL", "llama3.1:8b")
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))
    # Путь к CA-бандлу с корневым сертификатом провайдера.
    # Нужен, например, для GigaChat: его сертификат подписан "Russian Trusted Root CA",
    # которого нет в стандартном бандле Python (certifi).
    llm_ca_bundle: str = os.getenv("LLM_CA_BUNDLE", "")
    # Отдельный шлюз выдачи OAuth-токенов GigaChat (API v2, form-urlencoded).
    # Пусто -> берётся <LLM_BASE_URL>/oauth.
    llm_oauth_url: str = os.getenv("LLM_OAUTH_URL", "")

    # Эмбеддинги
    embedding_provider: str = os.getenv("EMBEDDING_PROVIDER", "local")  # local | openai
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-base")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")

    # Векторная БД
    vector_db: str = os.getenv("VECTOR_DB", "chroma")  # chroma | qdrant
    chroma_dir: str = os.getenv("CHROMA_DIR", "./storage/chroma")
    qdrant_url: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "documents")

    # RAG-параметры
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "800"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "150"))
    top_k: int = int(os.getenv("TOP_K", "8"))
    data_dir: str = os.getenv("DATA_DIR", "./data/docs")


def _read_user_file() -> dict:
    """Прочитать storage/settings.json (если есть). Битый файл игнорируем."""
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if k in USER_KEYS}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def _apply_user_overrides(s: Settings) -> None:
    for k, v in _read_user_file().items():
        setattr(s, k, v)


settings = Settings()
_apply_user_overrides(settings)


def reload_settings() -> Settings:
    """Перечитать настройки НА МЕСТЕ (ссылки на объект у других модулей остаются валидны)."""
    fresh = Settings()
    _apply_user_overrides(fresh)
    for f in fields(settings):
        setattr(settings, f.name, getattr(fresh, f.name))
    return settings


def save_user_settings(updates: dict) -> dict:
    """Сохранить изменения из веб-интерфейса в storage/settings.json и применить их."""
    current = _read_user_file()
    for k, v in updates.items():
        if k in USER_KEYS and v is not None and v != "":
            current[k] = v
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return reload_settings().__dict__


def public_status() -> dict:
    """Статус для интерфейса — БЕЗ секретов (только факт наличия ключа)."""
    return {
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model,
        "llm_api_key_set": bool(settings.llm_api_key and settings.llm_api_key.lower() not in ("", "ollama", "empty")),
        "llm_temperature": settings.llm_temperature,
        "top_k": settings.top_k,
        "embedding_provider": settings.embedding_provider,
        "vector_db": settings.vector_db,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
    }