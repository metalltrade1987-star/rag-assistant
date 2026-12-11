"""Эмбеддинги: локальные (sentence-transformers, бесплатно) или OpenAI."""
from .config import settings


class LocalEmbeddings:
    """Модель sentence-transformers грузится лениво (первый вызов ~несколько секунд)."""

    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model = None
        # Для семейства e5 текст должен идти с префиксами "passage:"/"query:"
        self._is_e5 = "e5" in model_name.lower() or "bge-" in model_name.lower()

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name)
        return self._model

    @property
    def dim(self) -> int:
        m = self.model
        # новый API sentence-transformers (fallback — старый, для совместимости)
        if hasattr(m, "get_embedding_dimension"):
            return m.get_embedding_dimension()
        return m.get_sentence_embedding_dimension()

    def _prep(self, texts: list[str], prefix: str) -> list[str]:
        return [f"{prefix}: {t}" for t in texts] if self._is_e5 else texts

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode(self._prep(texts, "passage"), normalize_embeddings=True)
        return [v.tolist() for v in vecs]

    def embed_query(self, text: str) -> list[float]:
        v = self.model.encode(self._prep([text], "query"), normalize_embeddings=True)[0]
        return v.tolist()


class OpenAIEmbeddings:
    def __init__(self, model_name: str = "text-embedding-3-small"):
        from openai import OpenAI
        self._client = OpenAI(api_key=settings.openai_api_key)
        self._model_name = model_name

    @property
    def dim(self) -> int:
        return 1536 if "3-small" in self._model_name else 3072

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        r = self._client.embeddings(model=self._model_name, input=texts)
        return [d.embedding for d in r.data]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def get_embeddings():
    if settings.embedding_provider == "openai":
        return OpenAIEmbeddings()
    return LocalEmbeddings(settings.embedding_model)