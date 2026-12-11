"""Реализация ``SearchClient`` поверх Tavily Search API."""

from __future__ import annotations

from collections.abc import Mapping

import httpx

from tg_ai_admin.search.base import SearchError, SearchResult

TAVILY_URL = "https://api.tavily.com/search"


class TavilySearchClient:
    """Клиент Tavily для поиска текстов и картинок."""

    def __init__(self, api_key: str, client: httpx.AsyncClient, url: str = TAVILY_URL) -> None:
        """Создать клиент.

        Args:
            api_key: Ключ Tavily.
            client: Общий ``httpx.AsyncClient``.
            url: Адрес API (переопределяется в тестах).
        """
        self._api_key = api_key
        self._client = client
        self._url = url

    async def _search(
        self, query: str, max_results: int, *, include_images: bool
    ) -> Mapping[str, object]:
        """Выполнить запрос и вернуть JSON-объект ответа."""
        payload: dict[str, object] = {
            "query": query,
            "max_results": max_results,
            "include_images": include_images,
        }
        try:
            response = await self._client.post(
                self._url,
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SearchError(f"Tavily request failed: {exc}") from exc
        if not isinstance(data, dict):
            raise SearchError("Tavily returned an unexpected payload")
        return data

    async def search_text(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Найти актуальные текстовые материалы по запросу."""
        data = await self._search(query, max_results, include_images=False)
        raw = data.get("results")
        results: list[SearchResult] = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                url = item.get("url")
                if not isinstance(url, str):
                    continue
                title = item.get("title")
                content = item.get("content")
                results.append(
                    SearchResult(
                        title=title if isinstance(title, str) else "",
                        url=url,
                        content=content if isinstance(content, str) else "",
                    )
                )
        return results

    async def search_images(self, query: str, max_results: int = 8) -> list[str]:
        """Найти URL картинок по запросу."""
        data = await self._search(query, max_results, include_images=True)
        raw = data.get("images")
        urls: list[str] = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, str):
                    urls.append(item)
                elif isinstance(item, dict) and isinstance(item.get("url"), str):
                    urls.append(item["url"])
        return urls[:max_results]
