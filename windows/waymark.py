#!/usr/bin/env python3
"""Waymark for Windows. Records desktop workflows, keyboard shortcuts, drags and click areas."""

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
from library import LibraryMixin
from transfer import TransferMixin
from native import clipboard_sequence, foreground_window, is_own_window, activate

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
        # A topmost Tk child can sit above its owner. Cut the card out of the trail.
        c.create_rectangle(*card, fill=CHROMA_KEY, outline="")


class WaymarkFloatingApp(LibraryMixin, TransferMixin):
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

        self.repeat_count = 1
        self.style_index = 0
        self.collapsed = False
        self.drag_origin = (0, 0)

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
            return f"{len(self.take['clicks'])} steps ready · recorded timing"
        return "Click Test to verify, or Record to teach a task"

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

        row2 = tk.Frame(self.card, bg="#111827")
        row2.pack(fill="x", pady=(8, 0))
        tk.Label(row2, text="Repeat", bg="#111827", fg="#D1D5DB", font=("TkDefaultFont", 8)).pack(side="left")
        self._make_btn(row2, "−", lambda: self.adjust_repeat(-1), bg="#1F2937", fg="#FFFFFF", padx=6, pady=2).pack(side="left", padx=(6, 0))
        self.rep_lbl = tk.Label(row2, text=f"{self.repeat_count}×", bg="#111827", fg="#FFFFFF", font=("TkFixedFont", 9), width=4)
        self.rep_lbl.pack(side="left")
        self._make_btn(row2, "+", lambda: self.adjust_repeat(1), bg="#1F2937", fg="#FFFFFF", padx=6, pady=2).pack(side="left")
        self.style_btn = self._make_btn(row2, f"Style: {STYLE_LABELS[STYLES[self.style_index]]}", self.cycle_style, bg="#1F2937", fg="#E5E7EB", font=("TkDefaultFont", 8), padx=8, pady=3)
        self.style_btn.pack(side="right")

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
        for label, command in [("Save profile", self.on_save_profile), ("Library", self.on_library), ("Steps / Areas", self.on_steps)]:
            self._make_btn(row4, label, command, padx=7, pady=3).pack(side="left", padx=(0, 5))
        self.mini = tk.Frame(self.root, bg="#111827", highlightbackground="#374151", highlightthickness=1, padx=10, pady=7)
        self.mini_lbl = tk.Label(self.mini, text="Waymark · Ready", bg="#111827", fg="#FFFFFF",
                                 font=("TkDefaultFont", 9, "bold"), cursor="hand2")
        self.mini_lbl.pack(side="left")
        for widget in (self.mini, self.mini_lbl):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._finish_drag)

    def _finish_drag(self, event):
        if not self.dragged:
            self.toggle_collapse()

    def _start_drag(self, event):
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

    def adjust_repeat(self, delta: int):
        with self.lock:
            if self.state["mode"] != "idle":
                return
        self.repeat_count = int(clamp(self.repeat_count + delta, 1, 99))
        self.rep_lbl.config(text=f"{self.repeat_count}×")

    def cycle_style(self):
        with self.lock:
            if self.state["mode"] != "idle":
                return
        self.style_index = (self.style_index + 1) % len(STYLES)
        self._style_btn(self.style_btn, text=f"Style: {STYLE_LABELS[STYLES[self.style_index]]}")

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
        self.status_lbl.config(text=st["status"])
        self.sub_lbl.config(text=st["sub"])
        self.mini_lbl.config(text=f"Waymark · {st['status']}")

        if mode == "recording":
            self.status_lbl.config(fg="#FCA5A5")
            self._style_btn(self.rec_btn, text="Done", bg="#DC2626", fg="#FFFFFF")
            self._style_btn(self.run_btn, text="Start", bg="#1F2937", fg="#6B7280")
        elif mode == "running":
            self.status_lbl.config(fg="#6EE7B7")
            self._style_btn(self.rec_btn, text="Record", bg="#1F2937", fg="#6B7280")
            self._style_btn(self.run_btn, text="Pause", bg="#B45309", fg="#FFFFFF")
        elif mode == "paused":
            self.status_lbl.config(fg="#FCD34D")
            self._style_btn(self.rec_btn, text="Record", bg="#1F2937", fg="#6B7280")
            self._style_btn(self.run_btn, text="Resume", bg="#1D4ED8", fg="#FFFFFF")
        elif mode == "testing":
            self.status_lbl.config(fg="#93C5FD")
            self._style_btn(self.run_btn, text="Testing…", bg="#1F2937", fg="#9CA3AF")
        else:
            self.status_lbl.config(fg="#93C5FD")
            self._style_btn(self.rec_btn, text="Record", bg="#1F2937", fg="#FCA5A5")
            label = f"Start {self.repeat_count}×" if self.repeat_count > 1 else "Start"
            self._style_btn(self.run_btn, text=label, bg="#1D4ED8" if self.take else "#1F2937", fg="#FFFFFF" if self.take else "#9CA3AF")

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
        self._set_state(mode="testing", status="Testing", sub="Drawing a sample arc beside this card (no clicks)")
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
        self.mouse_ctrl.position = start
        expected = start
        for a, b in ((start, mid), (mid, end)):
            frames = generate_segment(a, b, self.model, "explore", self.screen_w, self.screen_h)
            for fx, fy, dt in frames:
                if self.stop_event.is_set():
                    with self.lock:
                        self.ov_cursor = None
                        self.dirty_overlay = True
                    self._set_state(mode='idle', status='Stopped', sub='Test stopped')
                    return
                self.mouse_ctrl.position = (fx, fy)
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
                elif self.pending_drag is not None:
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
        last_t = self.rec_clicks[-1]["t"]
        trimmed = [p for p in self.rec_points if p["t"] <= last_t + 160]
        if len(trimmed) < 2:
            trimmed = [{"x": c["x"], "y": c["y"], "t": c["t"]} for c in self.rec_clicks]
        t0 = min(trimmed[0]["t"], self.rec_clicks[0]["t"])
        points = [{"x": p["x"], "y": p["y"], "t": max(0, p["t"] - t0)} for p in trimmed]
        clicks = [{**c, "t": max(0, c["t"] - t0), **({'endT': c['endT'] - t0} if 'endT' in c else {})} for c in self.rec_clicks]
        self.active_profile_id = None
        self.active_profile_name = None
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
        with self.lock:
            mode = self.state["mode"]
        if mode == "recording":
            self._stop_recording()
            return
        if mode == "running":
            self.pause_event.clear()
            with self.lock:
                self.state["mode"] = "paused"
                self.state["status"] = f"Paused · {self.state['current_rep']}/{self.state['total_reps']}"
                self.state["sub"] = "Click Resume to continue or Stop to cancel"
            return
        if mode == "paused":
            try:
                activate(self.playback_window)
            except RuntimeError as exc:
                self._set_state(sub=str(exc))
                return
            self.pause_event.set()
            with self.lock:
                self.state["mode"] = "running"
                self.state["status"] = f"Running · {self.state['current_rep']}/{self.state['total_reps']}"
                self.state["sub"] = "Continuing on a fresh path · move mouse to stop"
            return
        if mode != "idle":
            return
        if not self.take or not self.take.get("clicks"):
            self._set_state(sub="Record a task or click Load first")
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
        total = self.repeat_count
        style = STYLES[self.style_index]
        self._set_state(mode="running", status=f"Running · 1/{total}", sub="Starting… move mouse anytime to stop", current_rep=1, total_reps=total)
        threading.Thread(target=self._replay_worker, args=(self.take, dict(self.model), style, total), daemon=True).start()

    def on_stop(self):
        with self.lock:
            mode = self.state["mode"]
        if mode == "recording":
            self._stop_recording()
            return
        if mode in ("running", "paused", "testing"):
            self.stop_event.set()
            self.pause_event.set()
            with self.lock:
                self.ov_cursor = None
                self.dirty_overlay = True
            self._set_state(mode="stopping", status="Stopping", sub="Waiting for input release…")

    def _sleep_interruptible(self, seconds: float) -> bool:
        if self.stop_event.is_set():
            return False
        while not self.pause_event.is_set():
            if self.stop_event.wait(0.015):
                return False
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            if self.stop_event.is_set():
                return False
            while not self.pause_event.is_set():
                if self.stop_event.is_set():
                    return False
                time.sleep(0.015)
                end += 0.015
            time.sleep(min(0.015, max(0.001, end - time.perf_counter())))
        return not self.stop_event.is_set()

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

    def _wait_clipboard(self, baseline):
        remaining = 5.0
        while remaining > 0:
            if clipboard_sequence() != baseline:
                return True
            if not self._sleep_interruptible(0.05):
                return False
            remaining -= 0.05
        raise RuntimeError('Clipboard did not change within 5 seconds; check the copy step')

    def _move_pointer(self, dst, model, style, duration=None):
        cur = tuple(self.mouse_ctrl.position)
        frames = generate_segment(cur, dst, model, style, self.screen_w, self.screen_h)
        if duration is not None:
            span = sum(f[2] for f in frames)
            frames = [(x, y, dt * max(duration, 0.05) / span) for x, y, dt in frames]
        expected = cur
        for x, y, dt in frames:
            if not self._sleep_interruptible(0):
                return False
            if math.dist(self.mouse_ctrl.position, expected) > 6:
                raise RuntimeError('Pointer moved; playback stopped')
            self.mouse_ctrl.position = (x, y)
            expected = tuple(self.mouse_ctrl.position)
            with self.lock:
                self.ov_active.append(expected)
                self.ov_cursor = expected
                self.dirty_overlay = True
            if not self._sleep_interruptible(dt):
                return False
        return True

    def _replay_worker(self, take, model, style, total_reps):
        escape = keyboard.Listener(on_press=lambda key: self.stop_event.set() if key == keyboard.Key.esc else None)
        try:
            escape.start()
            if not self._sleep_interruptible(0.65):
                return
            sx, sy = self.screen_w / take['screenW'], self.screen_h / take['screenH']
            for rep in range(1, total_reps + 1):
                self._set_state(mode='running', status=f'Running · {rep}/{total_reps}', current_rep=rep,
                                sub='Recorded timing · Escape or move pointer to stop')
                self.run_counter += 1
                color = PALETTE[(self.run_counter - 1) % len(PALETTE)]
                with self.lock:
                    self.ov_active = []
                    self.ov_markers = []
                    self.ov_color = color
                    self.ov_dashed = style == 'rigid'
                previous_end = 0
                previous_action_duration = 0
                baseline = clipboard_sequence()
                expected = tuple(self.mouse_ctrl.position)
                for index, step in enumerate(take['clicks']):
                    # Preserve application/network waits; movement/action time counts toward the gap.
                    gap = max(0, (step['t'] - previous_end) / 1000 - previous_action_duration)
                    self._set_state(sub=f'Step {index + 1}/{len(take["clicks"])} · {step.get("kind") or "click"}')
                    if not self._sleep_interruptible(gap):
                        return
                    if math.dist(self.mouse_ctrl.position, expected) > 6:
                        raise RuntimeError('Pointer moved; playback stopped')
                    if is_own_window(foreground_window()):
                        raise RuntimeError('Waymark has keyboard focus; restore the target and start again')
                    started = time.perf_counter()
                    kind = step.get('kind') or 'click'
                    if kind in ('click', 'scroll'):
                        dst = landing(step, sx, sy, self.screen_w, self.screen_h, style == 'rigid', self._point_inside_self)
                        if not self._move_pointer(dst, model, style):
                            return
                        if not self._sleep_interruptible(0.05):
                            return
                        if math.dist(self.mouse_ctrl.position, dst) > 3:
                            raise RuntimeError('Pointer moved before click')
                        baseline = clipboard_sequence()
                        if kind == 'scroll':
                            self.mouse_ctrl.scroll(step['dx'], step['dy'])
                        elif step.get('dragEndX') is not None:
                            end = (step['dragEndX'] * sx, step['dragEndY'] * sy)
                            if self._point_inside_self(*end):
                                raise RuntimeError('Waymark covers the drag destination')
                            button = getattr(mouse.Button, step.get('button', 'left'))
                            self.mouse_ctrl.press(button)
                            try:
                                if not self._move_pointer(end, model, 'rigid', (step.get('endT', step['t'] + 300) - step['t']) / 1000):
                                    return
                            finally:
                                self.mouse_ctrl.release(button)
                        else:
                            self.mouse_ctrl.click(getattr(mouse.Button, step.get('button', 'left')), 1)
                        with self.lock:
                            self.ov_markers.append((*dst, index + 1, color))
                            self.dirty_overlay = True
                    elif kind == 'clipboardWait':
                        if not self._wait_clipboard(baseline):
                            return
                    elif kind in ('copy', 'cut', 'paste'):
                        baseline = clipboard_sequence()
                        self._shortcut({'copy': 'c', 'cut': 'x', 'paste': 'v'}[kind], step.get('modifiers', ['ctrl']))
                        if kind != 'paste' and not self._wait_clipboard(baseline):
                            return
                    elif kind == 'key':
                        encoded = step['key']
                        if 'vk' in encoded:
                            key = keyboard.KeyCode.from_vk(encoded['vk'])
                        elif 'char' in encoded:
                            key = keyboard.KeyCode.from_char(encoded['char'])
                        else:
                            key = getattr(keyboard.Key, encoded['name'])
                        self._shortcut(key, step.get('modifiers', []))
                    expected = tuple(self.mouse_ctrl.position)
                    previous_end = step.get('endT', step['t'])
                    previous_action_duration = max(0, time.perf_counter() - started - (previous_end - step['t']) / 1000)
                if rep < total_reps and not self._sleep_interruptible(0.5):
                    return
            self._set_state(status=f'Done · {total_reps}/{total_reps}', sub='All recorded steps completed')
        except Exception as exc:
            self._set_state(status='Stopped', sub=str(exc))
        finally:
            escape.stop()
            with self.lock:
                self.ov_cursor = None
                self.dirty_overlay = True
                self.state['mode'] = 'idle'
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
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass
        self.recording = False
        if self.keyboard_listener is not None:
            self.keyboard_listener.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if "--input-fixture" in sys.argv:
        from smoke import input_fixture
        input_fixture(sys.argv[sys.argv.index('--input-fixture') + 1])
        sys.exit(0)
    app = WaymarkFloatingApp()
    if "--smoke-test" in sys.argv:
        from smoke import run
        try:
            run(app)
        finally:
            app.on_close()
        sys.exit(0)
    app.run()
