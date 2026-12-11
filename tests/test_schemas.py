"""Валидация Pydantic-схем ParsedCommand и PostPlan."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from tg_ai_admin.llm.schemas import Action, ParsedCommand, PostPlan


def test_parsed_command_create_task_valid() -> None:
    cmd = ParsedCommand.model_validate(
        {
            "action": "create_task",
            "channel_title": " Котики ",
            "topic": "новости про животных",
            "cron": "0 12 * * *",
        }
    )
    assert cmd.action is Action.CREATE_TASK
    assert cmd.channel_title == "Котики"


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "create_task", "topic": "коты"},  # нет cron
        {"action": "create_task", "cron": "0 12 * * *", "topic": "  "},  # пустая тема
        {"action": "pause_task"},  # нет task_number
        {"action": "delete_task", "task_number": 0},  # номер < 1
        {"action": "unknown"},  # нет reply_to_user
        {"action": "dance"},  # неизвестное действие
    ],
)
def test_parsed_command_rejects_invalid_payloads(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ParsedCommand.model_validate(payload)


def test_parsed_command_from_json_string() -> None:
    cmd = ParsedCommand.model_validate_json('{"action": "pause_task", "task_number": 3}')
    assert cmd.task_number == 3


def test_post_plan_caption_limit_is_1024_with_image() -> None:
    ok = PostPlan(need_image=True, image_query="cat", post_text="а" * 1024)
    assert len(ok.post_text) == 1024
    with pytest.raises(ValidationError):
        PostPlan(need_image=True, image_query="cat", post_text="а" * 1025)


def test_post_plan_text_limit_is_4096_without_image() -> None:
    ok = PostPlan(need_image=False, post_text="б" * 4096)
    assert ok.image_query is None
    with pytest.raises(ValidationError):
        PostPlan(need_image=False, post_text="б" * 4097)


def test_post_plan_requires_image_query_when_image_needed() -> None:
    with pytest.raises(ValidationError):
        PostPlan(need_image=True, image_query="  ", post_text="текст")


def test_post_plan_rejects_empty_text() -> None:
    with pytest.raises(ValidationError):
        PostPlan(need_image=False, post_text="   ")
