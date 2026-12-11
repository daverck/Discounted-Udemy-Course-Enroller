import json
from unittest.mock import MagicMock

import pytest

from duce import http as duce_http
from duce.enroller import Udemy
from duce.models import Course, RateLimitException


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
        assert 300.5 <= duce_http.parse_retry_after("9999", 0) <= 302.0
        assert 5.5 <= duce_http.parse_retry_after("1", 0) <= 7.0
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
