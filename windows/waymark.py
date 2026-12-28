#!/usr/bin/env python3
"""Waymark for Windows. Records desktop workflows, keyboard shortcuts, drags and click areas."""

from collections import deque
import ctypes
import datetime
import json
import math
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

from motion import clamp, fit_model_from_take, generate_segment
from workflows import ProfileStore, atomic_json, validate_take, landing, KEY_NAMES
from library import LibraryMixin, draw_review
from transfer import TransferMixin
from native import (clipboard_sequence, foreground_window, is_own_window, activate,
                    post_pointer, post_button, post_scroll, display_scale, WAYMARK_INPUT_TAG)
from playback import PlaybackPaused, MotionGuard, SPEEDS, SENSITIVITIES, preferences, motion_frames
from time_saved import TimeSavedStore, estimate_step_human_seconds, format_duration
from celebration import CelebrationOverlay, TimeSavedMixin

if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    from pynput import mouse, keyboard
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "Waymark — Missing Dependency",
        "Could not import 'pynput'.\n\nRun the included installer script, or install it with:\n  pip install pynput",
    )
    sys.exit(1)

BASE_DIR = os.path.join(os.environ["LOCALAPPDATA"], "Waymark")
os.makedirs(BASE_DIR, exist_ok=True)
version_dir = os.path.dirname(__file__) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(version_dir, "VERSION"), encoding="ascii") as version_file:
    VERSION = version_file.read().strip()
with open(os.path.join(version_dir, "APP_INFO.json"), encoding="utf-8") as info_file:
    APP_INFO = json.load(info_file)
DEFAULT_TAKE_PATH = os.path.join(BASE_DIR, "waymark-take.json")
DEFAULT_PROFILE_PATH = os.path.join(BASE_DIR, "waymark-profile.json")
DEFAULT_MODEL = {
    "medianSpeedPxS": 680,
    "fittsInterceptMs": 120,
    "fittsSlopeMs": 145,
    "arcMeanRatio": 0.06,
    "arcStdRatio": 0.09,
    "preClickDwellMs": 115,
    "interStepPauseMs": 125,
    "overshootMeanPx": 7,
    "overshootProbability": 0.28,
    "landingOffsetMean": [
        0.04,
        -0.03
    ],
    "landingOffsetStd": [
        0.24,
        0.2
    ],
    "jitterPx": 0.9
}

STYLES = ["smarter", "learned", "explore", "rigid"]
STYLE_LABELS = {
    "smarter": "Smarter",
    "learned": "Learned",
    "explore": "Explore",
    "rigid": "Rigid",
}
PALETTE = ["#1D4ED8", "#0284C7", "#0D9488", "#4F46E5"]
CHROMA_KEY = "#01FF01"


class ScreenOverlay:
    """Click-through transparent full-screen trail & cursor overlay on Windows."""

    def __init__(self, root: tk.Tk, w: int, h: int):
        self.enabled = sys.platform == "win32"
        self.visible = True
        self.win = None
        self.canvas = None
        self.review_items = []
        if not self.enabled:
            return
        try:
            self.win = tk.Toplevel(root)
            self.win.overrideredirect(True)
            self.win.geometry(f"{w}x{h}+0+0")
            self.win.attributes("-topmost", True)
            self.win.attributes("-transparentcolor", CHROMA_KEY)
            self.win.configure(bg=CHROMA_KEY)
            self.canvas = tk.Canvas(self.win, width=w, height=h, bg=CHROMA_KEY, highlightthickness=0)
            self.canvas.pack(fill="both", expand=True)
            self.win.update_idletasks()
            user32 = ctypes.windll.user32
            user32.GetParent.argtypes = [ctypes.c_void_p]
            user32.GetParent.restype = ctypes.c_void_p
            user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
            hwnd = user32.GetParent(self.win.winfo_id())
            if not hwnd:
                hwnd = self.win.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            # WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style | 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000)
            if user32.GetWindowLongW(hwnd, -20) & 0x80020 != 0x80020:
                raise OSError("Click-through overlay unavailable")
        except Exception:
            self.enabled = False
            if self.win:
                try:
                    self.win.destroy()
                except Exception:
                    pass
                self.win = None

    def redraw(self, ghosts, active_pts, color, dashed, markers, cursor_pt, card):
        if not self.enabled or not self.canvas:
            return
        c = self.canvas
        c.delete("all")
        if self.visible:
            for g_pts, g_col in ghosts:
                if len(g_pts) >= 2:
                    flat = [coord for pt in g_pts for coord in pt]
                    c.create_line(*flat, fill="#FFFFFF", width=4, capstyle=tk.ROUND, joinstyle=tk.ROUND)
                    c.create_line(*flat, fill=g_col, width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND)
            if len(active_pts) >= 2:
                flat = [coord for pt in active_pts for coord in pt]
                dash = (7, 5) if dashed else None
                c.create_line(*flat, fill="#FFFFFF", width=6, capstyle=tk.ROUND, joinstyle=tk.ROUND, dash=dash)
                c.create_line(*flat, fill=color, width=3, capstyle=tk.ROUND, joinstyle=tk.ROUND, dash=dash)
            for mx, my, idx, mcol in markers:
                r = 9
                c.create_oval(mx - r, my - r, mx + r, my + r, fill="#FFFFFF", outline=mcol, width=2)
                c.create_text(mx, my, text=str(idx), fill=mcol, font=("TkFixedFont", 8, "bold"))
        if cursor_pt is not None:
            cx, cy = cursor_pt
            poly = [cx, cy, cx, cy + 19, cx + 5, cy + 14.5, cx + 9, cy + 22, cx + 12, cy + 20.5, cx + 8, cy + 13, cx + 14.5, cy + 12.5]
            c.create_polygon(*poly, fill=color, outline="#FFFFFF", width=2)
        draw_review(c, self.review_items)
        # A topmost Tk child can sit above its owner. Cut the card out of the trail.
        c.create_rectangle(*card, fill=CHROMA_KEY, outline="")


