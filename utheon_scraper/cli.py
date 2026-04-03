from __future__ import annotations

import logging
import sys

import click
from rich.logging import RichHandler

from utheon_scraper import __version__
from utheon_scraper.config import load_config, apply_cli_overrides
from utheon_scraper.orchestrator import run_scrape
from utheon_scraper.output import write_csv, print_summary


def _setup_logging(level: str) -> None:
    numeric = getattr(logging, level.upper(), logging.INFO)
    handler = RichHandler(rich_tracebacks=True, show_path=False, markup=False, console=__import__("rich.console", fromlist=["Console"]).Console(stderr=True))
    logging.basicConfig(
        level=numeric,
        format="%(message)s",
        datefmt="[%Y-%m-%d %H:%M:%S]",
        handlers=[handler],
    )


@click.command()
@click.option("--config", "config_path", default="config.yaml", show_default=True,
              help="Path to YAML config file.")
@click.option("--keywords", multiple=True, metavar="TEXT",
              help="Override keywords from config. Repeatable.")
@click.option("--platforms", multiple=True, type=click.Choice(["tiktok", "instagram", "youtube"]),
              help="Override platforms from config. Repeatable.")
@click.option("--min-followers", type=int, default=None,
              help="Minimum follower count.")
@click.option("--max-followers", type=int, default=None,
              help="Maximum follower count.")
@click.option("--require-email/--no-require-email", default=None,
              help="Only include creators with a discoverable email.")
@click.option("--max-age-days", type=int, default=None,
              help="Exclude creators who have not posted within this many days.")
@click.option("--output", "output_path", default=None,
              help="Path to write CSV output.")
@click.option("--log-level", default="INFO",
              type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"], case_sensitive=False),
              show_default=True, help="Log verbosity.")
@click.option("--dry-run", is_flag=True, default=False,
              help="Validate config and print planned operations without making requests.")
@click.version_option(__version__, prog_name="utheon-scraper")
def main(
    config_path: str,
    keywords: tuple[str, ...],
    platforms: tuple[str, ...],
    min_followers: int | None,
    max_followers: int | None,
    require_email: bool | None,
    max_age_days: int | None,
    output_path: str | None,
    log_level: str,
    dry_run: bool,
) -> None:
    """
    Scrape education creator profiles from TikTok, Instagram, and YouTube.

    Builds influencer outreach lists with emails, follower counts,
    engagement rates, and recent activity data.
    """
    _setup_logging(log_level)
    logger = logging.getLogger(__name__)

    config = load_config(config_path, platform_override=list(platforms) if platforms else None)
    config = apply_cli_overrides(
        config,
        keywords=keywords or None,
        platforms=None,  # already applied in load_config
        min_followers=min_followers,
        max_followers=max_followers,
        require_email=require_email,
        max_age_days=max_age_days,
        output=output_path,
    )

    if dry_run:
        click.echo("DRY RUN — no network requests will be made.")
        click.echo(f"  Platforms:       {', '.join(config.platforms)}")
        click.echo(f"  Keywords ({len(config.keywords)}):")
        for kw in config.keywords:
            click.echo(f"    - {kw}")
        click.echo(f"  Min followers:   {config.filters.min_followers:,}")
        click.echo(f"  Max followers:   {config.filters.max_followers:,}")
        click.echo(f"  Require email:   {config.filters.require_email}")
        click.echo(f"  Max age (days):  {config.filters.max_age_days}")
        click.echo(f"  Output file:     {config.output.file_path}")
        click.echo(f"  Results/keyword: {config.scraping.results_per_keyword}")
        sys.exit(0)

    logger.info(
        "Starting utheon-scraper v%s | platforms=%s | keywords=%d | output=%s",
        __version__,
        ", ".join(config.platforms),
        len(config.keywords),
        config.output.file_path,
    )

    deduped, filtered, total_raw, total_with_email, had_errors = run_scrape(config)

    try:
        write_csv(filtered, config.output.file_path, config.output.encoding)
        logger.info("CSV written to %s (%d rows)", config.output.file_path, len(filtered))
    except OSError:
        had_errors = True

    print_summary(
        platforms=config.platforms,
        keywords=config.keywords,
        total_raw=total_raw,
        total_deduped=len(deduped),
        total_with_email=total_with_email,
        total_filtered=len(filtered),
        output_file=config.output.file_path,
        had_errors=had_errors,
    )

    sys.exit(2 if had_errors else 0)
