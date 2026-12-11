import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import requests

from duce import config as duce_config
from duce.enroller import Udemy
from duce.models import Course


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
        u.request_delay = 0.0
        u.currency = "EUR"
        u.cookie_dict = {"access_token": "tok", "client_id": "cid"}
        u.enrolled_courses = {}
        u.settings = {"save_txt": False, "discounted_only": False}
        u.update_progress = lambda: None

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
