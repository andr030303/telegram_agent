"""Веб-поиск и работа с картинками."""

from tg_ai_admin.search.base import SearchClient, SearchError, SearchResult
from tg_ai_admin.search.images import FetchedImage, HttpxImageFetcher, ImageFetcher
from tg_ai_admin.search.tavily import TavilySearchClient

__all__ = [
    "FetchedImage",
    "HttpxImageFetcher",
    "ImageFetcher",
    "SearchClient",
    "SearchError",
    "SearchResult",
    "TavilySearchClient",
]
