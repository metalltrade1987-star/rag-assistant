"""Клиент к LLM через OpenAI-совместимый API (Ollama / GigaChat / YandexGPT / OpenAI / LM Studio).

Особенности:
- GigaChat не принимает «сырой» ключ: сначала OAuth-токен (живёт ~30 мин) —
  клиент получает и обновляет его сам (см. _gigachat_token).
- Для провайдеров с «Russian Trusted Root CA» (GigaChat) нужен CA-бандл:
  LLM_CA_BUNDLE в .env (пример: ./storage/certs/ca_bundle.pem).

Настройки читаются из app.config.settings в момент вызова — их можно менять
через веб-интерфейс без перезапуска сервера.
"""
import time
import uuid

from openai import OpenAI

from .config import settings
from .prompts import RAG_SYSTEM_PROMPT, build_user_prompt


class LLMClient:
    def __init__(self):
        self._client = None
        self._client_key = None
        self._gc_token: str | None = None
        self._gc_token_exp: float = 0.0

    # ---------- GigaChat OAuth ----------
    def _is_gigachat(self) -> bool:
        base = settings.llm_base_url.lower()
        return "gigachat" in base or "giga.chat" in base

    def _gigachat_token(self) -> str:
        """OAuth-токен GigaChat с кэшем (токен живёт ~30 минут).

        Токен выдаёт отдельный шлюз (ngw.devices.sberbank.ru:9443, API v2);
        тело запроса — form-urlencoded, не JSON. URL шлюза: LLM_OAUTH_URL.
        """
        if self._gc_token and time.time() < self._gc_token_exp - 120:
            return self._gc_token
        import httpx
        auth_url = settings.llm_oauth_url or settings.llm_base_url.rstrip("/") + "/oauth"
        r = httpx.post(
            auth_url,
            headers={
                "Authorization": f"Basic {settings.llm_api_key}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "RqUID": str(uuid.uuid4()),
            },
            data={"scope": "GIGACHAT_API_PERS"},
            verify=settings.llm_ca_bundle or True,
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
        self._gc_token = data["access_token"]
        exp = data.get("expires_at", 0)
        self._gc_token_exp = float(exp) if isinstance(exp, (int, float)) else time.time() + 1500
        return self._gc_token

    # ---------- клиент ----------
    def _get_client(self) -> OpenAI:
        api_key = self._gigachat_token() if self._is_gigachat() else settings.llm_api_key
        key = (settings.llm_base_url, api_key, settings.llm_ca_bundle)
        if self._client is None or self._client_key != key:
            kwargs = {}
            if settings.llm_ca_bundle:
                import httpx
                kwargs["http_client"] = httpx.Client(verify=settings.llm_ca_bundle)
            self._client = OpenAI(base_url=settings.llm_base_url,
                                  api_key=api_key or "empty", **kwargs)
            self._client_key = key
        return self._client

    def answer(self, question: str, contexts: list[str]) -> str:
        """Полный ответ одним куском."""
        resp = self._get_client().chat.completions.create(
            model=settings.llm_model,
            messages=self._messages(question, contexts),
            temperature=settings.llm_temperature,
        )
        return resp.choices[0].message.content or ""

    def answer_stream(self, question: str, contexts: list[str]):
        """Генератор кусочков ответа (для стриминга в интерфейс)."""
        stream = self._get_client().chat.completions.create(
            model=settings.llm_model,
            messages=self._messages(question, contexts),
            temperature=settings.llm_temperature,
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta

    @staticmethod
    def _messages(question: str, contexts: list[str]) -> list[dict]:
        return [
            {"role": "system", "content": RAG_SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(question, contexts)},
        ]

    def ping(self) -> tuple[bool, str, float]:
        """Быстрая проверка соединения. Возвращает (ok, ответ_или_ошибка, задержка_мс)."""
        import time
        t0 = time.time()
        try:
            resp = self._get_client().chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "user", "content": "Ответь одним словом: ok"}],
                max_tokens=10,
            )
            ms = (time.time() - t0) * 1000
            reply = resp.choices[0].message.content or ""
            return True, reply.strip()[:50], ms
        except Exception as e:
            ms = (time.time() - t0) * 1000
            return False, str(e)[:300], ms