"""Оркестрация RAG: индексация документов и ответы на вопросы.

Использование:
    from app.pipeline import RAGPipeline
    pipe = RAGPipeline()
    pipe.ingest_folder("./data/docs")
    result = pipe.ask("О чём мои документы?")
    print(result["answer"], result["sources"])
"""
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .chunking import chunk_text
from .config import settings
from .embeddings import get_embeddings
from .llm import LLMClient
from .loaders import SUPPORTED, load_text
from .vectorstore import _chunk_id, get_store


@dataclass
class AskResult:
    answer: str
    sources: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"answer": self.answer, "sources": self.sources}


class RAGPipeline:
    def __init__(self):
        self.embeddings = get_embeddings()
        self.store = get_store(self.embeddings.dim)
        self.llm = LLMClient()

    # ---------- индексация ----------
    def ingest_file(self, path: str | Path) -> int:
        """Проиндексировать один файл. Возвращает число чанков."""
        p = Path(path)
        text = load_text(p)
        chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
        if not chunks:
            return 0

        ids = [_chunk_id(p.name, i) for i in range(len(chunks))]
        metas = [{"source": p.name, "chunk": i} for i in range(len(chunks))]
        embs = self.embeddings.embed_documents(chunks)
        self.store.add(ids, chunks, embs, metas)
        return len(chunks)

    def ingest_folder(self, folder: str | Path) -> dict:
        """Проиндексировать все поддерживаемые файлы папки (рекурсивно)."""
        stats = {"files": 0, "chunks": 0, "skipped": []}
        for p in sorted(Path(folder).rglob("*")):
            if p.is_file() and p.suffix.lower() in SUPPORTED:
                try:
                    n = self.ingest_file(p)
                    stats["files"] += 1
                    stats["chunks"] += n
                except Exception as e:  # один битый файл не должен ронять индексацию
                    stats["skipped"].append(f"{p.name}: {e}")
        return stats

    # ---------- вопросы и ответы ----------
    def ask(self, question: str, top_k: int | None = None) -> AskResult:
        top_k = top_k or settings.top_k
        q_emb = self.embeddings.embed_query(question)
        # Гибридный поиск: кандидаты по векторам + переранжирование BM25 (RRF).
        # Чистый векторный поиск промахивается по именам/цифрам («кто автор…»),
        # BM25 их ловит по точному вхождению слов.
        candidates = self.store.search(q_emb, max(top_k * 3, 24))
        hits = self._hybrid_rank(question, q_emb, candidates, top_k)
        contexts = [h["text"] for h in hits]
        answer = self.llm.answer(question, contexts)
        sources = [{"source": h["metadata"].get("source", "?"),
                    "chunk": h["metadata"].get("chunk"),
                    "score": round(h["score"], 3)} for h in hits]
        return AskResult(answer=answer, sources=sources)

    def _hybrid_rank(self, question: str, q_emb: list[float],
                     candidates: list[dict], top_k: int) -> list[dict]:
        """Reciprocal Rank Fusion: векторный список + BM25 по всему индексу.

        Чистый векторный поиск промахивается по точным словам (имена, цифры);
        BM25 по всему корпусу их ловит, а RRF честно смешивает два списка рангов.
        Векторные score остаются для показа в источниках; для найденных только
        по keywords score досчитывается косинусом.
        """
        n = len(candidates)
        if n == 0:
            return []

        def key(d: dict) -> str:
            md = d.get("metadata") or {}
            return f"{md.get('source')}#{md.get('chunk')}"

        bm_top: list[dict] = []
        try:
            from rank_bm25 import BM25Okapi

            def tokenize(s: str) -> list[str]:
                words = re.findall(r"[а-яёa-z0-9]+", s.lower())
                if st:
                    words = [st.stemWord(w) for w in words]
                return words

            try:  # стемминг: «авторе» и «автор» — один корень, иначе BM25 слеп
                from snowballstemmer import stemmer
                st = stemmer("russian")
            except Exception:
                st = None

            docs = self.store.all_docs()
            bm = BM25Okapi([tokenize(d["text"]) for d in docs])
            scores = bm.get_scores(tokenize(question))
            idx = sorted(range(len(docs)), key=lambda i: -scores[i])[:30]
            bm_top = [{"text": docs[i]["text"], "metadata": docs[i]["metadata"], "score": None}
                      for i in idx]
        except Exception:
            bm_top = []

        fused: dict[str, float] = {}
        for rank, h in enumerate(candidates):
            fused[key(h)] = fused.get(key(h), 0.0) + 1.0 / (60 + rank)
        for rank, d in enumerate(bm_top):
            fused[key(d)] = fused.get(key(d), 0.0) + 1.0 / (60 + rank)

        by_key = {key(h): h for h in candidates}
        by_key.update({key(d): d for d in bm_top})
        order = sorted(fused.items(), key=lambda kv: -kv[1])
        result = [by_key[k] for k, _ in order[:top_k]]

        missing = [d for d in result if d.get("score") is None]
        if missing:
            vecs = self.embeddings.embed_documents([d["text"] for d in missing])
            for d, v in zip(missing, vecs):
                d["score"] = sum(a * b for a, b in zip(v, q_emb))  # эмбеддинги нормированы
        return result

    def indexed_chunks(self) -> int:
        return self.store.count()

    def list_documents(self) -> list[dict]:
        """Список проиндексированных документов: имя файла → число чанков."""
        counts: dict[str, int] = {}
        for src in self.store.list_sources():
            counts[src] = counts.get(src, 0) + 1
        return [{"source": s, "chunks": n} for s, n in sorted(counts.items())]