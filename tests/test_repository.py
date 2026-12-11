"""Изоляция каналов и задач между пользователями."""

from __future__ import annotations

import pytest

from tg_ai_admin.db.repository import ChannelNotFoundError, Repository

ALICE = 1
BOB = 2


async def _setup(repo: Repository) -> None:
    await repo.upsert_channel(-100, ALICE, "Котики")
    await repo.upsert_channel(-200, BOB, "Машины")


async def test_channels_are_listed_per_owner(repo: Repository) -> None:
    await _setup(repo)
    assert [c.title for c in await repo.list_channels(ALICE)] == ["Котики"]
    assert [c.title for c in await repo.list_channels(BOB)] == ["Машины"]
    assert await repo.list_channels(999) == []


async def test_cannot_create_task_in_foreign_channel(repo: Repository) -> None:
    await _setup(repo)
    with pytest.raises(ChannelNotFoundError):
        await repo.create_task(BOB, -100, "коты", "0 12 * * *")
    assert await repo.list_tasks(BOB) == []


async def test_tasks_are_isolated_and_numbered_per_user(repo: Repository) -> None:
    await _setup(repo)
    a1 = await repo.create_task(ALICE, -100, "коты", "0 12 * * *")
    b1 = await repo.create_task(BOB, -200, "авто", "0 9 * * 1")
    assert (a1.number, b1.number) == (1, 1)
    assert a1.id != b1.id
    assert [t.topic for t in await repo.list_tasks(ALICE)] == ["коты"]
    assert [t.topic for t in await repo.list_tasks(BOB)] == ["авто"]


async def test_user_cannot_modify_or_delete_foreign_task(repo: Repository) -> None:
    await _setup(repo)
    alice_task = await repo.create_task(ALICE, -100, "коты", "0 12 * * *")
    await repo.create_task(BOB, -200, "авто", "0 9 * * 1")

    # У Боба есть своя задача №1, но чужая (тоже №1) недоступна по id.
    assert await repo.get_task(999, 1) is None
    paused = await repo.set_task_active(BOB, 1, False)
    assert paused is not None and paused.topic == "авто" and not paused.active

    still_active = await repo.get_task(ALICE, alice_task.number)
    assert still_active is not None and still_active.active

    assert await repo.delete_task(999, 1) is None
    assert await repo.get_task(ALICE, 1) is not None


async def test_removing_channel_cascades_to_tasks(repo: Repository) -> None:
    await _setup(repo)
    task = await repo.create_task(ALICE, -100, "коты", "0 12 * * *")
    await repo.record_post(task.id, "hash", None)
    await repo.remove_channel(-100)
    assert await repo.list_tasks(ALICE) == []
    assert await repo.get_task_by_id(task.id) is None
    assert not await repo.has_post_hash(task.id, "hash")


async def test_pause_removes_task_from_active_list(repo: Repository) -> None:
    await _setup(repo)
    await repo.create_task(ALICE, -100, "коты", "0 12 * * *")
    assert len(await repo.list_active_tasks()) == 1
    await repo.set_task_active(ALICE, 1, False)
    assert await repo.list_active_tasks() == []
