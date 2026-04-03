from __future__ import annotations

import logging
from datetime import date, datetime, timezone

import httpx
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from utheon_scraper.config import AppConfig
from utheon_scraper.email_extractor import extract_email
from utheon_scraper.models import CreatorProfile, PlatformError, QuotaExceededError
from utheon_scraper.platforms.base import BaseScraper
from utheon_scraper.utils.rate_limiter import delay, with_retry

logger = logging.getLogger(__name__)


class YouTubeScraper(BaseScraper):
    def __init__(self, config: AppConfig, http_client: httpx.Client) -> None:
        self._config = config
        self._http = http_client
        self._delay = config.rate_limiting.youtube_delay_seconds
        self._retries = config.rate_limiting.max_retries
        self._backoff = config.rate_limiting.retry_backoff_seconds
        self._yt = build(
            "youtube", "v3",
            developerKey=config.api_keys.youtube_data_api_v3,
            cache_discovery=False,
        )
        self._quota_used = 0

    def _log_quota(self, units: int, operation: str) -> None:
        self._quota_used += units
        logger.debug("YouTube quota: +%d units (%s) | total used: ~%d", units, operation, self._quota_used)

    def search_creators(self, keyword: str, max_results: int) -> list[CreatorProfile]:
        label = f"YouTube | keyword={keyword!r}"
        logger.info("%s | Searching channels", label)

        try:
            channel_ids = self._search_channels(keyword, max_results)
        except QuotaExceededError:
            raise
        except Exception as exc:
            raise PlatformError(f"YouTube search failed for keyword '{keyword}': {exc}") from exc

        profiles: list[CreatorProfile] = []
        for channel_id in channel_ids:
            try:
                profile = self._fetch_channel(channel_id, keyword, label)
                if profile:
                    profiles.append(profile)
            except QuotaExceededError:
                raise
            except Exception as exc:
                logger.warning("%s | Skipping channel %s: %s", label, channel_id, exc)
                logger.debug("%s | channel error detail", label, exc_info=True)
            delay(self._delay)

        logger.info("%s | Found %d profiles", label, len(profiles))
        return profiles

    def _search_channels(self, keyword: str, max_results: int) -> list[str]:
        def _call():
            response = (
                self._yt.search()
                .list(
                    part="snippet",
                    q=keyword,
                    type="channel",
                    maxResults=min(max_results, 50),
                    relevanceLanguage="en",
                )
                .execute()
            )
            self._log_quota(100, "search.list")
            return [
                item["snippet"]["channelId"]
                for item in response.get("items", [])
            ]

        return with_retry(_call, self._retries, self._backoff, label=f"YouTube search '{keyword}'")

    def _fetch_channel(self, channel_id: str, keyword: str, label: str) -> CreatorProfile | None:
        def _call():
            resp = (
                self._yt.channels()
                .list(
                    part="snippet,statistics,brandingSettings",
                    id=channel_id,
                )
                .execute()
            )
            self._log_quota(1, "channels.list")
            return resp

        try:
            data = with_retry(_call, self._retries, self._backoff, label=f"{label} channel {channel_id}")
        except HttpError as exc:
            if exc.resp.status == 403 and "quotaExceeded" in str(exc.content):
                logger.error("YouTube API quota exceeded. Skipping remaining YouTube requests.")
                raise QuotaExceededError("YouTube quota exceeded") from exc
            raise

        items = data.get("items", [])
        if not items:
            return None

        item = items[0]
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})

        display_name = snippet.get("title", "")
        custom_url = snippet.get("customUrl", "")
        description = snippet.get("description", "")

        # Subscriber count may be hidden
        sub_count_str = stats.get("subscriberCount")
        follower_count = int(sub_count_str) if sub_count_str else None

        if custom_url:
            username = custom_url.lstrip("@")
            profile_url = f"https://www.youtube.com/@{username}"
        else:
            username = channel_id
            profile_url = f"https://www.youtube.com/channel/{channel_id}"

        logger.info("%s | Fetching profile: %s (%s)", label, display_name, username)

        last_post_date, engagement_rate = self._fetch_recent_activity(channel_id, label)

        email, email_sources = extract_email(
            bio=description,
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
            platform="youtube",
            follower_count=follower_count,
            bio=description,
            profile_url=profile_url,
            last_post_date=last_post_date,
            engagement_rate=engagement_rate,
            email=email,
            source_keywords=[keyword],
            raw_email_sources=email_sources,
        )

    def _fetch_recent_activity(
        self, channel_id: str, label: str
    ) -> tuple[date | None, float | None]:
        try:
            # Get 5 most recent video IDs
            search_resp = (
                self._yt.search()
                .list(
                    part="snippet",
                    channelId=channel_id,
                    order="date",
                    type="video",
                    maxResults=5,
                )
                .execute()
            )
            self._log_quota(100, "search.list (recent videos)")
            delay(self._delay)

            items = search_resp.get("items", [])
            if not items:
                return None, None

            # Most recent post date from first result
            published_str = items[0]["snippet"].get("publishedAt", "")
            last_post_date: date | None = None
            if published_str:
                last_post_date = datetime.fromisoformat(
                    published_str.replace("Z", "+00:00")
                ).astimezone(timezone.utc).date()

            # Fetch video stats for engagement
            video_ids = [
                item["id"]["videoId"]
                for item in items
                if item.get("id", {}).get("videoId")
            ]
            if not video_ids:
                return last_post_date, None

            videos_resp = (
                self._yt.videos()
                .list(part="statistics", id=",".join(video_ids))
                .execute()
            )
            self._log_quota(1, "videos.list")

            total_likes = 0
            total_comments = 0
            count = 0
            for v in videos_resp.get("items", []):
                vstats = v.get("statistics", {})
                likes = int(vstats.get("likeCount", 0))
                comments = int(vstats.get("commentCount", 0))
                total_likes += likes
                total_comments += comments
                count += 1

            return last_post_date, None  # engagement calculated in orchestrator with follower_count

        except QuotaExceededError:
            raise
        except HttpError as exc:
            if exc.resp.status == 403 and "quotaExceeded" in str(exc.content):
                raise QuotaExceededError("YouTube quota exceeded") from exc
            logger.debug("%s | Failed to fetch recent activity: %s", label, exc)
            return None, None
        except Exception as exc:
            logger.debug("%s | Failed to fetch recent activity: %s", label, exc)
            return None, None
