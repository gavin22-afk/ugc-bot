from __future__ import annotations

import time
import logging

logger = logging.getLogger(__name__)


def delay(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def with_retry(
    fn,
    max_retries: int,
    backoff_seconds: float,
    label: str = "",
):
    """
    Call fn(), retrying up to max_retries times on exception.
    Uses exponential backoff: backoff_seconds * 2^attempt.
    Returns the result of fn() on success.
    Raises the last exception if all retries are exhausted.
    """
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                wait = backoff_seconds * (2 ** attempt)
                logger.warning(
                    "%sRetrying in %.0fs (attempt %d/%d): %s",
                    f"{label} | " if label else "",
                    wait,
                    attempt + 1,
                    max_retries,
                    exc,
                )
                time.sleep(wait)
            else:
                logger.debug("%sFailed after %d retries: %s", label, max_retries, exc, exc_info=True)
    raise last_exc
