"""Доменные модели слоя хранения."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Channel:
    """Telegram-канал, привязанный к пользователю-владельцу.

    Attributes:
        chat_id: Идентификатор чата в Telegram.
        owner_user_id: Telegram ID пользователя, добавившего бота.
        title: Название канала.
    """

    chat_id: int
    owner_user_id: int
    title: str


@dataclass(frozen=True, slots=True)
class Task:
    """Задача автопубликации.

    Attributes:
        id: Глобальный внутренний идентификатор (не показывается пользователю).
        number: Порядковый номер задачи у владельца (его видит пользователь).
        owner_user_id: Владелец задачи.
        chat_id: Канал, в который публикуем.
        channel_title: Название канала.
        topic: Тема постов.
        cron: Пятиполевое cron-выражение.
        active: Активна ли задача (False — на паузе).
    """

    id: int
    number: int
    owner_user_id: int
    chat_id: int
    channel_title: str
    topic: str
    cron: str
    active: bool
