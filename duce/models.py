import traceback
from typing import ClassVar
from urllib.parse import parse_qs, urlparse, urlsplit, urlunparse

from duce.config import logger


class LoginException(Exception):
    """Login Error

    Args:
        Exception (str): Exception Reason
    """


class RateLimitException(Exception):
    """Raised when Udemy continues returning HTTP 429 after retries."""


class Course:
    CATEGORY_SLUG_MAP: ClassVar[dict[str, str]] = {
        "business": "Business",
        "design": "Design",
        "development": "Development",
        "finance-and-accounting": "Finance & Accounting",
        "health-and-fitness": "Health & Fitness",
        "it-and-software": "IT & Software",
        "lifestyle": "Lifestyle",
        "marketing": "Marketing",
        "music": "Music",
        "office-productivity": "Office Productivity",
        "personal-development": "Personal Development",
        "photography-and-video": "Photography & Video",
        "teaching-and-academics": "Teaching & Academics",
    }

    def __init__(self, title: str, url: str, site: str | None = None):
        self.title = title
        self.site = site
        self.url = None
        self.slug = None
        self.course_id = None
        self.coupon_code = None
        self.is_coupon_valid = False

        self.is_free = False
        self.is_valid = True
        self.is_excluded = False

        self.price = None
        self.instructors = []
        self.language = None
        self.category = None
        self.rating = None
        self.last_update = None

        self.retry = False
        self.retry_after = None
        self.ready_time = None
        self.error: str | None = None
        self.set_url(url)
        self.extract_coupon_code()

    def set_url(self, url: str):
        """Set course URL and normalize it."""
        self.url = self.normalize_link(url)
        self.set_slug()

    @staticmethod
    def normalize_link(url: str) -> str:
        parsed_url = urlparse(url)
        path = (
            parsed_url.path if parsed_url.path.endswith("/") else parsed_url.path + "/"
        )
        return urlunparse(
            (
                parsed_url.scheme,
                parsed_url.netloc,
                path,
                parsed_url.params,
                parsed_url.query,
                parsed_url.fragment,
            )
        )

    def set_slug(self):
        """Set course slug from URL."""
        parsed_url = urlparse(self.url)
        path_parts = parsed_url.path.split("/")
        if len(path_parts) > 2 and path_parts[1] == "course":
            slug = path_parts[2]
        elif len(path_parts) > 1:
            slug = path_parts[1]
        else:
            logger.error(f"Invalid URL format: {self.url}")
            slug = None
        logger.debug(f"Course slug: {slug}")
        self.slug = slug

    def extract_coupon_code(self):
        """Extract coupon code from URL if present."""
        params = parse_qs(urlsplit(self.url).query)
        self.coupon_code = params.get("couponCode", [None])[0]

    def __str__(self):
        return f"{self.title} - {self.url}"

    def set_metadata(self, dma):
        """Set course metadata from the data-module-args JSON."""
        try:
            if dma.get("view_restriction"):
                self.is_valid = False
                self.error = dma["serverSideProps"]["limitedAccess"]["errorMessage"][
                    "title"
                ]
                return
            course_data = dma["serverSideProps"]["course"]
            self.instructors = [
                i["absolute_url"].split("/")[-2]
                for i in course_data["instructors"]["instructors_info"]
                if i["absolute_url"]
            ]
            self.language = course_data["localeSimpleEnglishTitle"]
            primary_breadcrumb = dma["serverSideProps"]["topicMenu"]["breadcrumbs"][0]
            breadcrumb_url = primary_breadcrumb.get("url", "")
            slug_parts = [p for p in breadcrumb_url.strip("/").split("/") if p]
            category_slug = (
                slug_parts[1].lower()
                if len(slug_parts) >= 2 and slug_parts[0].lower() == "courses"
                else ""
            )
            self.category = self.CATEGORY_SLUG_MAP.get(
                category_slug, primary_breadcrumb["title"]
            )
            self.rating = course_data["rating"]
            self.last_update = course_data["lastUpdateDate"]
            self.is_free = not course_data.get("isPaid", True)

        except Exception as e:
            traceback.print_exc()
            self.is_valid = False
            self.error = f"Error parsing course metadata: {e!s}"

    def __eq__(self, other):
        if not isinstance(other, Course):
            return False
        return self.url == other.url

    def __hash__(self):
        return hash(self.url)
