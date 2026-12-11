"""FastAPI-сервис RAG-ассистента + раздача веб-интерфейса.

Запуск:
    uvicorn app.main:app --reload
Открой в браузере:  http://localhost:8000  — там интерфейс.
Swagger API:        http://localhost:8000/docs
"""
import json
import shutil
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import public_status, reload_settings, save_user_settings, settings
from .loaders import SUPPORTED
from .pipeline import RAGPipeline

app = FastAPI(
    title="RAG Assistant",
    description="Ассистент, отвечающий на вопросы по вашей базе документов (RAG: поиск + генерация). "
                "Подключается к любому OpenAI-совместимому API.",
    version="0.2.0",
    docs_url=None,  # свой /docs ниже — со Swagger UI из локальных файлов, без CDN
)

_pipeline: RAGPipeline | None = None
WEB_DIR = Path(__file__).resolve().parents[1] / "web"


def get_pipeline() -> RAGPipeline:
    """Ленивая инициализация: тяжёлые модели грузятся при первом использовании."""
    global _pipeline
    if _pipeline is None:
        _pipeline = RAGPipeline()
    return _pipeline


def reset_pipeline() -> None:
    global _pipeline
    _pipeline = None


# ----------------------------- модели запросов -----------------------------

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000, description="Вопрос пользователя")
    top_k: int | None = Field(default=None, ge=1, le=20, description="Сколько фрагментов контекста искать")


class SettingsRequest(BaseModel):
    llm_base_url: str | None = Field(default=None, description="Base URL OpenAI-совместимого API")
    llm_model: str | None = None
    llm_api_key: str | None = Field(default=None, description="API-ключ (хранится только локально)")
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    top_k: int | None = Field(default=None, ge=1, le=20)


# ----------------------------- статус и настройки -----------------------------

@app.get("/health")
def health():
    try:
        chunks = get_pipeline().indexed_chunks()
    except Exception:
        chunks = -1
    return {"status": "ok", "indexed_chunks": chunks}


@app.get("/api/status")
def api_status():
    """Публичный статус для интерфейса — без секретов."""
    out = public_status()
    try:
        out["indexed_chunks"] = get_pipeline().indexed_chunks()
    except Exception:
        out["indexed_chunks"] = -1
    try:
        out["documents"] = get_pipeline().list_documents()
    except Exception:
        out["documents"] = []
    return out


@app.get("/api/settings")
def api_get_settings():
    return public_status()


@app.post("/api/settings")
def api_save_settings(req: SettingsRequest):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="Не передано ни одного поля")
    try:
        save_user_settings(updates)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить настройки: {e}")
    reset_pipeline()  # пересоздать пайплайн с новыми настройками
    return public_status()


@app.post("/api/settings/test")
def api_test_settings():
    """Проверить соединение с LLM (быстрый ping)."""
    try:
        ok, reply, ms = get_pipeline().llm.ping()
    except Exception as e:
        ok, reply, ms = False, str(e)[:300], 0.0
    return {"ok": ok, "reply": reply, "latency_ms": round(ms)}


# ----------------------------- вопросы и ответы: ask / ask-stream -----------------------------

@app.post("/ask")
def ask(req: AskRequest):
    try:
        result = get_pipeline().ask(req.question, req.top_k)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Ошибка генерации: {e}")
    return result.to_dict()


@app.post("/ask/stream")
def ask_stream(req: AskRequest):
    """Стриминг ответа: NDJSON-строки {type: sources|token|done|error}."""

    def event(obj: dict) -> str:
        return json.dumps(obj, ensure_ascii=False) + "\n"

    def generate():
        try:
            pipe = get_pipeline()
            top_k = req.top_k or settings.top_k
            q_emb = pipe.embeddings.embed_query(req.question)
            hits = pipe.store.search(q_emb, top_k)
            contexts = [h["text"] for h in hits]
            sources = [{"source": h["metadata"].get("source", "?"),
                        "chunk": h["metadata"].get("chunk"),
                        "score": round(h["score"], 3),
                        "preview": h["text"][:280]} for h in hits]
            yield event({"type": "sources", "sources": sources})
            if not contexts:
                yield event({"type": "token", "text": "В базе пока нет документов. Загрузите их во вкладке «Документы»."})
                yield event({"type": "done"})
                return
            for piece in pipe.llm.answer_stream(req.question, contexts):
                yield event({"type": "token", "text": piece})
            yield event({"type": "done"})
        except Exception as e:
            yield event({"type": "error", "text": f"Ошибка: {e}"})

    return StreamingResponse(generate(), media_type="application/x-ndjson")


# ----------------------------- документы -----------------------------

@app.post("/upload")
async def upload(files: list[UploadFile] = File(..., description=f"Документы: {', '.join(sorted(SUPPORTED))}")):
    dest = Path(settings.data_dir)
    dest.mkdir(parents=True, exist_ok=True)
    pipe = get_pipeline()
    saved, chunks_total, errors = [], 0, []

    for f in files:
        name = Path(f.filename or "doc").name          # защита от path traversal
        target = dest / name
        n = 2                                           # уникальное имя при коллизиях
        while target.exists():
            target = dest / f"{target.stem}_{n}{target.suffix}"
            n += 1
        try:
            with target.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            added = pipe.ingest_file(target)
            saved.append(target.name)
            chunks_total += added
        except Exception as e:
            errors.append(f"{f.filename}: {e}")

    return {"saved": saved, "chunks_added": chunks_total,
            "indexed_chunks": pipe.indexed_chunks(), "errors": errors}


@app.get("/api/documents")
def api_documents():
    try:
        return {"documents": get_pipeline().list_documents()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ----------------------------- Swagger (офлайн) -----------------------------
# Ассеты лежат в web/vendor — /docs работает даже без доступа к CDN.
@app.get("/docs", include_in_schema=False)
async def swagger_ui():
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="RAG Assistant — API",
        swagger_js_url="/vendor/swagger-ui-bundle.js",
        swagger_css_url="/vendor/swagger-ui.css",
    )


# ----------------------------- веб-интерфейс -----------------------------
# Статика монтируется последней: у API-роутов приоритет.
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")