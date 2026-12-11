"""Сервис команд: сценарии пользователя и изоляция между аккаунтами."""

from __future__ import annotations

from tests.fakes import FakeBackend, FakeScheduler, command_json
from tg_ai_admin.bot.service import CommandService, match_channel
from tg_ai_admin.db.models import Channel
from tg_ai_admin.db.repository import Repository
from tg_ai_admin.llm.client import LLMService

ALICE, BOB = 1, 2


def _service(
    repo: Repository, responses: list[str]
) -> tuple[CommandService, FakeBackend, FakeScheduler]:
    backend, scheduler = FakeBackend(responses), FakeScheduler()
    return CommandService(repo, LLMService(backend), scheduler), backend, scheduler


async def test_create_task_schedules_job(repo: Repository) -> None:
    await repo.upsert_channel(-100, ALICE, "Котики")
    service, _, scheduler = _service(
        repo,
        [command_json("create_task", channel_title="котики", topic="новости", cron="0 12 * * *")],
    )
    reply = await service.handle_text(ALICE, "каждый день в 12:00 пости новости")
    assert "#1" in reply
    assert len(scheduler.scheduled) == 1
    assert len(await repo.list_tasks(ALICE)) == 1


async def test_invalid_cron_does_not_create_task(repo: Repository) -> None:
    await repo.upsert_channel(-100, ALICE, "Котики")
    service, _, scheduler = _service(
        repo, [command_json("create_task", topic="новости", cron="every day")]
    )
    reply = await service.handle_text(ALICE, "постить новости")
    assert "расписание" in reply
    assert scheduler.scheduled == []
    assert await repo.list_tasks(ALICE) == []


async def test_user_cannot_target_foreign_channel_by_name(repo: Repository) -> None:
    await repo.upsert_channel(-100, ALICE, "Котики")
    await repo.upsert_channel(-200, BOB, "Машины")
    service, backend, scheduler = _service(
        repo,
        [command_json("create_task", channel_title="Котики", topic="x", cron="0 12 * * *")],
    )
    reply = await service.handle_text(BOB, "пости новости в канал про котиков")
    assert "Машины" in reply
    channel_listing = backend.calls[0][1].split("Сообщение пользователя:")[0]
    assert "Котики" not in channel_listing
    assert scheduler.scheduled == []
    assert await repo.list_tasks(BOB) == []
    assert await repo.list_tasks(ALICE) == []


async def test_user_cannot_pause_or_delete_foreign_task(repo: Repository) -> None:
    await repo.upsert_channel(-100, ALICE, "Котики")
    await repo.create_task(ALICE, -100, "коты", "0 12 * * *")
    service, _, scheduler = _service(
        repo,
        [command_json("pause_task", task_number=1), command_json("delete_task", task_number=1)],
    )
    assert "не найдена" in await service.handle_text(BOB, "пауза")
    assert "не найдена" in await service.handle_text(BOB, "удали")
    assert scheduler.unscheduled == []
    task = await repo.get_task(ALICE, 1)
    assert task is not None and task.active


async def test_pause_resume_list_delete_flow(repo: Repository) -> None:
    await repo.upsert_channel(-100, ALICE, "Котики")
    task = await repo.create_task(ALICE, -100, "коты", "0 12 * * *")
    service, _, scheduler = _service(
        repo,
        [
            command_json("pause_task", task_number=1),
            command_json("list_tasks"),
            command_json("resume_task", task_number=1),
            command_json("delete_task", task_number=1),
        ],
    )
    assert "пауз" in await service.handle_text(ALICE, "пауза")
    assert "на паузе" in await service.handle_text(ALICE, "покажи задачи")
    assert "возобновлена" in await service.handle_text(ALICE, "возобнови")
    assert "удалена" in await service.handle_text(ALICE, "удали")
    assert scheduler.unscheduled == [task.id, task.id]
    assert scheduler.scheduled == [task.id]
    assert await repo.list_tasks(ALICE) == []


async def test_unknown_action_returns_polite_reply(repo: Repository) -> None:
    service, _, _ = _service(repo, [command_json("unknown", reply_to_user="Уточните канал")])
    assert await service.handle_text(ALICE, "эээ") == "Уточните канал"


async def test_garbage_llm_answer_gives_friendly_error(repo: Repository) -> None:
    service, _, _ = _service(repo, ["???"] * 3)
    assert "Не получилось" in await service.handle_text(ALICE, "привет")


def test_match_channel_rules() -> None:
    channels = [Channel(1, 1, "Котики и собаки"), Channel(2, 1, "Машины")]
    assert match_channel(channels, "машины") == channels[1]
    assert match_channel(channels, "котики") == channels[0]  # однозначная подстрока
    assert match_channel(channels, "рыбки") is None
    assert match_channel(channels, None) is None
    assert match_channel(channels[:1], None) == channels[0]
