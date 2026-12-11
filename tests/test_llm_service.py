"""Парсинг ответов LLM, ретраи и изоляция контекста."""

from __future__ import annotations

import pytest

from tests.fakes import FakeBackend, command_json, plan_json
from tg_ai_admin.db.models import Channel
from tg_ai_admin.llm.client import LLMError, LLMService
from tg_ai_admin.llm.schemas import Action
from tg_ai_admin.search.base import SearchResult


async def test_parse_command_strips_markdown_fences() -> None:
    raw = "```json\n" + command_json("list_tasks") + "\n```"
    service = LLMService(FakeBackend([raw]))
    command = await service.parse_command("покажи мои задачи", [])
    assert command.action is Action.LIST_TASKS


async def test_invalid_answer_is_retried_with_error_feedback() -> None:
    backend = FakeBackend(["not a json", command_json("pause_task", task_number=1)])
    command = await LLMService(backend).parse_command("пауза", [])
    assert command.task_number == 1
    assert len(backend.calls) == 2
    assert "невалиден" in backend.calls[1][1]


async def test_llm_error_after_all_attempts() -> None:
    backend = FakeBackend(["bad", "still bad", "{}"])
    with pytest.raises(LLMError):
        await LLMService(backend, max_attempts=3).parse_command("???", [])
    assert len(backend.calls) == 3


async def test_only_given_channels_reach_the_prompt() -> None:
    backend = FakeBackend([command_json("list_tasks")])
    await LLMService(backend).parse_command("привет", [Channel(-1, 1, "Мой канал")])
    _, user_prompt = backend.calls[0]
    assert "Мой канал" in user_prompt
    assert "Чужой канал" not in user_prompt


async def test_plan_post_validates_caption_limit_and_retries() -> None:
    too_long = plan_json("я" * 1500, need_image=True, image_query="cat")
    fixed = plan_json("коротко", need_image=True, image_query="cat")
    backend = FakeBackend([too_long, fixed])
    plan = await LLMService(backend).plan_post("коты", [SearchResult("t", "https://x", "c")])
    assert plan.post_text == "коротко"
    assert len(backend.calls) == 2
