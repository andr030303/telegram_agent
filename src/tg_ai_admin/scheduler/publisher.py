"""Интерфейс публикации постов и режим dry-run."""

from __future__ import annotations

import logging
from typing import Protocol

from tg_ai_admin.search.images import FetchedImage

logger = logging.getLogger(__name__)


class PhotoRejectedError(Exception):
    """Telegram отклонил картинку (формат, размеры и т.п.); нужно публиковать текстом."""


class Publisher(Protocol):
    """Интерфейс отправки постов в канал."""

    async def send_text(self, chat_id: int, text: str) -> None:
        """Отправить текстовое сообщение."""
        ...

    async def send_photo(self, chat_id: int, image: FetchedImage, caption: str) -> None:
        """Отправить фото с подписью.

        Raises:
            PhotoRejectedError: Telegram не принял картинку.
        """
        ...


class DryRunPublisher:
    """Публикатор для тестового прогона: только пишет в лог."""

    async def send_text(self, chat_id: int, text: str) -> None:
        """Залогировать текстовый пост."""
        logger.info("[dry-run] chat=%s TEXT: %s", chat_id, text)

    async def send_photo(self, chat_id: int, image: FetchedImage, caption: str) -> None:
        """Залогировать пост с картинкой."""
        logger.info("[dry-run] chat=%s PHOTO %s CAPTION: %s", chat_id, image.url, caption)
