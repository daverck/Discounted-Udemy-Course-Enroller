import sys
import threading
import time
import traceback
from webbrowser import open as web

import FreeSimpleGUI as sg

from base import LINKS, VERSION, LoginException, Scraper, Udemy, logger, scraper_dict
from images import check_mark, icon

sg.set_global_icon(icon)

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "Helvetica"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_BOLD = (FONT_FAMILY, 10, "bold")
FONT_TITLE = (FONT_FAMILY, 13, "bold")
FONT_SECTION = (FONT_FAMILY, 11, "bold")

PALETTE = {
    "bg": "#0F172A",
    "surface": "#1E293B",
    "surface_hover": "#334155",
    "text": "#E2E8F0",
    "muted": "#94A3B8",
    "accent": "#38BDF8",
    "primary": "#2563EB",
    "primary_hover": "#3B82F6",
    "success": "#22C55E",
    "warning": "#F59E0B",
    "danger": "#EF4444",
    "danger_hover": "#DC2626",
}

sg.LOOK_AND_FEEL_TABLE["ModernSlate"] = {
    "BACKGROUND": PALETTE["bg"],
    "TEXT": PALETTE["text"],
    "INPUT": PALETTE["surface"],
    "TEXT_INPUT": "#F8FAFC",
    "SCROLL": PALETTE["surface_hover"],
    "BUTTON": ("#FFFFFF", PALETTE["primary"]),
    "PROGRESS": (PALETTE["accent"], PALETTE["surface"]),
    "BORDER": 1,
    "SLIDER_DEPTH": 0,
    "PROGRESS_DEPTH": 0,
}

sg.theme("ModernSlate")
sg.set_options(
    font=FONT_BODY,
    border_width=1,
    element_padding=(6, 4),
    margins=(14, 12),
)

PRIMARY_BTN = {
    "button_color": ("#FFFFFF", PALETTE["primary"]),
    "mouseover_colors": ("#FFFFFF", PALETTE["primary_hover"]),
    "border_width": 0,
    "font": FONT_BOLD,
    "pad": (6, 8),
}
SECONDARY_BTN = {
    "button_color": (PALETTE["text"], PALETTE["surface"]),
    "mouseover_colors": ("#FFFFFF", PALETTE["surface_hover"]),
    "border_width": 1,
    "font": FONT_BODY,
    "pad": (6, 8),
}
DANGER_BTN = {
    "button_color": ("#FFFFFF", "#334155"),
    "mouseover_colors": ("#FFFFFF", PALETTE["danger_hover"]),
    "border_width": 0,
    "font": FONT_SMALL,
    "pad": (6, 4),
}
TOGGLE_BTN = {
    "button_color": (PALETTE["text"], PALETTE["surface"]),
    "mouseover_colors": ("#FFFFFF", PALETTE["surface_hover"]),
    "border_width": 1,
    "font": (FONT_FAMILY, 8),
    "pad": ((2, 4), (0, 6)),
}
FRAME_STYLE = {
    "title_color": PALETTE["accent"],
    "font": FONT_SECTION,
    "border_width": 1,
    "relief": sg.RELIEF_GROOVE,
    "title_location": "nw",
    "pad": (6, 6),
}


def apply_pointer_cursors(window: sg.Window):
    """Apply a hand pointer cursor to all buttons and checkboxes in a finalized window."""
    for elem in window.element_list():
        if isinstance(elem, (sg.Button, sg.Checkbox)):
            elem.set_cursor("hand2")


def update_enrolled_courses():
    while True:
        logger.debug(f"Enrolled courses count: {len(udemy.enrolled_courses)}")
        new_menu = [
            ["Help", ["Refresh Enrolled Cache", "---", "Support", "Github", "Discord"]],
            [f"Total Courses: {len(udemy.enrolled_courses)}"],
        ]
        main_window.write_event_value("Update-Menu", new_menu)
        time.sleep(10)


