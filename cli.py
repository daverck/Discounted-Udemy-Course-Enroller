import argparse
import os
import sys
import threading
import time
import traceback
from datetime import datetime

from rich import box
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from base import (
    VERSION,
    LoginException,
    RateLimitException,
    Scraper,
    Udemy,
    logger,
    scraper_dict,
)

console = Console()


def handle_error(error_message, error=None, exit_program=True):
    logger.error(f"ERROR: {error_message}")
    """
    Handle errors consistently throughout the application.

    Args:
        error_message: User-friendly error message
        error: The exception object (optional)
        exit_program: Whether to exit the program after displaying the error (default: True)
    """
    console.print(
        f"\n[bold white on red] ERROR [/bold white on red] [bold red]{error_message}[/bold red]"
    )

    if error:
        error_details = str(error)
        trace = traceback.format_exc()
        console.print(f"[red]Details: {error_details}[/red]")
        console.print("[yellow]Full traceback:[/yellow]")
        console.print(Panel(trace, border_style="red"))

        logger.exception(f"{error_message} - Details: {error_details}")

    if exit_program:
        sys.exit(1)


def create_layout() -> Layout:
    """Create the application layout."""
    layout = Layout(name="root")

    layout.split(
        Layout(name="header", size=3),
        Layout(name="main", ratio=1),
        Layout(name="footer", size=3),
    )

    layout["main"].split(
        Layout(name="stats", size=10),
        Layout(name="course_info", size=14),
    )

    return layout


def create_header() -> Panel:
    """Create the header panel."""
    return Panel(
        f"[bold blue]Discounted Udemy Course Enroller[/bold blue] [cyan]{VERSION}[/cyan] | Logged in as: [bold green]{udemy.display_name}[/bold green] | [yellow]{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/yellow]",
        style="white on blue",
    )


def create_footer() -> Panel:
    """Create the footer panel."""

    return Panel(
        "Made with [bold magenta]:heart:[/bold magenta]  by techtanic",
        style="white on dark_blue",
        border_style="bright_blue",
        padding=(0, 2),
    )


def create_stats_panel(udemy: Udemy) -> Panel:
    """Create the statistics panel similar to the GUI version."""

    row1 = Table.grid(padding=3)
    row1.add_column(style="cyan", justify="right", width=22)
    row1.add_column(style="white", justify="left", width=15)
    row1.add_column(style="cyan", justify="right", width=18)
    row1.add_column(style="white", justify="left", width=12)
    row1.add_column(style="cyan", justify="right", width=18)
    row1.add_column(style="white", justify="left", width=12)

    row1.add_row(
        "Successfully Enrolled:",
        f"[green]{udemy.successfully_enrolled_c}[/green]",
        "Already Enrolled:",
        f"[cyan]{udemy.already_enrolled_c}[/cyan]",
        "Expired Courses:",
        f"[red]{udemy.expired_c}[/red]",
    )

    row2 = Table.grid(padding=3)
    row2.add_column(style="cyan", justify="right", width=22)
    row2.add_column(style="white", justify="left", width=15)
    row2.add_column(style="cyan", justify="right", width=18)
    row2.add_column(style="white", justify="left", width=12)
    row2.add_column(style="cyan", justify="right", width=18)
    row2.add_column(style="white", justify="left", width=12)

    row2.add_row(
        "Amount Saved:",
        f"[green]{round(udemy.amount_saved_c, 2)} {udemy.currency.upper()}[/green]",
        "Excluded Courses:",
        f"[yellow]{udemy.excluded_c}[/yellow]",
        "Pending Enrollment:",
        f"[orange1]{len(getattr(udemy, 'valid_courses', []))}/{getattr(udemy, 'checkout_batch_size', 5)}[/orange1]",
    )

    grid = Table.grid(padding=2)
    grid.add_row(row1)
    grid.add_row(row2)

    return Panel(
        grid,
        title="[bold yellow]Enrollment Stats[/bold yellow]",
        border_style="cyan",
        padding=(2, 2),
    )


