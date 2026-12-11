"""Командная строка: разбор аргументов, логирование и запуск."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.utils.token import TokenValidationError

from tg_ai_admin.bot.app import run_bot
from tg_ai_admin.config import ConfigError, load_settings

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
DEFAULT_ENV_FILE = Path(".env")


def build_parser() -> argparse.ArgumentParser:
    """Создать парсер аргументов командной строки."""
    parser = argparse.ArgumentParser(
        prog="tg-ai-admin",
        description="Многопользовательский Telegram-бот — AI-администратор каналов.",
    )
    parser.add_argument("--db-path", type=Path, default=None, help="путь к файлу SQLite")
    parser.add_argument(
        "--env-file", type=Path, default=None, help="путь к env-файлу (по умолчанию ./.env)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="тестовый прогон: посты не отправляются в Telegram, а пишутся в лог",
    )
    parser.add_argument(
        "--log-level", type=str.upper, choices=LOG_LEVELS, default="INFO", help="уровень логов"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа.

    Args:
        argv: Аргументы (по умолчанию ``sys.argv[1:]``).

    Returns:
        Код возврата процесса: 0 — успех, 1 — ошибка запуска, 2 — ошибка конфигурации.
    """
    args = build_parser().parse_args(argv)
    env_file: Path | None = args.env_file
    if env_file is None and DEFAULT_ENV_FILE.is_file():
        env_file = DEFAULT_ENV_FILE

    try:
        settings = load_settings(
            env_file=env_file,
            db_path=args.db_path,
            dry_run=args.dry_run,
            log_level=args.log_level,
        )
    except ConfigError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        asyncio.run(run_bot(settings))
    except KeyboardInterrupt:
        return 0
    except (TokenValidationError, TelegramUnauthorizedError):
        print(
            "Ошибка конфигурации: BOT_TOKEN недействителен. Проверьте токен у @BotFather.",
            file=sys.stderr,
        )
        return 2
    return 0
