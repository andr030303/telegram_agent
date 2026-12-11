"""Исполнение разобранных команд пользователя (без зависимости от aiogram)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from zoneinfo import ZoneInfo

from tg_ai_admin.db.models import Channel, Task
from tg_ai_admin.db.repository import ChannelNotFoundError, Repository
from tg_ai_admin.llm.client import LLMError, LLMService
from tg_ai_admin.llm.schemas import Action, ParsedCommand
from tg_ai_admin.scheduler.cron import InvalidCronError, build_trigger
from tg_ai_admin.scheduler.service import TaskScheduling

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 2000
LLM_FAILURE_TEXT = (
    "Не получилось разобрать запрос. Попробуйте переформулировать или повторить позже."
)
NO_CHANNELS_TEXT = (
    "У вас пока нет подключённых каналов. Добавьте меня администратором в свой канал "
    "(с правом публикации сообщений) — и я сразу его запомню."
)


def match_channel(channels: Sequence[Channel], title: str | None) -> Channel | None:
    """Найти канал пользователя по названию (без учёта регистра).

    Если название не указано и канал один — вернуть его. Допускается
    однозначное совпадение по подстроке.
    """
    if title is None:
        return channels[0] if len(channels) == 1 else None
    needle = title.strip().casefold()
    for channel in channels:
        if channel.title.casefold() == needle:
            return channel
    partial = [c for c in channels if needle in c.title.casefold()]
    return partial[0] if len(partial) == 1 else None


def format_task(task: Task) -> str:
    """Человекочитаемое описание задачи."""
    state = "▶️ активна" if task.active else "⏸ на паузе"
    return f"#{task.number} [{state}] «{task.channel_title}»: {task.topic} (cron: {task.cron})"


class CommandService:
    """Превращает текст пользователя в действия над его задачами."""

    def __init__(self, repo: Repository, llm: LLMService, scheduler: TaskScheduling) -> None:
        """Создать сервис.

        Args:
            repo: Репозиторий.
            llm: Сервис LLM для разбора команд.
            scheduler: Планировщик задач.
        """
        self._repo = repo
        self._llm = llm
        self._scheduler = scheduler
        self._utc = ZoneInfo("UTC")

    async def handle_text(self, user_id: int, text: str) -> str:
        """Обработать сообщение пользователя и вернуть текст ответа.

        В LLM передаются только каналы этого пользователя; все операции с
        задачами выполняются в рамках его ``user_id``.
        """
        channels = await self._repo.list_channels(user_id)
        try:
            command = await self._llm.parse_command(text[:MAX_TEXT_LENGTH], channels)
        except LLMError:
            logger.exception("Intent parsing failed")
            return LLM_FAILURE_TEXT

        if command.action is Action.CREATE_TASK:
            return await self._create_task(user_id, channels, command)
        if command.action is Action.LIST_TASKS:
            return await self._list_tasks(user_id)
        if command.action is Action.PAUSE_TASK and command.task_number is not None:
            return await self._set_active(user_id, command.task_number, active=False)
        if command.action is Action.RESUME_TASK and command.task_number is not None:
            return await self._set_active(user_id, command.task_number, active=True)
        if command.action is Action.DELETE_TASK and command.task_number is not None:
            return await self._delete_task(user_id, command.task_number)
        return command.reply_to_user or "Не понял запрос. Опишите, что нужно сделать с каналом."

    async def _create_task(
        self, user_id: int, channels: Sequence[Channel], command: ParsedCommand
    ) -> str:
        """Создать задачу публикации."""
        if not channels:
            return NO_CHANNELS_TEXT
        channel = match_channel(channels, command.channel_title)
        if channel is None:
            names = ", ".join(f"«{c.title}»" for c in channels)
            return f"Не понял, о каком канале речь. Ваши каналы: {names}. Укажите название."
        if command.topic is None or command.cron is None:
            return command.reply_to_user or "Уточните тему и расписание публикаций."
        try:
            build_trigger(command.cron, self._utc)
        except InvalidCronError:
            return "Не удалось разобрать расписание. Напишите, например: «каждый день в 12:00»."
        try:
            task = await self._repo.create_task(
                user_id, channel.chat_id, command.topic, command.cron
            )
        except ChannelNotFoundError:
            return "Этот канал недоступен для вашего аккаунта."
        self._scheduler.schedule(task)
        return f"✅ Задача создана: {format_task(task)}"

    async def _list_tasks(self, user_id: int) -> str:
        """Показать задачи пользователя."""
        tasks = await self._repo.list_tasks(user_id)
        if not tasks:
            return "У вас пока нет задач."
        return "Ваши задачи:\n" + "\n".join(format_task(t) for t in tasks)

    async def _set_active(self, user_id: int, number: int, *, active: bool) -> str:
        """Поставить задачу на паузу или возобновить."""
        task = await self._repo.set_task_active(user_id, number, active)
        if task is None:
            return f"Задача #{number} не найдена."
        if active:
            self._scheduler.schedule(task)
            return f"▶️ Задача #{number} возобновлена."
        self._scheduler.unschedule(task.id)
        return f"⏸ Задача #{number} поставлена на паузу."

    async def _delete_task(self, user_id: int, number: int) -> str:
        """Удалить задачу."""
        task = await self._repo.delete_task(user_id, number)
        if task is None:
            return f"Задача #{number} не найдена."
        self._scheduler.unschedule(task.id)
        return f"🗑 Задача #{number} удалена."
