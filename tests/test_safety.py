import os
import random
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import safety
from safety import PostHistory, SafetySettings


def test_parse_group_id_accepts_ids_and_urls():
    assert safety.parse_group_id("123456789") == "123456789"
    assert safety.parse_group_id("  my.group-name ") == "my.group-name"
    assert safety.parse_group_id("https://www.facebook.com/groups/123/") == "123"
    assert safety.parse_group_id("https://m.facebook.com/groups/abc?ref=share") == "abc"
    assert safety.parse_group_id("facebook.com/groups/xyz/posts/55") == "xyz"
    assert safety.parse_group_id("not a group!") is None
    assert safety.parse_group_id("# comment") is None
    assert safety.parse_group_id("") is None


def test_parse_groups_dedupes_and_reports_invalid():
    text = "111\n\n222\nhttps://facebook.com/groups/111/\nbad line\n# note\nABC\nabc\n"
    groups, invalid = safety.parse_groups(text)
    assert groups == ["111", "222", "ABC"]
    assert invalid == ["bad line"]


def test_classify_message():
    assert safety.classify_message("We limit how often you can post. You can try again later.") == "stop"
    assert safety.classify_message("You’re Temporarily Blocked") == "stop"
    assert safety.classify_message("Something went wrong. Please try again.") == "transient"
    assert safety.classify_message("Write something...") is None
    assert safety.classify_message("") is None


def test_checkpoint_url():
    assert safety.is_checkpoint_url("https://www.facebook.com/checkpoint/1501092823525282/")
    assert safety.is_checkpoint_url("https://www.facebook.com/login/?next=x")
    assert not safety.is_checkpoint_url("https://www.facebook.com/groups/123")


def test_cooldown_floor_and_backoff():
    rng = random.Random(1)
    assert safety.effective_cooldown_range(5, 10) == (60, 60)
    assert safety.effective_cooldown_range(90, 50) == (90, 90)
    for _ in range(50):
        assert 90 <= safety.next_cooldown(90, 180, 0, rng) <= 180
    assert safety.next_cooldown(100, 100, 1, rng) == 200
    assert safety.next_cooldown(100, 100, 2, rng) == 400
    assert safety.next_cooldown(300, 300, 10, rng) == safety.MAX_BACKOFF


def test_settings_clamp():
    s = SafetySettings(daily_cap=0, max_per_run=-3, long_break_min=5, long_break_max=1).clamp()
    assert s.daily_cap == 1 and s.max_per_run == 1
    assert s.long_break_min == 60 and s.long_break_max == 60


def test_history_daily_count_and_duplicates(tmp_path):
    path = str(tmp_path / "h.json")
    h = PostHistory(path)
    now = datetime.now().replace(microsecond=0)
    h.record("111", "Hello   World", now=now - timedelta(hours=30))
    h.record("222", "Hello World", now=now - timedelta(hours=2))
    h.record("333", "Other", now=now - timedelta(hours=1))

    assert h.posts_in_last_24h(now=now) == 2
    # whitespace / case normalised
    assert h.was_posted_recently("222", "hello world", days=7, now=now)
    assert h.was_posted_recently("111", "Hello World", days=7, now=now)
    assert not h.was_posted_recently("111", "Hello World", days=1, now=now)
    assert not h.was_posted_recently("111", "Different text", days=7, now=now)
    assert not h.was_posted_recently("222", "Hello World", days=0, now=now)

    # persisted and reloaded
    h2 = PostHistory(path)
    assert h2.posts_in_last_24h(now=now) == 2


def test_history_survives_corrupt_file(tmp_path):
    path = tmp_path / "h.json"
    path.write_text("{not json")
    h = PostHistory(str(path))
    assert h.entries == []
    h.record("1", "x")
    assert PostHistory(str(path)).entries
