import json
import os
from datetime import UTC, datetime

from duce import config
from duce.config import logger

ENROLLED_CACHE_VERSION = 1
ENROLLED_CACHE_TTL_HOURS = 24
ENROLLED_CACHE_FILENAME = "duce-enrolled-cache.json"


def get_enrolled_cache_path(filename: str = ENROLLED_CACHE_FILENAME) -> str:
    return config.get_user_data_path(filename)


def load_enrolled_courses_cache(
    expected_user=None,
    ttl_hours: int = ENROLLED_CACHE_TTL_HOURS,
    filename: str = ENROLLED_CACHE_FILENAME,
) -> dict[str, str] | None:
    """Load enrolled courses from local cache if valid, fresh, and matching user."""
    cache_path = get_enrolled_cache_path(filename)
    if not os.path.isfile(cache_path):
        return None

    try:
        with open(cache_path, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError) as e:
        logger.warning(f"Failed to read enrolled courses cache ({e}); refreshing")
        return None

    if not isinstance(payload, dict):
        return None
    if payload.get("version") != ENROLLED_CACHE_VERSION:
        logger.info("Enrolled courses cache version mismatch; refreshing")
        return None

    if expected_user is not None and payload.get("user_id") != expected_user:
        logger.info("Enrolled courses cache belongs to another user; refreshing")
        return None

    updated_at_raw = payload.get("updated_at")
    courses = payload.get("courses")
    if not isinstance(updated_at_raw, str) or not isinstance(courses, dict):
        logger.warning("Enrolled courses cache has invalid structure; refreshing")
        return None

    try:
        updated_at = datetime.strptime(
            updated_at_raw, "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=UTC)
    except ValueError:
        logger.warning("Enrolled courses cache has invalid timestamp; refreshing")
        return None

    age_seconds = (datetime.now(UTC) - updated_at).total_seconds()
    if age_seconds < 0 or age_seconds > ttl_hours * 3600:
        logger.info(
            f"Enrolled courses cache expired ({age_seconds / 3600:.1f}h old); refreshing"
        )
        return None

    logger.info(
        f"Loaded {len(courses)} enrolled courses from cache ({age_seconds / 3600:.1f}h old)"
    )
    return courses


def save_enrolled_courses_cache(
    courses: dict[str, str],
    user_id=None,
    updated_at: str | None = None,
    filename: str = ENROLLED_CACHE_FILENAME,
) -> None:
    """Persist enrolled courses to disk atomically."""
    cache_path = get_enrolled_cache_path(filename)
    payload = {
        "version": ENROLLED_CACHE_VERSION,
        "user_id": user_id,
        "updated_at": updated_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "courses": courses,
    }
    tmp_path = f"{cache_path}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_path, cache_path)
    except OSError as e:
        logger.warning(f"Could not save enrolled courses cache: {e}")
