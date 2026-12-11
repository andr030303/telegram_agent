"""Клиент LLM: HTTP-бэкенд и сервис с валидацией структурированных ответов."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from tg_ai_admin.db.models import Channel
from tg_ai_admin.llm.prompts import (
    INTENT_SYSTEM_PROMPT,
    PLAN_SYSTEM_PROMPT,
    build_intent_prompt,
    build_plan_prompt,
)
from tg_ai_admin.llm.schemas import ParsedCommand, PostPlan
from tg_ai_admin.search.base import SearchResult

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class LLMError(Exception):
    """Ошибка обращения к LLM или невалидный ответ после всех попыток."""


class ChatBackend(Protocol):
    """Интерфейс чат-бэкенда: system + user -> текст ответа."""

    async def complete(self, system: str, user: str) -> str:
        """Вернуть сырой текст ответа модели."""
        ...


class OpenAICompatibleBackend:
    """Бэкенд для любого OpenAI-совместимого ``/chat/completions`` API."""

    def __init__(self, api_key: str, base_url: str, model: str, client: httpx.AsyncClient) -> None:
        """Создать бэкенд.

        Args:
            api_key: Ключ API.
            base_url: Базовый URL (например, ``https://api.openai.com/v1``).
            model: Название модели.
            client: Общий ``httpx.AsyncClient``.
        """
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = client

    async def complete(self, system: str, user: str) -> str:
        """Выполнить запрос с принудительным JSON-режимом."""
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
        }
        try:
            response = await self._client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=90.0,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        if not isinstance(content, str):
            raise LLMError("LLM returned a non-text message")
        return content


def _extract_json(raw: str) -> str:
    """Вырезать JSON-объект из ответа (убрать ```-ограждения и лишний текст)."""
    text = _FENCE_RE.sub("", raw.strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


class LLMService:
    """Высокоуровневые операции: разбор команды и построение плана поста."""

    def __init__(self, backend: ChatBackend, max_attempts: int = 3) -> None:
        """Создать сервис.

        Args:
            backend: Бэкенд чата.
            max_attempts: Сколько раз просить исправить невалидный JSON.
        """
        self._backend = backend
        self._max_attempts = max_attempts

    async def parse_command(self, text: str, channels: Sequence[Channel]) -> ParsedCommand:
        """Разобрать сообщение пользователя (этап 1 — Intent Parsing).

        Args:
            text: Свободный текст пользователя.
            channels: Каналы ТОЛЬКО этого пользователя.

        Raises:
            LLMError: Не удалось получить валидный ответ.
        """
        return await self._ask(
            ParsedCommand, INTENT_SYSTEM_PROMPT, build_intent_prompt(text, channels)
        )

    async def plan_post(self, topic: str, results: Sequence[SearchResult]) -> PostPlan:
        """Построить план поста по теме и найденным материалам.

        Raises:
            LLMError: Не удалось получить валидный ответ.
        """
        return await self._ask(PostPlan, PLAN_SYSTEM_PROMPT, build_plan_prompt(topic, results))

    async def _ask(self, model: type[ModelT], system: str, user: str) -> ModelT:
        """Запросить JSON и провалидировать; при ошибке попросить исправить."""
        prompt = user
        last_error = ""
        for attempt in range(1, self._max_attempts + 1):
            raw = await self._backend.complete(system, prompt)
            try:
                return model.model_validate_json(_extract_json(raw))
            except ValidationError as exc:
                last_error = "; ".join(
                    f"{'.'.join(str(p) for p in err['loc']) or 'root'}: {err['msg']}"
                    for err in exc.errors()
                )
                logger.warning("LLM answer invalid (attempt %d): %s", attempt, last_error)
                prompt = (
                    f"{user}\n\nТвой предыдущий ответ невалиден: {last_error}\n"
                    "Исправь и верни только корректный JSON."
                )
        raise LLMError(f"LLM did not return a valid answer: {last_error}")
