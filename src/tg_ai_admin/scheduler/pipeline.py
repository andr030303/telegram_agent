"""Пайплайн публикации: поиск -> план поста -> картинка -> отправка."""

from __future__ import annotations

import hashlib
import logging
import re
from enum import StrEnum

from tg_ai_admin.db.models import Task
from tg_ai_admin.db.repository import Repository
from tg_ai_admin.llm.client import LLMService
from tg_ai_admin.scheduler.publisher import PhotoRejectedError, Publisher
from tg_ai_admin.search.base import SearchClient, SearchError
from tg_ai_admin.search.images import FetchedImage, ImageFetcher

logger = logging.getLogger(__name__)

MAX_IMAGE_CANDIDATES = 8


class Outcome(StrEnum):
    """Итог запуска пайплайна."""

    PUBLISHED_WITH_IMAGE = "published_with_image"
    PUBLISHED_TEXT = "published_text"
    SKIPPED_DUPLICATE = "skipped_duplicate"


def content_hash(text: str) -> str:
    """Хэш нормализованного текста (регистр и пробелы не влияют)."""
    normalized = re.sub(r"\s+", " ", text.casefold()).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class PublishPipeline:
    """Выполняет одну публикацию для задачи."""

    def __init__(
        self,
        repo: Repository,
        llm: LLMService,
        search: SearchClient,
        images: ImageFetcher,
        publisher: Publisher,
        *,
        dry_run: bool = False,
    ) -> None:
        """Создать пайплайн.

        Args:
            repo: Репозиторий (история публикаций).
            llm: Сервис LLM.
            search: Клиент веб-поиска.
            images: Загрузчик картинок.
            publisher: Отправитель постов.
            dry_run: Не записывать историю публикаций.
        """
        self._repo = repo
        self._llm = llm
        self._search = search
        self._images = images
        self._publisher = publisher
        self._dry_run = dry_run

    async def run(self, task: Task) -> Outcome:
        """Опубликовать один пост по задаче.

        Raises:
            SearchError: Текстовый поиск не удался.
            LLMError: LLM не вернула валидный план.
        """
        results = await self._search.search_text(task.topic)
        plan = await self._llm.plan_post(task.topic, results)

        digest = content_hash(plan.post_text)
        if await self._repo.has_post_hash(task.id, digest):
            logger.info("Task %s: duplicate post skipped", task.id)
            return Outcome.SKIPPED_DUPLICATE

        image: FetchedImage | None = None
        if plan.need_image and plan.image_query:
            image = await self._pick_image(task, plan.image_query)

        sent_image = await self._send(task, plan.post_text, image)
        if not self._dry_run:
            await self._repo.record_post(task.id, digest, sent_image.url if sent_image else None)
        return Outcome.PUBLISHED_WITH_IMAGE if sent_image else Outcome.PUBLISHED_TEXT

    async def _pick_image(self, task: Task, query: str) -> FetchedImage | None:
        """Найти первую валидную и ещё не использованную картинку."""
        try:
            candidates = await self._search.search_images(query)
        except SearchError:
            logger.warning("Task %s: image search failed", task.id, exc_info=True)
            return None
        for url in list(dict.fromkeys(candidates))[:MAX_IMAGE_CANDIDATES]:
            if await self._repo.has_image_url(task.id, url):
                continue
            image = await self._images.fetch(url)
            if image is not None:
                return image
        logger.info("Task %s: no valid image, falling back to text", task.id)
        return None

    async def _send(self, task: Task, text: str, image: FetchedImage | None) -> FetchedImage | None:
        """Отправить пост; при проблемах с картинкой — fallback на текст."""
        if image is not None:
            try:
                await self._publisher.send_photo(task.chat_id, image, text)
            except PhotoRejectedError:
                logger.warning("Task %s: photo rejected, sending text", task.id)
            else:
                return image
        await self._publisher.send_text(task.chat_id, text)
        return None
