# Facebook Auto Poster

A desktop automation tool for posting content to multiple Facebook groups automatically, built with Python, Tkinter, and Selenium.

> **Developed by [Asad Ijaz](https://www.linkedin.com/in/asad-ijaz-data-scientist/)**

---

## Features

### Login
- **Auto Login** — enter your email and password; the tool fills and submits the form automatically, types each character with a human-like random delay to reduce bot detection
- **Manual Login** — Chrome opens the Facebook login page; you log in yourself; the tool waits and detects when the home page is reached (handles 2FA and human verification automatically)
- **Saved Sessions** — if a Chrome profile is reused, an already-logged-in session is detected and the login step is skipped entirely

### Posting
- Posts to any number of Facebook groups sequentially from a list of group IDs
- **Anonymous Posting** — toggles the "Post anonymously" switch inside the group post dialog using three fallback detection strategies
- **Background Image Mode** — selects a random Facebook background colour for text-only posts (text capped at 125 characters)
- **Image Upload** — attach one or more images (PNG, JPG, JPEG, GIF) to the post
- **Configurable Cooldown** — random delay between posts (min/max in seconds, never below 60 s)
- **Group IDs or URLs** — paste either; duplicates are removed and invalid lines are flagged
- Post button detection uses three-pass strategy (instant scan → broad scan → short wait) to find the Post/Submit button as fast as possible

### Account Safety
- **Stops immediately on any Facebook warning** — "We limit how often you can post", temporary blocks, checkpoints / identity confirmation, spam or Community Standards notices. The run ends and you're told to wait 24 h.
- **Daily limit** (default 20 posts per rolling 24 h) — counted across runs, stored in `fb_poster_history.json`
- **Max posts per run** (default 15)
- **Long breaks** — a 10–20 minute pause after every N posts (default 5)
- **No repeat posts** — the same text is not posted to the same group again within N days (default 7)
- **Backoff on errors** — the cooldown doubles after each failure, and the run stops after 3 failures in a row
- **Shuffled group order** each run (optional)
- **Post confirmation** — a post only counts as successful once the post dialog actually closes

### Error Handling
- **Warnings are read from Facebook dialogs only**, so text inside other people's posts can't trigger false alarms
- **Group unavailable detection** — if a group is deleted, private, or you were removed, it is skipped and logged
- **Half-written posts are discarded** before moving on, so one failure doesn't break the next groups
- **Pause / Resume** — pause the run at any point between posts without losing progress; resume when ready
- **Stop** — cleanly halts the run after the current group finishes

### Logging and Results
- **Live activity log** — timestamped entries in a dark terminal-style panel, scrollable
- **Timestamped CSV file** — created at the start of every session, e.g. `fb_poster_results_20250501_143012.csv`
  - Columns: `Datetime`, `Group ID`, `Status`, `Note`
  - Status values: `Success`, `Failed`, `Skipped`
  - Note column contains the exact Facebook error text or the specific exception message
- **Export Log** — save the full activity log to a `.txt` file at any time
- **Legacy `failed_groups.txt`** — also maintained for backward compatibility

### Configuration
- **Save / Load Config** — credentials, group list, login mode, options, and cooldown settings are saved to `fb_poster_config.json` and reloaded automatically on next launch
- **Import Groups from File** — load a `.txt` file of group IDs (one per line) directly into the groups panel
- **Live counters** — success and fail chips in the header update in real time
- **Progress bar** — shows current group number and percentage

---

## Requirements

```
Python 3.10+
selenium
pyperclip
Pillow
```

Install dependencies:

```bash
pip install selenium pyperclip Pillow
```

You also need **Google Chrome**. Selenium 4.6+ downloads the matching ChromeDriver automatically (Selenium Manager), so you no longer need to install it by hand.

Extract `icons.zip` next to the script so the `icons/` folder exists (otherwise text links are shown instead of icons).

---

## Usage

```bash
pip install -r requirements.txt
python FB_Group-Poster.py
```

1. Select **Auto Login** or **Manual Login**
2. Enter your post text
3. Paste your group IDs (one per line) or import from a `.txt` file
4. Optionally add images or enable background / anonymous mode
5. Check cooldown and safety limits in the **Settings** tab
6. Click **Start Posting**

Results are saved automatically to a CSV file in the `result/` folder next to the script.

---

## Project Structure

```
FB_Group-Poster.py        Main application (GUI + automation)
safety.py                 Rate limits, warning detection, post history
tests/                    Unit tests (pip install pytest; pytest)
fb_poster_config.json     Saved configuration (password is never saved)
fb_poster_history.json    Successful posts, for the daily limit and repeat check
result/fb_poster_results_*.csv   Per-session results
failed_groups.txt         Legacy error log (appended on each run)
icons/
  linkedin_icon.png
  github_icon.png
  gmail_icon.png
```

---

## Version History

### v3.1 — Current
- Account-safety limits: daily cap, per-run cap, long breaks, no repeat posts, error backoff
- Stops the whole run on rate-limit, block, or checkpoint warnings (used to keep posting)
- Cooldown now also applies after failures and skipped groups
- A post is confirmed only when the dialog closes (used to assume success after 4 s)
- Fixed false "group unavailable" skips, Chrome left open after failed login, broken
  Ctrl+V on macOS, silent image-upload failures, UI read from a background thread, and more

### v3.0
- Same-type consecutive error tracking (terminate only after 5 of the same error in a row)
- Group page unavailable check before posting (deleted/banned groups skipped, never terminate)
- "This content isn't available" removed from rate-limit patterns — handled separately
- Full error reason written to CSV Note column for every failure type
- All log messages and code comments in English

### v2.0
- Complete login rewrite: always opens `/login` first, waits for `facebook.com/` or `facebook.com/home.php`
- Handles 2FA and human verification natively in both login modes
- Pause / Resume button with interruptible cooldown
- Timestamped CSV results file per session
- Manual login mode: Chrome opens for user, tool polls until home page detected
- Group import from `.txt` file
- Export log to `.txt` file
- Save / Load configuration (JSON)

### v1.0
- Initial release with Tkinter GUI
- Selenium-based auto login and group posting
- Anonymous posting toggle with three-strategy detection
- Background image mode
- Image upload support
- Live activity log, progress bar, success/fail counters
- Configurable cooldown, scrollable left panel
- Social icon links (LinkedIn, GitHub, Gmail)

---

## Keeping your account safe

Facebook mostly restricts accounts because of **behaviour**, not because it spots Selenium: posting the same text to many groups quickly, posting too many times a day, and continuing after a warning. That's why this tool focuses on posting less, slower, and stopping early, rather than on hiding the browser.

- Keep the defaults (90–180 s cooldown, 20 posts/day) or go lower. New or rarely used accounts should start with 5–10 posts a day.
- **If the tool stops with a warning, wait at least 24 hours.** Retrying right away is what turns a temporary limit into a long restriction.
- Vary your post text between runs. Identical text across many groups is the strongest spam signal.
- Only post in groups you're a member of, where the rules allow your kind of post.
- Use **Manual Login** with a saved Chrome profile (User Data Dir, default `C:\selenium_profile`), so you log in once and complete any 2FA yourself instead of the tool logging in every run.
- This tool doesn't include CAPTCHA solving or fingerprint spoofing. They break with every Facebook update, and getting caught using them is treated much more harshly than ordinary automation.

### Pages: use the official API instead

If you want to post to a **Facebook Page you manage**, use the official [Graph API Pages endpoint](https://developers.facebook.com/docs/pages-api/posts/) (`POST /{page-id}/feed` with a Page access token). It is allowed by Facebook, so there is no ban risk. Posting to **groups** through the API is no longer possible: Meta removed the Groups API in April 2024, so groups can only be automated through the browser like this tool does.

---

## Author

**Asad Ijaz** — Data Scientist  
[LinkedIn](https://www.linkedin.com/in/asad-ijaz-data-scientist/) · [GitHub](https://github.com/mirzaasadijaz) · [Email](mailto:mirzaasadijaz@gmail.com)