def create_scraping_thread(site: str):
    logger.info(f"Launching scraping thread for site: {site}")
    code_name = scraper_dict[site]
    main_window[f"i{site}"].update(visible=False)
    main_window[f"p{site}"].update(0, visible=True)

    try:
        threading.Thread(target=getattr(scraper, code_name), daemon=True).start()
        while (
            getattr(scraper, f"{code_name}_length") == 0
            and not getattr(scraper, f"{code_name}_done")
            and not getattr(scraper, f"{code_name}_error")
        ):
            time.sleep(0.1)
        if getattr(scraper, f"{code_name}_length") == -1 or getattr(
            scraper, f"{code_name}_error"
        ):
            raise Exception(f"Error in: {site}")
        main_window[f"p{site}"].update(0, max=getattr(scraper, f"{code_name}_length"))
        while not getattr(scraper, f"{code_name}_done") and not getattr(
            scraper, f"{code_name}_error"
        ):
            main_window[f"p{site}"].update(
                getattr(scraper, f"{code_name}_progress") + 1,
                max=getattr(scraper, f"{code_name}_length"),
            )

            time.sleep(0.1)
        logger.info(
            f"Courses Found {code_name}: {len(getattr(scraper, f'{code_name}_data'))}"
        )
        if getattr(scraper, f"{code_name}_error"):
            raise Exception(f"Error in: {site}")
    except Exception:
        error_message = getattr(scraper, f"{code_name}_error", "Unknown Error")
        logger.exception(f"Error in {site}: {error_message}")
        main_window.write_event_value(
            "Error", f"{error_message}|:|Unknown Error in: {site} {VERSION}"
        )
    finally:
        main_window[f"p{site}"].update(0, visible=False)
        main_window[f"i{site}"].update(visible=True)


##########################################


def scrape():
    try:
        for site in udemy.sites:
            main_window[f"pcol{site}"].update(visible=True)
        main_window["main_col"].update(visible=False)
        main_window["scrape_col"].update(visible=True)
        udemy.scraped_data = scraper.get_scraped_courses(create_scraping_thread)
        main_window["scrape_col"].update(visible=False)

        main_window["enrollment_panel"].update(visible=True)
        main_window["stats_panel"].update(visible=True)
        main_window["current_course_panel"].update(visible=True)

        total_courses = len(udemy.scraped_data)

        def update_progress():

            if hasattr(udemy, "course") and udemy.course:
                main_window["current_course_title"].update(value=udemy.course.title)
                main_window["current_course_url"].update(value=udemy.course.url)

            if hasattr(udemy, "total_courses_processed"):
                progress_text = (
                    f"Course {udemy.total_courses_processed:4d}/{total_courses:4d}"
                )
                main_window["course_progress"].update(value=progress_text)

            main_window["stat_enrolled"].update(
                value=f"{udemy.successfully_enrolled_c}"
            )
            main_window["stat_amount_saved"].update(
                value=f"{round(udemy.amount_saved_c, 2)} {udemy.currency.upper()}"
            )
            main_window["stat_already"].update(value=f"{udemy.already_enrolled_c}")
            main_window["stat_excluded"].update(value=f"{udemy.excluded_c}")
            main_window["stat_expired"].update(value=f"{udemy.expired_c}")

            ready_count = len(getattr(udemy, "valid_courses", []))
            main_window["stat_ready_enroll"].update(value=f"{ready_count}/5")

        udemy.update_progress = update_progress

        udemy.total_courses_processed = 0

        # Start enrollment process
        udemy.start_new_enroll()

        main_window["enrollment_panel"].update(visible=False)
        main_window["done_col"].update(visible=True)

        main_window["se_c"].update(
            value=f"Successfully Enrolled: {udemy.successfully_enrolled_c}"
        )
        main_window["as_c"].update(
            value=f"Amount Saved: {round(udemy.amount_saved_c,2)} {udemy.currency.upper()}"
        )
        main_window["ae_c"].update(
            value=f"Already Enrolled: {udemy.already_enrolled_c}"
        )
        main_window["e_c"].update(value=f"Expired Courses: {udemy.expired_c}")
        main_window["ex_c"].update(value=f"Excluded Courses: {udemy.excluded_c}")

    except Exception:
        e = traceback.format_exc()

        logger.exception(
            f"Error during scraping/enrollment: {e}\nCourse: {udemy.course!s}"
        )

        main_window.write_event_value(
            "Error",
            e + f"\n\n{udemy.course!s}" + f"|:|Error {VERSION}",
        )


