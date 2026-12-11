import webbrowser
import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
import threading
import json
import csv
import os
import sys
import random
import time
import traceback
from datetime import datetime

try:
    import pyperclip
except ImportError:
    pyperclip = None

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.common.exceptions import (
        NoAlertPresentException, UnexpectedAlertPresentException, WebDriverException)
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False

import safety
from safety import SafetySettings, PostHistory

# ──────────────────────────────────────────────────────────────────────────────
# Config helpers
# ──────────────────────────────────────────────────────────────────────────────
def app_dir():
    """Folder for config / results / history: next to the .exe or the script,
    so files don't end up wherever the app happened to be launched from."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_FILE  = os.path.join(app_dir(), "fb_poster_config.json")
HISTORY_FILE = os.path.join(app_dir(), "fb_poster_history.json")
RESULTS_DIR  = os.path.join(app_dir(), "result")
FAILED_TXT   = os.path.join(app_dir(), "failed_groups.txt")


def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


# ──────────────────────────────────────────────────────────────────────────────
# Main App
# ──────────────────────────────────────────────────────────────────────────────
class FacebookPosterGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Facebook Auto Poster  ·  Developed by Asad Ijaz")
        self.root.geometry("980x820")
        self.root.resizable(True, True)
        self.root.minsize(900, 750)

        # ── State ──────────────────────────────────────────────────────────
        self.email_var        = tk.StringVar()
        self.password_var     = tk.StringVar()
        self.show_pass_var    = tk.BooleanVar(value=False)
        self.login_mode_var   = tk.StringVar(value="auto")   # "auto" | "manual"
        self.anonymous_var    = tk.BooleanVar(value=False)
        self.background_var   = tk.BooleanVar(value=False)
        self.user_data_dir    = tk.StringVar(value=r"C:\selenium_profile")
        self.cooldown_min_var = tk.IntVar(value=90)
        self.cooldown_max_var = tk.IntVar(value=180)
        _d = SafetySettings()
        self.daily_cap_var    = tk.IntVar(value=_d.daily_cap)
        self.max_per_run_var  = tk.IntVar(value=_d.max_per_run)
        self.break_every_var  = tk.IntVar(value=_d.long_break_every)
        self.dup_days_var     = tk.IntVar(value=_d.duplicate_window_days)
        self.shuffle_var      = tk.BooleanVar(value=True)

        self.image_paths            = []
        self.groups                 = []
        self.is_running             = False
        self.driver                 = None
        self._stop_event            = threading.Event()
        self._pause_event           = threading.Event()
        self.csv_path               = None
        self.consecutive_failures   = 0   # any failure in a row (reset on success)
        self.history                = PostHistory(HISTORY_FILE)
        self._run_cfg               = None  # snapshot of the UI taken on the main thread

        self.success_count = 0
        self.fail_count    = 0
        self.skip_count    = 0

        self._build_ui()
        self._load_config()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ══════════════════════════════════════════════════════════════════════════
    # UI construction
    # ══════════════════════════════════════════════════════════════════════════
    def _build_ui(self):
        # ── Colour palette ────────────────────────────────────────────────
        BG        = "#f0f2f5"
        CARD      = "#ffffff"
        ACCENT    = "#1877f2"
        ACCENT2   = "#42b72a"
        DANGER    = "#fa3e3e"
        MUTED     = "#65676b"

        self.root.configure(bg=BG)

        # ── Header ────────────────────────────────────────────────────────
        header = tk.Frame(self.root, bg=ACCENT, height=68)
        header.pack(fill=tk.X, side=tk.TOP)
        header.pack_propagate(False)

        tk.Label(header, text="Facebook Auto Poster",
                 font=("Segoe UI", 17, "bold"), bg=ACCENT, fg="white"
                 ).pack(side=tk.LEFT, padx=18, pady=10)
        tk.Label(header, text="by Asad Ijaz",
                 font=("Segoe UI", 10), bg=ACCENT, fg="#d0e4ff"
                 ).pack(side=tk.LEFT, pady=10)

        chip_frame = tk.Frame(header, bg=ACCENT)
        chip_frame.pack(side=tk.RIGHT, padx=14)
        self.ok_chip  = tk.Label(chip_frame, text="✅  0", font=("Segoe UI", 10, "bold"),
                                 bg="#2ca52c", fg="white", padx=8, pady=3)
        self.ok_chip.pack(side=tk.LEFT, padx=4)
        self.fail_chip = tk.Label(chip_frame, text="❌  0", font=("Segoe UI", 10, "bold"),
                                  bg=DANGER, fg="white", padx=8, pady=3)
        self.fail_chip.pack(side=tk.LEFT, padx=4)

        # ── Progress bar ──────────────────────────────────────────────────
        prog_frame = tk.Frame(self.root, bg=BG)
        prog_frame.pack(fill=tk.X, side=tk.TOP, padx=12, pady=(8, 0))

        self.progress_label = tk.Label(prog_frame, text="Idle", font=("Segoe UI", 9),
                                       bg=BG, fg=MUTED)
        self.progress_label.pack(anchor="w")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Blue.Horizontal.TProgressbar",
                        troughcolor="#dde1e7", background=ACCENT,
                        lightcolor=ACCENT, darkcolor=ACCENT)

        self.progress = ttk.Progressbar(prog_frame, style="Blue.Horizontal.TProgressbar",
                                        mode="determinate", length=400)
        self.progress.pack(fill=tk.X, pady=(2, 4))

        # ── Status bar — packed FIRST at BOTTOM so it's always visible ────
        self.status_var = tk.StringVar(value="Ready")
        tk.Label(self.root, textvariable=self.status_var,
                 bg="#dde1e7", fg=MUTED, anchor="w",
                 font=("Segoe UI", 9), relief=tk.SUNKEN, padx=8
                 ).pack(fill=tk.X, side=tk.BOTTOM)

        # ── Action bar — packed SECOND at BOTTOM so it stays above status ─
        action_bar = tk.Frame(self.root, bg=BG, pady=6)
        action_bar.pack(fill=tk.X, side=tk.BOTTOM, padx=12)

        btn_cfg = dict(font=("Segoe UI", 10, "bold"), relief=tk.FLAT,
                       cursor="hand2", bd=0, padx=14, pady=7)

        self.start_btn = tk.Button(action_bar, text="▶  Start Posting",
                                   command=self.start_posting,
                                   bg=ACCENT2, fg="white", **btn_cfg)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.stop_btn = tk.Button(action_bar, text="■  Stop",
                                  command=self.stop_posting,
                                  bg="#e4e6eb", fg="#333", state=tk.DISABLED, **btn_cfg)
        self.stop_btn.pack(side=tk.LEFT)

        self.pause_btn = tk.Button(action_bar, text="⏸  Pause",
                                   command=self.toggle_pause,
                                   bg="#e4e6eb", fg="#333", state=tk.DISABLED, **btn_cfg)
        self.pause_btn.pack(side=tk.LEFT, padx=6)

        # Social icons — in action bar (right side), no more floating place()
        self._build_social_icons(action_bar, BG)

        tk.Button(action_bar, text="💾  Export Log",
                  command=self.export_log,
                  bg="#e4e6eb", fg="#333", **btn_cfg
                  ).pack(side=tk.RIGHT)

        tk.Button(action_bar, text="🗑  Clear Log",
                  command=self.clear_log,
                  bg="#e4e6eb", fg="#333", **btn_cfg
                  ).pack(side=tk.RIGHT, padx=6)

        # ── Notebook — fills ALL remaining space between progress and action bar
        nb = ttk.Notebook(self.root)
        nb.pack(fill=tk.BOTH, expand=True, side=tk.TOP, padx=12, pady=(4, 0))

        self._build_main_tab(nb, CARD, BG, MUTED)
        self._build_settings_tab(nb, CARD, BG)

    # ──────────────────────────────────────────────────────────────────────
    def _build_main_tab(self, nb, CARD, BG, MUTED):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="  🏠  Main  ")

        tab.columnconfigure(0, weight=1)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(0, weight=1)

        # ── LEFT — scrollable so credential fields never push buttons off ──
        left_outer = tk.LabelFrame(tab, text=" Credentials & Post ",
                                   font=("Segoe UI", 10, "bold"),
                                   bg=CARD, fg="#1877f2")
        left_outer.grid(row=0, column=0, sticky="nsew", padx=(6, 3), pady=6)
        left_outer.rowconfigure(0, weight=1)
        left_outer.columnconfigure(0, weight=1)

        # Canvas + scrollbar inside the LabelFrame
        _canvas = tk.Canvas(left_outer, bg=CARD, highlightthickness=0)
        _vsb    = tk.Scrollbar(left_outer, orient="vertical", command=_canvas.yview)
        _canvas.configure(yscrollcommand=_vsb.set)
        _vsb.grid(row=0, column=1, sticky="ns")
        _canvas.grid(row=0, column=0, sticky="nsew")

        left = tk.Frame(_canvas, bg=CARD, padx=12, pady=10)
        _win = _canvas.create_window((0, 0), window=left, anchor="nw")

        def _on_frame_configure(e):
            _canvas.configure(scrollregion=_canvas.bbox("all"))
        def _on_canvas_configure(e):
            _canvas.itemconfig(_win, width=e.width)
        def _on_mousewheel(e):
            if getattr(e, "num", None) == 4:
                step = -1
            elif getattr(e, "num", None) == 5:
                step = 1
            else:
                step = int(-1 * (e.delta / 120)) or (-1 if e.delta > 0 else 1)
            _canvas.yview_scroll(step, "units")

        def _bind_wheel(_e):
            _canvas.bind_all("<MouseWheel>", _on_mousewheel)
            _canvas.bind_all("<Button-4>", _on_mousewheel)
            _canvas.bind_all("<Button-5>", _on_mousewheel)

        def _unbind_wheel(_e):
            _canvas.unbind_all("<MouseWheel>")
            _canvas.unbind_all("<Button-4>")
            _canvas.unbind_all("<Button-5>")

        left.bind("<Configure>", _on_frame_configure)
        _canvas.bind("<Configure>", _on_canvas_configure)
        # Only scroll this panel while the mouse is over it (previously the
        # wheel scrolled this panel even when you were over the log or groups).
        left_outer.bind("<Enter>", _bind_wheel)
        left_outer.bind("<Leave>", _unbind_wheel)

        # ── Login Mode ────────────────────────────────────────────────────
        mode_frame = tk.LabelFrame(left, text=" Login Mode ", bg=CARD, font=("Segoe UI", 9))
        mode_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        tk.Radiobutton(mode_frame, text="🤖  Auto Login  (enter email & password)",
                       variable=self.login_mode_var, value="auto",
                       command=self._on_login_mode_change,
                       bg=CARD, font=("Segoe UI", 9)
                       ).pack(anchor="w", padx=8, pady=2)
        tk.Radiobutton(mode_frame, text="👤  Manual Login  (you log in yourself in Chrome)",
                       variable=self.login_mode_var, value="manual",
                       command=self._on_login_mode_change,
                       bg=CARD, font=("Segoe UI", 9)
                       ).pack(anchor="w", padx=8, pady=2)

        # ── Credentials (shown only in auto mode) ─────────────────────────
        self._cred_frame = tk.Frame(left, bg=CARD)
        self._cred_frame.grid(row=1, column=0, columnspan=2, sticky="ew")

        tk.Label(self._cred_frame, text="Email:", bg=CARD, font=("Segoe UI", 9)
                 ).grid(row=0, column=0, sticky="w", pady=4)
        tk.Entry(self._cred_frame, textvariable=self.email_var, width=32,
                 font=("Segoe UI", 9)
                 ).grid(row=0, column=1, padx=6, pady=4, sticky="ew")

        tk.Label(self._cred_frame, text="Password:", bg=CARD, font=("Segoe UI", 9)
                 ).grid(row=1, column=0, sticky="w", pady=4)
        pass_frame = tk.Frame(self._cred_frame, bg=CARD)
        pass_frame.grid(row=1, column=1, padx=6, pady=4, sticky="ew")
        self.pass_entry = tk.Entry(pass_frame, textvariable=self.password_var,
                                   show="*", width=26, font=("Segoe UI", 9))
        self.pass_entry.pack(side=tk.LEFT)
        tk.Checkbutton(pass_frame, text="Show", variable=self.show_pass_var,
                       command=self._toggle_pass, bg=CARD,
                       font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=4)

        self._cred_frame.columnconfigure(1, weight=1)

        # ── Options ───────────────────────────────────────────────────────
        opt_frame = tk.LabelFrame(left, text=" Options ", bg=CARD, font=("Segoe UI", 9))
        opt_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=8)
        tk.Checkbutton(opt_frame, text="Post Anonymously",
                       variable=self.anonymous_var, bg=CARD,
                       font=("Segoe UI", 9)).pack(anchor="w", padx=6, pady=2)
        tk.Checkbutton(opt_frame, text="Use Background Image  (≤125 chars)",
                       variable=self.background_var, bg=CARD,
                       command=self._update_char_count,
                       font=("Segoe UI", 9)).pack(anchor="w", padx=6, pady=2)

        # Post text
        tk.Label(left, text="Post Text:", bg=CARD,
                 font=("Segoe UI", 9, "bold")).grid(row=3, column=0, columnspan=2,
                                                     sticky="w", pady=(8, 2))
        self.post_text = scrolledtext.ScrolledText(left, width=38, height=10,
                                                   wrap=tk.WORD, font=("Segoe UI", 9))
        self.post_text.grid(row=4, column=0, columnspan=2, pady=4, sticky="ew")

        # Char counter
        self.char_count_var = tk.StringVar(value="0 chars")
        self.char_count_lbl = tk.Label(left, textvariable=self.char_count_var, bg=CARD,
                                       fg=MUTED, font=("Segoe UI", 8))
        self.char_count_lbl.grid(row=5, column=0, columnspan=2, sticky="e")
        self.post_text.bind("<KeyRelease>", self._update_char_count)

        # Images
        img_frame = tk.Frame(left, bg=CARD)
        img_frame.grid(row=6, column=0, columnspan=2, pady=6)
        tk.Button(img_frame, text="🖼  Add Images", command=self.add_images,
                  bg="#1877f2", fg="white", relief=tk.FLAT,
                  font=("Segoe UI", 9), padx=10, pady=4).pack(side=tk.LEFT, padx=4)
        tk.Button(img_frame, text="✕  Clear", command=self.clear_images,
                  bg="#e4e6eb", relief=tk.FLAT,
                  font=("Segoe UI", 9), padx=10, pady=4).pack(side=tk.LEFT)
        self.image_label = tk.Label(left, text="No images selected",
                                    bg=CARD, fg=MUTED, font=("Segoe UI", 8))
        self.image_label.grid(row=7, column=0, columnspan=2, pady=2)

        left.columnconfigure(1, weight=1)

        # ── RIGHT ─────────────────────────────────────────────────────────
        right = tk.Frame(tab, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(3, 6), pady=6)
        right.rowconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        # Groups
        grp_frame = tk.LabelFrame(right, text=" Facebook Groups ",
                                  font=("Segoe UI", 10, "bold"),
                                  bg="#ffffff", fg="#1877f2", padx=10, pady=8)
        grp_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 4))

        self.groups_text = scrolledtext.ScrolledText(grp_frame, width=46, height=12,
                                                     wrap=tk.WORD, font=("Courier New", 9))
        self.groups_text.pack(fill=tk.BOTH, expand=True)

        grp_btn_frame = tk.Frame(grp_frame, bg="#ffffff")
        grp_btn_frame.pack(pady=(4, 0))
        tk.Button(grp_btn_frame, text="📂  Import from File",
                  command=self.import_groups_file,
                  bg="#e4e6eb", relief=tk.FLAT,
                  font=("Segoe UI", 9), padx=8, pady=3).pack(side=tk.LEFT, padx=4)
        self.grp_count_lbl = tk.Label(grp_btn_frame, text="0 groups",
                                      bg="#ffffff", fg=MUTED, font=("Segoe UI", 8))
        self.grp_count_lbl.pack(side=tk.LEFT, padx=4)
        self.groups_text.bind("<KeyRelease>", self._update_group_count)

        # Log
        log_frame = tk.LabelFrame(right, text=" Activity Log ",
                                  font=("Segoe UI", 10, "bold"),
                                  bg="#ffffff", fg="#1877f2", padx=10, pady=8)
        log_frame.grid(row=1, column=0, sticky="nsew", pady=(4, 0))

        self.log_text = scrolledtext.ScrolledText(log_frame, width=46, height=12,
                                                  wrap=tk.WORD, state=tk.DISABLED,
                                                  bg="#1a1a2e", fg="#00d4aa",
                                                  font=("Courier New", 9),
                                                  insertbackground="white")
        self.log_text.pack(fill=tk.BOTH, expand=True)

        right.columnconfigure(0, weight=1)

    # ──────────────────────────────────────────────────────────────────────
    def _build_settings_tab(self, nb, CARD, BG):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text="  ⚙️  Settings  ")

        card = tk.LabelFrame(tab, text=" Runtime Settings ",
                             font=("Segoe UI", 10, "bold"),
                             bg=CARD, fg="#1877f2", padx=16, pady=12)
        card.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        def lbl(r, text):
            tk.Label(card, text=text, bg=CARD, font=("Segoe UI", 10)
                     ).grid(row=r, column=0, sticky="w", pady=8, padx=(0, 20))

        # Chrome User Data Dir
        lbl(0, "Chrome User Data Dir:")
        dir_frame = tk.Frame(card, bg=CARD)
        dir_frame.grid(row=0, column=1, sticky="ew")
        tk.Entry(dir_frame, textvariable=self.user_data_dir,
                 width=36, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Button(dir_frame, text="…", width=3,
                  command=self.browse_directory, relief=tk.FLAT,
                  bg="#e4e6eb").pack(side=tk.LEFT, padx=4)

        # Cooldown
        lbl(1, "Cooldown between posts (seconds):")
        cd_frame = tk.Frame(card, bg=CARD)
        cd_frame.grid(row=1, column=1, sticky="w")
        tk.Label(cd_frame, text="Min:", bg=CARD, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Spinbox(cd_frame, from_=safety.MIN_COOLDOWN_FLOOR, to=1800,
                   textvariable=self.cooldown_min_var,
                   width=6, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(2, 12))
        tk.Label(cd_frame, text="Max:", bg=CARD, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Spinbox(cd_frame, from_=safety.MIN_COOLDOWN_FLOOR, to=3600,
                   textvariable=self.cooldown_max_var,
                   width=6, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=2)
        tk.Label(cd_frame, text=f"(minimum {safety.MIN_COOLDOWN_FLOOR}s)",
                 bg=CARD, fg="#65676b", font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=6)

        # ── Account safety ────────────────────────────────────────────────
        def spin_row(r, text, var, lo, hi, hint):
            lbl(r, text)
            f = tk.Frame(card, bg=CARD)
            f.grid(row=r, column=1, sticky="w")
            tk.Spinbox(f, from_=lo, to=hi, textvariable=var, width=6,
                       font=("Segoe UI", 9)).pack(side=tk.LEFT)
            tk.Label(f, text=hint, bg=CARD, fg="#65676b",
                     font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=6)

        spin_row(2, "Daily post limit (24 h):", self.daily_cap_var, 1, 100,
                 "counted across all runs")
        spin_row(3, "Max posts per run:", self.max_per_run_var, 1, 100, "")
        spin_row(4, "Long break after every:", self.break_every_var, 1, 50,
                 "posts (10–20 min break)")
        spin_row(5, "Skip repeat posts for:", self.dup_days_var, 0, 60,
                 "days (same text to same group; 0 = off)")
        lbl(6, "Shuffle group order:")
        tk.Checkbutton(card, variable=self.shuffle_var, bg=CARD,
                       text="randomize order each run").grid(row=6, column=1, sticky="w")

        # Save / Load config
        lbl(7, "Configuration:")
        cfg_frame = tk.Frame(card, bg=CARD)
        cfg_frame.grid(row=7, column=1, sticky="w")
        tk.Button(cfg_frame, text="💾  Save Config",
                  command=self.save_config, bg="#1877f2", fg="white",
                  relief=tk.FLAT, font=("Segoe UI", 9), padx=10, pady=4
                  ).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(cfg_frame, text="📂  Load Config",
                  command=self.load_config_dialog, bg="#e4e6eb",
                  relief=tk.FLAT, font=("Segoe UI", 9), padx=10, pady=4
                  ).pack(side=tk.LEFT)

        card.columnconfigure(1, weight=1)

    # ──────────────────────────────────────────────────────────────────────
    def _build_social_icons(self, parent, BG):
        """Social icon links — placed inside action bar (right side)."""
        icon_frame = tk.Frame(parent, bg=BG)
        icon_frame.pack(side=tk.RIGHT, padx=(0, 8))

        def open_link(url):
            webbrowser.open(url)

        def load_icon(path):
            abs_path = resource_path(path)
            if not os.path.exists(abs_path) or not PIL_AVAILABLE:
                return None
            img = Image.open(abs_path).resize((22, 22), Image.LANCZOS)
            return ImageTk.PhotoImage(img)

        self.icons = {}
        self.icons["linkedin"] = load_icon("icons/linkedin_icon.png")
        self.icons["github"]   = load_icon("icons/github_icon.png")
        self.icons["gmail"]    = load_icon("icons/gmail_icon.png")

        links = [
            ("linkedin", "https://www.linkedin.com/in/asad-ijaz-data-scientist/"),
            ("github",   "https://github.com/mirzaasadijaz"),
            ("gmail",    "https://mail.google.com/mail/?view=cm&fs=1&to=mirzaasadijaz@gmail.com"),
        ]
        for key, url in links:
            if self.icons.get(key):
                lbl = tk.Label(icon_frame, image=self.icons[key], cursor="hand2", bg=BG)
                lbl.pack(side=tk.LEFT, padx=4)
                lbl.bind("<Button-1>", lambda e, u=url: open_link(u))
            else:
                # Fallback text link if icon file missing
                text_map = {"linkedin": "in", "github": "gh", "gmail": "✉"}
                lbl = tk.Label(icon_frame, text=text_map.get(key, key),
                               cursor="hand2", bg=BG, fg="#1877f2",
                               font=("Segoe UI", 9, "underline"))
                lbl.pack(side=tk.LEFT, padx=4)
                lbl.bind("<Button-1>", lambda e, u=url: open_link(u))

    # ══════════════════════════════════════════════════════════════════════
    # UI helpers / events
    # ══════════════════════════════════════════════════════════════════════
    def _toggle_pass(self):
        self.pass_entry.config(show="" if self.show_pass_var.get() else "*")

    def _on_login_mode_change(self):
        """Show/hide credential fields based on selected login mode."""
        if self.login_mode_var.get() == "auto":
            self._cred_frame.grid()
        else:
            self._cred_frame.grid_remove()

    def _update_char_count(self, _event=None):
        txt = self.post_text.get("1.0", tk.END).strip()
        n = len(txt)
        over = self.background_var.get() and n > 125
        color = "#fa3e3e" if over else "#65676b"
        self.char_count_var.set(f"{n} chars" + ("  (will be cut to 125)" if over else ""))
        self.char_count_lbl.config(fg=color)

    def _update_group_count(self, _event=None):
        groups, invalid = safety.parse_groups(self.groups_text.get("1.0", tk.END))
        txt = f"{len(groups)} groups"
        if invalid:
            txt += f"  ({len(invalid)} invalid)"
        self.grp_count_lbl.config(text=txt)

    def browse_directory(self):
        d = filedialog.askdirectory()
        if d:
            self.user_data_dir.set(d)

    def add_images(self):
        files = filedialog.askopenfilenames(
            title="Select Images",
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.gif")]
        )
        if files:
            for f in files:
                if f not in self.image_paths:
                    self.image_paths.append(f)
            self.image_label.config(text=f"{len(self.image_paths)} image(s) selected")

    def clear_images(self):
        self.image_paths = []
        self.image_label.config(text="No images selected")

    def import_groups_file(self):
        path = filedialog.askopenfilename(
            title="Import Groups",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if path:
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    content = f.read()
            except (OSError, UnicodeDecodeError) as e:
                messagebox.showerror("Import failed", f"Could not read file:\n{e}")
                return
            self.groups_text.delete("1.0", tk.END)
            self.groups_text.insert("1.0", content.strip())
            self._update_group_count()
            self.log(f"📂 Imported groups from: {os.path.basename(path)}")

    def clear_log(self):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state=tk.DISABLED)

    def export_log(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")],
            initialfile=f"fb_poster_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        )
        if path:
            content = self.log_text.get("1.0", tk.END)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            messagebox.showinfo("Exported", f"Log saved to:\n{path}")

    # ══════════════════════════════════════════════════════════════════════
    # Config save / load
    # ══════════════════════════════════════════════════════════════════════
    def save_config(self):
        cfg = {
            "email":        self.email_var.get(),
            "user_data_dir": self.user_data_dir.get(),
            "login_mode":   self.login_mode_var.get(),
            "anonymous":    self.anonymous_var.get(),
            "background":   self.background_var.get(),
            "cooldown_min": self._int(self.cooldown_min_var, 90),
            "cooldown_max": self._int(self.cooldown_max_var, 180),
            "daily_cap":    self._int(self.daily_cap_var, 20),
            "max_per_run":  self._int(self.max_per_run_var, 15),
            "break_every":  self._int(self.break_every_var, 5),
            "dup_days":     self._int(self.dup_days_var, 7),
            "shuffle":      self.shuffle_var.get(),
            "groups":       self.groups_text.get("1.0", tk.END).strip(),
        }
        # The password is never written to disk.
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
        except OSError as e:
            messagebox.showerror("Save failed", f"Could not save config:\n{e}")
            return
        messagebox.showinfo("Saved", f"Config saved to {CONFIG_FILE}")

    @staticmethod
    def _int(var, default):
        """IntVar.get() raises TclError when a spinbox is empty or not a number."""
        try:
            return int(var.get())
        except (tk.TclError, ValueError):
            return default

    def _load_config(self, path=None, show_errors=False):
        path = path or CONFIG_FILE
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self.email_var.set(cfg.get("email", ""))
                self.user_data_dir.set(cfg.get("user_data_dir", r"C:\selenium_profile"))
                self.login_mode_var.set(cfg.get("login_mode", "auto"))
                self._on_login_mode_change()
                self.anonymous_var.set(cfg.get("anonymous", False))
                self.background_var.set(cfg.get("background", False))
                lo, hi = safety.effective_cooldown_range(cfg.get("cooldown_min", 90),
                                                         cfg.get("cooldown_max", 180))
                self.cooldown_min_var.set(lo)
                self.cooldown_max_var.set(hi)
                self.daily_cap_var.set(cfg.get("daily_cap", 20))
                self.max_per_run_var.set(cfg.get("max_per_run", 15))
                self.break_every_var.set(cfg.get("break_every", 5))
                self.dup_days_var.set(cfg.get("dup_days", 7))
                self.shuffle_var.set(cfg.get("shuffle", True))
                groups = cfg.get("groups", "")
                if groups:
                    self.groups_text.delete("1.0", tk.END)
                    self.groups_text.insert("1.0", groups)
                    self._update_group_count()
                return True
            except Exception as e:
                if show_errors:
                    messagebox.showerror("Load failed", f"Could not read config:\n{e}")
        return False

    def load_config_dialog(self):
        path = filedialog.askopenfilename(
            title="Load Config",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        # Load from the chosen file without silently redirecting future saves there.
        if path and self._load_config(path, show_errors=True):
            messagebox.showinfo("Loaded", f"Config loaded from:\n{path}")

    # ══════════════════════════════════════════════════════════════════════
    # Logging (always called from main thread via root.after)
    # ══════════════════════════════════════════════════════════════════════
    def log(self, message):
        ts  = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}\n"
        self.root.after(0, self._append_log, line)

    def _append_log(self, line):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, line)
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _set_status(self, msg):
        self.root.after(0, self.status_var.set, msg)

    def _update_progress(self, current, total):
        def _do():
            pct = int(current / total * 100) if total else 0
            self.progress["value"] = pct
            self.progress_label.config(text=f"Group {current} of {total}  ({pct}%)")
        self.root.after(0, _do)

    def _update_chips(self):
        def _do():
            self.ok_chip.config(text=f"✅  {self.success_count}")
            self.fail_chip.config(text=f"❌  {self.fail_count + self.skip_count}")
        self.root.after(0, _do)

    # ══════════════════════════════════════════════════════════════════════
    # Validation
    # ══════════════════════════════════════════════════════════════════════
    def validate_inputs(self):
        if not SELENIUM_AVAILABLE:
            messagebox.showerror("Missing dependency",
                                 "Selenium is not installed.\n  pip install selenium")
            return False

        if self.login_mode_var.get() == "auto":
            if not self.email_var.get().strip():
                messagebox.showerror("Error", "Please enter your Facebook email.")
                return False
            if not self.password_var.get():
                messagebox.showerror("Error", "Please enter your Facebook password.")
                return False

        if not self.post_text.get("1.0", tk.END).strip():
            messagebox.showerror("Error", "Please enter post text.")
            return False

        groups, invalid = safety.parse_groups(self.groups_text.get("1.0", tk.END))
        if not groups:
            messagebox.showerror("Error", "Please enter at least one valid group ID or group URL.")
            return False
        if invalid:
            preview = "\n".join(invalid[:5]) + ("\n…" if len(invalid) > 5 else "")
            if not messagebox.askyesno(
                    "Invalid group lines",
                    f"{len(invalid)} line(s) are not valid group IDs/URLs and will be ignored:\n\n"
                    f"{preview}\n\nContinue anyway?"):
                return False

        try:
            mn, mx = int(self.cooldown_min_var.get()), int(self.cooldown_max_var.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Error", "Cooldown Min and Max must be whole numbers.")
            return False
        if mn > mx:
            messagebox.showerror("Error", "Cooldown Min must be ≤ Cooldown Max.")
            return False

        for var, name in ((self.daily_cap_var, "Daily post limit"),
                          (self.max_per_run_var, "Max posts per run"),
                          (self.break_every_var, "Long break after every"),
                          (self.dup_days_var, "Skip repeat posts for")):
            try:
                int(var.get())
            except (tk.TclError, ValueError):
                messagebox.showerror("Error", f"'{name}' must be a whole number.")
                return False

        missing = [p for p in self.image_paths if not os.path.exists(p)]
        if missing and not self.background_var.get():
            messagebox.showerror("Missing images",
                                 "These images no longer exist:\n" + "\n".join(missing[:5]))
            return False
        return True

    def _snapshot_config(self):
        """Read every Tk variable here, on the main thread.
        Tkinter is not thread-safe, so the worker thread must never call .get()."""
        groups, _ = safety.parse_groups(self.groups_text.get("1.0", tk.END))
        if self.shuffle_var.get():
            random.shuffle(groups)
        cd_min, cd_max = safety.effective_cooldown_range(
            self._int(self.cooldown_min_var, 90), self._int(self.cooldown_max_var, 180))
        settings = SafetySettings(
            daily_cap=self._int(self.daily_cap_var, 20),
            max_per_run=self._int(self.max_per_run_var, 15),
            long_break_every=self._int(self.break_every_var, 5),
            duplicate_window_days=self._int(self.dup_days_var, 7),
        ).clamp()
        return {
            "email":       self.email_var.get().strip(),
            "password":    self.password_var.get(),
            "login_mode":  self.login_mode_var.get(),
            "anonymous":   self.anonymous_var.get(),
            "background":  self.background_var.get(),
            "text":        self.post_text.get("1.0", tk.END).strip(),
            "images":      [p for p in self.image_paths if os.path.exists(p)],
            "user_data_dir": self.user_data_dir.get().strip(),
            "cd_min":      cd_min,
            "cd_max":      cd_max,
            "groups":      groups,
            "safety":      settings,
        }

    # ══════════════════════════════════════════════════════════════════════
    # Start / Stop
    # ══════════════════════════════════════════════════════════════════════
    def start_posting(self):
        if self.is_running:
            return
        if not self.validate_inputs():
            return

        cfg = self._snapshot_config()
        st  = cfg["safety"]

        used_today = self.history.posts_in_last_24h()
        if used_today >= st.daily_cap:
            messagebox.showwarning(
                "Daily limit reached",
                f"You already posted {used_today} times in the last 24 hours "
                f"(limit {st.daily_cap}).\nTry again later.")
            return

        self._run_cfg                = cfg
        self.groups                  = cfg["groups"]
        self.is_running              = True
        self.success_count           = 0
        self.fail_count              = 0
        self.skip_count              = 0
        self.consecutive_failures    = 0
        self._stop_event.clear()
        self._pause_event.clear()

        # ── Create timestamped CSV for this session ───────────────────────
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        try:
            os.makedirs(RESULTS_DIR, exist_ok=True)
            self.csv_path = os.path.join(RESULTS_DIR, f"fb_poster_results_{ts}.csv")
            with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(["Datetime", "Group ID", "Status", "Note"])
            self.log(f"📄  Results CSV: {self.csv_path}")
        except OSError as e:
            self.csv_path = None
            self.log(f"⚠️  Could not create results CSV ({e}) — continuing without it.")

        self.log(f"🛡️  Safety: cooldown {cfg['cd_min']}–{cfg['cd_max']}s, "
                 f"{st.max_per_run}/run, {st.daily_cap}/day "
                 f"({used_today} used), break every {st.long_break_every} posts.")

        self.start_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        self.pause_btn.config(state=tk.NORMAL)
        self.status_var.set("Running…")
        self.progress["value"] = 0
        self._update_chips()

        threading.Thread(target=self._run_posting, daemon=True).start()

    def stop_posting(self):
        self._stop_event.set()
        self._pause_event.clear()   # unblock thread so it can see stop
        self.pause_btn.config(text="⏸  Pause", bg="#e4e6eb", fg="#333")
        self.log("🛑 Stop requested — will halt after current group.")
        self._set_status("Stopping…")

    def _on_close(self):
        """Closing the window used to kill the worker and leave Chrome running."""
        if self.is_running:
            if not messagebox.askyesno("Quit", "Posting is still running. Stop and quit?"):
                return
            self._stop_event.set()
            self._pause_event.clear()
        drv = self.driver
        self.driver = None
        if drv is not None:
            try:
                drv.quit()
            except Exception:
                pass
        self.root.destroy()

    def toggle_pause(self):
        if self._pause_event.is_set():
            # ── Resume ────────────────────────────────────────────────────
            self._pause_event.clear()
            self.pause_btn.config(text="⏸  Pause", bg="#e4e6eb", fg="#333")
            self._set_status("Running…")
            self.log("▶️  Resumed.")
        else:
            # ── Pause ─────────────────────────────────────────────────────
            self._pause_event.set()
            self.pause_btn.config(text="▶  Resume", bg="#f5a623", fg="white")
            self._set_status("⏸  Paused — click Resume to continue.")
            self.log("⏸  Paused — click Resume to continue.")

    def _pause_check(self):
        """Call this in the background thread at safe checkpoints.
        Blocks until resumed or stopped. Returns True if stopped."""
        while self._pause_event.is_set():
            if self._stop_event.is_set():
                return True
            time.sleep(0.5)
        return self._stop_event.is_set()

    def _sleep(self, seconds):
        """Interruptible sleep that honours Pause and Stop. Returns True if stopped."""
        end = time.time() + seconds
        while time.time() < end:
            if self._stop_event.is_set():
                return True
            if self._pause_event.is_set():
                paused_at = time.time()
                if self._pause_check():
                    return True
                end += time.time() - paused_at   # don't eat the delay while paused
            time.sleep(min(0.5, max(0.0, end - time.time())))
        return self._stop_event.is_set()

    def _finish_ui(self):
        def _do():
            self.start_btn.config(state=tk.NORMAL)
            self.stop_btn.config(state=tk.DISABLED)
            self.pause_btn.config(state=tk.DISABLED, text="⏸  Pause", bg="#e4e6eb", fg="#333")
            self._pause_event.clear()
        self.root.after(0, _do)

    # ══════════════════════════════════════════════════════════════════════
    # Core automation (background thread)
    # ══════════════════════════════════════════════════════════════════════
    def _run_posting(self):
        cfg    = self._run_cfg
        st     = cfg["safety"]
        groups = cfg["groups"]
        TOTAL  = len(groups)
        driver = None
        stop_reason = None

        # ── Chrome options ────────────────────────────────────────────────
        options = Options()
        if cfg["user_data_dir"]:
            options.add_argument(f"--user-data-dir={cfg['user_data_dir']}")
        options.add_argument("--disable-notifications")
        options.add_argument("--start-maximized")
        options.add_argument("--disable-blink-features=AutomationControlled")
        # NOTE: "--no-sandbox" was removed. It turns off Chrome's security
        # sandbox and is only needed inside Docker/root containers.
        options.add_argument("--disable-dev-shm-usage")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)

        self.log("🚀  Launching Chrome…")

        try:
            try:
                driver = webdriver.Chrome(options=options)
            except Exception as e:
                msg = str(e).splitlines()[0] if str(e) else repr(e)
                self.log(f"❌  Could not start Chrome: {msg}")
                if "user data directory is already in use" in str(e).lower():
                    self.log("   Close any other Chrome window using this profile and try again.")
                return
            self.driver = driver
            wait    = WebDriverWait(driver, 25)
            actions = ActionChains(driver)

            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument",
                {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"}
            )

            if not self._login(driver, wait, cfg):
                return

            self.log(f"\n🎭 Anonymous: {'ON' if cfg['anonymous'] else 'OFF'}")
            self.log(f"🎨 Background: {'ON' if cfg['background'] else 'OFF'}\n")

            posted_this_run = 0

            # ── Group loop ────────────────────────────────────────────────
            for idx, group in enumerate(groups, start=1):
                if self._pause_check():
                    self.log("🛑  Stopped by user.")
                    break

                # ── Hard limits ───────────────────────────────────────────
                if posted_this_run >= st.max_per_run:
                    self.log(f"🛡️  Reached {st.max_per_run} posts for this run — stopping. "
                             "Run again later for the remaining groups.")
                    break
                used = self.history.posts_in_last_24h()
                if used >= st.daily_cap:
                    self.log(f"🛡️  Daily limit reached ({used}/{st.daily_cap} in 24 h) — stopping.")
                    break

                self._update_progress(idx, TOTAL)
                self._set_status(f"Group {idx}/{TOTAL}: {group}")
                self.log(f"\n[{idx}/{TOTAL}]  ➜  {group}")

                if self.history.was_posted_recently(group, cfg["text"], st.duplicate_window_days):
                    note = (f"Same text already posted here in the last "
                            f"{st.duplicate_window_days} days")
                    self.log(f"   ⏭️  {note} — skipping.")
                    self.skip_count += 1
                    self._update_chips()
                    self._csv_write(group, "Skipped", note)
                    continue   # nothing was loaded, no delay needed

                outcome, note = self._post_to_group(driver, wait, actions, group, cfg)

                if outcome == "success":
                    self.history.record(group, cfg["text"])
                    posted_this_run += 1
                    self.consecutive_failures = 0
                    self.success_count += 1
                    self._update_chips()
                    self.log("   ✅  POST SUCCESSFUL")
                    self._csv_write(group, "Success", note)

                elif outcome == "skipped":
                    self.skip_count += 1
                    self._update_chips()
                    self.log(f"   ⚠️  {note} — skipping.")
                    self._csv_write(group, "Skipped", note)

                elif outcome == "stop":
                    self.fail_count += 1
                    self._update_chips()
                    self._csv_write(group, "Failed", note)
                    self._write_failed_groups_txt(group, note)
                    stop_reason = note
                    break

                else:   # "failed" or "transient"
                    self.fail_count += 1
                    self.consecutive_failures += 1
                    self._update_chips()
                    self.log(f"   ❌  {note}")
                    self._csv_write(group, "Failed", note[:300])
                    self._write_failed_groups_txt(group, note)
                    if self.consecutive_failures >= st.max_consecutive_failures:
                        stop_reason = (f"{self.consecutive_failures} failures in a row — "
                                       "stopping to protect the account")
                        break

                if idx == TOTAL:
                    break

                # ── Delay before the next group ───────────────────────────
                # Delays now apply after failures and skips too. Before, a
                # failure moved on to the next group instantly, which made the
                # pattern faster (and more bot-like) exactly when FB was unhappy.
                if outcome == "success" and posted_this_run % st.long_break_every == 0:
                    delay = random.uniform(st.long_break_min, st.long_break_max)
                    self.log(f"   ☕  Long break: {int(delay // 60)} min {int(delay % 60)} s "
                             f"after {posted_this_run} posts…")
                elif outcome == "skipped":
                    delay = random.uniform(15, 40)
                    self.log(f"   Waiting {int(delay)}s…")
                else:
                    delay = safety.next_cooldown(cfg["cd_min"], cfg["cd_max"],
                                                 self.consecutive_failures)
                    extra = " (backing off after failure)" if self.consecutive_failures else ""
                    self.log(f"   Cooling down {int(delay)}s{extra}…")
                if self._sleep(delay):
                    self.log("🛑  Stopped by user.")
                    break

            if stop_reason:
                self.log(f"\n🛑  STOPPED TO PROTECT YOUR ACCOUNT: {stop_reason}")
                self.log("   Wait at least 24 hours and check Facebook for any warnings "
                         "before running again.")

            self.log(f"\n🏁  Done.  ✅ {self.success_count} posted  "
                     f"❌ {self.fail_count} failed  ⏭️ {self.skip_count} skipped")
            if self.csv_path:
                self.log(f"📄  Full results saved → {os.path.abspath(self.csv_path)}")

        except Exception as e:
            self.log(f"❌  Fatal error: {e}\n{traceback.format_exc()}")
        finally:
            # Always close Chrome — previously it stayed open when login was
            # stopped/failed or a fatal error happened.
            if driver is not None:
                try:
                    driver.quit()
                except Exception:
                    pass
            self.driver = None
            self.is_running = False
            self._finish_ui()
            self._set_status(f"Finished — ✅ {self.success_count}  ❌ {self.fail_count}  "
                             f"⏭️ {self.skip_count}" + ("  (stopped by safety check)" if stop_reason else ""))

    # ──────────────────────────────────────────────────────────────────────
    def _login(self, driver, wait, cfg) -> bool:
        # Step 1: Always open /login page first (works for both modes).
        # Step 2: After credentials submitted (or user logs in manually),
        #         wait until URL becomes facebook.com/ or facebook.com/home.php
        #         — this also handles human-verification / 2FA pages naturally.
        self.log("🌐  Opening Facebook login page…")
        driver.get("https://www.facebook.com/login")
        if self._sleep(random.uniform(4, 6)):
            return False

        if self._is_home_page(driver):
            self.log("ℹ️  Already logged in (saved session) — proceeding.")
            return True

        if cfg["login_mode"] == "auto":
            try:
                email_inp = wait.until(EC.presence_of_element_located(
                    (By.CSS_SELECTOR, "input[name='email']")
                ))
                email_inp.click()
                email_inp.clear()
                for ch in cfg["email"]:
                    email_inp.send_keys(ch)
                    time.sleep(random.uniform(0.04, 0.10))
                time.sleep(random.uniform(0.8, 1.4))

                pass_inp = wait.until(EC.presence_of_element_located(
                    (By.CSS_SELECTOR, "input[name='pass']")
                ))
                pass_inp.click()
                pass_inp.clear()
                for ch in cfg["password"]:
                    pass_inp.send_keys(ch)
                    time.sleep(random.uniform(0.04, 0.10))
                time.sleep(random.uniform(0.8, 1.4))

                # Pressing Enter in the password field works whether the
                # login button is a <button> or a <div role=button>.
                pass_inp.send_keys(Keys.ENTER)
                self.log("🔐  Credentials submitted — waiting for home page…")
                self.log("⏳  If Facebook asks for 2FA or verification, complete it in Chrome.")
            except Exception as e:
                self.log(f"⚠️  Auto-login error: {str(e).splitlines()[0] if str(e) else e}")
                self.log("⏳  Please finish logging in manually in the Chrome window…")
        else:
            self.log("👤  MANUAL LOGIN — Please log in in the Chrome window.")
            self.log("⏳  Waiting until you reach the home/feed page…")
            self._set_status("Waiting for manual login…")

        if not self._wait_for_home(driver):
            self.log("🛑  Login not completed — aborting.")
            return False
        self.log("✅  Logged in successfully!")
        return True

    # ──────────────────────────────────────────────────────────────────────
    def _post_to_group(self, driver, wait, actions, group, cfg):
        """Post to one group. Returns (outcome, note) where outcome is
        "success", "skipped", "failed", "transient" or "stop"."""
        outcome, note = "failed", ""
        try:
            self._safe_get(driver, f"https://www.facebook.com/groups/{group}")
            time.sleep(random.uniform(6, 10))

            if safety.is_checkpoint_url(driver.current_url):
                return "stop", f"Facebook redirected to a checkpoint/login page ({driver.current_url[:80]})"
            kind, text = self._scan_for_warning(driver, cfg["text"])
            if kind == "stop":
                return "stop", f"Facebook warning: {text}"

            self._close_chat_windows(driver)

            # ── Open post box ─────────────────────────────────────────────
            self.log("   Clicking Write something / post box...")
            try:
                post_box = WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.XPATH,
                    "//div[@role='button']//span[contains(text(),'Write') or "
                    "contains(text(),'Escribe') or contains(text(),'Crear')]"
                )))
            except Exception:
                # Only now decide whether the group itself is unavailable.
                # Checking the whole page source up front caused false skips,
                # because "This content isn't available" also appears inside
                # normal feeds (shared posts whose original was deleted).
                if safety.find_pattern(self._main_text(driver), safety.UNAVAILABLE_PATTERNS):
                    return "skipped", "Group page unavailable (deleted, private, or you were removed)"
                return "failed", ("Post box not found — you may not be a member, "
                                  "or posting is turned off in this group")
            post_box.click()
            time.sleep(random.uniform(4, 6))

            # ── Anonymous toggle ──────────────────────────────────────────
            if cfg["anonymous"]:
                self._enable_anonymous(driver, wait, actions)

            # ── Focus textbox ─────────────────────────────────────────────
            self.log("   Focusing post textbox...")
            try:
                textbox = wait.until(EC.presence_of_element_located((By.XPATH,
                    "//div[@role='dialog']//div[@role='textbox' and @contenteditable='true']"
                )))
            except Exception:
                return "failed", "Post textbox not found inside dialog"
            actions.move_to_element(textbox).click().perform()
            time.sleep(random.uniform(1, 2))

            # ── Text ──────────────────────────────────────────────────────
            text_to_paste = cfg["text"]
            if cfg["background"]:
                if len(text_to_paste) > 125:
                    self.log("   ✂️  Text cut to 125 characters for background mode.")
                text_to_paste = text_to_paste[:125]
                self._apply_background(driver, wait)

            self._insert_text(driver, textbox, text_to_paste)
            self.log("   Text inserted.")
            time.sleep(random.uniform(3, 4))

            self._close_chat_windows(driver)

            # ── Image upload ──────────────────────────────────────────────
            if not cfg["background"] and cfg["images"]:
                self._upload_images(driver, wait, cfg["images"])

            # ── Click Post/Submit ─────────────────────────────────────────
            time.sleep(random.uniform(2, 3))
            self._click_post_button(driver, wait, actions)

            outcome, note = self._wait_post_result(driver, cfg["text"])
            return outcome, note

        except Exception as e:
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            outcome, note = "failed", msg[:300]
            return outcome, note
        finally:
            if outcome != "success":
                self._discard_composer(driver)

    # ══════════════════════════════════════════════════════════════════════
    # Selenium helper methods
    # ══════════════════════════════════════════════════════════════════════

    def _is_home_page(self, driver) -> bool:
        """Return True if current URL is facebook.com/home.php or facebook.com/ (root)."""
        try:
            url = driver.current_url.rstrip("/").lower()
            return url in (
                "https://www.facebook.com",
                "https://www.facebook.com/home.php",
                "https://facebook.com",
                "https://facebook.com/home.php",
            )
        except Exception:
            return False

    def _wait_for_home(self, driver, poll_interval=3, timeout=600) -> bool:
        """
        Block until the browser URL becomes facebook.com/ or facebook.com/home.php.
        Works for BOTH auto-login (after submit) and manual login (user types creds).
        Also handles 2FA / human-verification pages — just waits them out.
        Respects Stop and Pause buttons.
        Returns True when home reached, False on stop/timeout.
        """
        deadline = time.time() + timeout
        attempt  = 0

        while time.time() < deadline:
            if self._stop_event.is_set():
                return False
            if self._pause_event.is_set():
                time.sleep(0.5)
                continue

            attempt += 1
            try:
                if self._is_home_page(driver):
                    return True

                url = driver.current_url.lower()
                if attempt % 5 == 1:
                    self.log(f"   ⏳  Waiting for home… [{attempt}] current: {url[:60]}")

            except Exception:
                pass  # driver briefly unavailable during navigation

            time.sleep(poll_interval)

        self.log("⏰  Wait for home page timed out (10 min).")
        return False

    def _csv_write(self, group: str, status: str, note: str):
        """Append one result row to the session CSV file."""
        if not self.csv_path:
            return
        try:
            with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow([
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    group,
                    status,
                    note,
                ])
        except Exception as e:
            self.log(f"⚠️  CSV write error: {e}")

    def _close_chat_windows(self, driver):
        try:
            btns = driver.find_elements(By.XPATH,
                "//div[@aria-label='Close chat' or @aria-label='Close tab' "
                "or @aria-label='Cerrar chat']")
            for btn in btns:
                driver.execute_script("arguments[0].click();", btn)
                self.log("   🧹  Closed stray chat window.")
                time.sleep(random.uniform(0.9, 1.3))
        except Exception:
            pass

    def _enable_anonymous(self, driver, wait, actions):
        self.log("   🎭  Trying to enable anonymous posting…")
        toggle = None

        # Strategy 1 – walk up from label text
        try:
            spans = driver.find_elements(By.XPATH,
                "//div[@role='dialog']//span[contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ',"
                "'abcdefghijklmnopqrstuvwxyz'),'anonymously')]")
            if spans:
                for level in range(1, 8):
                    parent = spans[0]
                    for _ in range(level):
                        parent = parent.find_element(By.XPATH, "..")
                    if parent.get_attribute("role") in ("switch", "button", "checkbox"):
                        toggle = parent
                        self.log(f"   ✓  Toggle found (level {level})")
                        break
        except Exception:
            pass

        # Strategy 2 – scan all switches in dialog
        if not toggle:
            try:
                switches = driver.find_elements(By.XPATH,
                    "//div[@role='dialog']//*[@role='switch' or "
                    "(@type='checkbox' and @role='switch')]")
                for sw in switches:
                    label = (sw.get_attribute("aria-label") or "").lower()
                    if "anonym" in label:
                        toggle = sw
                        self.log("   ✓  Toggle found via aria-label")
                        break
            except Exception:
                pass

        # Strategy 3 – clickable row containing the word
        if not toggle:
            try:
                containers = driver.find_elements(By.XPATH,
                    "//div[@role='dialog']//div[contains(.,'Post anonymously')]")
                for c in containers[:5]:
                    if c.get_attribute("tabindex") or c.get_attribute("role") in ("button","switch"):
                        toggle = c
                        self.log("   ✓  Toggle found via container row")
                        break
            except Exception:
                pass

        if toggle:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", toggle)
            time.sleep(0.8)
            if toggle.get_attribute("aria-checked") != "true":
                try:
                    actions.move_to_element(toggle).pause(0.4).click().perform()
                except Exception:
                    driver.execute_script("arguments[0].click();", toggle)
                time.sleep(random.uniform(2, 3))
                # Dismiss "Got it" popup if present
                try:
                    got_it = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.XPATH,
                        "//div[@role='button'][.//span[text()='Got it' or text()='Entendido']]"
                        " | //span[text()='Got it']//ancestor::div[@role='button'][1]"
                    )))
                    got_it.click()
                    time.sleep(random.uniform(1, 2))
                    self.log("   ✅  'Got it' popup dismissed")
                except Exception:
                    pass
                self.log("   ✅  Anonymous posting ENABLED")
            else:
                self.log("   ℹ️  Anonymous already ON")
        else:
            self.log("   ⚠️  Anonymous toggle not found — group may not support it.")

    def _apply_background(self, driver, wait):
        self.log("   🎨  Selecting background…")
        try:
            btn = wait.until(EC.element_to_be_clickable(
                (By.XPATH, "//div[@aria-label='Show Background Options']")
            ))
            btn.click()
            time.sleep(2)
            choices = ["purple magenta", "red blue", "yellow", "green"]
            choice  = random.choice(choices)
            bg_btn  = wait.until(EC.element_to_be_clickable(
                (By.XPATH, f"//*[contains(@aria-label,'{choice}')]")
            ))
            bg_btn.click()
            time.sleep(2)
            self.log(f"   ✅  Background '{choice}' selected")
        except Exception as e:
            self.log(f"   ⚠️  Background selection failed: {e}")

    def _upload_images(self, driver, wait, paths):
        """Attach images. Raises on failure so the group is marked Failed instead
        of silently publishing the post without its images (old behaviour)."""
        self.log("   🖼️  Uploading images…")
        abs_paths = [os.path.abspath(p) for p in paths if os.path.exists(p)]
        if not abs_paths:
            raise Exception("None of the selected images exist on disk")
        try:
            file_input = wait.until(EC.presence_of_element_located(
                (By.XPATH, "//div[@role='dialog']//input[@type='file']")
            ))
        except Exception:
            raise Exception("Image upload field not found in the post dialog")
        file_input.send_keys("\n".join(abs_paths))
        self.log(f"   ✅  {len(abs_paths)} image(s) attached")
        time.sleep(5 + len(abs_paths) * 3)

    def _safe_get(self, driver, url):
        """driver.get() that survives a leftover 'Leave page?' browser alert
        from a half-written post (which used to break every following group)."""
        self._accept_alert(driver)
        try:
            driver.get(url)
        except UnexpectedAlertPresentException:
            self._accept_alert(driver)
            driver.get(url)

    @staticmethod
    def _accept_alert(driver):
        try:
            driver.switch_to.alert.accept()
            time.sleep(0.5)
        except (NoAlertPresentException, WebDriverException):
            pass

    @staticmethod
    def _main_text(driver) -> str:
        """Visible text of the page's main area (falls back to <body>)."""
        for xp in ("//div[@role='main']", "//body"):
            try:
                els = driver.find_elements(By.XPATH, xp)
                if els:
                    return els[0].text or ""
            except WebDriverException:
                continue
        return ""

    @staticmethod
    def _scan_for_warning(driver, own_text: str = ""):
        """Look for Facebook warnings in dialogs/alerts only (not the whole page,
        so other people's posts in the feed can't trigger false alarms).
        Returns (kind, text) where kind is "stop", "transient" or None."""
        texts = []
        try:
            els = driver.find_elements(
                By.XPATH,
                "//div[@role='dialog'] | //div[@role='alertdialog'] | //div[@role='alert']")
            for el in els:
                try:
                    t = (el.text or "").strip()
                except WebDriverException:
                    continue
                if t:
                    texts.append(t)
        except WebDriverException:
            return None, None
        blob = "\n".join(texts)
        if own_text:
            blob = blob.replace(own_text, " ")   # ignore our own post text
        kind = safety.classify_message(blob)
        if not kind:
            return None, None
        pats = safety.STOP_PATTERNS if kind == "stop" else safety.TRANSIENT_PATTERNS
        pat = safety.find_pattern(blob, pats)
        # Return the line that contains the matched phrase, for the log / CSV.
        for line in blob.splitlines():
            if pat and pat.lower() in line.lower():
                return kind, line.strip()[:300]
        return kind, pat

    def _insert_text(self, driver, textbox, text):
        """Paste the post text. Restores the user's clipboard afterwards and uses
        Cmd on macOS (Ctrl+V did nothing there)."""
        pasted = False
        if pyperclip:
            previous = None
            try:
                previous = pyperclip.paste()
            except Exception:
                pass
            try:
                pyperclip.copy(text)
                time.sleep(0.4)
                mod = Keys.COMMAND if sys.platform == "darwin" else Keys.CONTROL
                ActionChains(driver).key_down(mod).send_keys("v").key_up(mod).perform()
                time.sleep(1)
                pasted = bool((textbox.text or "").strip())
            except Exception as e:
                self.log(f"   ⚠️  Clipboard paste failed ({e}) — typing instead.")
            finally:
                if previous is not None:
                    try:
                        pyperclip.copy(previous)
                    except Exception:
                        pass
        if not pasted:
            if any(ord(c) > 0xFFFF for c in text):
                raise Exception("Could not paste text, and ChromeDriver cannot type emoji. "
                                "Install pyperclip (pip install pyperclip).")
            textbox.send_keys(text)

    def _wait_post_result(self, driver, own_text, timeout=30):
        """After clicking Post, wait for the composer to close (= posted) while
        watching for Facebook warnings. The old code waited a fixed 4 s and
        counted the post as successful if no error text was seen yet."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(1.5)
            if safety.is_checkpoint_url(driver.current_url):
                return "stop", "Facebook redirected to a checkpoint page after posting"
            kind, text = self._scan_for_warning(driver, own_text)
            if kind == "stop":
                self.log(f"   🛑  Facebook warning: {text}")
                return "stop", f"Facebook warning: {text}"
            if kind == "transient":
                return "transient", f"Facebook error: {text}"
            if driver.find_elements(By.XPATH, "//div[@role='button' and normalize-space(.)='Give feedback']"):
                return "transient", "Facebook error dialog (Give feedback button present)"
            composer_open = driver.find_elements(
                By.XPATH, "//div[@role='dialog']//div[@role='textbox' and @contenteditable='true']")
            if not composer_open:
                note = ""
                body = self._main_text(driver).lower()
                if "pending" in body and "admin" in body:
                    note = "Submitted — may be waiting for admin approval"
                return "success", note
        return "failed", "Post dialog did not close within 30 s — post may not have been submitted"

    def _discard_composer(self, driver):
        """Close a half-finished post dialog so it can't interfere with the next group."""
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            time.sleep(1)
            for xp in ("//div[@role='dialog']//div[@role='button'][.//span[text()='Leave' or text()='Discard']]",
                       "//div[@role='dialog']//div[@aria-label='Leave' or @aria-label='Discard'][@role='button']"):
                btns = driver.find_elements(By.XPATH, xp)
                if btns:
                    driver.execute_script("arguments[0].click();", btns[0])
                    time.sleep(1)
                    break
        except Exception:
            pass
        self._accept_alert(driver)

    def _click_post_button(self, driver, wait, actions):
        self.log("   🔍  Looking for Post/Submit button…")

        # All known aria-labels + text variants (English + Spanish)
        ARIA_LABELS = ["Post", "Submit", "Enviar", "Publicar", "Publish"]
        SPAN_TEXTS  = ["Post", "Submit", "Enviar", "Publicar", "Publish"]

        btn = None

        # ── Pass 1: instant find_elements (no timeout cost) ───────────────
        # Try aria-label first — fastest and most reliable
        for label in ARIA_LABELS:
            els = driver.find_elements(
                By.XPATH,
                f"//div[@role='dialog']//div[@role='button' and @aria-label='{label}']"
                f" | //div[@role='dialog']//div[@aria-label='{label}']"
            )
            for el in els:
                try:
                    if el.is_displayed() and el.is_enabled():
                        btn = el
                        self.log(f"   ✓  Found via aria-label='{label}'")
                        break
                except Exception:
                    continue
            if btn:
                break

        # Try span text → ancestor button
        if not btn:
            for txt in SPAN_TEXTS:
                els = driver.find_elements(
                    By.XPATH,
                    f"//div[@role='dialog']//span[normalize-space(text())='{txt}']"
                    f"//ancestor::div[@role='button'][1]"
                )
                for el in els:
                    try:
                        if el.is_displayed() and el.is_enabled():
                            btn = el
                            self.log(f"   ✓  Found via span text='{txt}'")
                            break
                    except Exception:
                        continue
                if btn:
                    break

        # ── Pass 2: broad button text scan (still instant) ────────────────
        if not btn:
            self.log("   ⏳  Trying broad button scan…")
            terms = {"post", "submit", "enviar", "publicar", "publish"}
            all_btns = driver.find_elements(
                By.XPATH, "//div[@role='dialog']//div[@role='button']"
            )
            for el in all_btns:
                try:
                    label = (el.get_attribute("aria-label") or "").strip().lower()
                    text  = (el.text or "").strip().lower()
                    if any(t == label or t == text for t in terms):
                        if el.is_displayed() and el.is_enabled():
                            btn = el
                            self.log(f"   ✓  Found via broad scan: '{el.text or label}'")
                            break
                except Exception:
                    continue

        # ── Pass 3: short wait — single combined XPath (8s max, not 25×6) ─
        if not btn:
            self.log("   ⏳  Still not found — waiting up to 8s…")
            combined = (
                " | ".join(
                    f"//div[@role='dialog']//div[@aria-label='{l}']" for l in ARIA_LABELS
                )
            )
            try:
                btn = WebDriverWait(driver, 8).until(
                    EC.element_to_be_clickable((By.XPATH, combined))
                )
                self.log("   ✓  Found after short wait")
            except Exception:
                pass

        if not btn:
            raise Exception("Post/Submit button not found after all strategies.")

        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
        time.sleep(random.uniform(0.6, 1.2))

        try:
            actions.move_to_element(btn).click().perform()
            self.log("   ✅  Clicked (ActionChains)")
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", btn)
                self.log("   ✅  Clicked (JavaScript)")
            except Exception:
                btn.click()
                self.log("   ✅  Clicked (Direct)")

    def _write_failed_groups_txt(self, group: str, error_text: str):
        """Append to legacy failed_groups.txt for backward compatibility."""
        try:
            with open(FAILED_TXT, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now().isoformat()}  |  Group: {group}  |  {error_text}\n")
        except Exception:
            pass


# ──────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk()
    app  = FacebookPosterGUI(root)
    root.mainloop()