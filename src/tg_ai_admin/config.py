"""Загрузка и валидация конфигурации приложения."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import dotenv_values

REQUIRED_VARIABLES = ("BOT_TOKEN", "LLM_API_KEY", "SEARCH_API_KEY")
DEFAULT_DB_PATH = Path("tg_ai_admin.sqlite3")
DEFAULT_LLM_BASE_URL = "https://api.openai.com/v1"
DEFAULT_LLM_MODEL = "gpt-4o-mini"


class ConfigError(Exception):
    """Ошибка конфигурации, понятная пользователю (без стектрейса)."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Неизменяемые настройки приложения.

    Attributes:
        bot_token: Токен Telegram-бота.
        llm_api_key: Ключ OpenAI-совместимого LLM API.
        llm_base_url: Базовый URL LLM API.
        llm_model: Название модели.
        search_api_key: Ключ поискового API (Tavily).
        db_path: Путь к файлу SQLite.
        timezone: Часовой пояс (IANA) для cron-расписаний.
        dry_run: Если True, посты не отправляются, а только логируются.
        log_level: Уровень логирования.
    """

    bot_token: str
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    search_api_key: str
    db_path: Path
    timezone: str
    dry_run: bool
    log_level: str


def load_settings(
    *,
    env_file: Path | None,
    db_path: Path | None,
    dry_run: bool,
    log_level: str,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    """Собрать настройки из env-файла, переменных окружения и CLI-аргументов.

    Приоритет: переменные окружения > env-файл. Аргумент ``db_path`` из CLI
    приоритетнее ``DB_PATH``.

    Args:
        env_file: Путь к env-файлу или ``None``.
        db_path: Путь к БД из CLI или ``None``.
        dry_run: Режим тестового прогона.
        log_level: Уровень логирования.
        environ: Источник переменных окружения (по умолчанию ``os.environ``).

    Returns:
        Готовые настройки.

    Raises:
        ConfigError: Файл не найден, отсутствуют обязательные переменные
            или указан неизвестный часовой пояс.
    """
    values: dict[str, str] = {}
    if env_file is not None:
        if not env_file.is_file():
            raise ConfigError(f"Файл окружения не найден: {env_file}")
        values.update({k: v for k, v in dotenv_values(env_file).items() if v is not None})
    values.update(os.environ if environ is None else environ)

    missing = [name for name in REQUIRED_VARIABLES if not values.get(name, "").strip()]
    if missing:
        raise ConfigError(
            "Не заданы обязательные переменные окружения: "
            + ", ".join(missing)
            + ". Заполните их в .env (см. .env.example)."
        )

    timezone = values.get("TIMEZONE", "").strip() or "UTC"
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"Неизвестный часовой пояс TIMEZONE={timezone!r}") from exc

    resolved_db = db_path or Path(values.get("DB_PATH", "").strip() or DEFAULT_DB_PATH)
    return Settings(
        bot_token=values["BOT_TOKEN"].strip(),
        llm_api_key=values["LLM_API_KEY"].strip(),
        llm_base_url=values.get("LLM_BASE_URL", "").strip() or DEFAULT_LLM_BASE_URL,
        llm_model=values.get("LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL,
        search_api_key=values["SEARCH_API_KEY"].strip(),
        db_path=resolved_db,
        timezone=timezone,
        dry_run=dry_run,
        log_level=log_level,
    )
