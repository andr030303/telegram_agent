"""Абстракции веб-поиска: результат, ошибка и интерфейс ``SearchClient``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class SearchError(Exception):
    """Ошибка обращения к поисковому API."""


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Один результат текстового поиска.

    Attributes:
        title: Заголовок страницы.
        url: Адрес страницы.
        content: Выдержка/краткое содержание.
    """

    title: str
    url: str
    content: str


class SearchClient(Protocol):
    """Интерфейс поискового клиента (легко подменяется и мокается в тестах)."""

    async def search_text(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Найти актуальные текстовые материалы по запросу."""
        ...

    async def search_images(self, query: str, max_results: int = 8) -> list[str]:
        """Найти URL картинок по запросу."""
        ...
