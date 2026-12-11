"""Разбор и валидация cron-выражений."""

from __future__ import annotations

from datetime import tzinfo

from apscheduler.triggers.cron import CronTrigger


class InvalidCronError(ValueError):
    """Невалидное cron-выражение."""


def build_trigger(expression: str, timezone: tzinfo) -> CronTrigger:
    """Построить ``CronTrigger`` из пятиполевого cron-выражения.

    Args:
        expression: Выражение вида ``"0 12 * * *"``.
        timezone: Часовой пояс расписания.

    Raises:
        InvalidCronError: Выражение не удалось разобрать.
    """
    try:
        trigger: CronTrigger = CronTrigger.from_crontab(expression, timezone=timezone)
    except ValueError as exc:
        raise InvalidCronError(f"Invalid cron expression {expression!r}: {exc}") from exc
    return trigger
