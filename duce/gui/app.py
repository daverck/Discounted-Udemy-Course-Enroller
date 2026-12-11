import threading
import time
import traceback
from webbrowser import open as web

import FreeSimpleGUI as sg

from duce import LINKS, VERSION, Scraper, Udemy, logger, scraper_dict
from duce.gui.login import run_login_window, try_auto_login
from duce.gui.theme import (
    DANGER_BTN,
    FONT_BOLD,
    FONT_SECTION,
    FONT_SMALL,
    FONT_TITLE,
    FRAME_STYLE,
    PALETTE,
    PRIMARY_BTN,
    TOGGLE_BTN,
    apply_pointer_cursors,
    init_theme,
)
from images import check_mark


def _build_main_menu(enrolled_count: int) -> list:
    return [
        ["Help", ["Refresh Enrolled Cache", "---", "Support", "Github", "Discord"]],
        [f"Total Courses: {enrolled_count}"],
    ]


def _chunk_checkboxes(
    keys: list[str], values: list[bool], width: int, cols: int = 3
) -> list[list]:
    rows = []
    for index in range(0, len(keys), cols):
        row = [
            sg.Checkbox(
                keys[i],
                default=values[i],
                key=keys[i],
                size=(width, 1),
            )
            for i in range(index, min(index + cols, len(keys)))
        ]
        rows.append(row)
    return rows


