"""Скачивание и валидация картинок-кандидатов."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # лимит Telegram для sendPhoto


@dataclass(frozen=True, slots=True)
class FetchedImage:
    """Скачанная и проверенная картинка.

    Attributes:
        url: Исходный адрес.
        data: Содержимое в памяти.
        content_type: MIME-тип (``image/...``).
    """

    url: str
    data: bytes
    content_type: str


class ImageFetcher(Protocol):
    """Интерфейс загрузчика картинок."""

    async def fetch(self, url: str) -> FetchedImage | None:
        """Скачать и проверить картинку; ``None``, если она не подходит."""
        ...


class HttpxImageFetcher:
    """Загрузчик картинок на ``httpx``: проверяет статус 200 и ``Content-Type: image/*``."""

    def __init__(self, client: httpx.AsyncClient, max_bytes: int = MAX_IMAGE_BYTES) -> None:
        """Создать загрузчик.

        Args:
            client: Общий ``httpx.AsyncClient``.
            max_bytes: Максимально допустимый размер файла.
        """
        self._client = client
        self._max_bytes = max_bytes

    async def fetch(self, url: str) -> FetchedImage | None:
        """Скачать картинку в память и проверить её."""
        try:
            response = await self._client.get(url, follow_redirects=True)
        except httpx.HTTPError as exc:
            logger.info("Image download failed for %s: %s", url, exc)
            return None
        if response.status_code != 200:
            logger.info("Image %s returned HTTP %s", url, response.status_code)
            return None
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not content_type.startswith("image/") or content_type == "image/svg+xml":
            logger.info("Image %s has unsupported content type %r", url, content_type)
            return None
        data = response.content
        if not data or len(data) > self._max_bytes:
            logger.info("Image %s has invalid size %d", url, len(data))
            return None
        return FetchedImage(url=url, data=data, content_type=content_type)
