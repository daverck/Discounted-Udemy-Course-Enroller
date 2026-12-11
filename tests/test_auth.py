import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from duce import auth as duce_auth
from duce import config as duce_config
from duce import http as duce_http
from duce.enroller import Udemy
from duce.models import Course, LoginException, RateLimitException


class TestParseCookiesInput:
    def test_bare_access_token(self):
        result = Udemy.parse_cookies_input("tok_abc123XYZ")
        assert result == {"access_token": "tok_abc123XYZ"}

    def test_cookie_header_string(self):
        raw = "access_token=abc123; client_id=cid456; csrftoken=csrf789"
        result = Udemy.parse_cookies_input(raw)
        assert result == {
            "access_token": "abc123",
            "client_id": "cid456",
            "csrftoken": "csrf789",
        }

    def test_cookie_header_with_prefix(self):
        raw = "Cookie: access_token=abc=123; csrftoken=xyz"
        result = Udemy.parse_cookies_input(raw)
        assert result == {"access_token": "abc=123", "csrftoken": "xyz"}

    def test_json_object(self):
        raw = json.dumps({"access_token": "tok1", "csrftoken": "csrf1"})
        result = Udemy.parse_cookies_input(raw)
        assert result == {"access_token": "tok1", "csrftoken": "csrf1"}

    def test_json_cookie_editor_array_filters_non_udemy(self):
        raw = json.dumps(
            [
                {"domain": ".udemy.com", "name": "access_token", "value": "tok1"},
                {"domain": "www.udemy.com", "name": "csrftoken", "value": "csrf1"},
                {"domain": ".example.com", "name": "access_token", "value": "wrong"},
            ]
        )
        result = Udemy.parse_cookies_input(raw)
        assert result == {"access_token": "tok1", "csrftoken": "csrf1"}

    def test_netscape_cookies_file(self, tmp_path):
        cookie_file = tmp_path / "cookies.txt"
        cookie_file.write_text(
            "# Netscape HTTP Cookie File\n"
            ".udemy.com\tTRUE\t/\tTRUE\t2147483647\taccess_token\ttok_file\n"
            "www.udemy.com\tFALSE\t/\tTRUE\t2147483647\tcsrftoken\tcsrf_file\n"
            ".other.com\tTRUE\t/\tTRUE\t2147483647\taccess_token\tignored\n",
            encoding="utf-8",
        )
        result = Udemy.parse_cookies_input(f'"{cookie_file}"')
        assert result == {"access_token": "tok_file", "csrftoken": "csrf_file"}

    def test_empty_input_raises(self):
        with pytest.raises(LoginException):
            Udemy.parse_cookies_input("   ")

    def test_invalid_json_raises(self):
        with pytest.raises(LoginException, match="Invalid JSON"):
            Udemy.parse_cookies_input("{not valid json")


class TestCookieHelpers:
    def test_make_cookies_uses_csrftoken(self):
        u = Udemy("cli")
        u.make_cookies("cid", "tok", "csrf")
        assert u.cookie_dict == {
            "client_id": "cid",
            "access_token": "tok",
            "csrftoken": "csrf",
        }

    def test_set_cookies_normalizes_legacy_csrf_token_key(self):
        u = Udemy("cli")
        u.set_cookies({"access_token": "tok", "csrf_token": "csrf"})
        assert u.cookie_dict == {"access_token": "tok", "csrftoken": "csrf"}


