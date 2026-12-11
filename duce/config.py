import os
import sys

from loguru import logger
from rich.traceback import install as rich_traceback_install

rich_traceback_install()

VERSION = "v2.3.6"


def get_user_data_path(filename: str) -> str:
    """Get the path for user data files (next to executable if frozen, else cwd)."""
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), filename)
    return os.path.join(os.path.abspath("."), filename)


def resource_path(relative_path: str) -> str:
    """Resolve bundled PyInstaller resource path or local relative path."""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


log_file_path = get_user_data_path("duce.log")

logger.remove()
logger.add(log_file_path, rotation="10 MB", level="INFO", mode="w")
logger.info(f"Program started - {VERSION}")

scraper_dict: dict[str, str] = {
    "Real Discount": "rd",
    "Courson": "cxyz",
    "E-next": "en",
    "Discudemy": "du",
    "Udemy Freebies": "uf",
    "Course Joiner": "cj",
}

LINKS: dict[str, str] = {
    "github": "https://github.com/techtanic/Discounted-Udemy-Course-Enroller",
    "support": "https://techtanic.github.io/duce/support",
    "discord": "https://discord.gg/wFsfhJh4Rh",
}