#################################


udemy = Udemy("gui")
logger.info("Starting GUI application")
udemy.load_settings()
login_title, main_title = udemy.check_for_update()


menu = [["Help", ["Support", "Github", "Discord"]]]

login_error = False

try:
    if udemy.settings["stay_logged_in"]["auto"]:
        udemy.fetch_cookies()

    elif udemy.settings["stay_logged_in"]["manual"]:
        saved_cookies = udemy.settings.get("cookies") or {}
        if not saved_cookies:
            raise LoginException("No Saved Cookies Found")
        if "access_token" in saved_cookies and not saved_cookies.get("client_id"):
            raise LoginException("Saved cookies are missing 'client_id'")
        udemy.set_cookies(saved_cookies)
    else:
        raise LoginException("No Saved Login Found")
    udemy.get_session_info()
except LoginException:
    login_error = True
# if (
#     not udemy.settings["stay_logged_in"]["auto"]
#     and not udemy.settings["stay_logged_in"]["manual"]
# ) or login_error:
if login_error:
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

    def _run_login_worker(mode: str, stay_logged_in: bool, cookie_raw: str = "", client_id_val: str = ""):
        try:
            if mode == "auto":
                udemy.fetch_cookies()
                udemy.get_session_info()
                udemy.settings["stay_logged_in"]["auto"] = stay_logged_in
            else:
                parsed_cookies = Udemy.parse_cookies_input(cookie_raw)
                if client_id_val:
                    parsed_cookies["client_id"] = client_id_val
                if "access_token" in parsed_cookies and not parsed_cookies.get(
                    "client_id"
                ):
                    raise LoginException(
                        "Missing 'client_id' cookie (required by Udemy for checkout). "
                        "Paste your client_id in the second field, or paste a full Cookie header / JSON export."
                    )
                udemy.set_cookies(parsed_cookies)
                udemy.get_session_info()
                udemy.settings["stay_logged_in"]["manual"] = stay_logged_in
                if stay_logged_in:
                    udemy.settings["cookies"] = {
                        k: v
                        for k, v in udemy.cookie_dict.items()
                        if k
                        in (
                            "access_token",
                            "client_id",
                            "csrftoken",
                            "dj_session_id",
                        )
                    } or dict(udemy.cookie_dict)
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
                _set_login_busy(True, "Fetching browser cookies & loading enrolled courses...")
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
                    break
                _set_login_busy(False, "")
                if status == "login_error":
                    logger.error(f"Login failed ({mode}): {detail}")
                    popup_title = (
                        "Browser Cookie Login Failed" if mode == "auto" else "Login Error"
                    )
                    sg.popup_error(detail, title=popup_title)
                else:
                    logger.error(f"Unknown error in {mode} login:\n{detail}")
                    sg.popup_scrolled(detail, title=f"Unknown Error {VERSION}")
    except KeyboardInterrupt:
        login_window.close()
        sys.exit()

checkbox_lo = [
    [
        sg.Button("Select All", key="sites_select_all", **TOGGLE_BTN),
        sg.Button("Deselect All", key="sites_deselect_all", **TOGGLE_BTN),
    ]
]
for key in scraper_dict:
    checkbox_lo.append(
        [
            sg.Checkbox(
                key,
                key=key,
                default=udemy.settings["sites"].get(key, True),
                size=(18, 1),
            )
        ]
    )

