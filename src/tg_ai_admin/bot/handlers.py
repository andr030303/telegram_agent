"""Обработчики aiogram: привязка каналов и диалог с пользователем."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.types import (
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberUpdated,
    Message,
)

from tg_ai_admin.bot.service import CommandService
from tg_ai_admin.db.repository import Repository

logger = logging.getLogger(__name__)

WELCOME_TEXT = (
    "Привет! Я AI-администратор ваших Telegram-каналов.\n\n"
    "1. Добавьте меня администратором в свой канал (с правом публикации).\n"
    "2. Напишите мне, что и когда публиковать, например:\n"
    "«Каждый день в 12:00 пости в канал "
    "«Котики» новости про животных с картинкой».\n"
    "Команды: «покажи мои задачи», «поставь задачу 1 на паузу», "
    "«возобнови задачу 1», «удали задачу 1»."
)


def build_router(service: CommandService, repo: Repository) -> Router:
    """Собрать роутер с обработчиками.

    Args:
        service: Сервис исполнения команд.
        repo: Репозиторий (привязка каналов).
    """
    router = Router(name="tg_ai_admin")

    @router.my_chat_member()
    async def on_my_chat_member(event: ChatMemberUpdated, bot: Bot) -> None:
        """Привязать канал к тому, кто добавил бота администратором."""
        if event.chat.type != ChatType.CHANNEL:
            return
        member = event.new_chat_member
        if isinstance(member, ChatMemberLeft | ChatMemberBanned):
            await repo.remove_channel(event.chat.id)
            return
        if not isinstance(member, ChatMemberAdministrator):
            return
        title = event.chat.title or str(event.chat.id)
        await repo.upsert_channel(event.chat.id, event.from_user.id, title)
        note = f"✅ Канал «{title}» привязан к вашему аккаунту."
        if not member.can_post_messages:
            note += "\n⚠️ У меня нет права публиковать сообщения — включите его в правах бота."
        try:
            await bot.send_message(event.from_user.id, note)
        except TelegramAPIError:
            logger.info("Could not notify user %s (bot not started?)", event.from_user.id)

    @router.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
    async def on_start(message: Message) -> None:
        """Приветствие."""
        await message.answer(WELCOME_TEXT)

    @router.message(F.chat.type == ChatType.PRIVATE, F.text)
    async def on_text(message: Message) -> None:
        """Передать текст пользователя в сервис команд."""
        if message.from_user is None or not message.text:
            return
        reply = await service.handle_text(message.from_user.id, message.text)
        await message.answer(reply)

    return router