def create_course_panel(udemy: Udemy, total_courses: int) -> Panel:
    """Create the current course information panel."""
    if hasattr(udemy, "course") and udemy.course:
        title = udemy.course.title
        url = udemy.course.url
        progress = f"Course {udemy.total_courses_processed} / {total_courses}"
    else:
        title = "No course currently processing"
        url = "N/A"
        progress = "Waiting..."

    table = Table(box=None, show_header=False, show_edge=False, padding=(1, 3))
    table.add_column("", style="cyan", justify="right", width=10)
    table.add_column("", style="white", justify="left")

    table.add_row("Title:", Text(title, style="white", overflow="fold"))
    table.add_row("URL:", Text(url, style="bright_blue", overflow="fold"))
    table.add_row("Progress:", Text(progress, style="yellow"))

    return Panel(
        table,
        title="[bold yellow]Current Course[/bold yellow]",
        border_style="cyan",
        padding=(1, 2),
    )


def create_scraping_thread(site: str):

    code_name = scraper_dict[site]
    task_id = udemy.progress.add_task(site, total=100)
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
            raise Exception(getattr(scraper, f"{code_name}_error") or f"Error in: {site}")

        total_length = getattr(scraper, f"{code_name}_length")
        if total_length > 0:
            udemy.progress.update(task_id, total=total_length)

        while not getattr(scraper, f"{code_name}_done") and not getattr(
            scraper, f"{code_name}_error"
        ):
            current = getattr(scraper, f"{code_name}_progress")
            total_length = getattr(scraper, f"{code_name}_length")
            if total_length > 0:
                udemy.progress.update(
                    task_id,
                    completed=current,
                    total=total_length,
                )
            time.sleep(0.1)

        if getattr(scraper, f"{code_name}_error"):
            raise Exception(getattr(scraper, f"{code_name}_error"))

        final_length = getattr(scraper, f"{code_name}_length")
        if final_length > 0:
            udemy.progress.update(task_id, completed=final_length, total=final_length)
        else:
            udemy.progress.update(task_id, completed=1, total=1)
        logger.debug(
            f"Courses Found {code_name}: {len(getattr(scraper, f'{code_name}_data'))}"
        )
    except Exception as e:
        error = getattr(scraper, f"{code_name}_error", None) or str(e) or traceback.format_exc()
        logger.warning(f"Scraper failed for {site} (skipped): {error}")
        udemy.progress.update(
            task_id,
            description=f"[red]{site} (failed)[/red]",
            completed=0,
        )
        udemy.progress.stop_task(task_id)
        if hasattr(udemy, "failed_scrapers"):
            udemy.failed_scrapers.append(site)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Discounted Udemy Course Enroller (CLI)"
    )
    parser.add_argument(
        "--max-enroll",
        type=int,
        default=None,
        help="Stop after enrolling in N new courses (already enrolled, excluded, and expired courses do not count).",
    )
    parser.add_argument(
        "--refresh-enrolled",
        action="store_true",
        help="Bypass the 24h local enrolled-courses cache and fetch the full list from Udemy.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help="Base delay in seconds (+/-25%% random jitter) between Udemy course checks (default: 1.5, 0 to disable).",
    )
    args = parser.parse_args()
    if args.max_enroll is not None and args.max_enroll <= 0:
        parser.error("--max-enroll must be a positive integer")
    if args.delay is not None and args.delay < 0:
        parser.error("--delay must be >= 0")
    return args