class WaymarkFloatingApp(LibraryMixin, TransferMixin, TimeSavedMixin):
    def __init__(self):
        self.app_version = VERSION
        self.app_info = dict(APP_INFO)
        self.root = tk.Tk()
        self.root.title(f"Waymark {VERSION}")
        self.root.resizable(False, False)
        self.root.configure(bg="#111827")
        self.root.attributes("-topmost", True)
        if sys.platform == "win32":
            self.root.overrideredirect(True)

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()
        self.overlay = ScreenOverlay(self.root, self.screen_w, self.screen_h)
        self.celebration = CelebrationOverlay(self.root, self.screen_w, self.screen_h)
        self.celebration_queue = deque()
        self.time_saved = TimeSavedStore(os.path.join(BASE_DIR, "time-saved.json"))
        self.ui_state_path = os.path.join(BASE_DIR, "ui-state.json")

        self.mouse_ctrl = mouse.Controller()
        self.keyboard_ctrl = keyboard.Controller()
        self.keyboard_listener = None
        self.rec_lock = threading.RLock()
        self.recording = False
        self.modifiers = set()
        self.pending_drag = None
        self.clip_sequence = clipboard_sequence()
        self.last_shortcut = 0
        self.target_window = 0
        self.active_profile_id = None
        self.active_profile_name = None
        self.take_path = DEFAULT_TAKE_PATH
        self.profiles = ProfileStore(os.path.join(BASE_DIR, 'profiles'))
        self.listener = None
        self.lock = threading.Lock()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.stop_event = threading.Event()
        self.dirty_overlay = False

        self.model = self._load_initial_model()
        self.take = self._load_initial_take()
        self.rec_points = []
        self.rec_clicks = []
        self.rec_start = 0.0
        self.win_bounds = (0, 0, 0, 0)

        self.ov_ghosts = []
        self.ov_active = []
        self.ov_color = "#1D4ED8"
        self.ov_dashed = False
        self.ov_markers = []
        self.ov_cursor = None
        self.run_counter = 0

        self.state = {
            "mode": "idle",
            "status": "Ready",
            "sub": self._default_sub(),
            "current_rep": 0,
            "total_reps": 1,
        }

        self.preferences_path = os.path.join(BASE_DIR, 'preferences.json')
        settings = preferences(self.preferences_path)
        self.playback_speed = settings['speed']
        self.mouse_sensitivity = settings['sensitivity']
        self.restart_requested = threading.Event()
        self.repeat_count = 1
        self.style_index = 0
        self.collapsed = False
        self.drag_origin = (0, 0)
        self._load_ui_state()
        self.state["sub"] = self._default_sub()

        self._build_ui()
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        x = max(24, self.screen_w - w - 28)
        y = max(48, self.screen_h - h - 72)
        self.root.geometry(f"+{x}+{y}")
        self.root.lift()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._tick_ui()

    def _default_sub(self) -> str:
        if self.take:
            prefix = f"{self.active_profile_name} · " if self.active_profile_name else ""
            return f"{prefix}{len(self.take['clicks'])} steps ready · recorded timing"
        return "Click Test to verify, or Record to teach a task"

    def _load_ui_state(self):
        try:
            with open(self.ui_state_path, "r", encoding="utf-8") as state_file:
                data = json.load(state_file)
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(data, dict):
            return
        style = data.get("style")
        if style in STYLES:
            self.style_index = STYLES.index(style)
        saved_id = data.get("activeProfileId")
        if isinstance(saved_id, str) and saved_id:
            profiles, _ = self.profiles.list()
            for profile in profiles:
                if profile["id"] == saved_id:
                    self.active_profile_id = profile["id"]
                    self.active_profile_name = profile["name"]
                    self.take = profile["take"]
                    self.model = {**self.model, **profile.get("model", {})}
                    break

    def _save_ui_state(self):
        path = getattr(self, "ui_state_path", None)
        if not path:
            return
        idx = getattr(self, "style_index", 0)
        style = STYLES[idx] if 0 <= idx < len(STYLES) else STYLES[0]
        try:
            atomic_json(path, dict(style=style, activeProfileId=getattr(self, "active_profile_id", None)))
        except OSError:
            pass

    def _load_initial_model(self):
        model = dict(DEFAULT_MODEL)
        if os.path.exists(DEFAULT_PROFILE_PATH):
            try:
                with open(DEFAULT_PROFILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data.get("motionModel"), dict):
                    model.update(data["motionModel"])
            except Exception:
                pass
        return model

    @staticmethod
    def _validate_take(data):
        return validate_take(data)

    def _load_initial_take(self):
        if os.path.exists(DEFAULT_TAKE_PATH):
            try:
                with open(DEFAULT_TAKE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data.get("clicks"), list) and data["clicks"]:
                    return self._validate_take(data)
            except Exception:
                pass
        return None

    def _make_btn(self, parent, text, cmd, bg="#1F2937", fg="#F9FAFB", font=("TkDefaultFont", 9, "bold"), padx=9, pady=5):
        btn = tk.Label(parent, text=text, bg=bg, fg=fg, font=font, padx=padx, pady=pady, cursor="hand2", anchor="center")
        btn._base_bg = bg
        def on_enter(_e):
            if btn._base_bg == "#1F2937":
                btn.config(bg="#374151")
        def on_leave(_e):
            btn.config(bg=btn._base_bg)
        def on_press(_e):
            btn.config(relief="sunken")
        def on_release(_e):
            btn.config(relief="flat", bg=btn._base_bg)
            if self.root.focus_get() == self.repeat_field:
                self.root.focus_set()
            cmd()
            self._apply_ui()
        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)
        btn.bind("<ButtonPress-1>", on_press)
        btn.bind("<ButtonRelease-1>", on_release)
        return btn

    def _style_btn(self, btn, text=None, bg=None, fg=None):
        if text is not None:
            btn.config(text=text)
        if bg is not None:
            btn._base_bg = bg
            btn.config(bg=bg)
        if fg is not None:
            btn.config(fg=fg)

    def _build_ui(self):
        self.card = tk.Frame(self.root, bg="#111827", highlightbackground="#374151", highlightthickness=1, padx=12, pady=10)
        self.card.pack(fill="both", expand=True)

        top = tk.Frame(self.card, bg="#111827")
        top.pack(fill="x")
        top.bind("<ButtonPress-1>", self._start_drag)
        top.bind("<B1-Motion>", self._on_drag)

        title = tk.Label(top, text=f"Waymark {VERSION}", bg="#111827", fg="#FFFFFF", font=("TkDefaultFont", 10, "bold"))
        title.pack(side="left")
        title.bind("<ButtonPress-1>", self._start_drag)
        title.bind("<B1-Motion>", self._on_drag)

        self.status_lbl = tk.Label(top, text="Ready", bg="#111827", fg="#93C5FD", font=("TkDefaultFont", 9))
        self.status_lbl.pack(side="left", padx=(10, 0))
        self.status_lbl.bind("<ButtonPress-1>", self._start_drag)
        self.status_lbl.bind("<B1-Motion>", self._on_drag)

        self._make_btn(top, "×", self.on_close, bg="#111827", fg="#9CA3AF", padx=5, pady=1).pack(side="right")
        self._make_btn(top, "–", self.toggle_collapse, bg="#111827", fg="#9CA3AF", padx=5, pady=1).pack(side="right")

        self._make_btn(top, "About", self.on_about, bg="#111827", fg="#9CA3AF", padx=5, pady=1).pack(side="right")

        self.sub_lbl = tk.Label(self.card, text="", bg="#111827", fg="#9CA3AF", font=("TkDefaultFont", 8), anchor="w")
        self.sub_lbl.pack(fill="x", pady=(4, 8))

        row1 = tk.Frame(self.card, bg="#111827")
        row1.pack(fill="x")
        self.run_btn = self._make_btn(row1, "Start", self.on_run_or_pause, bg="#1D4ED8", fg="#FFFFFF", padx=12, pady=6)
        self.run_btn.pack(side="left", fill="x", expand=True)
        self.stop_btn = self._make_btn(row1, "Stop", self.on_stop, bg="#1F2937", fg="#E5E7EB", padx=10, pady=6)
        self.stop_btn.pack(side="left", padx=(6, 0))
        self.rec_btn = self._make_btn(row1, "Record", self.on_toggle_record, bg="#1F2937", fg="#FCA5A5", padx=10, pady=6)
        self.rec_btn.pack(side="left", padx=(6, 0))

        self.recovery_row = tk.Frame(self.card, bg="#111827")
        tk.Label(self.recovery_row, text="Check target before continuing", bg="#111827", fg="#FCD34D", font=("TkDefaultFont", 8)).pack(side="left")
        self._make_btn(self.recovery_row, "Restart flow", self.on_restart, padx=7, pady=2).pack(side="right")
        row2 = tk.Frame(self.card, bg="#111827")
        self.repeat_row = row2
        row2.pack(fill="x", pady=(8, 0))
        tk.Label(row2, text="Repeat", bg="#111827", fg="#D1D5DB", font=("TkDefaultFont", 8)).pack(side="left")
        self._make_btn(row2, "−", lambda: self.adjust_repeat(-1), bg="#1F2937", fg="#FFFFFF", padx=6, pady=2).pack(side="left", padx=(6, 0))
        self.repeat_text = tk.StringVar(value=str(self.repeat_count))
        self.repeat_field = tk.Entry(row2, textvariable=self.repeat_text, justify="center",
                                     bg="#1F2937", fg="white", insertbackground="white",
                                     font=("TkFixedFont", 9), width=4, validate="key", invalidcommand=self.root.bell,
                                     validatecommand=(self.root.register(self._validate_repeat), "%P"))
        self.repeat_field.pack(side="left")
        # The borderless Windows card may not receive keyboard focus on click.
        self.repeat_field.bind("<Button-1>", lambda event: self.repeat_field.focus_force()
                               if self.state["mode"] == "idle" else None)
        self.repeat_field.bind("<Return>", lambda event: self.root.focus_set())
        self.repeat_field.bind("<FocusOut>", lambda event: self.repeat_text.set(str(self.repeat_count)))
        self._make_btn(row2, "+", lambda: self.adjust_repeat(1), bg="#1F2937", fg="#FFFFFF", padx=6, pady=2).pack(side="left")
        self.style_btn = self._make_btn(row2, f"Style: {STYLE_LABELS[STYLES[self.style_index]]}", self.cycle_style, bg="#1F2937", fg="#E5E7EB", font=("TkDefaultFont", 8), padx=8, pady=3)
        self.style_btn.pack(side="right")

        self.settings_row = tk.Frame(self.card, bg="#111827")
        self.settings_row.pack(fill="x", pady=(8, 0))
        self.speed_btn = self._make_btn(self.settings_row, self._speed_label(), self.on_speed_menu, font=("TkDefaultFont", 8), padx=8, pady=3)
        self.speed_btn.pack(side="left")
        self.sensitivity_btn = self._make_btn(self.settings_row, self._sensitivity_label(), self.on_sensitivity_menu, font=("TkDefaultFont", 8), padx=8, pady=3)
        self.sensitivity_btn.pack(side="right")

        row3 = tk.Frame(self.card, bg="#111827")
        row3.pack(fill="x", pady=(8, 0))
        self._make_btn(row3, "Test", self.on_test, bg="#1F2937", fg="#E5E7EB", font=("TkDefaultFont", 8), padx=7, pady=2).pack(side="left")
        if self.overlay.enabled:
            self.lines_btn = self._make_btn(row3, "Lines: On", self.on_toggle_lines, bg="#1F2937", fg="#E5E7EB", font=("TkDefaultFont", 8), padx=7, pady=2)
            self.lines_btn.pack(side="left", padx=(5, 0))
            self._make_btn(row3, "Clear", self.on_clear_lines, bg="#111827", fg="#9CA3AF", font=("TkDefaultFont", 8), padx=4, pady=2).pack(side="left", padx=(3, 0))
        else:
            self.lines_btn = None
        self._make_btn(row3, "Import", self.on_import_flow, bg="#111827", fg="#9CA3AF", font=("TkDefaultFont", 8), padx=4, pady=2).pack(side="left", padx=(3, 0))
        self._make_btn(row3, "Export", self.on_export_flow, bg="#111827", fg="#9CA3AF", font=("TkDefaultFont", 8), padx=4, pady=2).pack(side="left", padx=(3, 0))
        row4 = tk.Frame(self.card, bg="#111827")
        row4.pack(fill="x", pady=(8, 0))
        for label, command in [("Save profile", self.on_save_profile), ("Library", self.on_library), ("Areas & drags", self.on_steps)]:
            self._make_btn(row4, label, command, padx=7, pady=3).pack(side="left", padx=(0, 5))

        self.time_saved_btn = self._make_btn(
            self.card, self._time_saved_badge_text(), self.on_time_saved,
            bg="#1E293B", fg="#FDE047", font=("TkDefaultFont", 8, "bold"), padx=8, pady=4
        )
        self.time_saved_btn.pack(fill="x", pady=(8, 0))

        self.mini = tk.Frame(self.root, bg="#111827", highlightbackground="#374151", highlightthickness=1, padx=8, pady=5)
        self.mini_lbl = tk.Label(self.mini, text="Waymark · Ready", bg="#111827", fg="#FFFFFF",
                                 font=("TkDefaultFont", 9, "bold"), cursor="hand2")
        self.mini_lbl.pack(side="left", padx=(2, 8))
        self.mini_play_btn = self._make_btn(self.mini, "▶", self.on_run_or_pause, bg="#1D4ED8", fg="#FFFFFF",
                                            font=("TkDefaultFont", 9, "bold"), padx=7, pady=2)
        self.mini_play_btn.pack(side="right")
        for widget in (self.mini, self.mini_lbl):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._finish_drag)

    def _finish_drag(self, event):
        if not self.dragged:
            self.toggle_collapse()

    def _start_drag(self, event):
        self._request_pause('Waymark moved')
        self.dragged = False
        self.press = (event.x_root, event.y_root)
        self.drag_origin = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _on_drag(self, event):
        if not self.dragged and math.dist(self.press, (event.x_root, event.y_root)) < 4:
            return
        self.dragged = True
        self._position(event.x_root - self.drag_origin[0], event.y_root - self.drag_origin[1])

    def _position(self, x, y):
        nx = clamp(x, 0, max(0, self.screen_w - self.root.winfo_width()))
        ny = clamp(y, 0, max(0, self.screen_h - self.root.winfo_height()))
        self.root.geometry(f"+{int(nx)}+{int(ny)}")

    def toggle_collapse(self):
        self.collapsed = not self.collapsed
        if self.collapsed:
            self.card.pack_forget()
            self.mini.pack(fill="both", expand=True)
        else:
            self.mini.pack_forget()
            self.card.pack(fill="both", expand=True)

        self.root.update_idletasks()
        self._position(self.root.winfo_x(), self.root.winfo_y())

    MAX_REPEATS = 500

    def _validate_repeat(self, value):
        if not value:
            return True
        if (len(value) > 3 or not value.isascii() or not value.isdigit()
                or value.startswith("0") or int(value) > self.MAX_REPEATS):
            return False
        if self.state["mode"] == "idle":
            self.repeat_count = int(value)
        return True

    def adjust_repeat(self, delta: int):
        with self.lock:
            if self.state["mode"] != "idle":
                return
        self.repeat_count = int(clamp(self.repeat_count + delta, 1, self.MAX_REPEATS))
        self.repeat_text.set(str(self.repeat_count))

    def cycle_style(self):
        with self.lock:
            if self.state["mode"] != "idle":
                return
        self.style_index = (self.style_index + 1) % len(STYLES)
        self._style_btn(self.style_btn, text=f"Style: {STYLE_LABELS[STYLES[self.style_index]]}")
        self._save_ui_state()

    def on_toggle_lines(self):
        self.overlay.visible = not self.overlay.visible
        if self.lines_btn:
            self._style_btn(self.lines_btn, text="Lines: On" if self.overlay.visible else "Lines: Off")
        self.dirty_overlay = True

    def on_clear_lines(self):
        with self.lock:
            self.ov_ghosts = []
            self.ov_active = []
            self.ov_markers = []
            self.ov_cursor = None
            self.dirty_overlay = True

    def _set_state(self, **kwargs):
        with self.lock:
            self.state.update(kwargs)

    def _apply_ui(self):
        with self.lock:
            st = dict(self.state)
            dirty = self.dirty_overlay
            if dirty:
                ghosts = list(self.ov_ghosts)
                active = list(self.ov_active)
                color = self.ov_color
                dashed = self.ov_dashed
                markers = list(self.ov_markers)
                cursor = self.ov_cursor
                self.dirty_overlay = False

        if dirty:
            self.overlay.redraw(ghosts, active, color, dashed, markers, cursor, self.win_bounds)

        mode = st["mode"]
        field_state = "normal" if mode == "idle" else "disabled"
        if self.repeat_field.cget("state") != field_state:
            self.repeat_field.config(state=field_state)
        self.status_lbl.config(text=st["status"])
        self.sub_lbl.config(text=st["sub"])
        self.mini_lbl.config(text=f"Waymark · {st['status']}")
        if hasattr(self, "time_saved_btn"):
            self._style_btn(self.time_saved_btn, text=self._time_saved_badge_text())

        if mode == "recording":
            self.status_lbl.config(fg="#FCA5A5")
            self._style_btn(self.rec_btn, text="Done", bg="#DC2626", fg="#FFFFFF")
            self._style_btn(self.run_btn, text="Start", bg="#1F2937", fg="#6B7280")
            if hasattr(self, "mini_play_btn"):
                self._style_btn(self.mini_play_btn, text="■", bg="#DC2626", fg="#FFFFFF")
        elif mode in ("running", "resuming"):
            self.status_lbl.config(fg="#6EE7B7")
            self._style_btn(self.rec_btn, text="Record", bg="#1F2937", fg="#6B7280")
            self._style_btn(self.run_btn, text="Pause", bg="#B45309", fg="#FFFFFF")
            if hasattr(self, "mini_play_btn"):
                self._style_btn(self.mini_play_btn, text="❚❚", bg="#B45309", fg="#FFFFFF")
        elif mode == "paused":
            self.status_lbl.config(fg="#FCD34D")
            self._style_btn(self.rec_btn, text="Record", bg="#1F2937", fg="#6B7280")
            self._style_btn(self.run_btn, text="Retry step" if st.get("retry_step") else "Resume", bg="#1D4ED8", fg="#FFFFFF")
            if hasattr(self, "mini_play_btn"):
                self._style_btn(self.mini_play_btn, text="▶", bg="#1D4ED8", fg="#FFFFFF")
        elif mode == "testing":
            self.status_lbl.config(fg="#93C5FD")
            self._style_btn(self.run_btn, text="Testing…", bg="#1F2937", fg="#9CA3AF")
            if hasattr(self, "mini_play_btn"):
                self._style_btn(self.mini_play_btn, text="■", bg="#1F2937", fg="#FFFFFF")
        else:
            self.status_lbl.config(fg="#93C5FD")
            self._style_btn(self.rec_btn, text="Record", bg="#1F2937", fg="#FCA5A5")
            label = f"Start {self.repeat_count}×" if self.repeat_count > 1 else "Start"
            self._style_btn(self.run_btn, text=label, bg="#1D4ED8" if self.take else "#1F2937", fg="#FFFFFF" if self.take else "#9CA3AF")
            if hasattr(self, "mini_play_btn"):
                self._style_btn(self.mini_play_btn, text="▶", bg="#1D4ED8" if self.take else "#1F2937", fg="#FFFFFF" if self.take else "#9CA3AF")

        if mode == 'paused':
            if not self.recovery_row.winfo_manager():
                self.recovery_row.pack(fill='x', pady=(8, 0), before=self.repeat_row)
        elif self.recovery_row.winfo_manager():
            self.recovery_row.pack_forget()

    def _speed_label(self):
        return f'Speed: {self.playback_speed:g}×'

    def _sensitivity_label(self):
        return f'Mouse: {self.mouse_sensitivity.title()}'

    def _save_preferences(self, speed=None, sensitivity=None):
        if self.state['mode'] != 'idle':
            return
        speed = self.playback_speed if speed is None else speed
        sensitivity = self.mouse_sensitivity if sensitivity is None else sensitivity
        if speed not in SPEEDS or sensitivity not in SENSITIVITIES:
            return
        try:
            atomic_json(self.preferences_path, dict(speed=speed, sensitivity=sensitivity))
        except OSError as exc:
            self._set_state(sub=f'Could not save playback settings: {exc}')
            return
        self.playback_speed, self.mouse_sensitivity = speed, sensitivity
        self._style_btn(self.speed_btn, text=self._speed_label())
        self._style_btn(self.sensitivity_btn, text=self._sensitivity_label())

    def on_speed_menu(self):
        if self.state['mode'] != 'idle':
            return
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label='Pointer travel only · waits and drags keep timing', state='disabled')
        menu.add_separator()
        for speed, label in zip(SPEEDS, ('Slower', 'Normal', 'A little faster', 'Fast')):
            prefix = '✓ ' if speed == self.playback_speed else ''
            menu.add_command(label=f'{prefix}{speed:g}× · {label}', command=lambda value=speed: self._save_preferences(speed=value))
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def on_sensitivity_menu(self):
        if self.state['mode'] != 'idle':
            return
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label='Mouse movement pauses · Escape always stops', state='disabled')
        menu.add_separator()
        for key, description in [('strict', 'Small deliberate movement'), ('balanced', 'Ignore brief bumps'), ('tolerant', 'Larger deliberate movement')]:
            prefix = '✓ ' if key == self.mouse_sensitivity else ''
            menu.add_command(label=f'{prefix}{key.title()} · {description}', command=lambda value=key: self._save_preferences(sensitivity=value))
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def _tick_ui(self):
        hwnd = foreground_window()
        if hwnd and not is_own_window(hwnd):
            self.target_window = hwnd
        with self.rec_lock:
            if self.recording:
                sequence = clipboard_sequence()
                if sequence != self.clip_sequence:
                    self.clip_sequence = sequence
                    if (time.perf_counter() - self.last_shortcut > 0.5 and self.rec_clicks
                            and (self.rec_clicks[-1].get('kind') or 'click') == 'click'):
                        self._record_step('clipboardWait')
        try:
            bounds = (
                self.root.winfo_rootx(),
                self.root.winfo_rooty(),
                self.root.winfo_rootx() + self.root.winfo_width(),
                self.root.winfo_rooty() + self.root.winfo_height(),
            )
            if bounds != self.win_bounds:
                self.win_bounds = bounds
                self.dirty_overlay = True
        except Exception:
            pass
        self._apply_ui()
        pending_milestones = []
        with self.lock:
            while self.celebration_queue:
                pending_milestones.append(self.celebration_queue.popleft())
        for milestone in pending_milestones:
            self._trigger_celebration(milestone)
        self.root.after(33, self._tick_ui)

    def _point_inside_self(self, x: float, y: float) -> bool:
        x0, y0, x1, y1 = self.win_bounds
        return (x0 - 6) <= x <= (x1 + 6) and (y0 - 6) <= y <= (y1 + 6)

    def on_test(self):
        with self.lock:
            if self.state["mode"] != "idle":
                return
        self.stop_event.clear()
        self.pause_event.set()
        self._set_state(mode="testing", status="Testing", sub="Testing the selected movement style and speed · no clicks")
        threading.Thread(target=self._test_worker, daemon=True).start()

    def _test_worker(self):
        x0, y0, x1, y1 = self.win_bounds
        start = (max(80.0, x0 - 60.0), clamp((y0 + y1) * 0.5, 100.0, self.screen_h - 100.0))
        mid = (max(60.0, start[0] - 180.0), clamp(start[1] - 95.0, 80.0, self.screen_h - 80.0))
        end = (max(80.0, start[0] - 24.0), clamp(start[1] - 20.0, 80.0, self.screen_h - 80.0))
        with self.lock:
            self.ov_active = [start]
            self.ov_markers = []
            self.ov_color = "#1D4ED8"
            self.ov_dashed = False
            self.ov_cursor = start
            self.dirty_overlay = True
        self._post_pointer(start)
        expected = start
        for a, b in ((start, mid), (mid, end)):
            frames = motion_frames(generate_segment(a, b, self.model, STYLES[self.style_index], self.screen_w, self.screen_h), self.playback_speed)
            for fx, fy, dt in frames:
                if self.stop_event.is_set():
                    with self.lock:
                        self.ov_cursor = None
                        self.dirty_overlay = True
                    self._set_state(mode='idle', status='Stopped', sub='Test stopped')
                    return
                self._post_pointer((fx, fy))
                expected = (fx, fy)
                with self.lock:
                    self.ov_active.append(expected)
                    self.ov_cursor = expected
                    self.dirty_overlay = True
                time.sleep(dt)
        with self.lock:
            self.ov_cursor = None
            self.dirty_overlay = True
        self._set_state(mode="idle", status="Ready", sub="Working — cursor movement verified")

    def on_toggle_record(self):
        with self.lock:
            mode = self.state["mode"]
        if mode not in ('idle', 'recording'):
            return
        if mode == "recording":
            self._stop_recording()
        else:
            self._start_recording()

    def _record_step(self, kind, **extra):
        with self.rec_lock:
            if not self.recording:
                return None
            x, y = self.mouse_ctrl.position
            step = dict(x=round(float(x), 1), y=round(float(y), 1),
                        t=round((time.perf_counter() - self.rec_start) * 1000),
                        relX=0, relY=0, rectW=0, rectH=0, kind=kind, **extra)
            self.rec_clicks.append(step)
            n = len(self.rec_clicks)
            self._set_state(status=f'Recording · {n}', sub=f'{n} steps captured · Done saves · keyboard input is recorded')
            return step

    def _start_recording(self):
        self.rec_points = []
        self.rec_clicks = []
        self.rec_start = time.perf_counter()
        self.recording = True
        self.modifiers.clear()
        self.pending_drag = None
        self.clip_sequence = clipboard_sequence()
        self.last_shortcut = 0
        self.on_clear_lines()
        self._set_state(mode='recording', status='Recording · 0', sub='Clicks, drags, keys and Ctrl+C/X/V · Done saves')

        def on_move(x, y):
            with self.rec_lock:
                if not self.recording or self._point_inside_self(x, y):
                    return
                t = round((time.perf_counter() - self.rec_start) * 1000)
                self.rec_points.append(dict(x=float(x), y=float(y), t=t))
                with self.lock:
                    self.ov_active.append((x, y))
                    self.ov_color = '#DC2626'
                    self.dirty_overlay = True

        def on_click(x, y, button, pressed):
            if button not in (mouse.Button.left, mouse.Button.right, mouse.Button.middle):
                return
            with self.rec_lock:
                if not self.recording:
                    return
                if pressed:
                    if self._point_inside_self(x, y):
                        return
                    self.pending_drag = self._record_step('click', button=button.name)
                    self.pending_drag.update(x=float(x), y=float(y))
                    with self.lock:
                        self.ov_markers.append((x, y, len(self.rec_clicks), '#DC2626'))
                        self.dirty_overlay = True
                elif self.pending_drag is not None and self.pending_drag['button'] == button.name:
                    if math.dist((x, y), (self.pending_drag['x'], self.pending_drag['y'])) >= 5:
                        self.pending_drag.update(dragEndX=float(x), dragEndY=float(y),
                                                 endT=round((time.perf_counter() - self.rec_start) * 1000))
                    self.pending_drag = None

        def on_scroll(x, y, dx, dy):
            if not self._point_inside_self(x, y) and not is_own_window(foreground_window()):
                self._record_step('scroll', dx=dx, dy=dy)

        modifier_keys = {
            keyboard.Key.ctrl_l: 'ctrl', keyboard.Key.ctrl_r: 'ctrl',
            keyboard.Key.shift: 'shift', keyboard.Key.shift_r: 'shift',
            keyboard.Key.alt_l: 'alt', keyboard.Key.alt_r: 'alt',
            keyboard.Key.cmd_l: 'cmd', keyboard.Key.cmd_r: 'cmd',
            keyboard.Key.alt_gr: 'alt_gr',
        }
        def on_key(key, pressed):
            with self.rec_lock:
                if not self.recording:
                    return
                if key in modifier_keys:
                    if pressed:
                        self.modifiers.add(key)
                    else:
                        self.modifiers.discard(key)
                    return
                if not pressed or is_own_window(foreground_window()):
                    return
                mods = sorted({modifier_keys[k] for k in self.modifiers})
                vk = getattr(key, 'vk', None)
                char = getattr(key, 'char', None)
                letter = chr(vk).lower() if vk in (67, 86, 88) else (char or '').lower()
                if 'ctrl' in mods and letter in ('c', 'x', 'v'):
                    self.last_shortcut = time.perf_counter()
                    self._record_step({'c': 'copy', 'x': 'cut', 'v': 'paste'}[letter], modifiers=mods)
                    return
                if isinstance(vk, int):
                    encoded = {'vk': vk}
                elif isinstance(char, str) and len(char) == 1:
                    encoded = {'char': char}
                elif getattr(key, 'name', None) in KEY_NAMES:
                    encoded = {'name': key.name}
                else:
                    return
                self._record_step('key', key=encoded, modifiers=mods)

        try:
            self.listener = mouse.Listener(on_move=on_move, on_click=on_click, on_scroll=on_scroll)
            self.keyboard_listener = keyboard.Listener(on_press=lambda k: on_key(k, True), on_release=lambda k: on_key(k, False))
            self.listener.start()
            self.keyboard_listener.start()
            self.listener.wait()
            self.keyboard_listener.wait()
        except Exception as exc:
            self.recording = False
            for listener in (self.listener, self.keyboard_listener):
                if listener:
                    listener.stop()
            self._set_state(mode='idle', status='Error', sub=f'Could not start input recording: {exc}')

    def _stop_recording(self):
        with self.rec_lock:
            self.recording = False
        if self.keyboard_listener is not None:
            self.keyboard_listener.stop()
            self.keyboard_listener = None
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass
            self.listener = None
        if not self.rec_clicks:
            self.on_clear_lines()
            self._set_state(mode="idle", status="Ready", sub="No input outside Waymark was captured")
            return
        last_t = max(step.get("endT", step["t"]) for step in self.rec_clicks)
        trimmed = [p for p in self.rec_points if p["t"] <= last_t + 160]
        if len(trimmed) < 2:
            trimmed = [{"x": c["x"], "y": c["y"], "t": c["t"]} for c in self.rec_clicks]
        t0 = min(trimmed[0]["t"], self.rec_clicks[0]["t"])
        points = [{"x": p["x"], "y": p["y"], "t": max(0, p["t"] - t0)} for p in trimmed]
        clicks = [{**c, "t": max(0, c["t"] - t0), **({'endT': c['endT'] - t0} if 'endT' in c else {})} for c in self.rec_clicks]
        self.active_profile_id = None
        self.active_profile_name = None
        self._save_ui_state()
        self.model = fit_model_from_take(points, [c for c in clicks if c.get("kind") == "click"], self.model)
        self.take = {
            "schema": "waymark-desktop-take",
            "recordedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "platform": sys.platform,
            "appName": "Desktop",
            "screenW": self.screen_w,
            "screenH": self.screen_h,
            "points": points,
            "clicks": clicks,
        }
        try:
            validate_take(self.take)
            atomic_json(self.take_path, self.take)
        except (OSError, ValueError) as error:
            self._set_state(mode="idle", status="Unsaved", sub=f"Could not save recording: {error}")
            return
        self._set_state(mode="idle", status="Recorded", sub=f"{len(clicks)} steps · Save profile to keep in Library")
        self.on_save_profile()

    def on_run_or_pause(self):
        mode = self.state['mode']
        if mode == 'testing':
            self.on_stop()
        elif mode == 'recording':
            self._stop_recording()
        elif mode in ('running', 'resuming'):
            self._request_pause('Paused by you')
        elif mode == 'paused':
            self.pause_event.set()  # Worker restores focus and handles the countdown.
        elif mode == 'idle':
            if not self.take or not self.take.get('clicks'):
                self._set_state(sub='Record a flow or choose Import first')
                return
            try:
                validate_take(self.take)
                self.playback_window = self.target_window
                activate(self.playback_window)
            except (ValueError, RuntimeError) as exc:
                self._set_state(status='Cannot start', sub=str(exc))
                return
            self.stop_event.clear()
            self.pause_event.set()
            self._set_state(mode='running', status=f'Running · 1/{self.repeat_count}',
                            sub='F8 pauses · Escape stops', current_rep=1, total_reps=self.repeat_count)
            threading.Thread(target=self._replay_worker,
                args=(self.take, dict(self.model), STYLES[self.style_index], self.repeat_count), daemon=True).start()

    def on_restart(self):
        if self.state['mode'] == 'paused':
            self.restart_requested.set()
            self.pause_event.set()

    def _request_pause(self, reason):
        with self.lock:
            if self.state['mode'] not in ('running', 'resuming'):
                return
            self.pause_event.clear()
            self.state.update(mode='paused', status='Paused', pause_reason=reason,
                              sub=f'{reason} · check the target, then Resume · Escape stops')

    def on_stop(self):
        mode = self.state['mode']
        if mode == 'recording':
            self._stop_recording()
        elif mode in ('running', 'paused', 'resuming', 'testing'):
            self.stop_event.set()
            self.pause_event.set()
            self._set_state(mode='stopping', status='Stopping', sub='Releasing held inputs…')

    def _sleep_interruptible(self, seconds):
        end = time.perf_counter() + seconds
        while True:
            if self.stop_event.is_set():
                return False
            if not self.pause_event.is_set():
                raise PlaybackPaused(max(0, end - time.perf_counter()))
            remaining = end - time.perf_counter()
            if remaining <= 0:
                return True
            self.stop_event.wait(min(0.015, remaining))

    def _post_pointer(self, point):
        if not post_pointer(point):
            self.mouse_ctrl.position = point
        self.resume_position = tuple(self.mouse_ctrl.position)

    def _post_button(self, button, pressed):
        if not post_button(button.name, pressed):
            (self.mouse_ctrl.press if pressed else self.mouse_ctrl.release)(button)

    def _click(self, button):
        if not post_button(button.name, True):
            self.mouse_ctrl.click(button, 1)
            return
        try:
            if not post_button(button.name, False):
                self.mouse_ctrl.release(button)
        except Exception:
            self.mouse_ctrl.release(button)
            raise

    def _pointer_filter(self, msg, data):
        point = (data.pt.x, data.pt.y)
        previous = self.input_last
        self.input_last = point
        stats = getattr(self, 'input_stats', None)
        if data.flags & 1 and int(data.dwExtraInfo or 0) == WAYMARK_INPUT_TAG:
            if stats is not None:
                stats['own'] += 1
            return True
        if stats is not None:
            stats['external'] += 1
        if self.state['mode'] not in ('running', 'resuming'):
            return True
        if self._point_inside_self(*point):
            self.motion_guard.reset()
            return True
        if msg == 0x0200:  # WM_MOUSEMOVE; sample external deltas, not our own travel.
            if self.motion_guard.observe(point[0] - previous[0], point[1] - previous[1], time.perf_counter()):
                self._request_pause('Pointer moved')
        elif msg in (0x0201, 0x0204, 0x0207, 0x020A, 0x020B, 0x020E):
            self._request_pause('Mouse click or scroll detected')
        return True  # Observe only: never block or suppress the user's input.

    def _wait_for_resume(self, step_index, total_steps, context):
        retry = bool(context.get('retry_drag'))
        while not self.stop_event.is_set():
            self._set_state(mode='paused', status=f'Paused · step {step_index + 1}/{total_steps}',
                retry_step=retry, sub=('Drag interrupted · restore the target, then Retry step' if retry else
                    f'{self.state.get("pause_reason", "Paused")} · Resume or Restart flow · Escape stops'))
            while not self.pause_event.is_set():
                if self.stop_event.wait(0.02):
                    return False
            if self.stop_event.is_set():
                return False
            try:
                window = getattr(self, 'playback_window', 0)
                if not window:
                    window = foreground_window()
                    if is_own_window(window):
                        raise RuntimeError('Focus the target window, then press F8 to resume')
                    self.playback_window = window
                activate(window)
                position = getattr(self, 'resume_position', tuple(self.mouse_ctrl.position))
                if not self._point_inside_self(*position):
                    self._post_pointer(position)
                self.motion_guard.reset()
                self._set_state(mode='resuming', status='Resuming', sub='Restoring the target · Escape stops')
                for count in (3, 2, 1):
                    self._set_state(status=f'Resuming · {count}')
                    if not self._sleep_interruptible(1):
                        return False
                context['retry_drag'] = False
                if not context.get('action_done'):
                    context['elapsed'] = 0
                self._set_state(mode='running', status=f'Running · {self.state.get("current_rep", 1)}/{self.state.get("total_reps", 1)}', retry_step=False)
                return True
            except PlaybackPaused:
                continue
            except RuntimeError as exc:
                self._set_state(pause_reason=str(exc))
                self.pause_event.clear()
        return False

    def _shortcut(self, key, modifiers):
        held = []
        try:
            for name in modifiers:
                modifier = getattr(keyboard.Key, name)
                self.keyboard_ctrl.press(modifier)
                held.append(modifier)
            self.keyboard_ctrl.press(key)
            self.keyboard_ctrl.release(key)
        finally:
            for modifier in reversed(held):
                self.keyboard_ctrl.release(modifier)

    def _wait_clipboard(self, baseline, context=None):
        context = context if context is not None else {}
        context.setdefault('clipboard_remaining', 5.0)
        while context['clipboard_remaining'] > 0:
            if not self._sleep_interruptible(0):
                return False
            if clipboard_sequence() != baseline:
                return True
            if not self._sleep_interruptible(0.05):
                return False
            context['clipboard_remaining'] -= 0.05
        raise RuntimeError('Clipboard did not change within 5 seconds; check the copy step')

    def _move_pointer(self, dst, model, style, duration=None):
        frames = motion_frames(generate_segment(tuple(self.mouse_ctrl.position), dst, model,
                            style, self.screen_w, self.screen_h), getattr(self, 'playback_speed', 1.0), duration)
        for x, y, dt in frames:
            if not self._sleep_interruptible(0):
                return False
            self._post_pointer((x, y))
            with self.lock:
                self.ov_active.append(self.resume_position)
                self.ov_cursor = self.resume_position
                self.dirty_overlay = True
            if not self._sleep_interruptible(dt):
                return False
        return True

    def _execute_step(self, step, context, model, style, sx, sy, previous_baseline):
        kind = step.get('kind') or 'click'
        if not context.get('action_done'):
            if not self._sleep_interruptible(0):
                return False
            foreground = foreground_window()
            if is_own_window(foreground):
                if kind not in ('click', 'scroll'):
                    self._request_pause('Restore the target window')
                    raise PlaybackPaused()
            elif foreground:
                self.playback_window = foreground
            if kind in ('click', 'scroll'):
                if 'destination' not in context:
                    context['destination'] = landing(step, sx, sy, self.screen_w, self.screen_h,
                                                    style == 'rigid', self._point_inside_self)
                dst = context['destination']
                context['phase'] = 'movement'
                if not self._move_pointer(dst, model, style):
                    return False
                # Small bumps may be ignored during travel, but a click always needs an exact,
                # stationary landing. Reposition once, then pause if the pointer is still moving.
                for attempt in range(2):
                    if not self._sleep_interruptible(0.05):
                        return False
                    if math.dist(self.mouse_ctrl.position, dst) <= 2:
                        break
                    if attempt == 1:
                        self._request_pause('Pointer moved near the target')
                        raise PlaybackPaused()
                    if not self._move_pointer(dst, model, 'rigid'):
                        return False
                if self._point_inside_self(*dst):
                    self._request_pause('Move Waymark away from the target')
                    raise PlaybackPaused()
                context['baseline'] = clipboard_sequence()
                if kind == 'scroll':
                    if not post_scroll(step['dx'], step['dy']):
                        self.mouse_ctrl.scroll(step['dx'], step['dy'])
                elif step.get('dragEndX') is not None:
                    end = (step['dragEndX'] * sx, step['dragEndY'] * sy)
                    if not (0 <= end[0] < self.screen_w and 0 <= end[1] < self.screen_h) or self._point_inside_self(*end):
                        raise RuntimeError('Drag destination is outside the display or covered by Waymark')
                    button = getattr(mouse.Button, step.get('button', 'left'))
                    context['retry_drag'] = True
                    context['phase'] = 'drag'
                    self.held_button = button
                    self._post_button(button, True)
                    try:
                        if not self._move_pointer(end, model, 'rigid', (step.get('endT', step['t'] + 300) - step['t']) / 1000):
                            return False
                    finally:
                        self._post_button(button, False)
                        self.held_button = None
                    context['retry_drag'] = False
                else:
                    self._click(getattr(mouse.Button, step.get('button', 'left')))
            elif kind in ('copy', 'cut', 'paste'):
                context['baseline'] = clipboard_sequence()
                self._shortcut({'copy': 'c', 'cut': 'x', 'paste': 'v'}[kind], step.get('modifiers', ['ctrl']))
            elif kind == 'key':
                encoded = step['key']
                key = (keyboard.KeyCode.from_vk(encoded['vk']) if 'vk' in encoded else
                       keyboard.KeyCode.from_char(encoded['char']) if 'char' in encoded else
                       getattr(keyboard.Key, encoded['name']))
                self._shortcut(key, step.get('modifiers', []))
            context['action_done'] = True
        if kind in ('copy', 'cut', 'clipboardWait'):
            context['phase'] = 'clipboard'
            if not self._wait_clipboard(context.get('baseline', previous_baseline), context):
                return False
        context['phase'] = 'done'
        return self._sleep_interruptible(0)

    def _replay_worker(self, take, model, style, total_reps):
        self.restart_requested = threading.Event()
        self.motion_guard = MotionGuard(getattr(self, 'mouse_sensitivity', 'balanced'), display_scale())
        self.input_stats = {'own': 0, 'external': 0}
        self.input_last = tuple(self.mouse_ctrl.position)
        self.resume_position = self.input_last
        def on_key(key):
            if key == keyboard.Key.esc:
                self.stop_event.set()
                self.pause_event.set()
            elif key == getattr(keyboard.Key, 'f8', None):
                if self.state['mode'] == 'paused':
                    self.pause_event.set()
                else:
                    self._request_pause('Paused with F8')
        escape = keyboard.Listener(on_press=on_key)
        pointer = mouse.Listener(win32_event_filter=self._pointer_filter)
        time_saved = getattr(self, 'time_saved', None)
        celebration_queue = getattr(self, 'celebration_queue', None)
        profile_name = getattr(self, 'active_profile_name', None) or 'Unsaved'
        session_work, session_human, session_reps, session_steps = 0.0, 0.0, 0, 0
        pending_work, pending_human, pending_steps = 0.0, 0.0, 0

        def flush_progress(completed_rep: bool):
            nonlocal session_work, session_human, session_reps, session_steps
            nonlocal pending_work, pending_human, pending_steps
            if time_saved is None or (pending_steps == 0 and pending_work <= 0):
                return
            reps_done = 1 if completed_rep else 0
            unlocked = time_saved.record_progress(pending_work, pending_human, reps_done, pending_steps)
            session_work += pending_work
            session_human += pending_human
            session_reps += reps_done
            session_steps += pending_steps
            pending_work, pending_human, pending_steps = 0.0, 0.0, 0
            if unlocked and celebration_queue is not None:
                with self.lock:
                    for milestone in unlocked:
                        celebration_queue.append(milestone)

        try:
            escape.start()
            pointer.start()
            pointer.wait()
            sx, sy = self.screen_w / take['screenW'], self.screen_h / take['screenH']
            rep, index = 1, 0
            previous_end, previous_duration = 0, 0
            baseline = clipboard_sequence()
            context = {'gap_remaining': 0.65}
            color = PALETTE[self.run_counter % len(PALETTE)]
            self.run_counter += 1
            with self.lock:
                self.ov_active = []
                self.ov_markers = []
                self.ov_color = color
                self.ov_dashed = style == 'rigid'
            while rep <= total_reps and not self.stop_event.is_set():
                step = take['clicks'][index]
                self._set_state(current_rep=rep, total_reps=total_reps, current_step=index + 1,
                    total_steps=len(take['clicks']), status=f'Running · {rep}/{total_reps}',
                    sub=f'Step {index + 1}/{len(take["clicks"])} · F8 pauses · Escape stops')
                started = None
                gap_started = None
                is_initial_countdown = (rep == 1 and index == 0)
                try:
                    context['phase'] = 'gap'
                    gap_dur = context.get('gap_remaining', 0)
                    if gap_dur > 0:
                        gap_started = time.perf_counter()
                    if not self._sleep_interruptible(gap_dur):
                        return
                    if gap_started is not None and not is_initial_countdown:
                        context['gap_work'] = context.get('gap_work', 0.0) + max(0.0, time.perf_counter() - gap_started)
                    gap_started = None
                    context['gap_remaining'] = 0
                    started = time.perf_counter()
                    if not self._execute_step(step, context, model, style, sx, sy, baseline):
                        return
                except PlaybackPaused as pause:
                    if gap_started is not None and not is_initial_countdown:
                        context['gap_work'] = context.get('gap_work', 0.0) + max(0.0, time.perf_counter() - gap_started)
                    if started is not None:
                        context['elapsed'] = context.get('elapsed', 0) + time.perf_counter() - started
                    if context['phase'] == 'gap' and pause.remaining is not None:
                        context['gap_remaining'] = pause.remaining
                    if not self._wait_for_resume(index, len(take['clicks']), context):
                        return
                    if self.restart_requested.is_set():
                        self.restart_requested.clear()
                        flush_progress(completed_rep=False)
                        rep, index, previous_end, previous_duration = 1, 0, 0, 0
                        baseline = clipboard_sequence()
                        context = {'gap_remaining': 0}
                        with self.lock:
                            self.ov_active = []
                            self.ov_markers = []
                        continue
                    continue  # Retry only the unfinished portion; completed input is never repeated.
                step_active = max(0.0, context.get('elapsed', 0.0) + (time.perf_counter() - started))
                pending_work += context.get('gap_work', 0.0) + step_active
                pending_human += estimate_step_human_seconds(take['clicks'], index, rep)
                pending_steps += 1
                baseline = context.get('baseline', baseline)
                previous_end = step.get('endT', step['t'])
                previous_duration = max(0, step_active - (previous_end - step['t']) / 1000)
                with self.lock:
                    destination = context.get('destination')
                    if destination:
                        self.ov_markers.append((*destination, index + 1, color))
                        self.dirty_overlay = True
                index += 1
                if index == len(take['clicks']):
                    flush_progress(completed_rep=True)
                    rep += 1
                    index, previous_end, previous_duration = 0, 0, 0
                    if rep <= total_reps:
                        context = {'gap_remaining': 0.5}
                else:
                    context = {'gap_remaining': max(0, (take['clicks'][index]['t'] - previous_end) / 1000 - previous_duration)}
            if not self.stop_event.is_set():
                saved_note = f' · saved ~{format_duration(session_human)}' if session_steps > 0 else ''
                self._set_state(status=f'Done · {total_reps}/{total_reps}', sub='All recorded steps completed' + saved_note)
        except Exception as exc:
            self._set_state(status='Stopped', sub=str(exc))
        finally:
            flush_progress(completed_rep=False)
            if time_saved is not None and session_steps > 0:
                time_saved.append_session(profile_name, session_reps, session_steps, session_work, session_human)
            escape.stop()
            pointer.stop()
            with self.lock:
                self.ov_cursor = None
                self.dirty_overlay = True
                self.state.update(mode='idle', retry_step=False)
                if self.stop_event.is_set():
                    self.state.update(status='Stopped', sub='Playback stopped; held inputs released')

    def on_load_file(self):
        if self.state["mode"] != "idle":
            return
        path = filedialog.askopenfilename(title="Open Waymark take or recipe JSON", filetypes=[("JSON files", "*.json")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data.get("clicks"), list) and data["clicks"]:
                candidate = self._validate_take(data)
                atomic_json(self.take_path, candidate)
                self.take = candidate
                self.active_profile_id = None
                self.active_profile_name = None
                self._save_ui_state()
                if isinstance(data.get("points"), list):
                    self.model = fit_model_from_take(data["points"], data["clicks"], self.model)
                self._set_state(status="Loaded", sub=f"{len(data['clicks'])} steps loaded from {os.path.basename(path)}")
                return
            if isinstance(data.get("motionModel"), dict):
                self.model.update(data["motionModel"])
                self._set_state(sub=f"Motion profile updated from {os.path.basename(path)}")
                return
            raise ValueError("Not a Waymark take or recipe JSON")
        except Exception as exc:
            self._set_state(sub=f"Could not open file: {exc}")

    def on_close(self):
        self.stop_event.set()
        self.pause_event.set()
        if hasattr(self, 'celebration'):
            self.celebration.stop()
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass
        self.recording = False
        if self.keyboard_listener is not None:
            self.keyboard_listener.stop()
        button = getattr(self, 'held_button', None)
        if button is not None:
            self._post_button(button, False)
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if "--input-fixture" in sys.argv:
        from smoke import input_fixture
        input_fixture(sys.argv[sys.argv.index('--input-fixture') + 1])
        sys.exit(0)
    if "--smoke-test" in sys.argv:
        from smoke import run
        app = None
        exit_code = 0
        try:
            app = WaymarkFloatingApp()
            run(app)
        except Exception:
            import traceback
            exit_code = 1
            if os.environ.get('WAYMARK_SMOKE_LOG'):
                with open(os.environ['WAYMARK_SMOKE_LOG'], 'w', encoding='utf-8') as log:
                    log.write(traceback.format_exc())
        finally:
            if app is not None:
                app.on_close()
        sys.exit(exit_code)
    app = WaymarkFloatingApp()
    app.run()
