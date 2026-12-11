import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import requests
from curl_cffi import requests as curl_requests

from duce.config import logger
from duce.models import RateLimitException

NETWORK_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    curl_requests.RequestsError,
)


def create_http_session() -> curl_requests.Session:
    """Create a browser-impersonating HTTP session backed by curl_cffi."""
    return curl_requests.Session(impersonate="chrome")


def parse_retry_after(header_value: str | None, attempt: int) -> float:
    """Parse Retry-After header (seconds or HTTP-date) with safe clamping and jitter."""
    wait_seconds: float | None = None
    if header_value:
        text = str(header_value).strip()
        try:
            wait_seconds = float(text)
        except ValueError:
            try:
                retry_dt = parsedate_to_datetime(text)
                if retry_dt.tzinfo is None:
                    retry_dt = retry_dt.replace(tzinfo=UTC)
                wait_seconds = (retry_dt - datetime.now(UTC)).total_seconds()
            except (TypeError, ValueError):
                wait_seconds = None

    if wait_seconds is None:
        wait_seconds = float(10 * (2**attempt))

    clamped = min(max(wait_seconds, 5.0), 300.0)
    return clamped + random.uniform(0.5, 2.0)


def sleep_with_jitter(delay: float) -> float:
    """Sleep for delay +/- 25% random jitter; returns actual seconds slept."""
    if delay <= 0:
        return 0.0
    actual = delay * random.uniform(0.75, 1.25)
    time.sleep(actual)
    return actual


def udemy_request(
    client, method: str, url: str, max_retries: int = 3, **kwargs
) -> requests.Response:
    """Execute a Udemy HTTP request with graceful HTTP 429 / Retry-After backoff."""
    method_upper = method.upper()
    for attempt in range(max_retries + 1):
        if method_upper == "GET":
            response = client.get(url, **kwargs)
        elif method_upper == "POST":
            response = client.post(url, **kwargs)
        else:
            response = client.request(method_upper, url, **kwargs)

        headers = getattr(response, "headers", None)
        retry_after = None
        if hasattr(headers, "get"):
            candidate = headers.get("retry-after") or headers.get("Retry-After")
            if isinstance(candidate, (str, int, float)):
                retry_after = candidate
        status_code = getattr(response, "status_code", None)
        if status_code != 429 and not retry_after:
            return response

        if attempt >= max_retries:
            logger.error(
                f"Rate limited by Udemy on {url} (HTTP {status_code}) after {max_retries} retries."
            )
            raise RateLimitException(
                f"Rate limited by Udemy (HTTP {status_code}). Wait a few minutes or increase --delay."
            )

        wait_seconds = parse_retry_after(retry_after, attempt)
        logger.warning(
            f"Rate limited by Udemy (HTTP {status_code}). Waiting {wait_seconds:.1f}s before retry {attempt + 1}/{max_retries}..."
        )
        time.sleep(wait_seconds)

    raise RateLimitException("Rate limited by Udemy.")
