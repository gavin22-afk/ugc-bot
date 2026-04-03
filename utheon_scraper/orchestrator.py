from __future__ import annotations

import logging
from datetime import date, timedelta

import httpx

from utheon_scraper.config import AppConfig
from utheon_scraper.models import CreatorProfile, PlatformError, QuotaExceededError
from utheon_scraper.utils.http_client import make_client

logger = logging.getLogger(__name__)


def _make_scraper(platform: str, config: AppConfig, http_client: httpx.Client):
    if platform == "youtube":
        from utheon_scraper.platforms.youtube import YouTubeScraper
        return YouTubeScraper(config, http_client)
    if platform == "instagram":
        from utheon_scraper.platforms.instagram import InstagramScraper
        return InstagramScraper(config, http_client)
    if platform == "tiktok":
        from utheon_scraper.platforms.tiktok import TikTokScraper
        return TikTokScraper(config, http_client)
    raise ValueError(f"Unknown platform: {platform}")


def run_scrape(config: AppConfig) -> tuple[list[CreatorProfile], list[CreatorProfile], int, int, bool]:
    """
    Returns (deduped, filtered, total_raw, total_with_email, had_errors).
    """
    http_client = make_client()
    scrapers = {}
    had_errors = False

    for platform in config.platforms:
        try:
            scrapers[platform] = _make_scraper(platform, config, http_client)
        except Exception as exc:
            logger.error("Failed to initialize %s scraper: %s", platform, exc)
            had_errors = True

    all_profiles: list[CreatorProfile] = []

    for keyword in config.keywords:
        for platform, scraper in scrapers.items():
            try:
                results = scraper.search_creators(keyword, config.scraping.results_per_keyword)
                all_profiles.extend(results)
            except QuotaExceededError as exc:
                logger.error("%s | %s — skipping remaining %s requests.", platform, exc, platform)
                del scrapers[platform]
                had_errors = True
                break
            except PlatformError as exc:
                logger.error("%s | keyword=%r | Platform error: %s", platform, keyword, exc)
                had_errors = True
            except Exception as exc:
                logger.error("%s | keyword=%r | Unexpected error: %s", platform, keyword, exc)
                logger.debug("detail", exc_info=True)
                had_errors = True

    total_raw = len(all_profiles)
    deduped = _deduplicate(all_profiles)
    filtered = _apply_filters(deduped, config)
    total_with_email = sum(1 for p in deduped if p.email)

    return deduped, filtered, total_raw, total_with_email, had_errors


def _deduplicate(profiles: list[CreatorProfile]) -> list[CreatorProfile]:
    seen: dict[tuple[str, str], CreatorProfile] = {}
    for profile in profiles:
        key = profile.dedup_key()
        if key in seen:
            seen[key].merge_keywords(profile)
        else:
            seen[key] = profile
    result = list(seen.values())
    logger.info("Deduplication: %d raw -> %d unique profiles", len(profiles), len(result))
    return result


def _apply_filters(profiles: list[CreatorProfile], config: AppConfig) -> list[CreatorProfile]:
    f = config.filters
    today = date.today()
    cutoff = today - timedelta(days=f.max_age_days)

    filtered: list[CreatorProfile] = []
    for p in profiles:
        # Follower count filters
        if p.follower_count is None:
            continue
        if p.follower_count < f.min_followers:
            continue
        if p.follower_count > f.max_followers:
            continue

        # Email filter
        if f.require_email and not p.email:
            continue

        # Recency filter
        if p.last_post_date is None or p.last_post_date < cutoff:
            continue

        filtered.append(p)

    # Sort by follower count descending
    filtered.sort(key=lambda p: p.follower_count or 0, reverse=True)
    logger.info("Filtering: %d unique -> %d passed all filters", len(profiles), len(filtered))
    return filtered
