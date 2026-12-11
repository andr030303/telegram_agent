"""Выбор формата поста, fallback на текст и защита от дублей."""

from __future__ import annotations

import pytest

from tests.fakes import FakeBackend, FakeImageFetcher, FakeSearch, RecordingPublisher, plan_json
from tg_ai_admin.db.models import Task
from tg_ai_admin.db.repository import Repository
from tg_ai_admin.llm.client import LLMService
from tg_ai_admin.scheduler.pipeline import Outcome, PublishPipeline, content_hash

CHAT_ID = -100


@pytest.fixture
async def task(repo: Repository) -> Task:
    await repo.upsert_channel(CHAT_ID, 1, "Котики")
    return await repo.create_task(1, CHAT_ID, "новости про животных", "0 12 * * *")


def _pipeline(
    repo: Repository,
    responses: list[str],
    search: FakeSearch,
    fetcher: FakeImageFetcher,
    publisher: RecordingPublisher,
    *,
    dry_run: bool = False,
) -> PublishPipeline:
    return PublishPipeline(
        repo, LLMService(FakeBackend(responses)), search, fetcher, publisher, dry_run=dry_run
    )


async def test_text_only_post_does_not_search_images(repo: Repository, task: Task) -> None:
    search, publisher = FakeSearch(images=["https://img/1"]), RecordingPublisher()
    pipeline = _pipeline(
        repo,
        [plan_json("Цитата дня", need_image=False)],
        search,
        FakeImageFetcher(set()),
        publisher,
    )
    outcome = await pipeline.run(task)
    assert outcome is Outcome.PUBLISHED_TEXT
    assert publisher.texts == [(CHAT_ID, "Цитата дня")]
    assert publisher.photos == []
    assert search.image_queries == []


async def test_image_post_uses_first_valid_candidate(repo: Repository, task: Task) -> None:
    search = FakeSearch(images=["https://img/bad", "https://img/good"])
    fetcher, publisher = FakeImageFetcher({"https://img/good"}), RecordingPublisher()
    pipeline = _pipeline(
        repo, [plan_json("Котик!", need_image=True, image_query="cat")], search, fetcher, publisher
    )
    outcome = await pipeline.run(task)
    assert outcome is Outcome.PUBLISHED_WITH_IMAGE
    assert publisher.photos == [(CHAT_ID, "https://img/good", "Котик!")]
    assert publisher.texts == []
    assert search.image_queries == ["cat"]
    assert fetcher.fetched == ["https://img/bad", "https://img/good"]


async def test_falls_back_to_text_when_no_image_is_valid(repo: Repository, task: Task) -> None:
    search = FakeSearch(images=["https://img/1", "https://img/2"])
    publisher = RecordingPublisher()
    pipeline = _pipeline(
        repo,
        [plan_json("Новость", need_image=True, image_query="news")],
        search,
        FakeImageFetcher(set()),
        publisher,
    )
    outcome = await pipeline.run(task)
    assert outcome is Outcome.PUBLISHED_TEXT
    assert publisher.texts == [(CHAT_ID, "Новость")]
    assert publisher.photos == []


async def test_falls_back_to_text_when_image_search_fails(repo: Repository, task: Task) -> None:
    publisher = RecordingPublisher()
    pipeline = _pipeline(
        repo,
        [plan_json("Новость", need_image=True, image_query="news")],
        FakeSearch(fail_images=True),
        FakeImageFetcher(set()),
        publisher,
    )
    assert await pipeline.run(task) is Outcome.PUBLISHED_TEXT
    assert publisher.texts == [(CHAT_ID, "Новость")]


async def test_falls_back_to_text_when_telegram_rejects_photo(repo: Repository, task: Task) -> None:
    publisher = RecordingPublisher(reject_photo=True)
    pipeline = _pipeline(
        repo,
        [plan_json("Новость", need_image=True, image_query="news")],
        FakeSearch(images=["https://img/1"]),
        FakeImageFetcher({"https://img/1"}),
        publisher,
    )
    assert await pipeline.run(task) is Outcome.PUBLISHED_TEXT
    assert publisher.texts == [(CHAT_ID, "Новость")]


async def test_duplicate_post_is_not_published_twice(repo: Repository, task: Task) -> None:
    publisher = RecordingPublisher()
    plan = plan_json("Один и тот же пост", need_image=False)
    # Второй раз — тот же текст с другим регистром/пробелами.
    again = plan_json("один  и тот же   ПОСТ", need_image=False)
    pipeline = _pipeline(repo, [plan, again], FakeSearch(), FakeImageFetcher(set()), publisher)
    assert await pipeline.run(task) is Outcome.PUBLISHED_TEXT
    assert await pipeline.run(task) is Outcome.SKIPPED_DUPLICATE
    assert len(publisher.texts) == 1


async def test_already_used_image_url_is_skipped(repo: Repository, task: Task) -> None:
    await repo.record_post(task.id, content_hash("старый пост"), "https://img/old")
    search = FakeSearch(images=["https://img/old", "https://img/new"])
    fetcher = FakeImageFetcher({"https://img/old", "https://img/new"})
    publisher = RecordingPublisher()
    pipeline = _pipeline(
        repo,
        [plan_json("Свежий пост", need_image=True, image_query="q")],
        search,
        fetcher,
        publisher,
    )
    await pipeline.run(task)
    assert publisher.photos == [(CHAT_ID, "https://img/new", "Свежий пост")]
    assert "https://img/old" not in fetcher.fetched


async def test_dry_run_does_not_record_history(repo: Repository, task: Task) -> None:
    publisher = RecordingPublisher()
    pipeline = _pipeline(
        repo,
        [plan_json("Пробный пост", need_image=False)],
        FakeSearch(),
        FakeImageFetcher(set()),
        publisher,
        dry_run=True,
    )
    await pipeline.run(task)
    assert not await repo.has_post_hash(task.id, content_hash("Пробный пост"))
