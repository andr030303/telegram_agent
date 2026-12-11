"""Тестовые двойники внешних зависимостей (Telegram, LLM, поиск, картинки)."""

from __future__ import annotations

import json

from tg_ai_admin.db.models import Task
from tg_ai_admin.scheduler.publisher import PhotoRejectedError
from tg_ai_admin.search.base import SearchError, SearchResult
from tg_ai_admin.search.images import FetchedImage


class FakeBackend:
    """Бэкенд LLM, отдающий заготовленные ответы по очереди."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    async def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        return self.responses.pop(0)


class FakeSearch:
    """Поиск без сети."""

    def __init__(
        self,
        images: list[str] | None = None,
        *,
        fail_images: bool = False,
    ) -> None:
        self.images = images or []
        self.fail_images = fail_images
        self.text_queries: list[str] = []
        self.image_queries: list[str] = []

    async def search_text(self, query: str, max_results: int = 5) -> list[SearchResult]:
        self.text_queries.append(query)
        return [SearchResult("Заголовок", "https://example.com/a", "Содержимое новости")]

    async def search_images(self, query: str, max_results: int = 8) -> list[str]:
        self.image_queries.append(query)
        if self.fail_images:
            raise SearchError("boom")
        return list(self.images)


class FakeImageFetcher:
    """Загрузчик: «скачивает» только заранее разрешённые URL."""

    def __init__(self, valid: set[str]) -> None:
        self.valid = valid
        self.fetched: list[str] = []

    async def fetch(self, url: str) -> FetchedImage | None:
        self.fetched.append(url)
        if url in self.valid:
            return FetchedImage(url=url, data=b"\x89PNG", content_type="image/png")
        return None


class RecordingPublisher:
    """Публикатор, запоминающий отправленные посты."""

    def __init__(self, *, reject_photo: bool = False) -> None:
        self.reject_photo = reject_photo
        self.texts: list[tuple[int, str]] = []
        self.photos: list[tuple[int, str, str]] = []

    async def send_text(self, chat_id: int, text: str) -> None:
        self.texts.append((chat_id, text))

    async def send_photo(self, chat_id: int, image: FetchedImage, caption: str) -> None:
        if self.reject_photo:
            raise PhotoRejectedError("PHOTO_INVALID_DIMENSIONS")
        self.photos.append((chat_id, image.url, caption))


class FakeScheduler:
    """Планировщик, запоминающий вызовы."""

    def __init__(self) -> None:
        self.scheduled: list[int] = []
        self.unscheduled: list[int] = []

    def schedule(self, task: Task) -> None:
        self.scheduled.append(task.id)

    def unschedule(self, task_id: int) -> None:
        self.unscheduled.append(task_id)


def plan_json(text: str, *, need_image: bool, image_query: str | None = None) -> str:
    """JSON-ответ LLM с планом поста."""
    return json.dumps(
        {"need_image": need_image, "image_query": image_query, "post_text": text},
        ensure_ascii=False,
    )


def command_json(action: str, **fields: object) -> str:
    """JSON-ответ LLM с разобранной командой."""
    return json.dumps({"action": action, **fields}, ensure_ascii=False)
