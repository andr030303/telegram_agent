"""Обёртка над APScheduler: регистрация и запуск задач публикации."""

from __future__ import annotations

import logging
from typing import Protocol
from zoneinfo import ZoneInfo

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from tg_ai_admin.db.models import Task
from tg_ai_admin.db.repository import Repository
from tg_ai_admin.scheduler.cron import InvalidCronError, build_trigger
from tg_ai_admin.scheduler.pipeline import PublishPipeline

logger = logging.getLogger(__name__)


class TaskScheduling(Protocol):
    """Минимальный интерфейс планировщика, нужный обработчику команд."""

    def schedule(self, task: Task) -> None:
        """Зарегистрировать (или перерегистрировать) задачу."""
        ...

    def unschedule(self, task_id: int) -> None:
        """Снять задачу с расписания."""
        ...


def _job_id(task_id: int) -> str:
    """Идентификатор job'а APScheduler для задачи."""
    return f"task-{task_id}"


class TaskScheduler:
    """Запускает активные задачи по cron через ``AsyncIOScheduler``."""

    def __init__(self, repo: Repository, pipeline: PublishPipeline, timezone: str) -> None:
        """Создать планировщик.

        Args:
            repo: Репозиторий задач.
            pipeline: Пайплайн публикации.
            timezone: Часовой пояс (IANA) для cron-расписаний.
        """
        self._repo = repo
        self._pipeline = pipeline
        self._tz = ZoneInfo(timezone)
        self._scheduler = AsyncIOScheduler(timezone=self._tz)

    def start(self) -> None:
        """Запустить планировщик (вызывать внутри работающего event loop)."""
        self._scheduler.start()

    def shutdown(self) -> None:
        """Остановить планировщик."""
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    async def load_active_tasks(self) -> int:
        """Зарегистрировать все активные задачи из БД; вернуть число успешно добавленных."""
        loaded = 0
        for task in await self._repo.list_active_tasks():
            try:
                self.schedule(task)
            except InvalidCronError:
                logger.error("Task %s has invalid cron %r, skipped", task.id, task.cron)
            else:
                loaded += 1
        return loaded

    def schedule(self, task: Task) -> None:
        """Зарегистрировать задачу в расписании.

        Raises:
            InvalidCronError: Невалидное cron-выражение.
        """
        trigger = build_trigger(task.cron, self._tz)
        self._scheduler.add_job(
            self.run_task,
            trigger=trigger,
            args=[task.id],
            id=_job_id(task.id),
            replace_existing=True,
            coalesce=True,
            misfire_grace_time=300,
        )

    def unschedule(self, task_id: int) -> None:
        """Снять задачу с расписания (если она там есть)."""
        try:
            self._scheduler.remove_job(_job_id(task_id))
        except JobLookupError:
            logger.debug("Job for task %s was not scheduled", task_id)

    async def run_task(self, task_id: int) -> None:
        """Выполнить публикацию по задаче; любые ошибки логируются и не роняют планировщик."""
        task = await self._repo.get_task_by_id(task_id)
        if task is None:
            logger.info("Task %s no longer exists, removing job", task_id)
            self.unschedule(task_id)
            return
        if not task.active:
            return
        try:
            outcome = await self._pipeline.run(task)
        except Exception:
            logger.exception("Task %s failed", task_id)
        else:
            logger.info("Task %s finished: %s", task_id, outcome.value)
