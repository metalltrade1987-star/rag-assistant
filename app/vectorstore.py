"""Векторное хранилище: Chroma (локальный файл, по умолчанию) или Qdrant (сервер).

Оба бэкенда дают одинаковый интерфейс: add() и search().
Переключение — переменной окружения VECTOR_DB.
"""
import hashlib
from pathlib import Path

from .config import settings


def _chunk_id(source: str, index: int) -> str:
    return hashlib.sha1(f"{source}#{index}".encode()).hexdigest()[:16]


class ChromaStore:
    def __init__(self, collection: str = "documents"):
        import chromadb
        Path(settings.chroma_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=settings.chroma_dir)
        self._col = self._client.get_or_create_collection(
            name=collection, metadata={"hnsw:space": "cosine"}
        )

    def add(self, ids: list[str], texts: list[str], embeddings: list[list[float]],
            metadatas: list[dict]) -> None:
        self._col.upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)

    def search(self, query_embedding: list[float], top_k: int) -> list[dict]:
        res = self._col.query(query_embeddings=[query_embedding], n_results=top_k)
        out = []
        for i, doc in enumerate(res["documents"][0]):
            out.append({
                "text": doc,
                "score": 1 - res["distances"][0][i],   # cosine distance -> similarity
                "metadata": res["metadatas"][0][i],
            })
        return out

    def count(self) -> int:
        return self._col.count()

    def list_sources(self) -> list[str]:
        res = self._col.get(include=["metadatas"])
        return [str(md["source"]) for md in res["metadatas"] if md and md.get("source")]

    def all_docs(self) -> list[dict]:
        """Все чанки индекса — для BM25-переранжирования по всему корпусу."""
        res = self._col.get(include=["documents", "metadatas"])
        return [{"text": d, "metadata": m or {}}
                for d, m in zip(res["documents"], res["metadatas"])]


class QdrantStore:
    def __init__(self, dim: int):
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams
        self._client = QdrantClient(url=settings.qdrant_url)
        name = settings.qdrant_collection
        if not self._client.collection_exists(name):
            self._client.create_collection(
                collection_name=name,
                vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
            )

    def add(self, ids: list[str], texts: list[str], embeddings: list[list[float]],
            metadatas: list[dict]) -> None:
        from qdrant_client.models import PointStruct
        points = [
            PointStruct(id=_qdrant_id(i), vector=emb, payload={"text": t, **(m or {})})
            for i, t, emb, m in zip(ids, texts, embeddings, metadatas)
        ]
        self._client.upsert(collection_name=settings.qdrant_collection, points=points)

    def search(self, query_embedding: list[float], top_k: int) -> list[dict]:
        hits = self._client.search(
            collection_name=settings.qdrant_collection,
            query_vector=query_embedding, limit=top_k, with_payload=True,
        )
        return [{"text": h.payload.get("text", ""), "score": h.score,
                 "metadata": {k: v for k, v in h.payload.items() if k != "text"}} for h in hits]

    def count(self) -> int:
        from qdrant_client.models import CountRequest
        return self._client.count(collection_name=settings.qdrant_collection).count

    def list_sources(self) -> list[str]:
        out, offset = [], None
        while True:
            points, offset = self._client.scroll(
                collection_name=settings.qdrant_collection, limit=100,
                offset=offset, with_payload=["source"],
            )
            out.extend(str(p.payload["source"]) for p in points if p.payload and p.payload.get("source"))
            if offset is None:
                break
        return out

    def all_docs(self) -> list[dict]:
        """Все чанки индекса — для BM25-переранжирования по всему корпусу."""
        out, offset = [], None
        while True:
            points, offset = self._client.scroll(
                collection_name=settings.qdrant_collection, limit=200,
                offset=offset, with_payload=True,
            )
            out.extend([{"text": p.payload.get("text", ""),
                         "metadata": {k: v for k, v in p.payload.items() if k != "text"}}
                        for p in points])
            if offset is None:
                break
        return out


def _qdrant_id(hex_id: str) -> int:
    # Qdrant требует целочисленные id (или uuid); хэшируем в int64
    return int(hex_id[:15], 16)


def get_store(dim: int):
    if settings.vector_db == "qdrant":
        return QdrantStore(dim)
    return ChromaStore()