if __name__ == "__main__":
    args = parse_args()
    try:
        logger.info("Starting CLI application")
        udemy = Udemy("cli")
        udemy.load_settings()
        if args.delay is not None:
            udemy.request_delay = args.delay
        login_title, main_title = udemy.check_for_update()

        console.print(
            Panel.fit(
                f"[bold blue]Discounted Udemy Course Enroller[/bold blue] [cyan]{VERSION}[/cyan]",
                title="Welcome",
                border_style="cyan",
            )
        )

        if login_title.__contains__("Update"):
            console.print(f"[bold yellow]{login_title}[/bold yellow]")

        login_successful = False
        tried_env_cookies = False
        while not login_successful:
            try:
                login_method = ""
                env_cookies = (
                    os.environ.get("UDEMY_COOKIES")
                    or os.environ.get("UDEMY_ACCESS_TOKEN")
                )
                saved_cookies = udemy.settings.get("cookies") or {}

                if udemy.settings["use_browser_cookies"]:
                    login_method = "Browser Cookies"
                    with console.status(
                        "[cyan]Trying to login using browser cookies...[/cyan]"
                    ):
                        udemy.fetch_cookies()
                elif env_cookies and not tried_env_cookies:
                    login_method = "Environment Cookies"
                    tried_env_cookies = True
                    parsed_env = Udemy.parse_cookies_input(env_cookies)
                    if (
                        "client_id" not in parsed_env
                        and os.environ.get("UDEMY_CLIENT_ID")
                    ):
                        parsed_env["client_id"] = os.environ["UDEMY_CLIENT_ID"].strip()
                    udemy.set_cookies(parsed_env)
                elif saved_cookies:
                    login_method = "Saved Cookies"
                    if (
                        "access_token" in saved_cookies
                        and not saved_cookies.get("client_id")
                    ):
                        console.print(
                            "[yellow]Your saved cookies are missing 'client_id' (required by Udemy for checkout).[/yellow]"
                        )
                        cid = console.input(
                            "[cyan]Paste your Udemy client_id cookie value (DevTools -> Application -> Cookies): [/cyan]"
                        ).strip()
                        if cid:
                            saved_cookies = dict(saved_cookies)
                            saved_cookies["client_id"] = cid
                    udemy.set_cookies(saved_cookies)
                else:
                    console.print(
                        Panel(
                            "[yellow]Udemy no longer supports email/password login.[/yellow]\n"
                            "Sign in to [bold]https://www.udemy.com[/bold] in your browser, then:\n"
                            "  • Paste your [bold cyan]access_token[/bold cyan] cookie (you'll also be asked for [bold cyan]client_id[/bold cyan], required for checkout)\n"
                            "  • Or paste a full [bold cyan]Cookie[/bold cyan] header, [bold cyan]Cookie-Editor JSON[/bold cyan], or path to [bold cyan]cookies.txt[/bold cyan]\n"
                            "  • Or type [bold cyan]browser[/bold cyan] (e.g. [dim]browser firefox[/dim]) to load from a local browser",
                            title="Cookie / Token Login",
                            border_style="cyan",
                        )
                    )
                    raw_input = console.input(
                        "[cyan]Paste access_token / cookies (or 'browser [name]'): [/cyan]"
                    ).strip()
                    if raw_input.lower() == "browser" or raw_input.lower().startswith(
                        "browser "
                    ):
                        login_method = "Browser Cookies"
                        parts = raw_input.split(None, 1)
                        browser_name = parts[1].strip() if len(parts) > 1 else None
                        with console.status(
                            "[cyan]Trying to login using browser cookies...[/cyan]"
                        ):
                            udemy.fetch_cookies(browser=browser_name)
                    else:
                        login_method = "Pasted Cookies"
                        parsed_cookies = Udemy.parse_cookies_input(raw_input)
                        if (
                            "access_token" in parsed_cookies
                            and not parsed_cookies.get("client_id")
                        ):
                            cid = console.input(
                                "[cyan]Paste your Udemy client_id cookie value (required for checkout): [/cyan]"
                            ).strip()
                            if cid:
                                parsed_cookies["client_id"] = cid
                        udemy.set_cookies(parsed_cookies)

                logger.info(f"Trying to login using {login_method}")
                console.print(f"[cyan]Trying to login using {login_method}...[/cyan]")

                with console.status("[cyan]Loading Enrolled Courses...[/cyan]"):
                    udemy.get_session_info(
                        force_refresh_enrolled=args.refresh_enrolled
                    )

                if login_method in ("Pasted Cookies", "Saved Cookies", "Environment Cookies"):
                    udemy.settings["cookies"] = {
                        k: v
                        for k, v in udemy.cookie_dict.items()
                        if k in ("access_token", "client_id", "csrftoken", "dj_session_id")
                    } or dict(udemy.cookie_dict)
                elif login_method == "Browser Cookies":
                    udemy.settings["use_browser_cookies"] = True
                login_successful = True
            except LoginException as e:
                logger.error(f"Login error ({login_method or 'Input'}): {e}")
                console.print(f"[bold red]Login failed:[/bold red] [red]{e}[/red]")
                if "Browser" in login_method:
                    udemy.settings["use_browser_cookies"] = False
                elif login_method == "Saved Cookies":
                    console.print(
                        "[yellow]Saved cookies expired or invalid. Please provide fresh cookies.[/yellow]"
                    )
                    udemy.settings["cookies"] = {}

        udemy.save_settings()
        console.print(f"[bold green]Logged in as {udemy.display_name}[/bold green]")
        logger.info("Logged in")

        user_dumb = udemy.is_user_dumb()
        if user_dumb:
            console.print("[bold red]What do you even expect to happen![/bold red]")
            console.print(
                "[yellow]You need to select at least one site, language, and category in the settings.[/yellow]"
            )
            console.input("\nPress Enter to exit...")
            sys.exit(0)

        scraper = Scraper(udemy.sites)

        console.print(
            "\n[bold cyan]Scraping courses from selected sites...[/bold cyan]"
        )
        logger.info("Scraping courses from selected sites")

        udemy.progress = Progress(
            SpinnerColumn(finished_text="🟢"),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            TextColumn("{task.percentage:.0f}%"),
            TimeRemainingColumn(elapsed_when_finished=True),
        )
        udemy.failed_scrapers = []
        with udemy.progress:
            udemy.scraped_data = scraper.get_scraped_courses(create_scraping_thread)
        if udemy.failed_scrapers:
            failed_list = ", ".join(udemy.failed_scrapers)
            console.print(
                f"[yellow]Warning: Skipped failed scraper(s): {failed_list} (see duce.log for details)[/yellow]"
            )
        total_courses = len(udemy.scraped_data)
        console.print(f"[green]Found {total_courses} courses to process[/green]")

        layout = create_layout()
        layout["header"].update(create_header())
        layout["footer"].update(create_footer())
        layout["main"]["course_info"].update(create_course_panel(udemy, total_courses))
        layout["main"]["stats"].update(create_stats_panel(udemy))

        udemy.total_courses_processed = 0
        udemy.total_courses = total_courses

        with Live(layout, screen=False, transient=True) as live:

            def update_progress():
                layout["main"]["course_info"].update(
                    create_course_panel(udemy, total_courses)
                )
                layout["main"]["stats"].update(create_stats_panel(udemy))
                live.update(layout)

            udemy.update_progress = update_progress

            try:
                udemy.start_new_enroll(max_enroll=args.max_enroll)
            except KeyboardInterrupt:
                console.print("[bold yellow]Process interrupted by user[/bold yellow]")
            except RateLimitException as e:
                logger.error(f"Rate limit reached: {e}")
                console.print(f"[bold yellow]Rate limited by Udemy:[/bold yellow] {e}")
            except Exception as e:
                handle_error(
                    "An unexpected error occurred", error=e, exit_program=False
                )
        console.print(
            Panel.fit("[bold blue]Enrollment Results[/bold blue]", border_style="cyan")
        )

        table = Table(box=box.ROUNDED)
        table.add_column("Stat", style="cyan")
        table.add_column("Value", style="yellow")

        table.add_row(
            "Successfully Enrolled", f"[green]{udemy.successfully_enrolled_c}[/green]"
        )
        table.add_row(
            "Amount Saved",
            f"[green]{round(udemy.amount_saved_c, 2)} {udemy.currency.upper()}[/green]",
        )
        table.add_row("Already Enrolled", f"[cyan]{udemy.already_enrolled_c}[/cyan]")
        table.add_row("Excluded Courses", f"[yellow]{udemy.excluded_c}[/yellow]")
        table.add_row("Expired Courses", f"[red]{udemy.expired_c}[/red]")

        console.print(table)

    except Exception as e:
        handle_error("A critical error occurred", error=e, exit_program=True)
