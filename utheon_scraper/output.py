from __future__ import annotations

import csv
import sys
from io import StringIO
from pathlib import Path

from utheon_scraper.models import CreatorProfile

CSV_COLUMNS = [
    "display_name",
    "username",
    "platform",
    "follower_count",
    "email",
    "bio",
    "profile_url",
    "last_post_date",
    "engagement_rate",
    "source_keyword",
]


def _profile_to_row(p: CreatorProfile) -> dict:
    bio_clean = (p.bio or "").replace("\n", " | ").replace("\r", "")
    engagement = f"{p.engagement_rate:.4f}" if p.engagement_rate is not None else ""
    last_post = p.last_post_date.isoformat() if p.last_post_date else ""
    return {
        "display_name": p.display_name,
        "username": p.username,
        "platform": p.platform,
        "follower_count": p.follower_count if p.follower_count is not None else "",
        "email": p.email or "",
        "bio": bio_clean,
        "profile_url": p.profile_url,
        "last_post_date": last_post,
        "engagement_rate": engagement,
        "source_keyword": " | ".join(p.source_keywords),
    }


def write_csv(profiles: list[CreatorProfile], file_path: str, encoding: str = "utf-8") -> None:
    path = Path(file_path)

    def _write(dest):
        writer = csv.DictWriter(dest, fieldnames=CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for p in profiles:
            writer.writerow(_profile_to_row(p))

    try:
        with path.open("w", newline="", encoding=encoding) as f:
            _write(f)
    except OSError as exc:
        # Fallback: write to stdout
        print(f"ERROR: Could not write to {file_path}: {exc}", file=sys.stderr)
        print("Falling back to stdout:", file=sys.stderr)
        buf = StringIO()
        _write(buf)
        print(buf.getvalue())
        raise


def print_summary(
    platforms: list[str],
    keywords: list[str],
    total_raw: int,
    total_deduped: int,
    total_with_email: int,
    total_filtered: int,
    output_file: str,
    had_errors: bool,
) -> None:
    line = "━" * 42
    print(line)
    print("  utheon-scraper results summary")
    print(line)
    print(f"  Platforms scraped:           {', '.join(p.capitalize() for p in platforms)}")
    print(f"  Keywords searched:           {len(keywords)}")
    print(f"  Total profiles found (raw):  {total_raw}")
    print(f"  After deduplication:         {total_deduped}")
    print(f"  Profiles with email:         {total_with_email}")
    print(f"  Passed all filters:          {total_filtered}")
    print(f"  Output file:                 {output_file}")
    print(line)
    if had_errors:
        print("  WARNINGS: Some platforms/keywords were skipped due to errors.")
        print("            Check logs above for details.")
        print(line)
