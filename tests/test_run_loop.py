"""Drives the real posting loop with a fake browser to check the safety logic.
Needs Tkinter and a display (use xvfb-run on Linux). Skipped otherwise."""
import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

tk = pytest.importorskip("tkinter")


def _load_app_module():
    spec = importlib.util.spec_from_file_location("fbposter", os.path.join(ROOT, "FB_Group-Poster.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeDriver:
    def __init__(self):
        self.quit_called = False

    def execute_cdp_cmd(self, *a, **k):
        pass

    def quit(self):
        self.quit_called = True


@pytest.fixture
def app(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    mod = _load_app_module()
    monkeypatch.setattr(mod, "HISTORY_FILE", str(tmp_path / "history.json"))
    monkeypatch.setattr(mod, "CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setattr(mod, "RESULTS_DIR", str(tmp_path / "result"))
    monkeypatch.setattr(mod, "FAILED_TXT", str(tmp_path / "failed.txt"))
    a = mod.FacebookPosterGUI(root)
    a.history = mod.PostHistory(str(tmp_path / "history.json"))
    a.driver_fake = FakeDriver()
    monkeypatch.setattr(mod.webdriver, "Chrome", lambda options=None: a.driver_fake)
    monkeypatch.setattr(a, "_login", lambda *x: True)
    a.sleeps = []
    monkeypatch.setattr(a, "_sleep", lambda s: a.sleeps.append(s) or False)
    yield mod, a
    root.destroy()


def _run(mod, a, groups, outcomes, **safety_kw):
    calls = []
    script = list(outcomes)

    def fake_post(driver, wait, actions, group, cfg):
        calls.append(group)
        return script.pop(0) if script else ("success", "")

    a._post_to_group = fake_post
    a._run_cfg = {
        "email": "", "password": "", "login_mode": "manual", "anonymous": False,
        "background": False, "text": "hello", "images": [], "user_data_dir": "",
        "cd_min": 60, "cd_max": 60, "groups": groups,
        "safety": mod.SafetySettings(**safety_kw).clamp(),
    }
    a.is_running = True
    a._run_posting()
    return calls


def test_stops_immediately_on_facebook_warning(app):
    mod, a = app
    calls = _run(mod, a, ["1", "2", "3"], [("success", ""), ("stop", "We limit how often you can post")])
    assert calls == ["1", "2"]
    assert a.success_count == 1 and a.fail_count == 1
    assert a.driver_fake.quit_called


def test_stops_after_consecutive_failures_and_backs_off(app):
    mod, a = app
    calls = _run(mod, a, list("12345"), [("failed", "x")] * 5, max_consecutive_failures=3)
    assert calls == ["1", "2", "3"]
    # cooldown doubles after each failure (60 -> 120 -> 240)
    assert a.sleeps == [120, 240]


def test_respects_max_per_run_and_long_breaks(app):
    mod, a = app
    calls = _run(mod, a, [str(i) for i in range(10)], [], max_per_run=4, long_break_every=2)
    assert len(calls) == 4
    assert a.success_count == 4
    # after posts 2 and 4 a long break (>=600s) is taken; others are normal cooldowns
    assert a.sleeps[0] == 60 and a.sleeps[1] >= 600 and a.sleeps[2] == 60


def test_daily_cap_counts_previous_runs(app):
    mod, a = app
    for g in ("a", "b"):
        a.history.record(g, "older post")
    calls = _run(mod, a, ["1", "2", "3"], [], daily_cap=3)
    assert calls == ["1"]


def test_skips_duplicate_text_in_same_group(app):
    mod, a = app
    a.history.record("2", "hello")
    calls = _run(mod, a, ["1", "2", "3"], [])
    assert calls == ["1", "3"]
    assert a.skip_count == 1


def test_driver_quit_when_login_fails(app, monkeypatch):
    mod, a = app
    monkeypatch.setattr(a, "_login", lambda *x: False)
    calls = _run(mod, a, ["1"], [])
    assert calls == []
    assert a.driver_fake.quit_called