categories_lo = [
    [
        sg.Button("Select All", key="categories_select_all", **TOGGLE_BTN),
        sg.Button("Deselect All", key="categories_deselect_all", **TOGGLE_BTN),
    ]
]
categories_k = list(udemy.settings["categories"].keys())
categories_v = list(udemy.settings["categories"].values())
for index, _ in enumerate(udemy.settings["categories"]):
    if index % 3 == 0:
        try:
            categories_lo.append(
                [
                    sg.Checkbox(
                        categories_k[index],
                        default=categories_v[index],
                        key=categories_k[index],
                        size=(18, 1),
                    ),
                    sg.Checkbox(
                        categories_k[index + 1],
                        default=categories_v[index + 1],
                        key=categories_k[index + 1],
                        size=(18, 1),
                    ),
                    sg.Checkbox(
                        categories_k[index + 2],
                        default=categories_v[index + 2],
                        key=categories_k[index + 2],
                        size=(18, 1),
                    ),
                ]
            )
        except IndexError:
            categories_lo.append(
                [
                    sg.Checkbox(
                        categories_k[index],
                        default=categories_v[index],
                        key=categories_k[index],
                        size=(18, 1),
                    )
                ]
            )

languages_lo = [
    [
        sg.Button("Select All", key="languages_select_all", **TOGGLE_BTN),
        sg.Button("Deselect All", key="languages_deselect_all", **TOGGLE_BTN),
    ]
]
languages_k = list(udemy.settings["languages"].keys())
languages_v = list(udemy.settings["languages"].values())
for index, _ in enumerate(udemy.settings["languages"]):
    if index % 3 == 0:
        try:
            languages_lo.append(
                [
                    sg.Checkbox(
                        languages_k[index],
                        default=languages_v[index],
                        key=languages_k[index],
                        size=(10, 1),
                    ),
                    sg.Checkbox(
                        languages_k[index + 1],
                        default=languages_v[index + 1],
                        key=languages_k[index + 1],
                        size=(10, 1),
                    ),
                    sg.Checkbox(
                        languages_k[index + 2],
                        default=languages_v[index + 2],
                        key=languages_k[index + 2],
                        size=(10, 1),
                    ),
                ]
            )

        except IndexError:
            languages_lo.append(
                [
                    sg.Checkbox(
                        languages_k[index],
                        default=languages_v[index],
                        key=languages_k[index],
                        size=(10, 1),
                    ),
                    sg.Checkbox(
                        languages_k[index + 1],
                        default=languages_v[index + 1],
                        key=languages_k[index + 1],
                        size=(10, 1),
                    ),
                ]
            )

main_tab = [
    [
        sg.Frame(
            "Websites",
            checkbox_lo,
            key="fcb",
            expand_y=True,
            **FRAME_STYLE,
        ),
        sg.Frame(
            "Languages",
            languages_lo,
            key="fl",
            expand_x=True,
            expand_y=True,
            **FRAME_STYLE,
        ),
    ],
    [
        sg.Frame(
            "Categories",
            categories_lo,
            key="fc",
            expand_x=True,
            **FRAME_STYLE,
        )
    ],
]

instructor_ex_lo = [
    [
        sg.Multiline(
            default_text=udemy.instructor_exclude,
            key="instructor_exclude",
            size=(22, 10),
        )
    ],
    [
        sg.Text(
            "One instructor username per line",
            font=FONT_SMALL,
            text_color=PALETTE["muted"],
        )
    ],
]
title_ex_lo = [
    [
        sg.Multiline(
            default_text=udemy.title_exclude, key="title_exclude", size=(26, 10)
        )
    ],
    [
        sg.Text(
            "One keyword per line (case-insensitive)",
            font=FONT_SMALL,
            text_color=PALETTE["muted"],
        )
    ],
]

rating_lo = [
    [
        sg.Spin(
            [i * 0.5 for i in range(11)],
            initial_value=udemy.settings["min_rating"],
            key="min_rating",
            size=(6, 1),
        ),
        sg.Text("0.0 - 5.0", font=FONT_SMALL, text_color=PALETTE["muted"]),
    ]
]

courses_last_updated_lo = [
    [
        sg.Text("Past", font=FONT_SMALL, text_color=PALETTE["muted"]),
        sg.Spin(
            list(range(1, 48)),
            initial_value=udemy.settings["course_update_threshold_months"],
            key="course_update_threshold_months",
            size=(6, 1),
        ),
        sg.Text("month(s)", font=FONT_SMALL, text_color=PALETTE["muted"]),
    ]
]

