"""Проверка загрузчика картинок и Tavily-клиента на мок-транспорте httpx."""

from __future__ import annotations

import httpx
import pytest

from tg_ai_admin.search.base import SearchError
from tg_ai_admin.search.images import HttpxImageFetcher
from tg_ai_admin.search.tavily import TavilySearchClient


def _client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


@pytest.mark.parametrize(
    ("status", "content_type", "body", "ok"),
    [
        (200, "image/png", b"data", True),
        (200, "image/jpeg; charset=binary", b"data", True),
        (404, "image/png", b"data", False),
        (200, "text/html", b"<html>", False),
        (200, "image/svg+xml", b"<svg/>", False),
        (200, "image/png", b"", False),
    ],
)
async def test_image_fetcher_validates_response(
    status: int, content_type: str, body: bytes, ok: bool
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, headers={"content-type": content_type}, content=body)

    async with _client(httpx.MockTransport(handler)) as client:
        image = await HttpxImageFetcher(client).fetch("https://img.example/x")
    assert (image is not None) is ok


async def test_image_fetcher_rejects_oversized_and_network_errors() -> None:
    def big(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "image/png"}, content=b"x" * 10)

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network", request=request)

    async with _client(httpx.MockTransport(big)) as client:
        assert await HttpxImageFetcher(client, max_bytes=5).fetch("https://a/b") is None
    async with _client(httpx.MockTransport(broken)) as client:
        assert await HttpxImageFetcher(client).fetch("https://a/b") is None


async def test_tavily_parses_results_and_images() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer key"
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "T", "url": "https://a", "content": "C"},
                    {"title": "no url"},
                    "garbage",
                ],
                "images": ["https://i/1", {"url": "https://i/2"}, 5],
            },
        )

    async with _client(httpx.MockTransport(handler)) as client:
        tavily = TavilySearchClient("key", client)
        results = await tavily.search_text("q")
        images = await tavily.search_images("q")
    assert [(r.title, r.url, r.content) for r in results] == [("T", "https://a", "C")]
    assert images == ["https://i/1", "https://i/2"]


async def test_tavily_http_error_becomes_search_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={})

    async with _client(httpx.MockTransport(handler)) as client:
        with pytest.raises(SearchError):
            await TavilySearchClient("key", client).search_text("q")
