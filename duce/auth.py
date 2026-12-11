import json
import os

import requests
import rookiepy

from duce.config import logger
from duce.models import LoginException

SUPPORTED_BROWSERS: tuple[str, ...] = (
    "firefox",
    "chrome",
    "edge",
    "brave",
    "opera",
    "opera_gx",
    "vivaldi",
    "chromium",
    "arc",
    "librewolf",
)

AUTH_COOKIE_NAMES: tuple[str, ...] = ("access_token", "dj_session_id")
PERSISTED_COOKIE_NAMES: tuple[str, ...] = (
    "access_token",
    "client_id",
    "csrftoken",
    "dj_session_id",
)


def parse_cookies_input(raw_input: str) -> dict[str, str]:
    """Parse cookies from a raw access_token, Cookie header, JSON export, or file path.

    Supported formats:
    - Path to a Netscape cookies.txt, JSON cookie export, or plain Cookie header file
    - JSON object: {"access_token": "...", "client_id": "...", "csrftoken": "..."}
    - JSON list of cookie dicts (Cookie-Editor / EditThisCookie): [{"name": ..., "value": ...}]
    - HTTP Cookie header string: "access_token=...; client_id=...; csrftoken=..."
    - Bare access_token value
    """
    text = raw_input.strip()
    if not text:
        raise LoginException("No cookie or access_token provided")

    # Strip surrounding quotes if the user dragged/pasted a file path
    unquoted = text.strip('"').strip("'")
    if os.path.isfile(unquoted):
        try:
            with open(unquoted, encoding="utf-8") as f:
                text = f.read().strip()
        except OSError as e:
            raise LoginException(f"Could not read cookie file: {e}") from e

    if not text:
        raise LoginException("Cookie file is empty")

    # 1. JSON object or array
    if text.startswith(("{", "[")):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as e:
            raise LoginException(f"Invalid JSON cookie input: {e}") from e

        cookies: dict[str, str] = {}
        if isinstance(parsed, dict):
            for key, value in parsed.items():
                if value is not None and str(value).strip():
                    cookies[str(key).strip()] = str(value).strip()
        elif isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                domain = str(item.get("domain", "")).lower()
                if domain and "udemy.com" not in domain:
                    continue
                name = item.get("name")
                value = item.get("value")
                if name and value is not None:
                    cookies[str(name).strip()] = str(value).strip()
        else:
            raise LoginException("Unsupported JSON cookie format")

        if not cookies:
            raise LoginException("No Udemy cookies found in JSON input")
        return cookies

    # 2. Netscape cookies.txt format (tab-separated, 7 columns)
    netscape_cookies: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split("\t")
        if len(parts) >= 7:
            domain, _, _, _, _, name, value = parts[:7]
            if "udemy.com" in domain.lower() and name:
                netscape_cookies[name.strip()] = value.strip()
    if netscape_cookies:
        return netscape_cookies

    # 3. Cookie header string (e.g. "Cookie: access_token=...; csrftoken=...")
    header_text = text
    if header_text.lower().startswith("cookie:"):
        header_text = header_text.split(":", 1)[1].strip()

    if "=" in header_text and (
        ";" in header_text
        or any(
            header_text.startswith(f"{k}=") for k in PERSISTED_COOKIE_NAMES
        )
    ):
        cookies = {}
        for pair in header_text.split(";"):
            item = pair.strip()
            if not item or "=" not in item:
                continue
            name, value = item.split("=", 1)
            name = name.strip()
            value = value.strip()
            if name:
                cookies[name] = value
        if cookies:
            return cookies

    # 4. Bare access_token string
    if "\n" not in text and " " not in text:
        return {"access_token": text}

    raise LoginException(
        "Could not parse cookie input. Paste your access_token, Cookie header, "
        "Cookie-Editor JSON, or path to a cookies.txt file."
    )


