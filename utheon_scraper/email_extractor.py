from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)

# Image extensions and placeholder domains to discard
_BAD_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico"}
_BAD_DOMAINS = {"example.com", "sentry.io", "email.com", "domain.com", "yoursite.com"}
_BAD_LOCAL_PARTS = {"youremail", "email", "name", "user", "yourname", "info"}


def _is_valid_email(email: str) -> bool:
    if not re.fullmatch(
        r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", email
    ):
        return False
    parts = email.lower().rsplit("@", 1)
    local, domain = parts[0], parts[1]
    # Reject image-extension-lookalike domains
    if any(domain.endswith(ext) for ext in _BAD_EXTENSIONS):
        return False
    if domain in _BAD_DOMAINS:
        return False
    if local in _BAD_LOCAL_PARTS:
        return False
    # Reject "placeholder" patterns like name@email or youremail@anything
    if "@email" in email.lower() or local.startswith("youremail"):
        return False
    return True


def _extract_emails_from_text(text: str) -> list[str]:
    found = EMAIL_REGEX.findall(text)
    return [e for e in found if _is_valid_email(e)]


def _find_link_in_bio_url(bio: str, external_url: str | None, domains: list[str]) -> str | None:
    candidates: list[str] = []
    if external_url:
        candidates.append(external_url)
    candidates.extend(re.findall(r"https?://\S+", bio))

    for url in candidates:
        parsed = urlparse(url)
        host = parsed.netloc.lower().lstrip("www.")
        if any(host == d or host.endswith("." + d) for d in domains):
            return url
    return None


def _fetch_page_emails(url: str, client: httpx.Client) -> list[str]:
    try:
        resp = client.get(url, follow_redirects=True)
        resp.raise_for_status()
    except Exception as exc:
        logger.debug("Link-in-bio fetch failed for %s: %s", url, exc)
        return []

    html = resp.text
    # Search raw HTML for mailto: links
    mailto_emails = re.findall(r'mailto:([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})', html)

    # Parse visible text
    soup = BeautifulSoup(html, "lxml")
    visible_text = soup.get_text(separator=" ")
    text_emails = _extract_emails_from_text(visible_text)

    all_emails = mailto_emails + text_emails
    return [e for e in all_emails if _is_valid_email(e)]


def extract_email(
    bio: str,
    external_url: str | None,
    link_in_bio_domains: list[str],
    follow_links: bool,
    client: httpx.Client,
) -> tuple[str | None, list[str]]:
    """
    Returns (email, sources) where sources is a list of where the email was found.
    """
    # Stage 1: bio text
    bio_emails = _extract_emails_from_text(bio)
    if bio_emails:
        logger.debug("Email found in bio: %s", bio_emails[0])
        return bio_emails[0], ["bio"]

    if not follow_links:
        return None, []

    # Stage 2: follow link-in-bio URL
    lib_url = _find_link_in_bio_url(bio, external_url, link_in_bio_domains)
    if lib_url:
        parsed = urlparse(lib_url)
        source_domain = parsed.netloc.lstrip("www.")
        logger.debug("Following link-in-bio: %s", lib_url)
        page_emails = _fetch_page_emails(lib_url, client)
        if page_emails:
            logger.debug("Email found on %s: %s", source_domain, page_emails[0])
            return page_emails[0], [source_domain]

    return None, []
