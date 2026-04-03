from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone
from typing import Any

import httpx

from utheon_scraper.config import AppConfig
from utheon_scraper.email_extractor import extract_email
from utheon_scraper.models import CreatorProfile, PlatformError
from utheon_scraper.platforms.base import BaseScraper
from utheon_scraper.utils.rate_limiter import delay, with_retry

logger = logging.getLogger(__name__)


class TikTokScraper(BaseScraper):
    """
    TikTok scraper using the TikTokApi package (Playwright-based).
    Requires: pip install TikTokApi playwright && playwright install chromium
    """

    def __init__(self, config: AppConfig, http_client: httpx.Client) -> None:
        self._config = config
        self._http = http_client
        self._delay = config.rate_limiting.tiktok_delay_seconds
        self._retries = config.rate_limiting.max_retries
        self._backoff = config.rate_limiting.retry_backoff_seconds
        self._api: Any = None

    def _get_api(self):
        if self._api is not None:
            return self._api
        try:
            from TikTokApi import TikTokApi
            import asyncio

            # TikTokApi v6+ uses async context manager
            # We run it sync via asyncio
            self._api = TikTokApi()
            return self._api
        except ImportError:
            raise PlatformError(
                "TikTok support requires additional packages. Run:\n"
                "  pip install TikTokApi playwright\n"
                "  playwright install chromium"
            )

    def search_creators(self, keyword: str, max_results: int) -> list[CreatorProfile]:
        import asyncio

        label = f"TikTok | keyword={keyword!r}"
        logger.info("%s | Searching users", label)

        try:
            profiles = asyncio.run(self._async_search(keyword, max_results, label))
        except PlatformError:
            raise
        except Exception as exc:
            raise PlatformError(f"TikTok search failed for keyword '{keyword}': {exc}") from exc

        logger.info("%s | Found %d profiles", label, len(profiles))
        return profiles

    async def _async_search(self, keyword: str, max_results: int, label: str) -> list[CreatorProfile]:
        try:
            from TikTokApi import TikTokApi
        except ImportError:
            raise PlatformError(
                "TikTok support requires: pip install TikTokApi playwright && playwright install chromium"
            )

        profiles: list[CreatorProfile] = []

        async with TikTokApi() as api:
            await api.create_sessions(headless=True, num_sessions=1, sleep_after=3)

            try:
                async for user in api.search.users(keyword, count=max_results):
                    try:
                        profile = await self._build_profile(api, user, keyword, label)
                        if profile:
                            profiles.append(profile)
                    except Exception as exc:
                        logger.warning("%s | Skipping user: %s", label, exc)
                        logger.debug("%s | detail", label, exc_info=True)
                    import asyncio as _asyncio
                    await _asyncio.sleep(self._delay)
            except Exception as exc:
                logger.warning("%s | Search iteration error: %s", label, exc)

        return profiles

    async def _build_profile(self, api, user, keyword: str, label: str) -> CreatorProfile | None:
        try:
            user_info = user.as_dict
        except Exception:
            user_info = {}

        # TikTokApi user dict structure
        user_data = user_info.get("user", user_info)
        stats = user_info.get("stats", {})

        username = user_data.get("uniqueId", "") or user_data.get("username", "")
        display_name = user_data.get("nickname", username)
        bio = user_data.get("signature", "")
        follower_count = stats.get("followerCount") or user_data.get("followerCount")
        if follower_count is not None:
            follower_count = int(follower_count)

        if not username:
            return None

        profile_url = f"https://www.tiktok.com/@{username}"
        logger.info("%s | Fetching profile: @%s", label, username)

        # Get recent videos for last post date and engagement
        last_post_date: date | None = None
        engagement_rate: float | None = None
        try:
            profile_obj = api.user(username=username)
            recent_likes = []
            recent_comments = []
            count = 0
            async for video in profile_obj.videos(count=5):
                v = video.as_dict
                create_time = v.get("createTime")
                if create_time and count == 0:
                    last_post_date = datetime.fromtimestamp(int(create_time), tz=timezone.utc).date()
                vstats = v.get("stats", {})
                recent_likes.append(vstats.get("diggCount", 0))
                recent_comments.append(vstats.get("commentCount", 0))
                count += 1

            if count >= 2 and follower_count and follower_count > 0:
                avg_likes = sum(recent_likes) / len(recent_likes)
                avg_comments = sum(recent_comments) / len(recent_comments)
                engagement_rate = round((avg_likes + avg_comments) / follower_count, 4)
        except Exception as exc:
            logger.debug("%s | Could not fetch videos for @%s: %s", label, username, exc)

        email, email_sources = extract_email(
            bio=bio,
            external_url=None,
            link_in_bio_domains=self._config.scraping.link_in_bio_domains,
            follow_links=self._config.scraping.linktree_follow,
            client=self._http,
        )
        if email:
            logger.info("%s | Email found (%s): %s", label, ", ".join(email_sources), email)

        return CreatorProfile(
            display_name=display_name,
            username=username,
            platform="tiktok",
            follower_count=follower_count,
            bio=bio,
            profile_url=profile_url,
            last_post_date=last_post_date,
            engagement_rate=engagement_rate,
            email=email,
            source_keywords=[keyword],
            raw_email_sources=email_sources,
        )
