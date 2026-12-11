"""
Account-safety helpers for the Facebook Group Poster.

Everything in here is plain Python (no Selenium, no Tkinter) so it can be
unit-tested on its own. The goal is to keep the posting pattern conservative
and to stop as soon as Facebook signals that something is wrong, instead of
pushing through warnings — which is what actually gets accounts restricted.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Optional

# ──────────────────────────────────────────────────────────────────────────────
# Limits
# ──────────────────────────────────────────────────────────────────────────────
# Hard floor for the cooldown between posts. The UI lets the user pick a range,
# but anything below this is raised to this value.
MIN_COOLDOWN_FLOOR = 60

# Upper bound for the error backoff (seconds).
MAX_BACKOFF = 30 * 60


@dataclass
class SafetySettings:
    daily_cap: int = 20                 # posts per rolling 24 h, across all runs
    max_per_run: int = 15               # posts in a single run
    long_break_every: int = 5           # take a long break after this many posts
    long_break_min: int = 10 * 60       # long break range (seconds)
    long_break_max: int = 20 * 60
    duplicate_window_days: int = 7      # don't repost the same text to the same group
    max_consecutive_failures: int = 3   # stop after this many failures in a row

    def clamp(self) -> "SafetySettings":
        self.daily_cap = max(1, int(self.daily_cap))
        self.max_per_run = max(1, int(self.max_per_run))
        self.long_break_every = max(1, int(self.long_break_every))
        self.long_break_min = max(60, int(self.long_break_min))
        self.long_break_max = max(self.long_break_min, int(self.long_break_max))
        self.duplicate_window_days = max(0, int(self.duplicate_window_days))
        self.max_consecutive_failures = max(1, int(self.max_consecutive_failures))
        return self


# ──────────────────────────────────────────────────────────────────────────────
# Facebook warning detection
# ──────────────────────────────────────────────────────────────────────────────
# Any of these means "stop the whole run now". Continuing after one of them is
# the fastest way to turn a temporary limit into a long restriction.
STOP_PATTERNS = [
    "We limit how often you can post",
    "You’re temporarily blocked",
    "You're temporarily blocked",
    "temporarily restricted",
    "Your account has been restricted",
    "Your account is restricted",
    "You can’t post right now",
    "You can't post right now",
    "You can try again later",
    "We removed your post",
    "goes against our Community Standards",
    "looks like spam",
    "Confirm your identity",
    "Confirm it’s you",
    "Confirm it's you",
    "We suspended your account",
    "Your account has been disabled",
    "This feature is temporarily blocked",
]

# Transient errors: back off and retry later, but stop if they keep happening.
TRANSIENT_PATTERNS = [
    "We’re having trouble completing",
    "We're having trouble completing",
    "having trouble completing your request",
    "We’re sorry, but something went wrong",
    "Something went wrong. Please try again",
]

# Shown instead of a group when it is deleted, private, or you were removed.
UNAVAILABLE_PATTERNS = [
    "This content isn’t available",
    "This content isn't available",
    "This Page Isn’t Available",
    "This Page Isn't Available",
    "page you requested cannot be displayed",
    "content isn’t available right now",
    "content isn't available right now",
]


def find_pattern(text: str, patterns: Iterable[str]) -> Optional[str]:
    """Return the first pattern found in ``text`` (case-insensitive), else None."""
    if not text:
        return None
    low = text.lower()
    for p in patterns:
        if p.lower() in low:
            return p
    return None


def classify_message(text: str) -> Optional[str]:
    """Classify text from a Facebook dialog/alert.

    Returns "stop", "transient" or None.
    """
    if find_pattern(text, STOP_PATTERNS):
        return "stop"
    if find_pattern(text, TRANSIENT_PATTERNS):
        return "transient"
    return None


def is_checkpoint_url(url: str) -> bool:
    """True when Facebook redirected to a checkpoint / login / verification page."""
    u = (url or "").lower()
    return any(k in u for k in ("/checkpoint", "/login", "two_step_verification",
                                "/recover", "/confirmemail", "/disabled"))


# ──────────────────────────────────────────────────────────────────────────────
# Group list parsing
# ──────────────────────────────────────────────────────────────────────────────
_GROUP_URL_RE = re.compile(r"facebook\.com/groups/([^/?#\s]+)", re.IGNORECASE)
_GROUP_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def parse_group_id(line: str) -> Optional[str]:
    """Accept a bare group id/slug or a full group URL. Returns None if invalid."""
    s = (line or "").strip()
    if not s or s.startswith("#"):
        return None
    m = _GROUP_URL_RE.search(s)
    if m:
        s = m.group(1)
    s = s.strip("/")
    return s if _GROUP_ID_RE.match(s) else None


def parse_groups(text: str) -> tuple[list[str], list[str]]:
    """Parse the groups box. Returns (unique_valid_ids, invalid_lines)."""
    seen, groups, invalid = set(), [], []
    for line in (text or "").splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        gid = parse_group_id(line)
        if gid is None:
            invalid.append(line.strip())
        elif gid.lower() not in seen:
            seen.add(gid.lower())
            groups.append(gid)
    return groups, invalid


# ──────────────────────────────────────────────────────────────────────────────
# Delays
# ──────────────────────────────────────────────────────────────────────────────
def effective_cooldown_range(cd_min: int, cd_max: int) -> tuple[int, int]:
    lo = max(MIN_COOLDOWN_FLOOR, int(cd_min))
    hi = max(lo, int(cd_max))
    return lo, hi


def next_cooldown(cd_min: int, cd_max: int, consecutive_failures: int = 0,
                  rng: random.Random = random) -> float:
    """Random cooldown in seconds. Doubles for each consecutive failure."""
    lo, hi = effective_cooldown_range(cd_min, cd_max)
    base = rng.uniform(lo, hi)
    if consecutive_failures > 0:
        base *= 2 ** min(consecutive_failures, 5)
    return min(base, MAX_BACKOFF)


# ──────────────────────────────────────────────────────────────────────────────
# Post history (daily cap + duplicate protection)
# ──────────────────────────────────────────────────────────────────────────────
def text_fingerprint(text: str) -> str:
    norm = " ".join((text or "").split()).lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


class PostHistory:
    """Successful posts stored in a small JSON file next to the app."""

    KEEP_DAYS = 30

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self.entries: list[dict] = []
        self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.entries = [e for e in data.get("posts", []) if "ts" in e]
        except (OSError, ValueError):
            self.entries = []

    def _save(self):
        cutoff = datetime.now() - timedelta(days=self.KEEP_DAYS)
        self.entries = [e for e in self.entries if _parse_ts(e["ts"]) >= cutoff]
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"posts": self.entries}, f, indent=1)
        os.replace(tmp, self.path)

    def posts_in_last_24h(self, now: Optional[datetime] = None) -> int:
        now = now or datetime.now()
        cutoff = now - timedelta(hours=24)
        with self._lock:
            return sum(1 for e in self.entries if _parse_ts(e["ts"]) >= cutoff)

    def was_posted_recently(self, group: str, text: str, days: int,
                            now: Optional[datetime] = None) -> bool:
        if days <= 0:
            return False
        now = now or datetime.now()
        cutoff = now - timedelta(days=days)
        fp = text_fingerprint(text)
        g = group.lower()
        with self._lock:
            return any(e.get("group", "").lower() == g and e.get("hash") == fp
                       and _parse_ts(e["ts"]) >= cutoff for e in self.entries)

    def record(self, group: str, text: str, now: Optional[datetime] = None):
        now = now or datetime.now()
        with self._lock:
            self.entries.append({"ts": now.isoformat(timespec="seconds"),
                                 "group": group, "hash": text_fingerprint(text)})
            self._save()


def _parse_ts(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return datetime.min
