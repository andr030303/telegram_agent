"""Репозиторий SQLite: каналы, задачи и история публикаций.

Все пользовательские методы принимают ``owner_user_id`` и фильтруют данные
строго по нему — это основа изоляции прав между пользователями. Методы
``get_task_by_id`` и ``list_active_tasks`` предназначены только для
планировщика (системный код) и не вызываются из обработчиков команд.
"""

from __future__ import annotations

from pathlib import Path

import aiosqlite

from tg_ai_admin.db.models import Channel, Task

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    chat_id INTEGER NOT NULL,
    owner_user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    PRIMARY KEY (chat_id, owner_user_id)
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number INTEGER NOT NULL,
    owner_user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    topic TEXT NOT NULL,
    cron TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE (owner_user_id, number),
    FOREIGN KEY (chat_id, owner_user_id)
        REFERENCES channels (chat_id, owner_user_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS published_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    content_hash TEXT NOT NULL,
    image_url TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_posts_hash ON published_posts (task_id, content_hash);
CREATE INDEX IF NOT EXISTS idx_posts_image ON published_posts (task_id, image_url);
"""

_TASK_SELECT = """
SELECT t.id, t.number, t.owner_user_id, t.chat_id, c.title, t.topic, t.cron, t.active
FROM tasks t
JOIN channels c ON c.chat_id = t.chat_id AND c.owner_user_id = t.owner_user_id
"""


class ChannelNotFoundError(LookupError):
    """Канал не найден среди каналов указанного владельца."""


def _row_to_task(row: aiosqlite.Row) -> Task:
    """Преобразовать строку результата в ``Task``."""
    return Task(
        id=int(row[0]),
        number=int(row[1]),
        owner_user_id=int(row[2]),
        chat_id=int(row[3]),
        channel_title=str(row[4]),
        topic=str(row[5]),
        cron=str(row[6]),
        active=bool(row[7]),
    )


class Repository:
    """Асинхронный репозиторий поверх одного соединения ``aiosqlite``."""

    def __init__(self, db_path: Path | str) -> None:
        """Создать репозиторий (соединение открывается в ``connect``)."""
        self._db_path = str(db_path)
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Открыть соединение и создать схему, если её нет."""
        conn = await aiosqlite.connect(self._db_path)
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.executescript(SCHEMA)
        await conn.commit()
        self._conn = conn

    async def close(self) -> None:
        """Закрыть соединение."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def _db(self) -> aiosqlite.Connection:
        """Активное соединение; ошибка, если ``connect`` не вызывали."""
        if self._conn is None:
            raise RuntimeError("Repository is not connected; call connect() first")
        return self._conn

    # ------------------------------------------------------------- каналы

    async def upsert_channel(self, chat_id: int, owner_user_id: int, title: str) -> None:
        """Привязать канал к владельцу (или обновить название)."""
        await self._db.execute(
            "INSERT INTO channels (chat_id, owner_user_id, title) VALUES (?, ?, ?) "
            "ON CONFLICT (chat_id, owner_user_id) DO UPDATE SET title = excluded.title",
            (chat_id, owner_user_id, title),
        )
        await self._db.commit()

    async def remove_channel(self, chat_id: int) -> None:
        """Удалить канал (бота убрали из канала) вместе с задачами и историей."""
        await self._db.execute("DELETE FROM channels WHERE chat_id = ?", (chat_id,))
        await self._db.commit()

    async def list_channels(self, owner_user_id: int) -> list[Channel]:
        """Вернуть каналы только указанного владельца."""
        async with self._db.execute(
            "SELECT chat_id, owner_user_id, title FROM channels "
            "WHERE owner_user_id = ? ORDER BY title",
            (owner_user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [Channel(int(r[0]), int(r[1]), str(r[2])) for r in rows]

    # ------------------------------------------------------------- задачи

    async def create_task(self, owner_user_id: int, chat_id: int, topic: str, cron: str) -> Task:
        """Создать задачу в канале владельца.

        Raises:
            ChannelNotFoundError: Канал не принадлежит ``owner_user_id``.
        """
        try:
            cursor = await self._db.execute(
                "INSERT INTO tasks (number, owner_user_id, chat_id, topic, cron) "
                "SELECT COALESCE(MAX(number), 0) + 1, ?, ?, ?, ? FROM tasks "
                "WHERE owner_user_id = ?",
                (owner_user_id, chat_id, topic, cron, owner_user_id),
            )
        except aiosqlite.IntegrityError as exc:
            raise ChannelNotFoundError(f"Channel {chat_id} not found for user") from exc
        await self._db.commit()
        task = await self.get_task_by_id(cursor.lastrowid or 0)
        if task is None:  # pragma: no cover - защитная проверка
            raise RuntimeError("Task was not persisted")
        return task

    async def list_tasks(self, owner_user_id: int) -> list[Task]:
        """Вернуть задачи только указанного владельца."""
        async with self._db.execute(
            _TASK_SELECT + " WHERE t.owner_user_id = ? ORDER BY t.number",
            (owner_user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_task(r) for r in rows]

    async def get_task(self, owner_user_id: int, number: int) -> Task | None:
        """Найти задачу по пользовательскому номеру у конкретного владельца."""
        async with self._db.execute(
            _TASK_SELECT + " WHERE t.owner_user_id = ? AND t.number = ?",
            (owner_user_id, number),
        ) as cursor:
            row = await cursor.fetchone()
        return _row_to_task(row) if row is not None else None

    async def set_task_active(self, owner_user_id: int, number: int, active: bool) -> Task | None:
        """Поставить задачу на паузу / возобновить. ``None``, если задачи нет у владельца."""
        await self._db.execute(
            "UPDATE tasks SET active = ? WHERE owner_user_id = ? AND number = ?",
            (int(active), owner_user_id, number),
        )
        await self._db.commit()
        return await self.get_task(owner_user_id, number)

    async def delete_task(self, owner_user_id: int, number: int) -> Task | None:
        """Удалить задачу владельца; вернуть удалённую задачу или ``None``."""
        task = await self.get_task(owner_user_id, number)
        if task is None:
            return None
        await self._db.execute(
            "DELETE FROM tasks WHERE id = ? AND owner_user_id = ?", (task.id, owner_user_id)
        )
        await self._db.commit()
        return task

    async def get_task_by_id(self, task_id: int) -> Task | None:
        """Системный метод для планировщика: задача по внутреннему id."""
        async with self._db.execute(_TASK_SELECT + " WHERE t.id = ?", (task_id,)) as cursor:
            row = await cursor.fetchone()
        return _row_to_task(row) if row is not None else None

    async def list_active_tasks(self) -> list[Task]:
        """Системный метод для планировщика: все активные задачи всех владельцев."""
        async with self._db.execute(_TASK_SELECT + " WHERE t.active = 1") as cursor:
            rows = await cursor.fetchall()
        return [_row_to_task(r) for r in rows]

    # ------------------------------------------------------ история постов

    async def has_post_hash(self, task_id: int, content_hash: str) -> bool:
        """Был ли уже опубликован пост с таким хэшем текста в рамках задачи."""
        async with self._db.execute(
            "SELECT 1 FROM published_posts WHERE task_id = ? AND content_hash = ? LIMIT 1",
            (task_id, content_hash),
        ) as cursor:
            return await cursor.fetchone() is not None

    async def has_image_url(self, task_id: int, image_url: str) -> bool:
        """Отправлялась ли уже эта картинка в рамках задачи."""
        async with self._db.execute(
            "SELECT 1 FROM published_posts WHERE task_id = ? AND image_url = ? LIMIT 1",
            (task_id, image_url),
        ) as cursor:
            return await cursor.fetchone() is not None

    async def record_post(self, task_id: int, content_hash: str, image_url: str | None) -> None:
        """Сохранить факт публикации (хэш текста и URL картинки)."""
        await self._db.execute(
            "INSERT INTO published_posts (task_id, content_hash, image_url) VALUES (?, ?, ?)",
            (task_id, content_hash, image_url),
        )
        await self._db.commit()