request_delay_lo = [
    [
        sg.Spin(
            [i * 0.5 for i in range(21)],
            initial_value=udemy.settings.get("request_delay", 1.5),
            key="request_delay",
            size=(6, 1),
        ),
        sg.Text("sec (+/-25% jitter)", font=FONT_SMALL, text_color=PALETTE["muted"]),
    ]
]


advanced_tab = [
    [
        sg.Frame(
            "Exclude Instructors",
            instructor_ex_lo,
            expand_x=True,
            **FRAME_STYLE,
        ),
        sg.Frame(
            "Exclude Title Keywords",
            title_ex_lo,
            expand_x=True,
            **FRAME_STYLE,
        ),
    ],
    [
        sg.Frame(
            "Minimum Rating",
            rating_lo,
            key="f_min_rating",
            expand_x=True,
            **FRAME_STYLE,
        ),
        sg.Frame(
            "Course Last Updated",
            courses_last_updated_lo,
            key="f_course_last_updated",
            expand_x=True,
            **FRAME_STYLE,
        ),
    ],
    [
        sg.Frame(
            "Request Delay (Anti-Ban)",
            request_delay_lo,
            key="f_request_delay",
            expand_x=True,
            **FRAME_STYLE,
        ),
    ],
    [
        sg.Checkbox(
            "Save enrolled courses to .txt",
            key="save_txt",
            default=udemy.settings["save_txt"],
        )
    ],
    [
        sg.Checkbox(
            "Enroll in discounted courses only (skip free)",
            key="discounted_only",
            default=udemy.settings["discounted_only"],
        )
    ],
]


scrape_col = []
for key in udemy.settings["sites"]:
    scrape_col.append(
        [
            sg.pin(
                sg.Column(
                    [
                        [
                            sg.Text(key, size=(16, 1)),
                            sg.ProgressBar(
                                3,
                                orientation="h",
                                key=f"p{key}",
                                bar_color=(PALETTE["accent"], PALETTE["surface"]),
                                border_width=0,
                                size=(26, 16),
                            ),
                            sg.Image(data=check_mark, visible=False, key=f"i{key}"),
                        ]
                    ],
                    key=f"pcol{key}",
                    visible=False,
                )
            )
        ]
    )

output_col = [
    [sg.Text("Output", font=FONT_SECTION, text_color=PALETTE["accent"])],
    [sg.Multiline(size=(69, 12), key="out", autoscroll=False, disabled=True)],
]

done_col = [
    [sg.Text("Enrollment Summary", font=FONT_TITLE, text_color=PALETTE["accent"])],
    [
        sg.Text(
            "Successfully Enrolled:             ",
            key="se_c",
            text_color=PALETTE["success"],
            font=FONT_BOLD,
        )
    ],
    [
        sg.Text(
            "Amount Saved:                                   ",
            key="as_c",
            text_color="#34D399",
            font=FONT_BOLD,
        )
    ],
    [sg.Text("Already Enrolled:              ", key="ae_c", text_color=PALETTE["accent"])],
    [sg.Text("Expired Courses:           ", key="e_c", text_color=PALETTE["danger"])],
    [sg.Text("Excluded Courses:          ", key="ex_c", text_color=PALETTE["warning"])],
]

current_course_panel = [
    [
        sg.Text(
            "Current Course",
            font=FONT_SECTION,
            key="course_progress",
            text_color=PALETTE["accent"],
        )
    ],
    [
        sg.Text("Title:", text_color=PALETTE["muted"], size=(6, 1)),
        sg.Text("", size=(60, 1), key="current_course_title", text_color=PALETTE["text"]),
    ],
    [
        sg.Text("URL:", text_color=PALETTE["muted"], size=(6, 1)),
        sg.Multiline(
            "",
            size=(60, 2),
            key="current_course_url",
            text_color=PALETTE["accent"],
            background_color=PALETTE["bg"],
            no_scrollbar=True,
            disabled=True,
            autoscroll=False,
            border_width=0,
        ),
    ],
]


