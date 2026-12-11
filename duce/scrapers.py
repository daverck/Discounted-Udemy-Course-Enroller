import concurrent.futures
import inspect
import threading
import time
import traceback
from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

import requests
from bs4 import BeautifulSoup as bs
from curl_cffi import requests as curl_requests

from duce.config import logger, scraper_dict
from duce.http import NETWORK_EXCEPTIONS
from duce.models import Course


class Scraper:
    """Coupon site scrapers: Real Discount, Courson, E-next, Discudemy, Udemy Freebies, Course Joiner."""

    def __init__(
        self,
        site_to_scrape: list | None = None,
        debug: bool = False,
    ):
        self.sites = (
            list(scraper_dict.keys()) if site_to_scrape is None else site_to_scrape
        )
        self.debug = debug
        for site in self.sites:
            code_name = scraper_dict[site]
            setattr(self, f"{code_name}_length", 0)
            setattr(self, f"{code_name}_data", [])
            setattr(self, f"{code_name}_done", False)
            setattr(self, f"{code_name}_progress", 0)
            setattr(self, f"{code_name}_error", "")

    def get_scraped_courses(self, target: object) -> list[Course]:
        logger.info(f"Starting scrape for sites: {self.sites}")
        threads = []
        scraped_data = set()
        for site in self.sites:
            logger.info(f"Scraping site: {site}")
            t = threading.Thread(
                target=target,
                args=(site,),
                daemon=True,
            )
            t.start()
            threads.append(t)
            time.sleep(0.2)
        for t in threads:
            t.join()
        logger.info("All scraping threads completed, combining results")
        for site in self.sites:
            courses: list[Course] = getattr(self, f"{scraper_dict[site]}_data")

            for course in courses:
                course.site = site
                scraped_data.add(course)

        logger.info(f"Scraping finished. Found {len(scraped_data)} unique courses.")
        return list(scraped_data)

    def scrape_site(self, site: str, on_start=None, on_progress=None) -> int:
        """Run a single site scraper in a worker thread and poll until completion.

        Callbacks:
            on_start(total: int): called once initial item count is known (> 0)
            on_progress(current: int, total: int): called periodically while scraping
        Returns:
            Number of courses scraped for this site.
        Raises:
            RuntimeError: if the scraper reports an error or length == -1.
        """
        code_name = scraper_dict[site]
        threading.Thread(target=getattr(self, code_name), daemon=True).start()

        while (
            getattr(self, f"{code_name}_length") == 0
            and not getattr(self, f"{code_name}_done")
            and not getattr(self, f"{code_name}_error")
        ):
            time.sleep(0.1)

        if getattr(self, f"{code_name}_length") == -1 or getattr(
            self, f"{code_name}_error"
        ):
            raise RuntimeError(
                getattr(self, f"{code_name}_error") or f"Error in: {site}"
            )

        total_length = getattr(self, f"{code_name}_length")
        if on_start and total_length > 0:
            on_start(total_length)

        while not getattr(self, f"{code_name}_done") and not getattr(
            self, f"{code_name}_error"
        ):
            current = getattr(self, f"{code_name}_progress")
            total_length = getattr(self, f"{code_name}_length")
            if on_progress and total_length > 0:
                on_progress(current, total_length)
            time.sleep(0.1)

        if getattr(self, f"{code_name}_error"):
            raise RuntimeError(getattr(self, f"{code_name}_error"))

        final_length = getattr(self, f"{code_name}_length")
        if on_progress and final_length > 0:
            on_progress(final_length, final_length)

        found = len(getattr(self, f"{code_name}_data"))
        logger.debug(f"Courses Found {code_name}: {found}")
        return found

    def append_to_list(self, title: str, link: str):
        target = getattr(self, f"{inspect.stack()[1].function}_data")
        course = Course(title, link)
        target.append(course)

    def fetch_page(self, url: str, headers: dict | None = None):
        for _ in range(3):
            try:
                return curl_requests.get(
                    url, headers=headers, impersonate="chrome", timeout=30
                )
            except NETWORK_EXCEPTIONS as e:
                logger.error(f"Network error occurred: {url} - {e!s}")
                time.sleep(3.5)
            except requests.exceptions.Timeout as e:
                logger.error(f"Timeout error occurred: {url} - {e!s}")
                time.sleep(3.5)
            except requests.exceptions.SSLError as e:
                logger.error(f"SSL error occurred: {url} - {e!s}")
                time.sleep(3.5)

    def parse_html(self, content: str):
        return bs(content, "lxml")

    def set_attr(self, attr: str, value):
        site_code = inspect.stack()[1].function
        setattr(self, f"{site_code}_{attr}", value)

    def handle_exception(self):
        logger.exception("An error occurred")
        site_code = inspect.stack()[1].function
        error_trace = traceback.format_exc()
        setattr(self, f"{site_code}_error", error_trace)
        setattr(self, f"{site_code}_length", -1)
        setattr(self, f"{site_code}_done", True)

    def cleanup_link(self, link: str) -> str:
        parsed_url = urlparse(link)

        if parsed_url.netloc.lower() in ("www.udemy.com", "udemy.com"):
            return link

        if parsed_url.netloc == "click.linksynergy.com":
            query_params = parse_qs(parsed_url.query)

            if "RD_PARM1" in query_params:
                return unquote(query_params["RD_PARM1"][0])
            if "murl" in query_params:
                return unquote(query_params["murl"][0])
            logger.error(f"Unknown link format: {link}")
            return ""

        raise ValueError(f"Unknown link format: {link}")

    def du(self):
        try:
            all_items = []
            head = {
                "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/92.0.4515.159 Safari/537.36 Edg/92.0.902.84",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.9",
                "referer": "https://www.discudemy.com",
            }

            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                future_page = [
                    executor.submit(
                        self.fetch_page,
                        f"https://www.discudemy.com/all/{page}",
                        headers=head,
                    )
                    for page in range(1, 11)
                ]
                self.set_attr("length", 11)

                for i, future in enumerate(
                    concurrent.futures.as_completed(future_page)
                ):
                    content = future.result().content
                    soup = self.parse_html(content)
                    page_items = soup.find_all("a", {"class": "card-header"})
                    all_items.extend(page_items)
                    self.set_attr("progress", i + 1)

                self.set_attr("length", len(all_items))

            def _fetch_course_details(item, headers):
                title = item.string
                url = item["href"].split("/")[-1]
                content = self.fetch_page(
                    f"https://www.discudemy.com/go/{url}", headers=headers
                ).content
                soup = self.parse_html(content)
                link = soup.find("div", {"class": "ui segment"}).a["href"]
                return title, link

            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                future_course_details = [
                    executor.submit(_fetch_course_details, item, head)
                    for item in all_items
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_course_details)
                ):
                    title, link = future.result()
                    if "udemy.com" in link:
                        link = self.cleanup_link(link)
                        self.append_to_list(title, link)
                    self.set_attr("progress", i + 1)

        except Exception:
            self.handle_exception()
        self.set_attr("done", True)

    def uf(self):
        try:
            all_items = []

            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                self.set_attr("length", 5)
                future_page = [
                    executor.submit(
                        self.fetch_page,
                        f"https://www.udemyfreebies.com/free-udemy-courses/{page}",
                    )
                    for page in range(1, 6)
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_page)
                ):
                    content = future.result().content
                    soup = self.parse_html(content)
                    page_items = soup.find_all("a", {"class": "theme-img"})
                    all_items.extend(page_items)
                    self.set_attr("progress", i + 1)

            def _fetch_course_details(item):
                title = item.img["alt"]
                link = requests.get(
                    f"https://www.udemyfreebies.com/out/{item['href'].split('/')[4]}"
                ).url
                return title, link

            self.set_attr("length", len(all_items))

            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                future_course_details = [
                    executor.submit(_fetch_course_details, item) for item in all_items
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_course_details)
                ):
                    title, link = future.result()
                    if "udemy.com" in link:
                        link = self.cleanup_link(link)
                        self.append_to_list(title, link)
                    else:
                        logger.error(f"Unknown link format: {link}")
                    self.set_attr("progress", i + 1)
        except Exception:
            self.handle_exception()
        self.set_attr("done", True)

    def rd(self):
        try:
            all_items = []
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/92.0.4515.159 Safari/537.36 Edg/92.0.902.84",
                "Host": "cdn.real.discount",
                "Connection": "Keep-Alive",
                "dnt": "1",
                "referer": "https://www.real.discount/",
            }
            try:
                r = requests.get(
                    "https://cdn.real.discount/api/courses?page=1&limit=500&sortBy=sale_start&store=Udemy&freeOnly=true",
                    headers=headers,
                    timeout=(10, 30),
                ).json()
            except requests.exceptions.Timeout:
                self.set_attr("error", "Timeout")
                self.set_attr("length", -1)
                self.set_attr("done", True)
                return
            all_items.extend(r["items"])

            self.set_attr("length", len(all_items))
            for index, item in enumerate(all_items):
                self.set_attr("progress", index)
                if item["store"] == "Sponsored":
                    continue
                title: str = item["name"]
                link: str = item["url"]
                link = self.cleanup_link(link)
                if link:
                    self.append_to_list(title, link)

        except Exception:
            self.handle_exception()
        self.set_attr("done", True)

    def en(self):
        try:
            all_items = []
            self.set_attr("length", 5)
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                future_page = [
                    executor.submit(
                        self.fetch_page,
                        f"https://jobs.e-next.in/course/udemy/{page}",
                    )
                    for page in range(1, 6)
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_page)
                ):
                    content = future.result().content
                    soup = self.parse_html(content)
                    page_items = soup.find_all(
                        "a", {"class": "btn btn-secondary btn-sm btn-block"}
                    )
                    all_items.extend(page_items)
                    self.set_attr("progress", i + 1)

            self.set_attr("length", len(all_items))
            with concurrent.futures.ThreadPoolExecutor(max_workers=7) as executor:
                future_course_details = [
                    executor.submit(
                        self.fetch_page,
                        item["href"],
                    )
                    for item in all_items
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_course_details)
                ):
                    content = future.result().content
                    soup = self.parse_html(content)
                    title = soup.find("h3").string.strip()
                    try:
                        link = soup.find("a", {"class": "btn btn-primary"})["href"]
                    except (TypeError, KeyError):
                        with open("error.html", "w", encoding="utf-8") as f:
                            f.write(soup.prettify())
                        continue
                    self.append_to_list(title, link)
                    self.set_attr("progress", i + 1)
        except Exception:
            self.handle_exception()
        self.set_attr("done", True)

    def cj(self):
        try:
            self.set_attr("length", 4)

            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:137.0) Gecko/20100101 Firefox/137.0",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
                "DNT": "1",
                "Sec-GPC": "1",
                "Alt-Used": "www.coursejoiner.com",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "cross-site",
                "Priority": "u=4",
                "Pragma": "no-cache",
                "Cache-Control": "no-cache",
            }
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                future_page = [
                    executor.submit(
                        self.fetch_page,
                        f"https://www.coursejoiner.com/wp-json/wp/v2/posts?categories=74&per_page=100&page={page}",
                        headers=headers,
                    )
                    for page in range(1, 5)
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_page)
                ):
                    content = future.result()
                    content = content.json()
                    if not content:
                        logger.debug("No more coupons")
                        break
                    for item in content:
                        title = unescape(item["title"]["rendered"])
                        title = (
                            title.replace("\u2013", "-")
                            .strip()
                            .removesuffix("- (Free Course)")
                            .strip()
                        )
                        rendered_content = item["content"]["rendered"]
                        soup = self.parse_html(rendered_content)
                        link = soup.find("a", string="APPLY HERE")

                        if link and link.has_attr("href"):
                            link = link["href"]
                            if "udemy.com" in link:
                                self.append_to_list(title, link)
                    self.set_attr("progress", i + 1)

        except Exception:
            self.handle_exception()
        self.set_attr("done", True)

    def cxyz(self):
        try:
            self.set_attr("length", 10)
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
                future_page = [
                    executor.submit(
                        requests.post,
                        "https://courson.xyz/load-more-coupons",
                        json={"filters": {}, "offset": (page - 1) * 30},
                    )
                    for page in range(1, 11)
                ]
                for i, future in enumerate(
                    concurrent.futures.as_completed(future_page)
                ):
                    content = future.result().json()["coupons"]
                    if not content:
                        logger.debug("No more coupons")
                        break
                    for item in content:
                        title = item["headline"].strip(' "')
                        link = f"https://www.udemy.com/course/{item['id_name']}/?couponCode={item['coupon_code']}"
                        self.append_to_list(title, link)
                    self.set_attr("progress", i + 1)
        except Exception:
            self.handle_exception()

        self.set_attr("done", True)