class TestFetchCookies:
    def test_picks_browser_with_auth_cookies(self, monkeypatch):
        u = Udemy("cli")

        def chrome_err(domains):
            raise RuntimeError("appbound encryption requires admin")

        def firefox_ok(domains):
            assert domains == ["udemy.com"]
            return [
                {
                    "domain": ".udemy.com",
                    "name": "access_token",
                    "value": "ff_tok",
                    "path": "/",
                    "secure": True,
                    "expires": None,
                },
                {
                    "domain": "www.udemy.com",
                    "name": "csrftoken",
                    "value": "ff_csrf",
                    "path": "/",
                    "secure": True,
                    "expires": None,
                },
            ]

        fake_rookie = SimpleNamespace(
            chrome=chrome_err,
            firefox=firefox_ok,
            to_cookiejar=lambda items: requests.utils.cookiejar_from_dict(
                {c["name"]: c["value"] for c in items}
            ),
        )
        monkeypatch.setattr(duce_auth, "rookiepy", fake_rookie)

        u.fetch_cookies()
        assert u.cookie_dict == {"access_token": "ff_tok", "csrftoken": "ff_csrf"}

    def test_reports_appbound_encryption_clearly(self, monkeypatch):
        u = Udemy("cli")

        def appbound_err(domains):
            raise RuntimeError(
                "Chrome cookies from version v130 can be decrypted only when running as admin due to appbound encryption!"
            )

        fake_rookie = SimpleNamespace(
            chrome=appbound_err,
            edge=appbound_err,
            firefox=lambda domains: [],
        )
        monkeypatch.setattr(duce_auth, "rookiepy", fake_rookie)

        with pytest.raises(LoginException, match="App-Bound Encryption"):
            u.fetch_cookies()

    def test_unknown_browser_raises(self):
        u = Udemy("cli")
        with pytest.raises(LoginException, match="Unsupported browser"):
            u.fetch_cookies(browser="nonexistent_browser")


class TestGetSessionInfo:
    def test_merges_refreshed_csrftoken(self, monkeypatch):
        u = Udemy("cli")
        u.set_cookies({"access_token": "tok123"})

        mock_session = MagicMock()
        mock_session.cookies = requests.utils.cookiejar_from_dict(
            {"csrftoken": "fresh_csrf", "ud_locale": "fr_FR"}
        )

        me_resp = MagicMock()
        me_resp.status_code = 200
        me_resp.json.return_value = {
            "header": {"isLoggedIn": True, "user": {"display_name": "Alice"}}
        }
        cart_resp = MagicMock()
        cart_resp.status_code = 200
        cart_resp.json.return_value = {"user": {"credit": {"currency_code": "USD"}}}
        mock_session.get.side_effect = [me_resp, cart_resp]

        client_session = MagicMock()
        client_session.cookies = requests.cookies.RequestsCookieJar()
        client_session.headers = {}

        sessions = iter([mock_session, client_session])
        monkeypatch.setattr(duce_http, "create_http_session", lambda: next(sessions))
        monkeypatch.setattr(u, "get_enrolled_courses", lambda **_: None)

        u.get_session_info()
        assert u.display_name == "Alice"
        assert u.currency == "USD"
        assert u.cookie_dict["csrftoken"] == "fresh_csrf"
        assert u.cookie_dict["access_token"] == "tok123"
        assert "ud_locale" not in u.cookie_dict

    def test_non_json_response_raises_login_exception(self, monkeypatch):
        u = Udemy("cli")
        u.set_cookies({"access_token": "tok123"})

        mock_session = MagicMock()
        bad_resp = MagicMock()
        bad_resp.status_code = 403
        bad_resp.json.side_effect = ValueError("No JSON")
        mock_session.get.return_value = bad_resp

        monkeypatch.setattr(duce_http, "create_http_session", lambda: mock_session)

        with pytest.raises(LoginException, match="HTTP 403"):
            u.get_session_info()


