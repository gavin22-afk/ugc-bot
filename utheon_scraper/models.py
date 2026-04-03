from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class CreatorProfile:
    display_name: str
    username: str
    platform: str  # "tiktok" | "instagram" | "youtube"
    follower_count: int | None
    bio: str
    profile_url: str
    last_post_date: date | None = None
    engagement_rate: float | None = None
    email: str | None = None
    source_keywords: list[str] = field(default_factory=list)
    raw_email_sources: list[str] = field(default_factory=list)

    def dedup_key(self) -> tuple[str, str]:
        return (self.platform, self.username.lower().lstrip("@"))

    def merge_keywords(self, other: "CreatorProfile") -> None:
        for kw in other.source_keywords:
            if kw not in self.source_keywords:
                self.source_keywords.append(kw)


class PlatformError(Exception):
    """Raised when an entire platform scrape operation fails unrecoverably."""
    pass


class QuotaExceededError(PlatformError):
    """Raised when an API quota is exhausted."""
    pass
