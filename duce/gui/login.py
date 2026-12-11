import sys
import threading
import traceback
from webbrowser import open as web

import FreeSimpleGUI as sg

from duce import (
    LINKS,
    VERSION,
    LoginException,
    Udemy,
    extract_persisted_cookies,
    logger,
    validate_checkout_cookies,
)
from duce.gui.theme import (
    FONT_SMALL,
    FONT_TITLE,
    PALETTE,
    PRIMARY_BTN,
    SECONDARY_BTN,
    apply_pointer_cursors,
)


def try_auto_login(udemy: Udemy) -> bool:
    """Attempt silent login from saved GUI settings. Returns True on success."""
    try:
        if udemy.settings["stay_logged_in"]["auto"]:
            udemy.fetch_cookies()
        elif udemy.settings["stay_logged_in"]["manual"]:
            saved_cookies = udemy.settings.get("cookies") or {}
            if not saved_cookies:
                raise LoginException("No Saved Cookies Found")
            validate_checkout_cookies(saved_cookies)
            udemy.set_cookies(saved_cookies)
        else:
            raise LoginException("No Saved Login Found")
        udemy.get_session_info()
        return True
    except LoginException:
        return False


def run_login_window(udemy: Udemy, login_title: str, menu: list) -> None:
    """Display the interactive login window until authenticated or exited."""
    saved_cookies = udemy.settings.get("cookies") or {}
    c1 = [
        [
            sg.Text(
                "Discounted Udemy Course Enroller",
                font=FONT_TITLE,
                text_color=PALETTE["accent"],
            )
        ],
        [
            sg.Text(
                "Choose how you want to sign in to Udemy:",
                font=FONT_SMALL,
                text_color=PALETTE["muted"],
                pad=((6, 6), (0, 10)),
            )
        ],
        [
            sg.Button(
                "Browser Cookies",
                key="a_login",
                size=(18, 1),
                **SECONDARY_BTN,
            ),
            sg.Button(
                "Cookie / Token Login",
                key="m_login",
                size=(20, 1),
                **PRIMARY_BTN,
            ),
        ],
        [
            sg.Checkbox(
                "Stay logged in with browser cookies",
                default=udemy.settings["stay_logged_in"]["auto"],
                key="sli_a",
                font=FONT_SMALL,
                pad=((6, 6), (6, 2)),
            )
        ],
    ]
    c2 = [
        [
            sg.Text(
                "Cookie / Token Login",
                font=FONT_TITLE,
                text_color=PALETTE["accent"],
            )
        ],
        [
            sg.Text(
                "Open udemy.com (logged in) -> DevTools (F12) -> Application -> Cookies:",
                font=FONT_SMALL,
                text_color=PALETTE["muted"],
                pad=((6, 6), (0, 8)),
            )
        ],
        [
            sg.Text("access_token / Cookies", size=(20, 1)),
            sg.InputText(
                default_text=saved_cookies.get("access_token", ""),
                key="cookie_input",
                size=(38, 1),
                pad=(6, 5),
                tooltip="Paste access_token, full Cookie header, Cookie-Editor JSON, or path to cookies.txt",
            ),
        ],
        [
            sg.Text("client_id", size=(20, 1)),
            sg.InputText(
                default_text=saved_cookies.get("client_id", ""),
                key="client_id",
                size=(38, 1),
                pad=(6, 5),
                tooltip="Required by Udemy for checkout when pasting a bare access_token",
            ),
        ],
        [
            sg.Checkbox(
                "Stay logged in",
                default=udemy.settings["stay_logged_in"]["manual"],
                key="sli_m",
                font=FONT_SMALL,
                pad=((6, 6), (6, 4)),
            )
        ],
        [
            sg.Button("Back", key="Back", size=(10, 1), **SECONDARY_BTN),
            sg.Push(),
            sg.Button("Login", key="Login", size=(14, 1), **PRIMARY_BTN),
        ],
    ]

    login_layout = [
        [sg.Menu(menu)],
        [
            sg.pin(sg.Column(c1, key="col1", pad=(4, 4))),
            sg.pin(sg.Column(c2, visible=False, key="col2", pad=(4, 4))),
        ],
        [
            sg.Text(
                "",
                key="login_status",
                font=FONT_SMALL,
                text_color=PALETTE["accent"],
                size=(55, 1),
                pad=((8, 8), (4, 2)),
            )
        ],
    ]

    login_window = sg.Window(login_title, login_layout, finalize=True)
    apply_pointer_cursors(login_window)
    login_window.bring_to_front()
    logger.info("Login window opened")

    def _set_login_busy(busy: bool, message: str = ""):
        for btn_key in ("a_login", "m_login", "Login", "Back"):
            login_window[btn_key].update(disabled=busy)
        login_window["login_status"].update(value=message)
        login_window.refresh()

    def _run_login_worker(
        mode: str,
        stay_logged_in: bool,
        cookie_raw: str = "",
        client_id_val: str = "",
    ):
        try:
            if mode == "auto":
                udemy.fetch_cookies()
                udemy.get_session_info()
                udemy.settings["stay_logged_in"]["auto"] = stay_logged_in
            else:
                parsed_cookies = Udemy.parse_cookies_input(cookie_raw)
                if client_id_val:
                    parsed_cookies["client_id"] = client_id_val
                validate_checkout_cookies(parsed_cookies)
                udemy.set_cookies(parsed_cookies)
                udemy.get_session_info()
                udemy.settings["stay_logged_in"]["manual"] = stay_logged_in
                if stay_logged_in:
                    udemy.settings["cookies"] = extract_persisted_cookies(
                        udemy.cookie_dict
                    )
                else:
                    udemy.settings["cookies"] = {}
            udemy.save_settings()
            login_window.write_event_value("LOGIN_RESULT", ("ok", mode, None))
        except LoginException as e:
            login_window.write_event_value("LOGIN_RESULT", ("login_error", mode, str(e)))
        except Exception:
            login_window.write_event_value(
                "LOGIN_RESULT", ("unknown_error", mode, traceback.format_exc())
            )

    try:
        while True:
            event, values = login_window.read(timeout=200)
            if event == sg.TIMEOUT_EVENT:
                continue
            logger.info(f"Login window event: {event}")
            if event in (None,):
                login_window.close()
                sys.exit()

            elif event == "a_login" and not login_window["a_login"].Disabled:
                _set_login_busy(
                    True, "Fetching browser cookies & loading enrolled courses..."
                )
                threading.Thread(
                    target=_run_login_worker,
                    args=("auto", values["sli_a"]),
                    daemon=True,
                ).start()

            elif event == "m_login":
                login_window["col1"].update(visible=False)
                login_window["col2"].update(visible=True)
                login_window["login_status"].update(value="")

                current_cookies = udemy.settings.get("cookies") or {}
                login_window["cookie_input"].update(
                    value=current_cookies.get("access_token", "")
                )
                login_window["client_id"].update(
                    value=current_cookies.get("client_id", "")
                )

            elif event == "Github":
                web(LINKS["github"])

            elif event == "Support":
                web(LINKS["support"])

            elif event == "Discord":
                web(LINKS["discord"])

            elif event == "Back":
                login_window["col1"].update(visible=True)
                login_window["col2"].update(visible=False)
                login_window["login_status"].update(value="")

            elif event == "Login" and not login_window["Login"].Disabled:
                _set_login_busy(True, "Signing in & loading enrolled courses...")
                threading.Thread(
                    target=_run_login_worker,
                    args=(
                        "manual",
                        values["sli_m"],
                        values["cookie_input"],
                        values["client_id"].strip(),
                    ),
                    daemon=True,
                ).start()

            elif event == "LOGIN_RESULT":
                status, mode, detail = values["LOGIN_RESULT"]
                if status == "ok":
                    login_window.close()
                    return
                _set_login_busy(False, "")
                if status == "login_error":
                    logger.error(f"Login failed ({mode}): {detail}")
                    popup_title = (
                        "Browser Cookie Login Failed"
                        if mode == "auto"
                        else "Login Error"
                    )
                    sg.popup_error(detail, title=popup_title)
                else:
                    logger.error(f"Unknown error in {mode} login:\n{detail}")
                    sg.popup_scrolled(detail, title=f"Unknown Error {VERSION}")
    except KeyboardInterrupt:
        login_window.close()
        sys.exit()
