"""Публикация постов через Telegram Bot API."""

from __future__ import annotations

import mimetypes

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile

from tg_ai_admin.scheduler.publisher import PhotoRejectedError
from tg_ai_admin.search.images import FetchedImage


class TelegramPublisher:
    """Реализация ``Publisher`` поверх ``aiogram.Bot``."""

    def __init__(self, bot: Bot) -> None:
        """Создать публикатор для бота."""
        self._bot = bot

    async def send_text(self, chat_id: int, text: str) -> None:
        """Отправить текстовое сообщение в канал."""
        await self._bot.send_message(chat_id, text)

    async def send_photo(self, chat_id: int, image: FetchedImage, caption: str) -> None:
        """Отправить фото с подписью; отказ Telegram превращается в ``PhotoRejectedError``."""
        extension = mimetypes.guess_extension(image.content_type) or ".jpg"
        photo = BufferedInputFile(image.data, filename=f"image{extension}")
        try:
            await self._bot.send_photo(chat_id, photo, caption=caption)
        except TelegramBadRequest as exc:
            raise PhotoRejectedError(str(exc)) from exc
