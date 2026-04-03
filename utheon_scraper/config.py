from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml


VALID_PLATFORMS = {"tiktok", "instagram", "youtube"}


@dataclass
class FilterConfig:
    min_followers: int = 5000
    max_followers: int = 200000
    require_email: bool = True
    max_age_days: int = 30


@dataclass
class OutputConfig:
    file_path: str = "output.csv"
    encoding: str = "utf-8"


@dataclass
class RateLimitConfig:
    tiktok_delay_seconds: float = 2.5
    instagram_delay_seconds: float = 3.0
    youtube_delay_seconds: float = 1.0
    max_retries: int = 3
    retry_backoff_seconds: float = 5.0


@dataclass
class ApiKeysConfig:
    youtube_data_api_v3: str = ""


@dataclass
class ScrapingConfig:
    results_per_keyword: int = 20
    linktree_follow: bool = True
    link_in_bio_domains: list[str] = field(default_factory=lambda: [
        "linktr.ee", "koji.to", "beacons.ai", "allmylinks.com",
        "bio.site", "tap.bio", "linkin.bio", "stan.store", "campsite.bio",
    ])


@dataclass
class AppConfig:
    keywords: list[str]
    platforms: list[str]
    filters: FilterConfig
    output: OutputConfig
    rate_limiting: RateLimitConfig
    api_keys: ApiKeysConfig
    scraping: ScrapingConfig


def load_config(path: str, platform_override: list[str] | None = None) -> AppConfig:
    config_path = Path(path)
    if not config_path.exists():
        print(f"ERROR: Config file not found: {path}", file=sys.stderr)
        sys.exit(1)

    with config_path.open() as f:
        raw = yaml.safe_load(f)

    if not isinstance(raw, dict):
        print("ERROR: Config file is empty or not valid YAML.", file=sys.stderr)
        sys.exit(1)

    errors: list[str] = []

    # Keywords
    keywords = raw.get("keywords", [])
    if not keywords or not isinstance(keywords, list):
        errors.append("'keywords' must be a non-empty list of strings.")
    keywords = [str(k) for k in keywords]

    # Platforms — CLI override applied before validation so API key checks are accurate
    if platform_override:
        raw["platforms"] = platform_override
    platforms = raw.get("platforms", list(VALID_PLATFORMS))
    if not isinstance(platforms, list) or not platforms:
        errors.append("'platforms' must be a non-empty list.")
    invalid = [p for p in platforms if p not in VALID_PLATFORMS]
    if invalid:
        errors.append(f"Invalid platforms: {invalid}. Must be one of {sorted(VALID_PLATFORMS)}.")

    # Filters
    f = raw.get("filters", {})
    min_f = f.get("min_followers", 5000)
    max_f = f.get("max_followers", 200000)
    require_email = f.get("require_email", True)
    max_age_days = f.get("max_age_days", 30)

    if not isinstance(min_f, int) or min_f < 0:
        errors.append("'filters.min_followers' must be a non-negative integer.")
    if not isinstance(max_f, int) or max_f <= 0:
        errors.append("'filters.max_followers' must be a positive integer.")
    if isinstance(min_f, int) and isinstance(max_f, int) and max_f <= min_f:
        errors.append("'filters.max_followers' must be greater than 'filters.min_followers'.")
    if not isinstance(max_age_days, int) or max_age_days < 1:
        errors.append("'filters.max_age_days' must be an integer >= 1.")

    # Scraping
    sc = raw.get("scraping", {})
    results_per_keyword = sc.get("results_per_keyword", 20)
    if not isinstance(results_per_keyword, int) or not (1 <= results_per_keyword <= 50):
        errors.append("'scraping.results_per_keyword' must be an integer between 1 and 50.")

    # API keys
    ak = raw.get("api_keys", {})
    yt_key = ak.get("youtube_data_api_v3", "")
    if "youtube" in platforms and not yt_key:
        errors.append(
            "'api_keys.youtube_data_api_v3' is required when 'youtube' is in platforms. "
            "Get a free key at console.cloud.google.com (enable YouTube Data API v3)."
        )

    if errors:
        print("ERROR: Configuration validation failed:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    rl = raw.get("rate_limiting", {})
    out = raw.get("output", {})

    return AppConfig(
        keywords=keywords,
        platforms=platforms,
        filters=FilterConfig(
            min_followers=min_f,
            max_followers=max_f,
            require_email=require_email,
            max_age_days=max_age_days,
        ),
        output=OutputConfig(
            file_path=out.get("file_path", "output.csv"),
            encoding=out.get("encoding", "utf-8"),
        ),
        rate_limiting=RateLimitConfig(
            tiktok_delay_seconds=rl.get("tiktok_delay_seconds", 2.5),
            instagram_delay_seconds=rl.get("instagram_delay_seconds", 3.0),
            youtube_delay_seconds=rl.get("youtube_delay_seconds", 1.0),
            max_retries=rl.get("max_retries", 3),
            retry_backoff_seconds=rl.get("retry_backoff_seconds", 5.0),
        ),
        api_keys=ApiKeysConfig(
            youtube_data_api_v3=yt_key,
        ),
        scraping=ScrapingConfig(
            results_per_keyword=results_per_keyword,
            linktree_follow=sc.get("linktree_follow", True),
            link_in_bio_domains=sc.get("link_in_bio_domains", ScrapingConfig().link_in_bio_domains),
        ),
    )


def apply_cli_overrides(
    config: AppConfig,
    keywords: tuple[str, ...] | None,
    platforms: tuple[str, ...] | None,
    min_followers: int | None,
    max_followers: int | None,
    require_email: bool | None,
    max_age_days: int | None,
    output: str | None,
) -> AppConfig:
    if keywords:
        config.keywords = list(keywords)
    if platforms:
        config.platforms = list(platforms)
    if min_followers is not None:
        config.filters.min_followers = min_followers
    if max_followers is not None:
        config.filters.max_followers = max_followers
    if require_email is not None:
        config.filters.require_email = require_email
    if max_age_days is not None:
        config.filters.max_age_days = max_age_days
    if output:
        config.output.file_path = output
    return config
