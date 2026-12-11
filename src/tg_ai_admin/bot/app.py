"""Сборка зависимостей и запуск бота (composition root)."""

from __future__ import annotations

import logging

import httpx
from aiogram import Bot, Dispatcher

from tg_ai_admin.bot.handlers import build_router
from tg_ai_admin.bot.publisher import TelegramPublisher
from tg_ai_admin.bot.service import CommandService
from tg_ai_admin.config import Settings
from tg_ai_admin.db.repository import Repository
from tg_ai_admin.llm.client import LLMService, OpenAICompatibleBackend
from tg_ai_admin.scheduler.pipeline import PublishPipeline
from tg_ai_admin.scheduler.publisher import DryRunPublisher, Publisher
from tg_ai_admin.scheduler.service import TaskScheduler
from tg_ai_admin.search.images import HttpxImageFetcher
from tg_ai_admin.search.tavily import TavilySearchClient

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; tg-ai-admin/0.1)"


async def run_bot(settings: Settings) -> None:
    """Запустить бота и планировщик; блокируется до остановки polling."""
    repo = Repository(settings.db_path)
    await repo.connect()
    async with httpx.AsyncClient(timeout=30.0, headers={"User-Agent": USER_AGENT}) as http:
        bot = Bot(token=settings.bot_token)
        publisher: Publisher = DryRunPublisher() if settings.dry_run else TelegramPublisher(bot)
        llm = LLMService(
            OpenAICompatibleBackend(
                settings.llm_api_key, settings.llm_base_url, settings.llm_model, http
            )
        )
        pipeline = PublishPipeline(
            repo,
            llm,
            TavilySearchClient(settings.search_api_key, http),
            HttpxImageFetcher(http),
            publisher,
            dry_run=settings.dry_run,
        )
        scheduler = TaskScheduler(repo, pipeline, settings.timezone)
        dispatcher = Dispatcher()
        dispatcher.include_router(build_router(CommandService(repo, llm, scheduler), repo))

        scheduler.start()
        loaded = await scheduler.load_active_tasks()
        logger.info("Scheduler started, %d active task(s) loaded", loaded)
        if settings.dry_run:
            logger.warning("Dry-run mode: posts will NOT be sent to Telegram")
        try:
            await dispatcher.start_polling(bot)
        finally:
            scheduler.shutdown()
            await bot.session.close()
            await repo.close()
