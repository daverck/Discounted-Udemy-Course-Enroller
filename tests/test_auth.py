import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

import base
from base import LoginException, Udemy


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
        monkeypatch.setattr(base, "rookiepy", fake_rookie)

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
        monkeypatch.setattr(base, "rookiepy", fake_rookie)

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
        monkeypatch.setattr(base.cloudscraper, "CloudScraper", lambda: next(sessions))
        monkeypatch.setattr(u, "get_enrolled_courses", lambda: None)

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

        monkeypatch.setattr(base.cloudscraper, "CloudScraper", lambda: mock_session)

        with pytest.raises(LoginException, match="HTTP 403"):
            u.get_session_info()


class TestCourseCategoryLocale:
    def test_maps_localized_french_category_via_breadcrumb_url(self):
        c = base.Course("Test Course", "https://www.udemy.com/course/test-course/")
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
        c = base.Course("Test Course", "https://www.udemy.com/course/test-course/")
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

        course = base.Course(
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
        u.settings = {"save_txt": False, "discounted_only": False}
        u.enrolled_courses = {"already-owned": "2026-01-01T00:00:00Z"}
        u.update_progress = lambda: None

        c_owned = base.Course("Owned", "https://www.udemy.com/course/already-owned/?couponCode=A")
        c_excluded = base.Course("Excluded", "https://www.udemy.com/course/excluded-one/?couponCode=B")
        c_expired = base.Course("Expired", "https://www.udemy.com/course/expired-one/?couponCode=C")
        c_valid_1 = base.Course("Valid 1", "https://www.udemy.com/course/valid-one/?couponCode=D")
        c_valid_2 = base.Course("Valid 2", "https://www.udemy.com/course/valid-two/?couponCode=E")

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
            base, "get_user_data_path", lambda filename: str(tmp_path / filename)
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