class TestCourseCategoryLocale:
    def test_maps_localized_french_category_via_breadcrumb_url(self):
        c = Course("Test Course", "https://www.udemy.com/course/test-course/")
        dma = {
            "serverSideProps": {
                "course": {
                    "instructors": {"instructors_info": [{"absolute_url": "/user/jane/"}]},
                    "localeSimpleEnglishTitle": "English",
                    "rating": 4.5,
                    "lastUpdateDate": "2026-10-01",
                    "isPaid": True,
                },
                "topicMenu": {
                    "breadcrumbs": [
                        {"title": "Informatique et logiciels", "url": "/courses/it-and-software/"}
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
            return MagicMock(status_code=200)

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

        c_owned = Course("Owned", "https://www.udemy.com/course/already-owned/?couponCode=A")
        c_excluded = Course("Excluded", "https://www.udemy.com/course/excluded-one/?couponCode=B")
        c_expired = Course("Expired", "https://www.udemy.com/course/expired-one/?couponCode=C")
        c_valid_1 = Course("Valid 1", "https://www.udemy.com/course/valid-one/?couponCode=D")
        c_valid_2 = Course("Valid 2", "https://www.udemy.com/course/valid-two/?couponCode=E")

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
        assert u.total_courses_processed == 4  # Stopped before processing valid-two


class TestGuiSettingsDefaults:
    def test_gui_load_settings_initializes_cookies(self, tmp_path, monkeypatch):
        settings_path = tmp_path / "duce-gui-settings.json"
        monkeypatch.setattr(
            duce_config, "get_user_data_path", lambda filename: str(tmp_path / filename)
        )
        u = Udemy("gui")
        u.load_settings()
        assert "cookies" in u.settings
        assert u.settings["cookies"] == {}
        assert settings_path.exists()


class TestGracefulScraperFailure:
    def test_failed_scraper_is_skipped_without_exiting(self, monkeypatch):
        import cli

        class FakeScraper:
            def __init__(self):
                self.rd_length = 0
                self.rd_progress = 0
                self.rd_done = False
                self.rd_error = None
                self.rd_data = []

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

        class EmptyScraper:
            def __init__(self):
                self.rd_length = 0
                self.rd_progress = 0
                self.rd_done = False
                self.rd_error = None
                self.rd_data = []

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


class TestEnrolledCoursesCache:
    def _make_udemy(self, tmp_path, monkeypatch, user_id=42):
        monkeypatch.setattr(
            duce_config, "get_user_data_path", lambda filename: str(tmp_path / filename)
        )
        u = Udemy("cli")
        u.user_id = user_id
        u.display_name = "Alice"
        u.client = MagicMock()
        return u

    def test_cache_hit_skips_udemy_api(self, tmp_path, monkeypatch):
        u = self._make_udemy(tmp_path, monkeypatch)
        u.enrolled_courses = {"python-101": "2026-12-01T00:00:00Z"}
        u.save_enrolled_courses_cache()

        u2 = self._make_udemy(tmp_path, monkeypatch)
        u2.get_enrolled_courses()

        assert u2.enrolled_courses == {"python-101": "2026-12-01T00:00:00Z"}
        u2.client.get.assert_not_called()

    def test_expired_cache_refreshes_from_udemy(self, tmp_path, monkeypatch):
        u = self._make_udemy(tmp_path, monkeypatch)
        old_ts = (datetime.now(UTC) - timedelta(hours=25)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        cache_file = tmp_path / Udemy.ENROLLED_CACHE_FILENAME
        cache_file.write_text(
            json.dumps(
                {
                    "version": 1,
                    "user_id": 42,
                    "updated_at": old_ts,
                    "courses": {"stale-course": "2025-01-01T00:00:00Z"},
                }
            ),
            encoding="utf-8",
        )

        resp = MagicMock()
        resp.json.return_value = {
            "results": [
                {
                    "url": "/course/fresh-course/",
                    "enrollment_time": "2026-12-10T10:00:00Z",
                }
            ],
            "next": None,
        }
        u.client.get.return_value = resp

        u.get_enrolled_courses()

        assert u.enrolled_courses == {"fresh-course": "2026-12-10T10:00:00Z"}
        u.client.get.assert_called_once()
        reloaded = json.loads(cache_file.read_text(encoding="utf-8"))
        assert reloaded["courses"] == {"fresh-course": "2026-12-10T10:00:00Z"}

    def test_mismatched_user_id_ignores_cache(self, tmp_path, monkeypatch):
        u_other = self._make_udemy(tmp_path, monkeypatch, user_id=999)
        u_other.enrolled_courses = {"other-user-course": "2026-12-01T00:00:00Z"}
        u_other.save_enrolled_courses_cache()

        u = self._make_udemy(tmp_path, monkeypatch, user_id=42)
        resp = MagicMock()
        resp.json.return_value = {
            "results": [
                {
                    "url": "/course/my-course/",
                    "enrollment_time": "2026-12-11T00:00:00Z",
                }
            ],
            "next": None,
        }
        u.client.get.return_value = resp

        u.get_enrolled_courses()

        assert u.enrolled_courses == {"my-course": "2026-12-11T00:00:00Z"}
        u.client.get.assert_called_once()

    def test_corrupted_cache_falls_back_gracefully(self, tmp_path, monkeypatch):
        u = self._make_udemy(tmp_path, monkeypatch)
        cache_file = tmp_path / Udemy.ENROLLED_CACHE_FILENAME
        cache_file.write_text("{not valid json", encoding="utf-8")

        resp = MagicMock()
        resp.json.return_value = {"results": [], "next": None}
        u.client.get.return_value = resp

        u.get_enrolled_courses()

        assert u.enrolled_courses == {}
        u.client.get.assert_called_once()

    def test_force_refresh_bypasses_fresh_cache(self, tmp_path, monkeypatch):
        u = self._make_udemy(tmp_path, monkeypatch)
        u.enrolled_courses = {"cached-only": "2026-12-01T00:00:00Z"}
        u.save_enrolled_courses_cache()

        resp = MagicMock()
        resp.json.return_value = {
            "results": [
                {
                    "url": "/course/refreshed-course/",
                    "enrollment_time": "2026-12-11T00:00:00Z",
                }
            ],
            "next": None,
        }
        u.client.get.return_value = resp

        u.get_enrolled_courses(force_refresh=True)

        assert u.enrolled_courses == {"refreshed-course": "2026-12-11T00:00:00Z"}
        u.client.get.assert_called_once()

    def test_bulk_and_free_enrollments_persist_to_cache(self, tmp_path, monkeypatch):
        u = self._make_udemy(tmp_path, monkeypatch)
        u.currency = "EUR"
        u.cookie_dict = {"access_token": "tok", "client_id": "cid"}
        u.enrolled_courses = {}
        u.settings = {"save_txt": False, "discounted_only": False}
        u.update_progress = lambda: None

        # 1. Free course enrollment updates cache
        free_course = Course("Free", "https://www.udemy.com/course/free-slug/")
        u.scraped_data = [free_course]

        def fake_get_course_id():
            u.course.course_id = "10"
            u.course.is_valid = True
            u.course.is_free = True
            u.course.is_excluded = False

        def fake_free_checkout():
            u.course.status = True

        u.get_course_id = fake_get_course_id
        u.free_checkout = fake_free_checkout
        u.start_new_enroll(max_enroll=1)

        cache_file = tmp_path / Udemy.ENROLLED_CACHE_FILENAME
        saved = json.loads(cache_file.read_text(encoding="utf-8"))
        assert "free-slug" in saved["courses"]

        # 2. Bulk checkout updates cache
        paid_course = Course(
            "Paid", "https://www.udemy.com/course/paid-slug/?couponCode=FREE"
        )
        paid_course.course_id = "20"
        paid_course.is_free = False
        paid_course.price = 19.99
        u.valid_courses = [paid_course]

        jar = requests.cookies.RequestsCookieJar()
        jar.set("csrftoken", "csrf123")
        u.client.cookies = jar
        post_resp = MagicMock()
        post_resp.status_code = 200
        post_resp.headers = {}
        post_resp.json.return_value = {"status": "succeeded"}
        u.client.post.return_value = post_resp

        u.bulk_checkout()

        saved = json.loads(cache_file.read_text(encoding="utf-8"))
        assert "free-slug" in saved["courses"]
        assert "paid-slug" in saved["courses"]


class TestRateLimitingAndSingleFetch:
    def test_get_course_id_fetches_once_on_success(self):
        u = Udemy("cli")
        u.client = MagicMock()
        u.categories = ["Development"]
        u.languages = ["English"]
        u.instructor_exclude = []
        u.title_exclude = []
        u.min_rating = 0.0
        u.settings = {
            "instructor_exclude": [],
            "course_update_threshold_months": 24,
        }

        dma = {
            "serverSideProps": {
                "course": {
                    "instructors": {"instructors_info": []},
                    "localeSimpleEnglishTitle": "English",
                    "rating": 4.5,
                    "lastUpdateDate": "2026-10-01",
                    "isPaid": True,
                },
                "topicMenu": {
                    "breadcrumbs": [
                        {"title": "Development", "url": "/courses/development/"}
                    ]
                },
            }
        }
        html = (
            f"<html><body data-clp-course-id='999' "
            f"data-module-args='{json.dumps(dma)}'></body></html>"
        ).encode()

        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.url = "https://www.udemy.com/course/test-course/"
        resp.content = html
        u.client.get.return_value = resp

        u.course = Course("Test", "https://www.udemy.com/course/test-course/")
        u.get_course_id()

        assert u.course.course_id == "999"
        assert u.client.get.call_count == 1

    def test_udemy_request_retries_on_429_and_succeeds(self, monkeypatch):
        u = Udemy("cli")
        u.client = MagicMock()

        slept = []
        monkeypatch.setattr(duce_http.time, "sleep", slept.append)

        r429 = MagicMock(status_code=429, headers={"Retry-After": "12"})
        r200 = MagicMock(status_code=200, headers={})
        u.client.get.side_effect = [r429, r200]

        result = u._udemy_request("GET", "https://www.udemy.com/test", max_retries=2)

        assert result is r200
        assert u.client.get.call_count == 2
        assert len(slept) == 1
        assert 12.5 <= slept[0] <= 14.0

    def test_udemy_request_raises_rate_limit_exception_when_exhausted(
        self, monkeypatch
    ):
        u = Udemy("cli")
        u.client = MagicMock()
        monkeypatch.setattr(duce_http.time, "sleep", lambda _s: None)

        r429 = MagicMock(status_code=429, headers={"Retry-After": "5"})
        u.client.post.return_value = r429

        with pytest.raises(RateLimitException):
            u._udemy_request("POST", "https://www.udemy.com/checkout", max_retries=2)
        assert u.client.post.call_count == 3

    def test_parse_retry_after_clamping_and_backoff(self):
        # Numeric value clamped to 300s max (+ 0.5..2.0 jitter)
        assert 300.5 <= duce_http.parse_retry_after("9999", 0) <= 302.0
        # Small value clamped to 5s min (+ 0.5..2.0 jitter)
        assert 5.5 <= duce_http.parse_retry_after("1", 0) <= 7.0
        # Missing header uses exponential backoff: 10 * 2**1 = 20 (+ jitter)
        assert 20.5 <= duce_http.parse_retry_after(None, 1) <= 22.0

    def test_sleep_with_jitter_respects_zero_and_bounds(self, monkeypatch):
        u = Udemy("cli")
        slept = []
        monkeypatch.setattr(duce_http.time, "sleep", slept.append)

        u.request_delay = 0.0
        assert u._sleep_with_jitter() == 0.0
        assert slept == []

        u.request_delay = 2.0
        actual = u._sleep_with_jitter()
        assert 1.5 <= actual <= 2.5
        assert slept == [actual]

    def test_create_http_session_returns_curl_cffi_session(self):
        session = duce_http.create_http_session()
        try:
            assert isinstance(session, duce_http.curl_requests.Session)
            assert session.impersonate == "chrome"
        finally:
            session.close()