stats_panel = [
    [sg.Text("Enrollment Stats", font=FONT_SECTION, text_color=PALETTE["accent"])],
    [
        sg.Text("Successfully Enrolled:", text_color=PALETTE["muted"], size=(18, 1)),
        sg.Text("0", key="stat_enrolled", text_color=PALETTE["success"], font=FONT_BOLD, size=(8, 1)),
        sg.Text("Already Enrolled:", text_color=PALETTE["muted"], size=(15, 1)),
        sg.Text("0", key="stat_already", text_color=PALETTE["accent"], font=FONT_BOLD, size=(8, 1)),
        sg.Text("Expired Courses:", text_color=PALETTE["muted"], size=(15, 1)),
        sg.Text("0", key="stat_expired", text_color=PALETTE["danger"], font=FONT_BOLD, size=(8, 1)),
    ],
    [
        sg.Text("Amount Saved:", text_color=PALETTE["muted"], size=(18, 1)),
        sg.Text(
            f"0 {udemy.currency.upper()}",
            key="stat_amount_saved",
            text_color="#34D399",
            font=FONT_BOLD,
            size=(14, 1),
        ),
        sg.Text("Excluded Courses:", text_color=PALETTE["muted"], size=(15, 1)),
        sg.Text("0", key="stat_excluded", text_color=PALETTE["warning"], font=FONT_BOLD, size=(8, 1)),
        sg.Text("Pending Batch:", text_color=PALETTE["muted"], size=(15, 1)),
        sg.Text("0/5", key="stat_ready_enroll", text_color=PALETTE["warning"], font=FONT_BOLD, size=(8, 1)),
    ],
]


enrollment_panel = [
    [sg.Column(stats_panel, key="stats_panel", visible=False)],
    [sg.Column(current_course_panel, key="current_course_panel", visible=False)],
]

main_col = [
    [
        sg.TabGroup(
            [[sg.Tab("Filters", main_tab), sg.Tab("Advanced", advanced_tab)]],
            border_width=1,
            tab_background_color=PALETTE["surface"],
            selected_background_color=PALETTE["primary"],
            selected_title_color="#FFFFFF",
            title_color=PALETTE["muted"],
            font=FONT_BOLD,
            expand_x=True,
        )
    ],
    [
        sg.Push(),
        sg.Button(
            "Start Enrolling",
            key="Start",
            size=(18, 1),
            tooltip="Once started will run until completed",
            **PRIMARY_BTN,
        ),
        sg.Push(),
    ],
]

if (
    udemy.settings["stay_logged_in"]["auto"]
    or udemy.settings["stay_logged_in"]["manual"]
):
    logout_btn_lo = sg.Button("Logout", key="Logout", size=(9, 1), **DANGER_BTN)
else:
    logout_btn_lo = sg.Button(
        "Logout", key="Logout", size=(9, 1), visible=False, **DANGER_BTN
    )

main_lo = [
    [
        sg.Menu(
            menu,
            key="mn",
        )
    ],
    [
        sg.Text(
            f"Signed in as {udemy.display_name}",
            key="user_t",
            font=FONT_BOLD,
            text_color=PALETTE["text"],
        ),
        sg.Push(),
        logout_btn_lo,
    ],
    [
        sg.pin(sg.Column(main_col, key="main_col", expand_x=True)),
        sg.pin(sg.Column(output_col, key="output_col", visible=False)),
        sg.pin(sg.Column(scrape_col, key="scrape_col", visible=False)),
        sg.pin(sg.Column(done_col, key="done_col", visible=False)),
        sg.pin(sg.Column(enrollment_panel, key="enrollment_panel", visible=False)),
    ],
    [
        sg.Button("Exit", key="Exit", size=(9, 1), **DANGER_BTN),
        sg.Text(
            f"DUCE {VERSION}",
            font=FONT_SMALL,
            text_color=PALETTE["muted"],
            justification="right",
            expand_x=True,
        ),
    ],
]


