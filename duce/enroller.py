import json
import os
import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import ClassVar
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup as bs
from rich import print

from duce import auth, cache, config, http
from duce.config import VERSION, logger, resource_path, scraper_dict
from duce.models import Course, LoginException, RateLimitException


class Udemy:
    SUPPORTED_BROWSERS: ClassVar[tuple[str, ...]] = auth.SUPPORTED_BROWSERS
    AUTH_COOKIE_NAMES: ClassVar[tuple[str, ...]] = auth.AUTH_COOKIE_NAMES
    ENROLLED_CACHE_VERSION: ClassVar[int] = cache.ENROLLED_CACHE_VERSION
    ENROLLED_CACHE_TTL_HOURS: ClassVar[int] = cache.ENROLLED_CACHE_TTL_HOURS
    ENROLLED_CACHE_FILENAME: ClassVar[str] = cache.ENROLLED_CACHE_FILENAME

    def __init__(self, interface: str, debug: bool = False):
        self.interface = interface
        self.client = requests.session()
        headers = {
            "User-Agent": "okhttp/4.9.2 UdemyAndroid 8.9.2(499) (phone)",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-GB,en;q=0.5",
            "Referer": "https://www.udemy.com/",
            "X-Requested-With": "XMLHttpRequest",
            "DNT": "1",
            "Connection": "keep-alive",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "Pragma": "no-cache",
            "Cache-Control": "no-cache",
        }

        self.client.headers.update(headers)
        self.debug = debug

        self.successfully_enrolled_c = 0
        self.already_enrolled_c = 0
        self.expired_c = 0
        self.excluded_c = 0
        self.amount_saved_c = Decimal(0)

        self.course: Course | None = None
        self.request_delay: float = 1.5

        logger.info(f"Program started - {self.interface} mode")

    def print(self, content: str, color: str = "red", **kargs):
        content = str(content)

        with open("log.txt", "a", encoding="utf-8") as f:
            if kargs.get("end") is None:
                f.write(content + "\n")
            else:
                f.write(content)
            f.flush()
            os.fsync(f.fileno())
        if self.debug:
            print(content, **kargs)

    def get_date_from_utc(self, d: str):
        utc_dt = datetime.strptime(d, "%Y-%m-%dT%H:%M:%SZ")
        dt = utc_dt.replace(tzinfo=UTC).astimezone(tz=None)
        return dt.strftime("%B %d, %Y")

    def get_now_to_utc(self):
        return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def load_settings(self):
        settings_file = config.get_user_data_path(
            f"duce-{self.interface}-settings.json"
        )
        try:
            with open(settings_file) as f:
                self.settings = json.load(f)
        except FileNotFoundError:
            with open(
                resource_path(f"default-duce-{self.interface}-settings.json")
            ) as f:
                self.settings = json.load(f)
        if self.interface == "cli" and "use_browser_cookies" not in self.settings:
            self.settings["use_browser_cookies"] = False
        if "cookies" not in self.settings:
            self.settings["cookies"] = {}
        if "course_update_threshold_months" not in self.settings:
            self.settings["course_update_threshold_months"] = 24
        if "request_delay" not in self.settings:
            self.settings["request_delay"] = 1.5
        self.request_delay = max(0.0, float(self.settings["request_delay"]))

        if "Vietnamese" not in self.settings["languages"]:
            self.settings["languages"]["Vietnamese"] = True

        if "Courson" not in self.settings["sites"]:
            self.settings["sites"]["Courson"] = True
        if "Course Joiner" not in self.settings["sites"]:
            self.settings["sites"]["Course Joiner"] = True

        self.settings["languages"] = dict(
            sorted(self.settings["languages"].items(), key=lambda item: item[0])
        )
        self.save_settings()
        self.title_exclude = "\n".join(self.settings["title_exclude"])
        self.instructor_exclude = "\n".join(self.settings["instructor_exclude"])

    def save_settings(self):
        settings_file = config.get_user_data_path(
            f"duce-{self.interface}-settings.json"
        )
        with open(settings_file, "w") as f:
            json.dump(self.settings, f, indent=4)

    def compare_versions(self, version1, version2):
        v1_parts = list(map(int, version1.split(".")))
        v2_parts = list(map(int, version2.split(".")))
        max_length = max(len(v1_parts), len(v2_parts))
        v1_parts.extend([0] * (max_length - len(v1_parts)))
        v2_parts.extend([0] * (max_length - len(v2_parts)))

        for v1, v2 in zip(v1_parts, v2_parts, strict=True):
            if v1 < v2:
                return -1
            if v1 > v2:
                return 1
        return 0

    def check_for_update(self) -> tuple[str, str]:
        logger.info("Checking for updates...")
        r_version = requests.get(
            "https://api.github.com/repos/techtanic/Discounted-Udemy-Course-Enroller/releases/latest"
        )

        if r_version.status_code != 200:
            logger.error("Failed to fetch latest version info")
            return ("Login " + VERSION, "Discounted-Udemy-Course-Enroller " + VERSION)
        r_version = r_version.json()
        r_version = r_version["tag_name"].removeprefix("v")
        c_version = VERSION.removeprefix("v")
        logger.info(f"Current version: {c_version}, Latest version: {r_version}")
        comparison = self.compare_versions(c_version, r_version)

        if comparison == -1:
            return (
                f"Update {r_version} Available",
                f"Update {r_version} Available",
            )
        if comparison == 0:
            return (
                f"Login {c_version}",
                f"Discounted-Udemy-Course-Enroller {c_version}",
            )
        return (
            f"Dev Login {c_version}",
            f"Dev Discounted-Udemy-Course-Enroller {c_version}",
        )

    # Authentication and session management
    def make_cookies(self, client_id: str, access_token: str, csrf_token: str = ""):
        cookies = {}
        if client_id:
            cookies["client_id"] = client_id
        if access_token:
            cookies["access_token"] = access_token
        if csrf_token:
            cookies["csrftoken"] = csrf_token
        self.cookie_dict = cookies

    @staticmethod
    def parse_cookies_input(raw_input: str) -> dict[str, str]:
        return auth.parse_cookies_input(raw_input)

    def set_cookies(self, cookies: dict[str, str]):
        cleaned = auth.normalize_cookies(cookies)
        self.cookie_dict = cleaned
        self.cookie_jar = requests.utils.cookiejar_from_dict(cleaned)

    def fetch_cookies(self, browser: str | None = None):
        self.cookie_dict, self.cookie_jar = auth.fetch_browser_cookies(browser=browser)

    def get_session_info(self, force_refresh_enrolled: bool = False):
        """Get session info and populate client session, currency, name, and enrolled courses."""
        logger.info("Getting session info")
        s = http.create_http_session()
        headers = {
            "User-Agent": "okhttp/4.9.2 UdemyAndroid 8.9.2(499) (phone)",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-GB,en;q=0.5",
            "Referer": "https://www.udemy.com/",
            "X-Requested-With": "XMLHttpRequest",
            "DNT": "1",
            "Connection": "keep-alive",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "Pragma": "no-cache",
            "Cache-Control": "no-cache",
        }
        r = s.get(
            "https://www.udemy.com/api-2.0/contexts/me/?header=True",
            cookies=self.cookie_dict,
            headers=headers,
        )
        try:
            data = r.json()
        except ValueError as e:
            logger.error(f"Unexpected response from contexts/me (HTTP {r.status_code})")
            raise LoginException(
                f"Login Failed (HTTP {r.status_code} from Udemy)"
            ) from e

        if not data.get("header", {}).get("isLoggedIn"):
            logger.error("Login Failed: " + str(data))
            raise LoginException("Login Failed")

        # Capture refreshed csrftoken if returned by Udemy (avoid copying ud_locale,
        # which can localize course category titles away from English settings keys).
        refreshed_csrf = s.cookies.get("csrftoken")
        if refreshed_csrf:
            self.cookie_dict["csrftoken"] = refreshed_csrf

        user_info = data["header"]["user"]
        self.display_name: str = user_info["display_name"]
        self.user_id = user_info.get("id") or self.display_name
        r = s.get(
            "https://www.udemy.com/api-2.0/shopping-carts/me/",
            headers=headers,
            cookies=self.cookie_dict,
        )
        try:
            cart_data = r.json()
        except ValueError as e:
            logger.error(
                f"Unexpected response from shopping-carts/me (HTTP {r.status_code})"
            )
            raise LoginException(
                f"Failed to retrieve cart info (HTTP {r.status_code})"
            ) from e

        self.currency: str = cart_data["user"]["credit"]["currency_code"]

        s = http.create_http_session()
        s.cookies.update(self.cookie_dict)
        s.headers.update(headers)
        self.client = s
        logger.info("Session info retrieved")
        self.get_enrolled_courses(force_refresh=force_refresh_enrolled)

    def load_enrolled_courses_cache(self) -> dict[str, str] | None:
        expected_user = getattr(self, "user_id", None) or getattr(
            self, "display_name", None
        )
        return cache.load_enrolled_courses_cache(
            expected_user=expected_user,
            ttl_hours=self.ENROLLED_CACHE_TTL_HOURS,
            filename=self.ENROLLED_CACHE_FILENAME,
        )

    def save_enrolled_courses_cache(self) -> None:
        user_id = getattr(self, "user_id", None) or getattr(self, "display_name", None)
        cache.save_enrolled_courses_cache(
            courses=getattr(self, "enrolled_courses", {}),
            user_id=user_id,
            updated_at=self.get_now_to_utc(),
            filename=self.ENROLLED_CACHE_FILENAME,
        )

    def _sleep_with_jitter(self, base_delay: float | None = None) -> float:
        delay = self.request_delay if base_delay is None else base_delay
        return http.sleep_with_jitter(delay)

    def _udemy_request(
        self, method: str, url: str, max_retries: int = 3, **kwargs
    ) -> requests.Response:
        return http.udemy_request(
            self.client, method, url, max_retries=max_retries, **kwargs
        )

    def get_enrolled_courses(self, force_refresh: bool = False):
        """Get enrolled courses, using the 24h local cache unless force_refresh is True."""
        if not force_refresh:
            cached = self.load_enrolled_courses_cache()
            if cached is not None:
                self.enrolled_courses = cached
                return

        logger.info("Getting enrolled courses from Udemy")
        next_page = "https://www.udemy.com/api-2.0/users/me/subscribed-courses/?ordering=-enroll_time&fields[course]=enrollment_time,url&page_size=100"
        courses = {}
        while next_page:
            r = self._udemy_request("GET", next_page)
            try:
                r = r.json()
            except (ValueError, requests.exceptions.JSONDecodeError) as e:
                logger.error(r.text)
                raise Exception("JSON Decode Error in get_enrolled_courses") from e
            for course in r["results"]:
                slug = course["url"].split("/")[2]
                if slug == "draft":
                    slug = course["url"].split("/")[3]
                courses[slug] = course["enrollment_time"]
            next_page = r["next"]
        self.enrolled_courses = courses
        logger.info(f"Enrolled courses: {len(courses)}")
        self.save_enrolled_courses_cache()

    # Course filtering and exclusion logic
    def is_keyword_excluded(self) -> bool:
        """Check if the course title contains any excluded keywords."""
        title = self.course.title
        title_words = title.casefold().split()
        return any(word in self.title_exclude for word in title_words)

    def is_instructor_excluded(self) -> bool:
        """Check if the course instructor is in the excluded list."""
        instructors = self.course.instructors
        for instructor in instructors:
            if instructor in self.settings["instructor_exclude"]:
                return True
        return False

    def is_course_updated(self) -> bool:
        """Check if the course is updated within the threshold months."""
        last_update = self.course.last_update
        if not last_update:
            return True
        current_date = datetime.now()
        last_update_date = datetime.strptime(last_update, "%Y-%m-%d")
        years = current_date.year - last_update_date.year
        months = current_date.month - last_update_date.month
        days = current_date.day - last_update_date.day

        if days < 0:
            months -= 1

        if months < 0:
            years -= 1
            months += 12

        month_diff = years * 12 + months
        return month_diff < self.settings["course_update_threshold_months"]

    def is_course_excluded(self):
        if not self.is_course_updated():
            logger.info(f"Course excluded: Last updated {self.course.last_update}")
        elif self.is_instructor_excluded():
            logger.info(f"Instructor excluded: {self.course.instructors[0]}")
        elif self.is_keyword_excluded():
            logger.info("Keyword Excluded")
        elif self.course.category not in self.categories:
            logger.info(f"Category excluded: {self.course.category}")
        elif self.course.language not in self.languages:
            logger.info(f"Language excluded: {self.course.language}")
        elif self.course.rating < self.min_rating:
            logger.info(f"Low rating: {self.course.rating}")
        else:
            return
        self.course.is_excluded = True

    def is_user_dumb(self) -> bool:
        self.sites = []
        for key in scraper_dict:
            if self.settings["sites"].get(key):
                self.sites.append(key)
        self.categories = [
            key for key, value in self.settings["categories"].items() if value
        ]
        self.languages = [
            key for key, value in self.settings["languages"].items() if value
        ]
        self.instructor_exclude = self.settings["instructor_exclude"]
        self.title_exclude = self.settings["title_exclude"]
        self.min_rating = self.settings["min_rating"]
        return not all([bool(self.sites), bool(self.categories), bool(self.languages)])

    # Course data retrieval
    def get_course_id(self):
        """Set course_id, metadata, and is_excluded."""
        if self.course.course_id:
            return
        url = re.sub(r"\W+$", "", unquote(self.course.url))
        r = None
        for _ in range(3):
            try:
                r = self._udemy_request("GET", url)
                break
            except RateLimitException:
                raise
            except http.NETWORK_EXCEPTIONS:
                r = None
                continue
            except Exception as e:
                logger.error(f"Error fetching course ID: {e}")
                logger.error(f"Course URL: {url}")
                r = None
                continue

        if r is None:
            logger.error("Failed to fetch course ID after 3 attempts")
            self.course.is_valid = False
            self.course.error = "Failed to fetch course ID: Report to developer"
            return

        self.course.set_url(r.url)
        soup = bs(r.content, "lxml")
        course_id = soup.find("body").get("data-clp-course-id", "invalid")
        if course_id == "invalid":
            self.course.is_valid = False
            self.course.error = "Course ID not found: Report to developer"
            return

        self.course.course_id = course_id
        dma = json.loads(soup.find("body")["data-module-args"])
        if self.debug:
            os.makedirs("debug/", exist_ok=True)
            with open("debug/dma.json", "w") as f:
                json.dump(dma, f, indent=4)
        self.course.set_metadata(dma)
        if not self.course.is_valid:
            return
        self.is_course_excluded()

    def check_course(self):
        if self.course.price is not None:
            return
        url = f"https://www.udemy.com/api-2.0/course-landing-components/{self.course.course_id}/me/?components=purchase"
        if self.course.coupon_code:
            url += f",redeem_coupon&couponCode={self.course.coupon_code}"
        logger.debug(f"Checking course: {url}")
        for _ in range(3):
            try:
                r = self._udemy_request("GET", url)
                r = r.json()
                break
            except RateLimitException:
                raise
            except http.NETWORK_EXCEPTIONS:
                r = None
            except Exception as e:
                logger.error(f"Error fetching course data: {e}")
                logger.error(f"Course ID: {self.course.course_id}")
                logger.error(f"Coupon Code: {self.course.coupon_code}")
                logger.error(f"URL: {url}")
                r = None
        amount = (
            r.get("purchase", {})
            .get("data", {})
            .get("list_price", {})
            .get("amount", None)
        )
        self.course.price = Decimal(str(amount)) if amount is not None else None
        if self.course.price is None:
            logger.error(f"Course not found {self.course.course_id}")
            logger.error("Report to developer")
            raise Exception("Course not found")

        if self.course.coupon_code and "redeem_coupon" in r:
            discount = r["purchase"]["data"]["pricing_result"]["discount_percent"]
            status = r["redeem_coupon"]["discount_attempts"][0]["status"]
            self.course.is_coupon_valid = discount == 100 and status == "applied"

    def save_course(self):
        if self.settings["save_txt"]:
            try:
                with open(self.txt_file_path, "a", encoding="utf-8") as f:
                    f.write(f"{self.course}\n")
                    f.flush()
                    os.fsync(f.fileno())
            except Exception as e:
                logger.exception(f"Error writing course to file: {e}")

    def is_already_enrolled(self):
        """Check if the course is already enrolled."""
        slug = self.course.slug
        if not slug or not isinstance(slug, str):
            logger.error("SLUG NOT FOUND")
            return False
        return slug in self.enrolled_courses

    def start_new_enroll(self, max_enroll: int | None = None):
        """Filter scraped courses and enroll via free or bulk checkout.

        Args:
            max_enroll (int | None): Optional cap on how many new courses to enroll in.
                Already-enrolled, excluded, and expired courses do not count toward this limit.
        """
        logger.info("Starting enrollment process")
        if max_enroll is not None and max_enroll <= 0:
            raise ValueError("max_enroll must be a positive integer")
        self.setup_txt_file()

        courses: list[Course] = self.scraped_data
        self.total_courses = len(courses)
        self.valid_courses: list[Course] = []
        self.total_courses_processed = 0
        self.checkout_batch_size = min(5, max_enroll) if max_enroll is not None else 5
        udemy_requests_made = 0

        for index, current_course in enumerate(courses):
            if max_enroll is not None and self.successfully_enrolled_c >= max_enroll:
                logger.info(
                    f"Reached max_enroll limit ({max_enroll}), stopping enrollment."
                )
                break

            self.course = current_course
            self.total_courses_processed = index + 1

            logger.info(
                f"Processing course {index + 1} / {self.total_courses}: {self.course!s}"
            )
            if self.is_already_enrolled():
                logger.info(
                    f"Already enrolled on {self.get_date_from_utc(self.enrolled_courses[self.course.slug])}"
                )
                self.already_enrolled_c += 1
            else:
                if udemy_requests_made > 0:
                    self._sleep_with_jitter()
                udemy_requests_made += 1
                self.get_course_id()
                if not self.course.is_valid:
                    logger.error(f"Invalid: {self.course.error}")
                    self.excluded_c += 1

                elif self.is_already_enrolled():
                    logger.info(
                        f"Already enrolled on {self.get_date_from_utc(self.enrolled_courses[self.course.slug])}"
                    )
                    self.already_enrolled_c += 1
                elif self.course.is_excluded:
                    self.excluded_c += 1

                elif self.course.is_free:
                    if self.settings["discounted_only"]:
                        logger.info(
                            "Free course excluded (discounted only setting)",
                            color="light blue",
                        )
                        self.excluded_c += 1
                    else:
                        self.free_checkout()
                        if self.course.status:
                            logger.success("Successfully Subscribed")
                            if self.course.slug:
                                self.enrolled_courses[self.course.slug] = (
                                    self.get_now_to_utc()
                                )
                                self.save_enrolled_courses_cache()
                            self.successfully_enrolled_c += 1
                            self.save_course()
                        else:
                            logger.info(
                                "Unknown Error: Report this link to the developer",
                            )
                            self.expired_c += 1

                elif not self.course.is_free:
                    self.check_course()
                    if not self.course.is_coupon_valid:
                        logger.info("Coupon Expired")
                        self.expired_c += 1

                if self.course.is_coupon_valid:
                    self.valid_courses.append(self.course)
                    logger.info("Added for enrollment")

                if max_enroll is not None:
                    remaining = max(0, max_enroll - self.successfully_enrolled_c)
                    batch_size = min(5, remaining) if remaining > 0 else 0
                    self.checkout_batch_size = max(1, batch_size)
                else:
                    batch_size = 5
                    self.checkout_batch_size = 5

                self.update_progress()
                if batch_size > 0 and len(self.valid_courses) >= batch_size:
                    self.bulk_checkout()
                    self.valid_courses.clear()
            self.update_progress()
            if max_enroll is not None and self.successfully_enrolled_c >= max_enroll:
                logger.info(
                    f"Reached max_enroll limit ({max_enroll}), stopping enrollment."
                )
                break

        if self.valid_courses and (
            max_enroll is None or self.successfully_enrolled_c < max_enroll
        ):
            if max_enroll is not None:
                remaining = max_enroll - self.successfully_enrolled_c
                self.valid_courses = self.valid_courses[:remaining]
            if self.valid_courses:
                self.bulk_checkout()
                self.valid_courses.clear()
        logger.info("Enrollment process completed")
        logger.info(
            f"Successfully Enrolled: {self.successfully_enrolled_c}\nAlready Enrolled: {self.already_enrolled_c}\nExpired: {self.expired_c}\nExcluded: {self.excluded_c}"
        )

    def setup_txt_file(self):
        if self.settings["save_txt"]:
            os.makedirs("Courses/", exist_ok=True)
            self.txt_file_path = f"Courses/{time.strftime('%Y-%m-%d--%H-%M')}.txt"
            with open(self.txt_file_path, "w", encoding="utf-8"):
                pass

    def bulk_checkout(self):
        logger.info("Enrolling in courses...")
        items = []
        for course in self.valid_courses:
            if not course.is_free:
                items.append(
                    {
                        "buyable": {"id": str(course.course_id), "type": "course"},
                        "discountInfo": {"code": course.coupon_code},
                        "price": {"amount": 0, "currency": self.currency.upper()},
                    }
                )
        if not items:
            logger.error("No courses to enroll in")
            return

        payload = {
            "checkout_environment": "Marketplace",
            "checkout_event": "Submit",
            "payment_info": {
                "method_id": "0",
                "payment_method": "free-method",
                "payment_vendor": "Free",
            },
            "shopping_info": {"items": items, "is_cart": True},
        }
        headers = {
            "User-Agent": "okhttp/4.10.0 UdemyAndroid 9.7.0(515) (phone)",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US",
            "Referer": "https://www.udemy.com/payment/checkout/",
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "x-checkout-is-mobile-app": "false",
            "Origin": "https://www.udemy.com",
            "Host": "www.udemy.com",
            "DNT": "1",
            "Sec-GPC": "1",
            "Connection": "keep-alive",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "Priority": "u=0",
        }

        def _current_csrf():
            return (
                self.client.cookies.get("csrftoken", domain="www.udemy.com")
                or self.client.cookies.get("csrftoken", domain=".udemy.com")
                or self.client.cookies.get("csrftoken")
                or self.cookie_dict.get("csrftoken")
                or self.cookie_dict.get("csrf_token")
            )

        if not _current_csrf():
            self._udemy_request(
                "GET", "https://www.udemy.com/payment/checkout/", headers=headers
            )

        for _ in range(3):
            csrf_token = _current_csrf()
            if csrf_token:
                headers["X-CSRF-Token"] = csrf_token
            r = self._udemy_request(
                "POST",
                "https://www.udemy.com/payment/checkout-submit/",
                json=payload,
                headers=headers,
            )
            status_code = r.status_code
            try:
                if status_code == 504:
                    r = {"status": "succeeded", "message": "Request Timeout"}
                else:
                    r = r.json()
            except Exception as e:
                logger.exception(
                    f"Unknown Error during bulk checkout: {e}\nResponse: {r.text} {payload}"
                )
                return
            if r.get("status") == "succeeded":
                for course in self.valid_courses:
                    self.course = course
                    self.enrolled_courses[self.course.slug] = self.get_now_to_utc()
                    self.amount_saved_c += (
                        Decimal(str(course.price))
                        if course.price is not None
                        else Decimal(0)
                    )
                    self.successfully_enrolled_c += 1
                    self.save_course()
                self.save_enrolled_courses_cache()
                logger.success(
                    f"Successfully Enrolled To {len(self.valid_courses)} Courses :)",
                    color="green",
                )
                return
            if status_code == 403 and not (
                self.client.cookies.get("client_id")
                or self.cookie_dict.get("client_id")
            ):
                logger.error(
                    "Bulk checkout returned HTTP 403 and 'client_id' cookie is missing. "
                    "Udemy requires both 'access_token' and 'client_id' cookies for checkout."
                )
            logger.error(f"Bulk checkout failed {_+1}: {r}, Retrying...")
            self._udemy_request(
                "GET", "https://www.udemy.com/payment/checkout/", headers=headers
            )
            time.sleep(5 + _)

        logger.error(r)
        logger.error(payload)
        raise Exception("Bulk checkout failed")

    def free_checkout(self):
        self._udemy_request(
            "GET",
            f"https://www.udemy.com/course/subscribe/?courseId={self.course.course_id}",
        )
        r = self._udemy_request(
            "GET",
            f"https://www.udemy.com/api-2.0/users/me/subscribed-courses/{self.course.course_id}/?fields%5Bcourse%5D=%40default%2Cbuyable_object_type%2Cprimary_subcategory%2Cis_private",
        )
        if r.status_code == 503:
            logger.error(r.text)
            self.course.status = True
            return
        r = r.json()
        self.course.status = r.get("_class") == "course"