def run_main_window(udemy: Udemy, main_title: str, menu: list) -> None:
    """Build and run the main DUCE enrollment GUI window."""
    checkbox_lo = [
        [
            sg.Button("Select All", key="sites_select_all", **TOGGLE_BTN),
            sg.Button("Deselect All", key="sites_deselect_all", **TOGGLE_BTN),
        ],
        *[
            [
                sg.Checkbox(
                    key,
                    key=key,
                    default=udemy.settings["sites"].get(key, True),
                    size=(18, 1),
                )
            ]
            for key in scraper_dict
        ],
    ]

    categories_k = list(udemy.settings["categories"].keys())
    categories_v = list(udemy.settings["categories"].values())
    categories_lo = [
        [
            sg.Button("Select All", key="categories_select_all", **TOGGLE_BTN),
            sg.Button("Deselect All", key="categories_deselect_all", **TOGGLE_BTN),
        ],
        *_chunk_checkboxes(categories_k, categories_v, width=18),
    ]

    languages_k = list(udemy.settings["languages"].keys())
    languages_v = list(udemy.settings["languages"].values())
    languages_lo = [
        [
            sg.Button("Select All", key="languages_select_all", **TOGGLE_BTN),
            sg.Button("Deselect All", key="languages_deselect_all", **TOGGLE_BTN),
        ],
        *_chunk_checkboxes(languages_k, languages_v, width=10),
    ]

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
            sg.Text(
                "sec (+/-25% jitter)", font=FONT_SMALL, text_color=PALETTE["muted"]
            ),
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

    scrape_col = [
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
        for key in udemy.settings["sites"]
    ]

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
        [
            sg.Text(
                "Already Enrolled:              ",
                key="ae_c",
                text_color=PALETTE["accent"],
            )
        ],
        [
            sg.Text(
                "Expired Courses:           ",
                key="e_c",
                text_color=PALETTE["danger"],
            )
        ],
        [
            sg.Text(
                "Excluded Courses:          ",
                key="ex_c",
                text_color=PALETTE["warning"],
            )
        ],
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
            sg.Text(
                "", size=(60, 1), key="current_course_title", text_color=PALETTE["text"]
            ),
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
            sg.Text(
                "0",
                key="stat_enrolled",
                text_color=PALETTE["success"],
                font=FONT_BOLD,
                size=(8, 1),
            ),
            sg.Text("Already Enrolled:", text_color=PALETTE["muted"], size=(15, 1)),
            sg.Text(
                "0",
                key="stat_already",
                text_color=PALETTE["accent"],
                font=FONT_BOLD,
                size=(8, 1),
            ),
            sg.Text("Expired Courses:", text_color=PALETTE["muted"], size=(15, 1)),
            sg.Text(
                "0",
                key="stat_expired",
                text_color=PALETTE["danger"],
                font=FONT_BOLD,
                size=(8, 1),
            ),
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
            sg.Text(
                "0",
                key="stat_excluded",
                text_color=PALETTE["warning"],
                font=FONT_BOLD,
                size=(8, 1),
            ),
            sg.Text("Pending Batch:", text_color=PALETTE["muted"], size=(15, 1)),
            sg.Text(
                "0/5",
                key="stat_ready_enroll",
                text_color=PALETTE["warning"],
                font=FONT_BOLD,
                size=(8, 1),
            ),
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

    show_logout = (
        udemy.settings["stay_logged_in"]["auto"]
        or udemy.settings["stay_logged_in"]["manual"]
    )
    logout_btn_lo = sg.Button(
        "Logout", key="Logout", size=(9, 1), visible=show_logout, **DANGER_BTN
    )

    main_lo = [
        [sg.Menu(menu, key="mn")],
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

    main_window = sg.Window(main_title, main_lo, finalize=True)
    apply_pointer_cursors(main_window)
    main_window.bring_to_front()
    logger.info("Main window opened")

    def _update_enrolled_courses_menu():
        while True:
            logger.debug(f"Enrolled courses count: {len(udemy.enrolled_courses)}")
            main_window.write_event_value(
                "Update-Menu", _build_main_menu(len(udemy.enrolled_courses))
            )
            time.sleep(10)

    def _run_scrape_and_enroll(active_scraper: Scraper):
        def _scrape_site(site: str):
            logger.info(f"Launching scraping thread for site: {site}")
            main_window[f"i{site}"].update(visible=False)
            main_window[f"p{site}"].update(0, visible=True)
            try:
                active_scraper.scrape_site(
                    site,
                    on_start=lambda total: main_window[f"p{site}"].update(0, max=total),
                    on_progress=lambda current, total: main_window[f"p{site}"].update(
                        current + 1, max=total
                    ),
                )
            except Exception as exc:
                code_name = scraper_dict[site]
                error_message = (
                    getattr(active_scraper, f"{code_name}_error", "") or str(exc)
                )
                logger.exception(f"Error in {site}: {error_message}")
                main_window.write_event_value(
                    "Error", f"{error_message}|:|Unknown Error in: {site} {VERSION}"
                )
            finally:
                main_window[f"p{site}"].update(0, visible=False)
                main_window[f"i{site}"].update(visible=True)

        try:
            for site in udemy.sites:
                main_window[f"pcol{site}"].update(visible=True)
            main_window["main_col"].update(visible=False)
            main_window["scrape_col"].update(visible=True)
            udemy.scraped_data = active_scraper.get_scraped_courses(_scrape_site)
            main_window["scrape_col"].update(visible=False)

            main_window["enrollment_panel"].update(visible=True)
            main_window["stats_panel"].update(visible=True)
            main_window["current_course_panel"].update(visible=True)

            total_courses = len(udemy.scraped_data)

            def _update_progress():
                if hasattr(udemy, "course") and udemy.course:
                    main_window["current_course_title"].update(value=udemy.course.title)
                    main_window["current_course_url"].update(value=udemy.course.url)
                    main_window["course_progress"].update(
                        value=f"Current Course ({udemy.total_courses_processed} / {total_courses})"
                    )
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

            udemy.update_progress = _update_progress
            udemy.total_courses_processed = 0
            udemy.start_new_enroll()

            main_window["enrollment_panel"].update(visible=False)
            main_window["done_col"].update(visible=True)
            main_window["se_c"].update(
                value=f"Successfully Enrolled: {udemy.successfully_enrolled_c}"
            )
            main_window["as_c"].update(
                value=f"Amount Saved: {round(udemy.amount_saved_c, 2)} {udemy.currency.upper()}"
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

    threading.Thread(target=_update_enrolled_courses_menu, daemon=True).start()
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
                ) = (False, False)
                udemy.settings["cookies"] = {}
                udemy.save_settings()
                break

            elif event == "Refresh Enrolled Cache":

                def _refresh_cache():
                    try:
                        udemy.get_enrolled_courses(force_refresh=True)
                        main_window.write_event_value(
                            "Update-Menu",
                            _build_main_menu(len(udemy.enrolled_courses)),
                        )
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

                udemy.settings["instructor_exclude"] = str(
                    values["instructor_exclude"]
                ).split()
                udemy.settings["title_exclude"] = list(
                    filter(None, values["title_exclude"].split("\n"))
                )
                udemy.settings["min_rating"] = float(values["min_rating"])
                udemy.settings["course_update_threshold_months"] = int(
                    values["course_update_threshold_months"]
                )
                udemy.settings["request_delay"] = max(
                    0.0, float(values["request_delay"])
                )
                udemy.request_delay = udemy.settings["request_delay"]
                udemy.settings["save_txt"] = values["save_txt"]
                udemy.settings["discounted_only"] = values["discounted_only"]
                udemy.save_settings()

                if udemy.is_user_dumb():
                    sg.popup_auto_close(
                        "What do you even expect to happen!",
                        auto_close_duration=5,
                        no_titlebar=True,
                    )
                    continue

                active_scraper = Scraper(udemy.sites)
                udemy.window = main_window
                threading.Thread(
                    target=_run_scrape_and_enroll,
                    args=(active_scraper,),
                    daemon=True,
                ).start()

            elif event == "Error":
                msg = values["Error"].split("|:|")
                error_text, title = msg[0], msg[1]
                logger.exception(f"GUI Error Popup: {title} - {error_text}")
                sg.popup_scrolled(error_text, title=title)

            elif event == "Update-Menu":
                menu = values["Update-Menu"]
                main_window["mn"].update(menu)
    except KeyboardInterrupt:
        pass
    main_window.close()


def main() -> None:
    """Entry point for the DUCE desktop GUI."""
    init_theme()
    udemy = Udemy("gui")
    logger.info("Starting GUI application")
    udemy.load_settings()
    login_title, main_title = udemy.check_for_update()
    menu = [["Help", ["Support", "Github", "Discord"]]]

    if not try_auto_login(udemy):
        run_login_window(udemy, login_title, menu)

    run_main_window(udemy, main_title, menu)