main_window = sg.Window(
    main_title,
    main_lo,
    finalize=True,
)
apply_pointer_cursors(main_window)
main_window.bring_to_front()
logger.info("Main window opened")
threading.Thread(target=update_enrolled_courses, daemon=True).start()
try:
    while True:
        event, values = main_window.read(timeout=200)
        if event == sg.TIMEOUT_EVENT:
            continue

        logger.info(f"Main window event: {event}")
        if event == "Dummy":
            logger.debug(f"Dummy event values: {values}")

        if event in (None, "Exit"):
            break

        elif event == "Logout":
            (
                udemy.settings["stay_logged_in"]["auto"],
                udemy.settings["stay_logged_in"]["manual"],
            ) = (
                False,
                False,
            )
            udemy.settings["cookies"] = {}
            udemy.save_settings()
            break

        elif event == "Refresh Enrolled Cache":

            def _refresh_cache():
                try:
                    udemy.get_enrolled_courses(force_refresh=True)
                    new_menu = [
                        [
                            "Help",
                            [
                                "Refresh Enrolled Cache",
                                "---",
                                "Support",
                                "Github",
                                "Discord",
                            ],
                        ],
                        [f"Total Courses: {len(udemy.enrolled_courses)}"],
                    ]
                    main_window.write_event_value("Update-Menu", new_menu)
                except Exception:
                    e = traceback.format_exc()
                    logger.exception("Error refreshing enrolled courses cache")
                    main_window.write_event_value(
                        "Error", f"{e}|:|Cache Refresh Error {VERSION}"
                    )

            threading.Thread(target=_refresh_cache, daemon=True).start()

        elif event == "Support":
            web(LINKS["support"])

        elif event == "Github":
            web(LINKS["github"])

        elif event == "Discord":
            web(LINKS["discord"])

        elif event in (
            "sites_select_all",
            "sites_deselect_all",
            "languages_select_all",
            "languages_deselect_all",
            "categories_select_all",
            "categories_deselect_all",
        ):
            target_map = {
                "sites": list(scraper_dict.keys()),
                "languages": languages_k,
                "categories": categories_k,
            }
            group, action = event.split("_", 1)
            checked = action == "select_all"
            for item_key in target_map[group]:
                main_window[item_key].update(value=checked)

        elif event == "Start" and main_window["main_col"].visible:

            for setting in ["languages", "categories", "sites"]:
                for key in udemy.settings[setting]:
                    if key in values:
                        udemy.settings[setting][key] = values[key]

            udemy.settings["instructor_exclude"] = str(values["instructor_exclude"]).split()
            udemy.settings["title_exclude"] = list(
                filter(None, values["title_exclude"].split("\n"))
            )
            udemy.settings["min_rating"] = float(values["min_rating"])
            udemy.settings["course_update_threshold_months"] = int(
                values["course_update_threshold_months"]
            )
            udemy.settings["request_delay"] = max(0.0, float(values["request_delay"]))
            udemy.request_delay = udemy.settings["request_delay"]
            udemy.settings["save_txt"] = values["save_txt"]
            udemy.settings["discounted_only"] = values["discounted_only"]
            udemy.save_settings()

            user_dumb = udemy.is_user_dumb()
            if user_dumb:
                sg.popup_auto_close(
                    "What do you even expect to happen!",
                    auto_close_duration=5,
                    no_titlebar=True,
                )
                continue
            scraper = Scraper(udemy.sites)
            udemy.window = main_window
            threading.Thread(target=scrape, daemon=True).start()

        elif event == "Error":
            msg = values["Error"].split("|:|")
            error_text = msg[0]
            title = msg[1]

            logger.exception(f"GUI Error Popup: {title} - {error_text}")

            sg.popup_scrolled(error_text, title=title)
        elif event == "Update-Menu":
            menu = values["Update-Menu"]
            main_window["mn"].update(menu)
except KeyboardInterrupt:
    pass
main_window.close()
