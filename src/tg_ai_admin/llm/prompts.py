"""Системные промпты и сборка пользовательских промптов для LLM."""

from __future__ import annotations

from collections.abc import Sequence

from tg_ai_admin.db.models import Channel
from tg_ai_admin.search.base import SearchResult

INTENT_SYSTEM_PROMPT = """\
Ты — парсер команд бота-администратора Telegram-каналов.
Пользователь пишет на естественном языке. Верни СТРОГО один JSON-объект без markdown:
{
  "action": "create_task" | "list_tasks" | "pause_task" | "resume_task" | "delete_task" | "unknown",
  "channel_title": string | null,
  "topic": string | null,
  "cron": string | null,
  "task_number": integer | null,
  "reply_to_user": string
}
Правила:
- create_task: обязательно topic (о чём постить) и cron. channel_title — название канала из списка
  каналов пользователя (если он не назван и канал один — null).
- cron — стандартное пятиполевое выражение: "минута час день месяц день_недели".
  Примеры: "каждый день в 12:00" -> "0 12 * * *"; "каждые 6 часов" -> "0 */6 * * *";
  "по понедельникам в 9 утра" -> "0 9 * * 1".
- pause_task / resume_task / delete_task: обязательно task_number (число из слов «задача N»).
- list_tasks: показать задачи пользователя.
- unknown: запрос не про управление задачами или не хватает данных; в reply_to_user вежливо
  уточни, что нужно.
- reply_to_user пиши по-русски, кратко.
"""

PLAN_SYSTEM_PROMPT = """\
Ты — редактор Telegram-канала. По теме и найденным свежим материалам напиши пост.
Верни СТРОГО один JSON-объект без markdown:
{
  "need_image": boolean,
  "image_query": string | null,
  "post_text": string
}
Правила:
- need_image=true для новостей, животных, обзоров, путешествий, еды — всего, что выигрывает от
  фото; false для цитат, мыслей, заметок, чисто текстовых форматов.
- image_query — короткий поисковый запрос для картинки (обязателен при need_image=true).
- post_text: опирайся только на предоставленные материалы, не выдумывай факты, пиши живо,
  можно использовать эмодзи. Если need_image=true — не длиннее 1024 символов, иначе — не
  длиннее 4096 символов. Без markdown-разметки.
"""


def build_intent_prompt(text: str, channels: Sequence[Channel]) -> str:
    """Собрать пользовательский промпт для разбора команды.

    В промпт попадают только названия каналов самого пользователя.
    """
    if channels:
        listing = "\n".join(f"- {channel.title}" for channel in channels)
    else:
        listing = "(каналов нет)"
    return f"Каналы пользователя:\n{listing}\n\nСообщение пользователя:\n{text}"


def build_plan_prompt(topic: str, results: Sequence[SearchResult]) -> str:
    """Собрать пользовательский промпт для генерации плана поста."""
    if results:
        sources = "\n\n".join(
            f"[{index}] {item.title}\n{item.url}\n{item.content[:700]}"
            for index, item in enumerate(results, start=1)
        )
    else:
        sources = "(материалов не найдено)"
    return f"Тема поста: {topic}\n\nНайденные материалы:\n{sources}"