def normalize_cookies(cookies: dict[str, str]) -> dict[str, str]:
    """Clean cookie keys/values and normalize legacy csrf_token -> csrftoken."""
    cleaned = {
        str(k).strip(): str(v).strip()
        for k, v in cookies.items()
        if v is not None and str(v).strip()
    }
    if "csrf_token" in cleaned and "csrftoken" not in cleaned:
        cleaned["csrftoken"] = cleaned.pop("csrf_token")
    if not cleaned:
        raise LoginException("No cookies provided")
    return cleaned


def extract_persisted_cookies(cookie_dict: dict[str, str]) -> dict[str, str]:
    """Return only the essential auth cookies to save in local settings."""
    return {
        k: v for k, v in cookie_dict.items() if k in PERSISTED_COOKIE_NAMES
    } or dict(cookie_dict)


def validate_checkout_cookies(cookies: dict[str, str]) -> dict[str, str]:
    """Ensure cookies include client_id when authenticating via access_token."""
    if "access_token" in cookies and not cookies.get("client_id"):
        raise LoginException(
            "Missing 'client_id' cookie (required by Udemy for checkout). "
            "Provide your client_id alongside access_token, or paste a full Cookie header / JSON export."
        )
    return cookies


def fetch_browser_cookies(
    browser: str | None = None,
) -> tuple[dict[str, str], requests.cookies.RequestsCookieJar]:
    """Get Udemy cookies from installed browsers via rookiepy.

    Tries browsers individually so encryption/permission errors (such as
    Chrome/Edge v130+ App-Bound Encryption on Windows) are surfaced clearly
    instead of silently returning an empty cookie jar.
    """
    logger.info(
        f"Fetching cookies from browser{f' ({browser})' if browser else ''}"
    )
    domains = ["udemy.com"]
    browsers_to_try = (
        [browser.lower().strip()] if browser else list(SUPPORTED_BROWSERS)
    )

    appbound_browsers: list[str] = []
    browser_errors: list[str] = []
    fallback_cookies: list[dict] = []

    for browser_name in browsers_to_try:
        loader = getattr(rookiepy, browser_name, None)
        if loader is None:
            if browser:
                raise LoginException(
                    f"Unsupported browser '{browser}'. Supported: {', '.join(SUPPORTED_BROWSERS)}"
                )
            continue
        try:
            loaded = loader(domains)
        except Exception as e:
            err_msg = str(e)
            logger.debug(f"rookiepy.{browser_name} failed: {err_msg}")
            if "appbound" in err_msg.lower() or "admin" in err_msg.lower():
                appbound_browsers.append(browser_name)
            else:
                browser_errors.append(f"{browser_name}: {err_msg}")
            continue

        if not loaded:
            continue

        cookie_names = {c.get("name") for c in loaded}
        if any(auth_key in cookie_names for auth_key in AUTH_COOKIE_NAMES):
            jar = rookiepy.to_cookiejar(loaded)
            cookie_dict = requests.utils.dict_from_cookiejar(jar)
            logger.info(
                f"Auth cookies fetched from {browser_name} ({len(cookie_dict)} cookies)"
            )
            return cookie_dict, jar

        if not fallback_cookies:
            fallback_cookies = loaded

    if fallback_cookies:
        jar = rookiepy.to_cookiejar(fallback_cookies)
        cookie_dict = requests.utils.dict_from_cookiejar(jar)
        logger.info("Cookies fetched (no auth cookie detected)")
        return cookie_dict, jar

    if appbound_browsers:
        names = ", ".join(appbound_browsers)
        raise LoginException(
            f"Cannot decrypt cookies from {names} due to browser App-Bound Encryption. "
            "Run as Administrator, log in to Udemy in Firefox, or paste your Udemy "
            "access_token / cookies instead."
        )

    if browser and browser_errors:
        raise LoginException(
            f"Could not read cookies from {browser}: {browser_errors[0]}"
        )

    raise LoginException(
        "No Udemy cookies found in any browser. Make sure you are logged in to "
        "www.udemy.com or paste your Udemy access_token / cookies."
    )
