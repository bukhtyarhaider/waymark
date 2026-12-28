#!/usr/bin/env python3
"""Waymark for Windows, run by Loop. Records desktop workflows, keyboard shortcuts, drags and click areas."""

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

import family
import look
from look import px
from motion import clamp, fit_model_from_take, generate_segment
from workflows import ProfileStore, atomic_json, validate_take, landing, step_summary, KEY_NAMES
from library import LibraryMixin, draw_review
from transfer import TransferMixin
from native import (clipboard_sequence, foreground_window, is_own_window, activate,
                    post_pointer, post_button, post_scroll, display_scale, WAYMARK_INPUT_TAG)
from playback import PlaybackPaused, MotionGuard, SPEEDS, SENSITIVITIES, preferences, motion_frames
from time_saved import TimeSavedStore, estimate_run_human_seconds, estimate_step_human_seconds, format_duration
from celebration import CelebrationOverlay, TimeSavedMixin
from desk import DeskMixin
from ears import EarsMixin, settings as ears_settings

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
PALETTE = [look.DEEP_TEAL, "#0a7f9c", "#167a63", "#2c6fa6"]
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


class WaymarkFloatingApp(LibraryMixin, TransferMixin, DeskMixin, EarsMixin, TimeSavedMixin):
    def __init__(self):
        self.app_version = VERSION
        self.app_info = dict(APP_INFO)
        self.root = tk.Tk()
        self.root.title(f"Waymark {VERSION}")
        self.root.resizable(False, False)
        self.root.configure(bg=look.MAT)
        look.setup(self.root)
        try:
            self.root.iconbitmap(default=str(family.ASSETS / "loop" / "app.ico"))
        except tk.TclError:
            pass
        self.root.attributes("-topmost", True)
        if sys.platform == "win32":
            self.root.overrideredirect(True)

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()
        self.overlay = ScreenOverlay(self.root, self.screen_w, self.screen_h)
        self.celebration = CelebrationOverlay(self.root, self.screen_w, self.screen_h)
        self.celebration_queue = deque()
        self.time_saved = TimeSavedStore(os.path.join(BASE_DIR, "time-saved.json"))
        self.time_saved.deliver_postcards()
        self.met_loop = False
        self.dictation = ears_settings(None)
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
        self.ov_color = PALETTE[0]
        self.ov_dashed = False
        self.ov_markers = []
        self.ov_cursor = None
        self.run_counter = 0

        self.state = {
            "mode": "idle",
            "status": "Ready",
            "sub": None,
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
        self.drag_origin, self.press, self.dragged = (0, 0), (0, 0), False
        self._load_ui_state()

        self._build_ui()
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        x = max(24, self.screen_w - w - 28)
        y = max(48, self.screen_h - h - 72)
        self.root.geometry(f"+{x}+{y}")
        self.root.lift()
        look.frame_window(self.root, corners=True)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._tick_ui()

    def _ready_fact(self):
        """One true thing about the loaded job. Counted again only when something changed."""
        record, take = self.time_saved.record, self.take
        done = record["jobs"].get(self.active_profile_id)
        key = (id(take), self.repeat_count, self.active_profile_id, done and done["runs"], len(record["postcardsRead"]))
        if getattr(self, "_fact", (None,))[0] != key:
            if family.unread(record):
                fact = family.mail_fact(record)
            elif not take:
                fact = "Press Record, do the job, press Done."
            elif done and done["runs"]:
                fact = f"This job saved you {format_duration(done['savedSeconds'])} in {family.count(done['runs'], 'run')}."
            else:
                saved = estimate_run_human_seconds(take["clicks"], self.repeat_count)
                fact = f"{family.count(self.repeat_count, 'round')} would save you about {format_duration(saved)}."
            self._fact = (key, fact)
        return self._fact[1]

    def _load_ui_state(self):
        try:
            with open(self.ui_state_path, "r", encoding="utf-8") as state_file:
                data = json.load(state_file)
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(data, dict):
            return
        self.met_loop = data.get("metLoop") is True
        self.dictation = ears_settings(data.get("dictation"))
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
            atomic_json(path, dict(style=style, activeProfileId=getattr(self, "active_profile_id", None),
                                   metLoop=getattr(self, "met_loop", False),
                                   dictation=getattr(self, "dictation", None)))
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

    CARD_SIZE, MINI_SIZE = (362, 406), (256, 48)

    def _btn(self, parent, text, cmd, x, y, width, height=28, size=12, behind=look.MAT, quiet=False, **style):
        def press():
            if self.root.focus_get() == self.repeat_field:
                self.root.focus_set()
            cmd()
            self._apply_ui()
        if quiet:
            style = dict(fill=behind, ink=look.MUTE, **style)
        b = look.pill(parent, text, press, width, height, behind=behind, size=size, quiet=quiet, **style)
        parent.create_window(px(x), px(y), anchor="nw", window=b)
        return b

    def _build_ui(self):
        """The card, in the same design coordinates as on the Mac. Loop stands inside it here."""
        def surface(size):
            c = tk.Canvas(self.root, width=px(size[0]), height=px(size[1]), bg=look.MAT, highlightthickness=0)
            c.create_image(0, 0, anchor="nw", image=look.mat(px(size[0]), px(size[1]), border=True))
            for event, handler in (("<ButtonPress-1>", self._start_drag), ("<B1-Motion>", self._on_drag), ("<ButtonRelease-1>", self._finish_drag)):
                c.bind(event, handler)
            return c

        c = self.card = surface(self.CARD_SIZE)
        c.pack()

        def text(x, y, size, ink, kind="text", width=0, **where):
            return c.create_text(px(x), px(y), anchor="nw", fill=ink, font=look.font(size, kind), width=px(width), **where)

        def box(x, y, w, h, radius, fill, square=""):
            return c.create_image(px(x), px(y), anchor="nw", image=look.rounded(px(w), px(h), px(radius), fill, square=square))

        self.loop_item = c.create_image(px(70), px(76), image=look.picture("loop/calm", 140))
        c.itemconfig(text(142, 9, 27, look.TEAL, "dots"), text="Loop")
        self._btn(c, "i", self.on_about, 262, 12, 26, 26, quiet=True)
        self.ears_btn = self._btn(c, "\ue720", self.on_ears_menu, 234, 12, 26, 26, size=14, quiet=True)
        self.ears_btn.face = look.font(14, "icon")
        self.ears_btn.paint()
        self._btn(c, "–", self.toggle_collapse, 290, 12, 26, 26, size=15, quiet=True)
        self._btn(c, "×", self.on_close_button, 320, 12, 26, 26, size=16, quiet=True)
        self.dot_item = c.create_image(px(144), px(49), anchor="nw")
        self.status_item = text(157, 44, 12, look.TEAL, "bold")
        box(140, 68, 208, 72, 15, look.UP, "bl")  # the square corner points at Loop
        self.line_item = text(150, 74, 13, look.TEXT, "bold")
        self.sub_item = text(150, 94, 11.5, look.SOFT, width=192)

        box(12, 150, 338, 96, 18, look.CARD)
        self.job_btn = self._btn(c, "", self.on_job_menu, 22, 159, 170, 29, size=13, behind=look.CARD)
        self.library_btn = self._btn(c, "Jobs", self.on_library, 198, 159, 66, 29, behind=look.CARD)
        self.areas_btn = self._btn(c, "Areas", self.on_steps, 270, 159, 70, 29, behind=look.CARD)
        self.feed_item = text(26, 194, 11.5, "#d4dddc")
        self.track_item = c.create_image(px(28), px(236), anchor="nw", image=look.rounded(px(306), px(4), px(2), look.UP), state="hidden")
        self.fill_item = c.create_image(px(28), px(236), anchor="nw", state="hidden")

        self.run_btn = self._btn(c, "Start", self.on_run_or_pause, 12, 256, 150, 40, size=14)
        self.stop_btn = self._btn(c, "Stop", self.on_stop, 170, 256, 70, 40, size=13)
        self.rec_btn = self._btn(c, "Record", self.on_record_or_restart, 248, 256, 102, 40, size=13)
        c.itemconfig(text(16, 311, 11.5, look.MUTE), text="Rounds")
        minus = self._btn(c, "−", lambda: self.adjust_repeat(-1), 64, 305, 28, 28, size=15)
        self.repeat_text = tk.StringVar(value=str(self.repeat_count))
        self.repeat_field = tk.Entry(c, textvariable=self.repeat_text, justify="center", relief="flat", bd=0, highlightthickness=0,
                                     bg=look.MAT, disabledbackground=look.MAT, fg=look.TEXT, disabledforeground=look.MUTE,
                                     insertbackground=look.TEXT, font=look.font(13, "bold"), width=3, validate="key",
                                     invalidcommand=self.root.bell, validatecommand=(self.root.register(self._validate_repeat), "%P"))
        c.create_window(px(110), px(319), window=self.repeat_field, width=px(34), height=px(22))
        # The borderless Windows card may not receive keyboard focus on click.
        self.repeat_field.bind("<Button-1>", lambda event: self.repeat_field.focus_force()
                               if self.state["mode"] == "idle" else None)
        self.repeat_field.bind("<Return>", lambda event: self.root.focus_set())
        self.repeat_field.bind("<FocusOut>", lambda event: self.repeat_text.set(str(self.repeat_count)))
        plus = self._btn(c, "+", lambda: self.adjust_repeat(1), 128, 305, 28, 28, size=15)
        self.style_btn = self._btn(c, STYLE_LABELS[STYLES[self.style_index]], self.cycle_style, 164, 305, 84, 28, size=11.5)
        self.speed_btn = self._btn(c, self._speed_label(), self.on_speed_menu, 254, 305, 96, 28, size=11.5)

        self.saved_btn = self._btn(c, "", self.on_time_saved, 12, 341, 236, 28, fill=look.CARD)
        self.mail_btn = self._btn(c, "Home", self.on_family_wall, 254, 341, 96, 28, size=11.5, fill=look.CARD, ink=look.HOME)
        self.test_btn = self._btn(c, "Test", self.on_test, 10, 373, 53, 26, quiet=True)
        self.lines_btn = None
        if self.overlay.enabled:
            self.lines_btn = self._btn(c, "Lines: On", self.on_toggle_lines, 64, 373, 78, 26, quiet=True)
            self._btn(c, "Clear", self.on_clear_lines, 144, 373, 55, 26, quiet=True)
        self.import_btn = self._btn(c, "Import", self.on_import_flow, 203, 373, 66, 26, quiet=True)
        self.save_btn = self._btn(c, "Save as", self.on_save_profile, 271, 373, 78, 26, quiet=True)
        self.idle_btns = [minus, plus, self.style_btn, self.speed_btn, self.job_btn, self.library_btn, self.mail_btn, self.import_btn, self.test_btn, self.ears_btn]

        m = self.mini = surface(self.MINI_SIZE)
        self.mini_loop = m.create_image(px(30), px(24), image=look.picture("loop/calm", 46))
        self.mini_text = m.create_text(px(60), px(24), anchor="w", fill=look.TEXT, font=look.font(12, "bold"))
        self.mini_play_btn = self._btn(m, "▶", self.on_run_or_pause, 215, 7, 34, 34)

        self.mood, self.mood_since, self.loop_line = None, time.monotonic(), ""
        self.pose, self.pose_until, self.next_blink = "calm", 0.0, time.monotonic() + 4
        self.motion = look.wants_motion()

    def _finish_drag(self, event):
        if self.dragged:
            return
        if self.collapsed:
            self.toggle_collapse()
        elif event.x < px(138) and event.y < px(146):
            self.poke_loop()
        elif getattr(self, "full_sub", None) and px(140) < event.x < px(348) and px(68) < event.y < px(140):
            messagebox.showinfo("Loop", self.full_sub, parent=self.root)  # the bubble had to shorten this

    def _start_drag(self, event):
        self._request_pause('You picked me up')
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
        """Fold up towards the bottom right corner, where the card usually lives."""
        right, bottom = self.root.winfo_x() + self.root.winfo_width(), self.root.winfo_y() + self.root.winfo_height()
        self.collapsed = not self.collapsed
        (self.card if self.collapsed else self.mini).pack_forget()
        (self.mini if self.collapsed else self.card).pack()
        self.root.update_idletasks()
        self._position(right - self.root.winfo_reqwidth(), bottom - self.root.winfo_reqheight())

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
        look.restyle(self.style_btn, text=STYLE_LABELS[STYLES[self.style_index]])
        self._save_ui_state()

    def on_toggle_lines(self):
        self.overlay.visible = not self.overlay.visible
        if self.lines_btn:
            look.restyle(self.lines_btn, text="Lines: On" if self.overlay.visible else "Lines: Off")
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

        mode, now = st["mode"], time.monotonic()
        idle, ready = mode == "idle", bool(self.take and self.take.get("clicks"))
        record = self.time_saved.record
        field_state = "normal" if idle else "disabled"
        if self.repeat_field.cget("state") != field_state:
            self.repeat_field.config(state=field_state)

        # What a finished run says stays for a while. Then the mail gets its turn.
        if idle and self.mood == "done" and now - self.mood_since > 8 and family.unread(record):
            self._set_state(status="Ready", sub=None)
            st.update(status="Ready", sub=None)
        status, sub = st["status"], st["sub"]
        if mode in ("recording", "paused", "testing"):
            mood = mode
        elif mode in ("running", "resuming"):
            mood = "running"
        elif mode == "stopping" or status == "Stopped":
            mood = "stopped"
        elif status.startswith("Done"):
            mood = "done"
        elif status in ("Stuck", "Error", "Cannot start", "Unsaved"):
            mood = "stuck"
        else:
            mood = "mail" if sub is None and family.unread(record) else "ready" if ready else "empty"
        self._speak(mood, now)
        color = {"recording": look.REC, "paused": look.WARN, "stuck": look.WARN}.get(mood, look.TEAL)

        sub = self._ready_fact() if sub is None else sub
        short = look.fit(sub, 11.5, 335) if sub != getattr(self, "_long_sub", None) else self._short_sub
        self._long_sub, self._short_sub, self.full_sub = sub, short, sub if short != sub else None
        c = self.card
        self._say(c, self.status_item, status, color)
        c.itemconfig(self.dot_item, image=look.rounded(px(8), px(8), px(4), color))
        self._say(c, self.line_item, self.loop_line)
        self._say(c, self.sub_item, short)
        self._say(c, self.feed_item, self._feed(st, mode))
        self._say(self.mini, self.mini_text, "Mail from home" if mood == "mail" else status, look.HOME if mood == "mail" else look.TEXT)

        share = 0.0
        if mode in ("running", "resuming", "paused"):
            steps = max(1, st.get("total_steps", 1))
            share = clamp((st["current_rep"] - 1 + (st.get("current_step", 1) - 1) / steps) / max(1, st["total_reps"]), 0, 1)
        c.itemconfig(self.track_item, state="hidden" if idle or mode in ("recording", "testing") else "normal")
        width = px(306 * share)
        c.itemconfig(self.fill_item, state="normal" if width >= px(4) else "hidden")
        if width >= px(4):
            c.itemconfig(self.fill_item, image=look.rounded(width, px(4), px(2), look.TEAL))

        go, wait, rest = (look.TEAL, look.INK), (look.WARN, look.WARN_INK), (look.UP, look.MUTE)
        if mode == "recording":
            run, rec, play = ("Start", *rest, False), ("Done", look.REC, look.REC_INK, True), ("■", look.REC, look.REC_INK, True)
        elif mode in ("running", "resuming"):
            run, rec, play = ("Pause", *wait, True), ("Record", *rest, False), ("❚❚", *wait, True)
        elif mode == "paused":
            run = ("Retry step" if st.get("retry_step") else "Resume", *go, True)
            rec, play = ("Restart", look.UP, look.TEXT, True), ("▶", *go, True)
        elif mode in ("testing", "stopping"):
            run, rec = ("Testing" if mode == "testing" else "Stopping", *rest, False), ("Record", *rest, False)
            play = ("■", look.UP, look.TEXT, mode == "testing")
        else:
            run = (f"Start {self.repeat_count}×" if self.repeat_count > 1 else "Start", *go, ready)
            rec, play = ("Record", look.UP, look.REC, True), ("▶", *go, ready)
        for button, (label, fill, ink, enabled) in ((self.run_btn, run), (self.rec_btn, rec), (self.mini_play_btn, play)):
            look.restyle(button, label, fill, ink, enabled)
        look.restyle(self.stop_btn, enabled=mode not in ("idle", "stopping"))
        for button in self.idle_btns:
            look.restyle(button, enabled=idle)
        look.restyle(self.save_btn, enabled=idle and ready)
        look.restyle(self.areas_btn, enabled=idle and ready)

        name = self.active_profile_name or ("Unsaved job" if self.take else "No job yet")
        if name != getattr(self, "_job_name", None):
            self._job_name = name
            look.restyle(self.job_btn, text=look.fit(name, 13, 126, "bold") + " ▾")
        unread = len(family.unread(record))
        look.restyle(self.mail_btn, f"Mail · {unread}" if unread else "Home", look.HOME if unread else look.CARD,
                     look.HOME_INK if unread else look.HOME)
        upcoming = self.time_saved.next_milestone()
        look.restyle(self.saved_btn, f"Saved {format_duration(record['totalSavedSeconds'], compact=True)}   ·   " + (
            f"{upcoming['milestone'].badge} next, {int(upcoming['progress'] * 100)}%" if upcoming else "and counting"), ink=look.TEAL)

    @staticmethod
    def _say(canvas, item, text, color=None):
        if canvas.itemcget(item, "text") != text:
            canvas.itemconfig(item, text=text)
        if color and canvas.itemcget(item, "fill") != color:
            canvas.itemconfig(item, fill=color)

    def _speak(self, mood, now):
        """Loop keeps one line and one pose for as long as a mood lasts."""
        if mood != self.mood:
            self.mood, self.mood_since = mood, now
            self.loop_line = family.line(mood, self.loop_line)
            self.pose_until = now + 4 if mood == "done" else 0
        elif mood in ("ready", "done", "empty") and now - self.mood_since > 180 and not self.collapsed:
            self.mood_since = now  # With nothing to do, his thoughts go home.
            self.loop_line = family.line("homesick", self.loop_line)
        busy = mood in ("running", "testing")
        pose = "cheer" if now < self.pose_until else "focus" if busy or mood == "recording" else "blink" if mood == "paused" else "calm"
        if pose == "calm" and self.motion:
            if now > self.next_blink + 0.14:
                self.next_blink = now + 3 + 3 * (now % 1)
            elif now > self.next_blink:
                pose = "blink"
        if pose != self.pose:
            self.pose = pose
            self.card.itemconfig(self.loop_item, image=look.picture("loop/" + pose, 140))
            self.mini.itemconfig(self.mini_loop, image=look.picture("loop/" + pose, 46))
        if self.motion:
            lift = abs(math.sin(now * 5.2)) * 5 if pose == "cheer" else math.sin(now * 3.4) * 2 if busy else 0
            self.card.coords(self.loop_item, px(70), px(76) - round(lift * px(100) / 100))

    def poke_loop(self):
        if self.state["mode"] != "idle":
            return
        now = time.monotonic()
        self.loop_line = family.line("poke" if int(now * 10) % 2 else "homesick", self.loop_line)
        self.mood_since, self.pose_until = now, now + 1.1

    def _feed(self, st, mode):
        """Two lines about the job in hand: what just happened, or what comes next."""
        if mode == "recording":
            with self.rec_lock:
                total, last = len(self.rec_clicks), [dict(step) for step in self.rec_clicks[-2:]]
            return "\n".join(step_summary(step, total - len(last) + n + 1) for n, step in enumerate(last)) or \
                "Waiting for your first click or key."
        steps = self.take["clicks"] if self.take else []
        if not steps:
            return "No job loaded.\nRecord one and its steps show up here."
        if mode in ("running", "resuming", "paused") and "current_step" in st:
            index = min(st["current_step"], len(steps))
            upcoming = (step_summary(steps[index], index + 1) if index < len(steps) else
                        f"Round {st['current_rep'] + 1} of {st['total_reps']}" if st["current_rep"] < st["total_reps"] else "Finish")
            return f"Now   {step_summary(steps[index - 1], index)}\nNext   {upcoming}"
        key = (id(self.take), len(steps))
        if getattr(self, "_overview", (None,))[0] != key:
            clicks = [step for step in steps if (step.get("kind") or "click") == "click"]
            parts = (family.count(len(steps), "step"), family.count(len(clicks), "click"),
                     family.count(sum(bool(step.get("markedArea")) for step in clicks), "area"))
            self._overview = (key, "   ·   ".join(parts) + "\nFirst   " + step_summary(steps[0], 1))
        return self._overview[1]

    def on_record_or_restart(self):
        if self.state["mode"] == "paused":
            self.on_restart()
        else:
            self.on_toggle_record()

    def on_close_button(self):
        self.root.after_idle(self.on_close)  # let the click finish before its button goes away

    def on_job_menu(self):
        if self.state["mode"] != "idle":
            return
        menu = tk.Menu(self.root, tearoff=False)
        for profile in self.profiles.list()[0][:20]:
            mark = "✓ " if profile["id"] == self.active_profile_id else ""
            menu.add_command(label=mark + profile["name"], command=lambda job=profile: self._load_job(job))
        if menu.index("end") is None:
            menu.add_command(label="No saved jobs yet", state="disabled")
        menu.add_separator()
        enabled = "normal" if self.take else "disabled"
        menu.add_command(label="Save as…", command=self.on_save_profile, state=enabled)
        menu.add_command(label="Export…", command=self.on_export_flow, state=enabled)
        menu.add_command(label="All jobs…", command=self.on_library)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def _speed_label(self):
        return f'Speed {self.playback_speed:g}× ▾'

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
            self._set_state(sub=f'I could not note that setting: {exc}')
            return
        self.playback_speed, self.mouse_sensitivity = speed, sensitivity
        look.restyle(self.speed_btn, text=self._speed_label())

    def on_speed_menu(self):
        if self.state['mode'] != 'idle':
            return
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label='Pointer speed · waits and drags keep their timing', state='disabled')
        menu.add_separator()
        for speed, label in zip(SPEEDS, ('Slower', 'Normal', 'A little faster', 'Fast')):
            prefix = '✓ ' if speed == self.playback_speed else ''
            menu.add_command(label=f'{prefix}{speed:g}× · {label}', command=lambda value=speed: self._save_preferences(speed=value))
        menu.add_separator()
        menu.add_command(label='I pause when you move the mouse · Escape always stops', state='disabled')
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
        self._set_state(mode="testing", status="Testing", sub="Drawing a sample curve beside this card. No clicks.")
        threading.Thread(target=self._test_worker, daemon=True).start()

    def _test_worker(self):
        x0, y0, x1, y1 = self.win_bounds
        start = (max(80.0, x0 - 60.0), clamp((y0 + y1) * 0.5, 100.0, self.screen_h - 100.0))
        mid = (max(60.0, start[0] - 180.0), clamp(start[1] - 95.0, 80.0, self.screen_h - 80.0))
        end = (max(80.0, start[0] - 24.0), clamp(start[1] - 20.0, 80.0, self.screen_h - 80.0))
        with self.lock:
            self.ov_active = [start]
            self.ov_markers = []
            self.ov_color = PALETTE[0]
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
                    self._set_state(mode='idle', status='Stopped', sub='Test stopped.')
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
        self._set_state(mode="idle", status="Ready", sub="The hand works. That was a test, no clicks.")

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
            self._set_state(status=f'Recording · {n}', sub='I note keys too, so no passwords. Done ends it.')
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
        self._set_state(mode='recording', status='Recording · 0', sub='Do the job, then press Done. I note keys too, so no passwords.')

        def on_move(x, y):
            with self.rec_lock:
                if not self.recording or self._point_inside_self(x, y):
                    return
                t = round((time.perf_counter() - self.rec_start) * 1000)
                self.rec_points.append(dict(x=float(x), y=float(y), t=t))
                with self.lock:
                    self.ov_active.append((x, y))
                    self.ov_color = look.DEEP_RED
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
                        self.ov_markers.append((x, y, len(self.rec_clicks), look.DEEP_RED))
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
            self._set_state(mode='idle', status='Error', sub=f'I could not start watching: {exc}')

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
            self._set_state(mode="idle", status="Ready", sub="I saw nothing outside this card. Try again?")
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
            self._set_state(mode="idle", status="Unsaved", sub=f"I could not save the recording: {error}")
            return
        self._set_state(mode="idle", status="Recorded", sub=f"{family.count(len(clicks), 'step')} noted. Save as keeps it under Jobs.")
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
                self._set_state(sub='Record a job or press Import first.')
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
            self._set_state(mode='running', status=f'Round 1/{self.repeat_count}',
                            sub='F8 or your mouse pauses me. Esc stops.', current_step=1, total_steps=len(self.take['clicks']), current_rep=1, total_reps=self.repeat_count)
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
                              sub=f'{reason}. Check the target, then Resume.')

    def on_stop(self):
        mode = self.state['mode']
        if mode == 'recording':
            self._stop_recording()
        elif mode in ('running', 'paused', 'resuming', 'testing'):
            self.stop_event.set()
            self.pause_event.set()
            self._set_state(mode='stopping', status='Stopping', sub='Letting go of everything.')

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
                retry_step=retry, sub=('The drag was interrupted. Put things back, then Retry step.' if retry else
                    f'{self.state.get("pause_reason", "Paused")}. Resume goes on from here, Restart from step 1.'))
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
                self._set_state(mode='resuming', status='Resuming', sub='Going back to the window. Esc stops.')
                for count in (3, 2, 1):
                    self._set_state(status=f'Resuming · {count}')
                    if not self._sleep_interruptible(1):
                        return False
                context['retry_drag'] = False
                if not context.get('action_done'):
                    context['elapsed'] = 0
                self._set_state(mode='running', status=f'Round {self.state.get("current_rep", 1)}/{self.state.get("total_reps", 1)}', retry_step=False)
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
        job_id = getattr(self, 'active_profile_id', None)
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

        def run_fact():
            """What the run has brought so far, and how long it still takes once a full round has been timed."""
            saved = session_human + pending_human
            fact = f'{format_duration(saved)} saved so far.' if saved >= 1 else 'F8 or your mouse pauses me. Esc stops.'
            left = session_work / session_reps * (total_reps - session_reps) - pending_work if session_reps else 0
            return fact + (f' About {format_duration(left, True)} to go.' if left >= 1 else '')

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
                    total_steps=len(take['clicks']), status=f'Round {rep}/{total_reps}', sub=run_fact())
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
                note = f' saved ~{format_duration(session_human)}.' if session_steps > 0 else ' done.'
                self._set_state(status=f'Done · {total_reps}/{total_reps}', sub=family.count(total_reps, 'round') + note)
        except Exception as exc:
            self._set_state(status='Stuck', sub=str(exc))
        finally:
            flush_progress(completed_rep=False)
            if time_saved is not None and session_steps > 0:
                time_saved.append_session(profile_name, session_reps, session_steps, session_work, session_human,
                                          job_id=job_id)
            escape.stop()
            pointer.stop()
            with self.lock:
                self.ov_cursor = None
                self.dirty_overlay = True
                self.state.update(mode='idle', retry_step=False)
                if self.stop_event.is_set():
                    self.state.update(status='Stopped', sub='Stopped. Nothing is held down.')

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
                self._set_state(status="Loaded", sub=f"{family.count(len(data['clicks']), 'step')} from {os.path.basename(path)}.")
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
        self.stop_ears()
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
        if not self.met_loop:
            self.root.after(400, self.on_welcome)
        if self.dictation["on"]:
            self.root.after(600, self.start_ears)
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
