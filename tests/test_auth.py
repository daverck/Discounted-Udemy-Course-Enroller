import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from duce import auth as duce_auth
from duce import config as duce_config
from duce import http as duce_http
from duce.enroller import Udemy
from duce.models import LoginException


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
        u.set_cookies({"access_token": "tok", "csrf_token": "legacy_csrf"})
        assert u.cookie_dict["csrftoken"] == "legacy_csrf"
        assert "csrf_token" not in u.cookie_dict

    def test_validate_checkout_cookies_requires_client_id(self):
        with pytest.raises(LoginException, match="client_id"):
            duce_auth.validate_checkout_cookies({"access_token": "tok"})
        valid = {"access_token": "tok", "client_id": "cid"}
        assert duce_auth.validate_checkout_cookies(valid) == valid

    def test_extract_persisted_cookies_filters_noise(self):
        result = duce_auth.extract_persisted_cookies(
            {
                "access_token": "tok",
                "client_id": "cid",
                "ud_locale": "fr_FR",
                "__cf_bm": "noise",
            }
        )
        assert result == {"access_token": "tok", "client_id": "cid"}


class TestFetchCookies:
    def test_picks_browser_with_auth_cookies(self, monkeypatch):
        def fake_firefox(domains):
            assert domains == ["udemy.com"]
            return [
                {
                    "domain": ".udemy.com",
                    "name": "access_token",
                    "value": "ff_tok",
                    "path": "/",
                    "secure": True,
                    "expires": None,
                }
            ]

        def fake_chrome(domains):
            raise RuntimeError(
                "Chrome cookies from version v130 can be decrypted only when running as admin due to appbound encryption!"
            )

        fake_rookie = SimpleNamespace(
            firefox=fake_firefox,
            chrome=fake_chrome,
            to_cookiejar=lambda items: requests.utils.cookiejar_from_dict(
                {c["name"]: c["value"] for c in items}
            ),
        )
        monkeypatch.setattr(duce_auth, "rookiepy", fake_rookie)

        u = Udemy("cli")
        u.fetch_cookies()
        assert u.cookie_dict["access_token"] == "ff_tok"

    def test_reports_appbound_encryption_clearly(self, monkeypatch):
        def fake_chrome(domains):
            raise RuntimeError(
                "Chrome cookies from version v130 can be decrypted only when running as admin due to appbound encryption!"
            )

        fake_rookie = SimpleNamespace(
            chrome=fake_chrome,
            edge=fake_chrome,
            firefox=lambda domains: [],
            to_cookiejar=lambda items: requests.cookies.RequestsCookieJar(),
        )
        monkeypatch.setattr(duce_auth, "rookiepy", fake_rookie)

        u = Udemy("cli")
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
