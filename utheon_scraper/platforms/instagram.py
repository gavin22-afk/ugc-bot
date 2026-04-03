from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone

import httpx
import instaloader
from instaloader import Profile, ProfileNotExistsException, QueryReturnedBadContentException

from utheon_scraper.config import AppConfig
from utheon_scraper.email_extractor import extract_email
from utheon_scraper.models import CreatorProfile, PlatformError
from utheon_scraper.platforms.base import BaseScraper
from utheon_scraper.utils.rate_limiter import delay, with_retry

logger = logging.getLogger(__name__)

# Regex to pull usernames from Instagram hashtag explore pages
_USERNAME_RE = re.compile(r'"owner":\s*\{"id":\s*"\d+",\s*"username":\s*"([^"]+)"')
# Alternative pattern for newer IG page structures
_SHORTCODE_OWNER_RE = re.compile(r'"username":"([a-zA-Z0-9_.]+)"')


def _hashtag_from_keyword(keyword: str) -> list[str]:
    """
    Convert a keyword to candidate hashtags.
    Multi-word keywords are split and each word tried individually,
    plus the concatenated version.
    """
    clean = re.sub(r"[^a-z0-9\s]", "", keyword.lower())
    words = clean.split()
    if not words:
        return []
    tags = []
    if len(words) > 1:
        tags.append("".join(words))  # e.g. "studywithme"
    tags.extend(words)  # individual words
    return tags


class InstagramScraper(BaseScraper):
    def __init__(self, config: AppConfig, http_client: httpx.Client) -> None:
        self._config = config
        self._http = http_client
        self._delay = config.rate_limiting.instagram_delay_seconds
        self._retries = config.rate_limiting.max_retries
        self._backoff = config.rate_limiting.retry_backoff_seconds
        self._loader = instaloader.Instaloader(
            quiet=True,
            download_pictures=False,
            download_videos=False,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            post_metadata_txt_pattern="",
            filename_pattern="",
        )

    def search_creators(self, keyword: str, max_results: int) -> list[CreatorProfile]:
        label = f"Instagram | keyword={keyword!r}"
        logger.info("%s | Searching hashtags", label)

        hashtags = _hashtag_from_keyword(keyword)
        usernames: set[str] = set()

        for tag in hashtags:
            if len(usernames) >= max_results:
                break
            found = self._scrape_hashtag_users(tag, label)
            usernames.update(found)
            delay(self._delay)

        logger.info("%s | Found %d candidate usernames", label, len(usernames))

        profiles: list[CreatorProfile] = []
        for username in list(usernames)[:max_results]:
            try:
                profile = self._fetch_profile(username, keyword, label)
                if profile:
                    profiles.append(profile)
            except ProfileNotExistsException:
                logger.debug("%s | Profile not found: %s", label, username)
            except QueryReturnedBadContentException as exc:
                logger.warning("%s | Rate limited fetching %s, backing off", label, username)
                logger.debug("%s | detail: %s", label, exc)
                delay(self._backoff * 2)
            except Exception as exc:
                logger.warning("%s | Skipping %s: %s", label, username, exc)
                logger.debug("%s | detail", label, exc_info=True)
            delay(self._delay)

        logger.info("%s | Fetched %d profiles", label, len(profiles))
        return profiles

    def _scrape_hashtag_users(self, hashtag: str, label: str) -> list[str]:
        url = f"https://www.instagram.com/explore/tags/{hashtag}/"
        try:
            resp = self._http.get(url)
            if resp.status_code == 404:
                logger.debug("%s | Hashtag not found: #%s", label, hashtag)
                return []
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            logger.debug("%s | HTTP error for #%s: %s", label, hashtag, exc)
            return []
        except Exception as exc:
            logger.debug("%s | Failed to fetch #%s: %s", label, hashtag, exc)
            return []

        html = resp.text

        # Try to extract from JSON data embedded in the page
        usernames: list[str] = []

        # Pattern 1: legacy shared data
        match = re.search(r'window\._sharedData\s*=\s*(\{.+?\});</script>', html, re.DOTALL)
        if match:
            import json
            try:
                data = json.loads(match.group(1))
                media = (
                    data.get("entry_data", {})
                    .get("TagPage", [{}])[0]
                    .get("graphql", {})
                    .get("hashtag", {})
                    .get("edge_hashtag_to_media", {})
                    .get("edges", [])
                )
                for edge in media:
                    owner = edge.get("node", {}).get("owner", {})
                    if owner.get("username"):
                        usernames.append(owner["username"])
            except Exception:
                pass

        # Pattern 2: newer embedded JSON
        if not usernames:
            found = _USERNAME_RE.findall(html)
            usernames.extend(found)

        # Pattern 3: username strings in HTML
        if not usernames:
            found = _SHORTCODE_OWNER_RE.findall(html)
            # Filter out common false positives
            skip = {"instagram", "explore", "reels", "stories"}
            usernames.extend(u for u in found if u not in skip and len(u) > 2)

        # Deduplicate while preserving order
        seen: set[str] = set()
        result: list[str] = []
        for u in usernames:
            if u not in seen:
                seen.add(u)
                result.append(u)

        logger.debug("%s | #%s yielded %d usernames", label, hashtag, len(result))
        return result

    def _fetch_profile(self, username: str, keyword: str, label: str) -> CreatorProfile | None:
        logger.info("%s | Fetching profile: @%s", label, username)

        def _load():
            return Profile.from_username(self._loader.context, username)

        profile = with_retry(
            _load,
            max_retries=self._retries,
            backoff_seconds=self._backoff,
            label=f"{label} @{username}",
        )

        follower_count = profile.followers
        bio = profile.biography or ""
        external_url = profile.external_url or None
        display_name = profile.full_name or username
        profile_url = f"https://www.instagram.com/{username}/"

        # Get most recent post date and engagement
        last_post_date: date | None = None
        engagement_rate: float | None = None
        try:
            posts = profile.get_posts()
            recent_likes = []
            recent_comments = []
            post_count = 0
            for post in posts:
                if post_count == 0:
                    last_post_date = post.date_utc.date()
                recent_likes.append(post.likes)
                recent_comments.append(post.comments)
                post_count += 1
                if post_count >= 5:
                    break
                delay(self._delay * 0.5)

            if post_count >= 2 and follower_count and follower_count > 0:
                avg_likes = sum(recent_likes) / len(recent_likes)
                avg_comments = sum(recent_comments) / len(recent_comments)
                engagement_rate = round((avg_likes + avg_comments) / follower_count, 4)
        except Exception as exc:
            logger.debug("%s | Could not fetch posts for @%s: %s", label, username, exc)

        email, email_sources = extract_email(
            bio=bio,
            external_url=external_url,
            link_in_bio_domains=self._config.scraping.link_in_bio_domains,
            follow_links=self._config.scraping.linktree_follow,
            client=self._http,
        )
        if email:
            logger.info("%s | Email found (%s): %s", label, ", ".join(email_sources), email)

        return CreatorProfile(
            display_name=display_name,
            username=username,
            platform="instagram",
            follower_count=follower_count,
            bio=bio,
            profile_url=profile_url,
            last_post_date=last_post_date,
            engagement_rate=engagement_rate,
            email=email,
            source_keywords=[keyword],
            raw_email_sources=email_sources,
        )
