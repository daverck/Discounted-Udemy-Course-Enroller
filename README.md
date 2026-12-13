<p align="center">
    <img src="https://raw.githubusercontent.com/techtanic/Discounted-Udemy-Course-Enroller/refs/heads/master/extra/promo.gif">
    <br/>
    <img src="https://forthebadge.com/images/badges/made-with-python.svg">
    <br/>
    <a href="https://github.com/techtanic/Discounted-Udemy-Course-Enroller/graphs/commit-activity"><img alt="Maintenance" src="https://img.shields.io/badge/Maintained%3F-yes-green.svg?style=for-the-badge"></a>
    <a target="_blank" href="https://discord.gg/wFsfhJh4Rh"><img alt="Discord" src="https://img.shields.io/discord/703266580846346361.svg?label=Discord&logo=Discord&colorB=7289da&style=for-the-badge"></a>
    <br/>
    <a href="https://github.com/techtanic/Discounted-Udemy-Course-Enroller"><img src="https://cdn.discordapp.com/attachments/823472016999972884/841661124410736710/standard_13.gif"></a>
</p>

# Discounted Udemy Course Enroller

> Software to enroll in available Udemy Paid/Free courses having coupons automatically to your Udemy account.

Everything you need can be on the website: https://techtanic.github.io/duce/

## Key Features

- Modern dark-themed GUI with non-blocking login and Select All / Deselect All filter controls
- Login via browser cookies (`rookiepy`) or pasted Udemy cookies / `access_token` + `client_id`
- One click to enroll in available discounted/free Udemy courses
- Supports multiple coupon sites with graceful failure handling
- CLI version with `--max-enroll` support for safe testing and automation
- Advanced filters (categories across all Udemy account locales, languages, rating, last updated, excluded instructors/keywords)

## Authentication (Cookie / Token Login)

Udemy has disabled traditional email/password login in favor of passwordless authentication. DUCE supports two ways to sign in:

### 1. Cookie / Token Login (Recommended)
1. Sign in to `https://www.udemy.com` in your browser.
2. Open DevTools (`F12`) -> **Application** -> **Cookies** -> `https://www.udemy.com`.
3. Copy your **`access_token`** and **`client_id`** cookie values (both are required by Udemy for checkout).
4. Paste them when prompted in the CLI or GUI — DUCE saves them to your local `duce-cli-settings.json` / `duce-gui-settings.json` (both gitignored) for future runs.

You can also paste any of the following formats directly:
- Full HTTP `Cookie:` header string
- Cookie-Editor / EditThisCookie JSON export
- Path to a Netscape `cookies.txt` file
- Environment variables (CLI): `UDEMY_COOKIES`, or `UDEMY_ACCESS_TOKEN` + `UDEMY_CLIENT_ID`

### 2. Browser Cookies (`rookiepy`)
- Works out of the box with **Firefox**.
- **Windows Chrome / Edge v130+ Note**: Chromium's App-Bound Encryption blocks cookie decryption unless the terminal/app is run as **Administrator**. If you don't want to run as Admin, use Firefox or Cookie / Token Login above.

## Running from Source

Uses [Astral `uv`](https://docs.astral.sh/uv/) for dependency management:

```bash
uv sync

# Run CLI
uv run python cli.py

# Run CLI capped to N new enrollments (skips already-enrolled/excluded/expired)
uv run python cli.py --max-enroll 5

# Force-refresh the 24h local enrolled-courses cache from Udemy
uv run python cli.py --refresh-enrolled

# Customize anti-ban delay between Udemy course checks (default: 1.5s +/-25% jitter, with automatic HTTP 429 Retry-After backoff)
uv run python cli.py --delay 2.0

# Run GUI
uv run python gui.py
```

### Tests & Linting

```bash
uv sync --group dev
uv run pytest -v
uv run ruff check .
```

# Downloads

<table>
<thead >
  <tr>
    <th style="text-align: center">GUI</th>
    <th style="text-align: center">CLI</th>
  </tr>
</thead>
<tbody>
  <tr align="center">
    <td><a href="https://github.com/techtanic/Discounted-Udemy-Course-Enroller/releases/latest/download/DUCE-GUI-windows.exe">
         <img alt="GUI Windows exe" src="https://img.shields.io/static/v1?message=Download&logo=windows&labelColor=5c5c5c&color=1182c3&label=%20&style=for-the-badge"
         >
      </a></td>
    <td><a href="https://github.com/techtanic/Discounted-Udemy-Course-Enroller/releases/latest/download/DUCE-CLI-windows.exe">
         <img alt="CLI Windows exe" src="https://img.shields.io/static/v1?message=Download&logo=windows&labelColor=5c5c5c&color=1182c3&label=%20&style=for-the-badge">
      </a></td>
    
  </tr>
</tbody>
</table>

<h2><details>
<summary>Screenshots of GUI</summary>

![Login](/extra/gui-login.png)

![Discounted Udemy Course Enroller](/extra/gui-main.png)

![Coupon Scraping](/extra/gui-scraping.png)

![Enrolling](/extra/gui-enrolling.png)

</details>

## Disclaimer

![](/extra/disclaimer.png)

## Donate

BTC `bc1qdyjwj0eqxjk5hxejah4gyclrumwtqs3hqp63uz`

BTC `14JNjiNoiKcbCHcxcqUxgJcVgyDfhGbxQF`


<center>
Made with ❤️
</center>