from __future__ import annotations

from abc import ABC, abstractmethod

from utheon_scraper.models import CreatorProfile


class BaseScraper(ABC):
    @abstractmethod
    def search_creators(self, keyword: str, max_results: int) -> list[CreatorProfile]:
        """
        Search for creators matching `keyword`.
        Returns up to `max_results` CreatorProfile objects.
        Handles its own rate limiting internally.
        Raises PlatformError on unrecoverable platform-level failures.
        """
        ...
