"""Pydantic-схемы ответов LLM: разбор команды и план поста."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, field_validator, model_validator

CAPTION_LIMIT = 1024
MESSAGE_LIMIT = 4096


class Action(StrEnum):
    """Поддерживаемые действия пользователя."""

    CREATE_TASK = "create_task"
    LIST_TASKS = "list_tasks"
    PAUSE_TASK = "pause_task"
    RESUME_TASK = "resume_task"
    DELETE_TASK = "delete_task"
    UNKNOWN = "unknown"


class ParsedCommand(BaseModel):
    """Результат разбора свободного текста пользователя (этап 1).

    Attributes:
        action: Распознанное действие.
        reply_to_user: Текст ответа (обязателен для ``unknown``).
        channel_title: Название канала (если упомянут).
        topic: Тема постов (для ``create_task``).
        cron: Пятиполевое cron-выражение (для ``create_task``).
        task_number: Номер задачи (для pause/resume/delete).
    """

    action: Action
    reply_to_user: str = ""
    channel_title: str | None = None
    topic: str | None = None
    cron: str | None = None
    task_number: int | None = Field(default=None, ge=1)

    @field_validator("channel_title", "topic", "cron", mode="after")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        """Пустые строки считаем отсутствием значения."""
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _check_required_fields(self) -> Self:
        """Проверить, что для действия заполнены нужные поля."""
        if self.action is Action.CREATE_TASK and (self.topic is None or self.cron is None):
            raise ValueError("create_task requires topic and cron")
        if (
            self.action in (Action.PAUSE_TASK, Action.RESUME_TASK, Action.DELETE_TASK)
            and self.task_number is None
        ):
            raise ValueError(f"{self.action.value} requires task_number")
        if self.action is Action.UNKNOWN and not self.reply_to_user.strip():
            raise ValueError("unknown requires reply_to_user")
        return self


class PostPlan(BaseModel):
    """План поста: нужна ли картинка, запрос для неё и готовый текст (этап 2).

    Attributes:
        need_image: Публиковать ли пост с картинкой.
        image_query: Поисковый запрос для картинки (обязателен при ``need_image``).
        post_text: Текст; до 1024 символов с картинкой и до 4096 без неё.
    """

    need_image: bool
    image_query: str | None = None
    post_text: str

    @model_validator(mode="after")
    def _check_limits(self) -> Self:
        """Проверить лимиты Telegram и согласованность полей."""
        text = self.post_text.strip()
        if not text:
            raise ValueError("post_text must not be empty")
        limit = CAPTION_LIMIT if self.need_image else MESSAGE_LIMIT
        if len(text) > limit:
            raise ValueError(f"post_text is {len(text)} chars, limit is {limit}")
        self.post_text = text
        if self.need_image:
            query = (self.image_query or "").strip()
            if not query:
                raise ValueError("image_query is required when need_image is true")
            self.image_query = query
        else:
            self.image_query = None
        return self
