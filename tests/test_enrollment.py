from types import SimpleNamespace
from unittest.mock import MagicMock

import requests

from duce.enroller import Udemy
from duce.models import Course
from duce.scrapers import Scraper


class TestCourseCategoryLocale:
    def test_maps_localized_french_category_via_breadcrumb_url(self):
        c = Course("Test Course", "https://www.udemy.com/course/test-course/")
        dma = {
            "serverSideProps": {
                "course": {
                    "instructors": {
                        "instructors_info": [{"absolute_url": "/user/jane/"}]
                    },
                    "localeSimpleEnglishTitle": "English",
                    "rating": 4.5,
                    "lastUpdateDate": "2026-10-01",
                    "isPaid": True,
                },
                "topicMenu": {
                    "breadcrumbs": [
                        {
                            "title": "Informatique et logiciels",
                            "url": "/courses/it-and-software/",
                        }
                    ]
                },
            }
        }
        c.set_metadata(dma)
        assert c.is_valid is True
        assert c.category == "IT & Software"

    def test_falls_back_to_breadcrumb_title_for_unknown_slug(self):
        c = Course("Test Course", "https://www.udemy.com/course/test-course/")
        dma = {
            "serverSideProps": {
                "course": {
                    "instructors": {"instructors_info": []},
                    "localeSimpleEnglishTitle": "English",
                    "rating": 4.0,
                    "lastUpdateDate": "2026-10-01",
                    "isPaid": True,
                },
                "topicMenu": {
                    "breadcrumbs": [
                        {"title": "Custom Category", "url": "/courses/custom-slug/"}
                    ]
                },
            }
        }
        c.set_metadata(dma)
        assert c.category == "Custom Category"


class TestBulkCheckoutCsrf:
    def test_fetches_missing_csrf_before_submit(self):
        u = Udemy("cli")
        u.currency = "EUR"
        u.cookie_dict = {"access_token": "tok", "client_id": "cid"}
        u.enrolled_courses = {}
        u.settings = {"save_txt": False}

        course = Course(
            "Test", "https://www.udemy.com/course/test-slug/?couponCode=FREE100"
        )
        course.course_id = "12345"
        course.is_free = False
        course.price = 19.99
        u.valid_courses = [course]

        jar = requests.cookies.RequestsCookieJar()
        jar.set("access_token", "tok")
        jar.set("client_id", "cid")

        mock_client = MagicMock()
        mock_client.cookies = jar

        def fake_get(url, headers=None):
            jar.set("csrftoken", "fetched_csrf_123")
            return MagicMock(status_code=200, headers={})

        captured_headers = {}

        def fake_post(url, json=None, headers=None):
            captured_headers.update(headers or {})
            resp = MagicMock()
            resp.status_code = 200
            resp.headers = {}
            resp.json.return_value = {"status": "succeeded"}
            return resp

        mock_client.get.side_effect = fake_get
        mock_client.post.side_effect = fake_post
        u.client = mock_client

        u.bulk_checkout()
        assert captured_headers.get("X-CSRF-Token") == "fetched_csrf_123"
        assert u.successfully_enrolled_c == 1


class TestMaxEnroll:
    def test_max_enroll_ignores_already_enrolled_excluded_and_expired(self):
        u = Udemy("cli")
        u.request_delay = 0.0
        u.settings = {"save_txt": False, "discounted_only": False}
        u.enrolled_courses = {"already-owned": "2026-01-01T00:00:00Z"}
        u.update_progress = lambda: None

        c_owned = Course(
            "Owned", "https://www.udemy.com/course/already-owned/?couponCode=A"
        )
        c_excluded = Course(
            "Excluded", "https://www.udemy.com/course/excluded-one/?couponCode=B"
        )
        c_expired = Course(
            "Expired", "https://www.udemy.com/course/expired-one/?couponCode=C"
        )
        c_valid_1 = Course(
            "Valid 1", "https://www.udemy.com/course/valid-one/?couponCode=D"
        )
        c_valid_2 = Course(
            "Valid 2", "https://www.udemy.com/course/valid-two/?couponCode=E"
        )

        u.scraped_data = [c_owned, c_excluded, c_expired, c_valid_1, c_valid_2]

        def fake_get_course_id():
            u.course.course_id = "1"
            u.course.is_valid = True
            u.course.is_free = False
            u.course.is_excluded = u.course.slug == "excluded-one"

        def fake_check_course():
            u.course.is_coupon_valid = u.course.slug.startswith("valid-")

        checked_out_batches = []

        def fake_bulk_checkout():
            checked_out_batches.append([c.slug for c in u.valid_courses])
            u.successfully_enrolled_c += len(u.valid_courses)

        u.get_course_id = fake_get_course_id
        u.check_course = fake_check_course
        u.bulk_checkout = fake_bulk_checkout

        u.start_new_enroll(max_enroll=1)

        assert checked_out_batches == [["valid-one"]]
        assert u.successfully_enrolled_c == 1
        assert u.already_enrolled_c == 1
        assert u.excluded_c == 1
        assert u.expired_c == 1
        assert u.total_courses_processed == 4


class TestGracefulScraperFailure:
    def test_failed_scraper_is_skipped_without_exiting(self, monkeypatch):
        import cli

        class FakeScraper(Scraper):
            def __init__(self):
                super().__init__(site_to_scrape=["Real Discount"])

            def rd(self):
                self.rd_error = "Site returned 500"
                self.rd_length = -1
                self.rd_done = True

        fake_progress = MagicMock()
        fake_progress.add_task.return_value = 1

        fake_udemy = SimpleNamespace(progress=fake_progress, failed_scrapers=[])
        monkeypatch.setattr(cli, "udemy", fake_udemy, raising=False)
        monkeypatch.setattr(cli, "scraper", FakeScraper(), raising=False)

        cli.create_scraping_thread("Real Discount")

        assert fake_udemy.failed_scrapers == ["Real Discount"]
        fake_progress.stop_task.assert_called_once_with(1)

    def test_empty_scraper_finishes_without_hanging(self, monkeypatch):
        import cli

        class EmptyScraper(Scraper):
            def __init__(self):
                super().__init__(site_to_scrape=["Real Discount"])

            def rd(self):
                self.rd_length = 0
                self.rd_done = True

        fake_progress = MagicMock()
        fake_progress.add_task.return_value = 2

        fake_udemy = SimpleNamespace(progress=fake_progress, failed_scrapers=[])
        monkeypatch.setattr(cli, "udemy", fake_udemy, raising=False)
        monkeypatch.setattr(cli, "scraper", EmptyScraper(), raising=False)

        cli.create_scraping_thread("Real Discount")

        assert fake_udemy.failed_scrapers == []
        fake_progress.update.assert_called_with(2, completed=1, total=1)
