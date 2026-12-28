"""Click-through confetti celebration overlay, fanfare + voice audio, and Time Saved UI for Windows."""
from collections import deque
import ctypes
import io
import math
import os
import random
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
import wave

try:
    from time_saved import (
        MILESTONES,
        estimate_run_human_seconds,
        format_duration,
    )
except ImportError:
    from windows.time_saved import (
        MILESTONES,
        estimate_run_human_seconds,
        format_duration,
    )

CELEBRATION_CHROMA = "#01FF01"
CONFETTI_COLORS = (
    "#FACC15",  # Gold
    "#3B82F6",  # Cobalt
    "#10B981",  # Emerald
    "#F43F5E",  # Coral
    "#A855F7",  # Violet
    "#EC4899",  # Pink
    "#06B6D4",  # Cyan
)


def make_fanfare_wav(sample_rate: int = 44100) -> bytes:
    """Synthesize a crisp ascending C-major sparkle arpeggio WAV in memory."""
    notes = (
        (523.25, 0.00, 0.24, 0.22),  # C5
        (659.25, 0.09, 0.25, 0.22),  # E5
        (783.99, 0.18, 0.28, 0.24),  # G5
        (1046.50, 0.27, 0.44, 0.28),  # C6
    )
    total_duration = 0.74
    sample_count = int(sample_rate * total_duration)
    pcm = bytearray(sample_count * 2)
    two_pi = 2.0 * math.pi
    for i in range(sample_count):
        t = i / sample_rate
        sample = 0.0
        for freq, start, dur, amp in notes:
            local = t - start
            if 0.0 <= local < dur:
                attack = min(1.0, local / 0.012)
                decay = math.exp(-local * 5.8)
                env = attack * decay
                val = math.sin(two_pi * freq * local) + 0.25 * math.sin(two_pi * freq * 2.0 * local)
                sample += val * amp * env
        clamped = max(-0.95, min(0.95, sample))
        struct.pack_into("<h", pcm, i * 2, int(clamped * 32767))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return buf.getvalue()


def play_celebration_audio(voice_line: str, silent: bool = False):
    """Play ascending fanfare chime followed by built-in Windows speech synthesis."""
    if silent or os.environ.get("WAYMARK_SILENT") == "1" or sys.platform != "win32":
        return

    def worker():
        try:
            import winsound

            wav = make_fanfare_wav()
            winsound.PlaySound(wav, winsound.SND_MEMORY)
        except Exception:
            pass
        if not voice_line:
            return
        try:
            script = (
                "try { "
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 1; "
                "$s.Speak($env:WAYMARK_SPEECH) "
                "} catch { "
                "(New-Object -ComObject SAPI.SpVoice).Speak($env:WAYMARK_SPEECH) | Out-Null "
                "}"
            )
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script],
                env={**os.environ, "WAYMARK_SPEECH": voice_line},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                timeout=15,
                check=False,
            )
        except Exception:
            pass

    threading.Thread(target=worker, daemon=True).start()


def _star_points(cx, cy, radius, angle):
    inner = radius * 0.45
    pts = []
    for i in range(10):
        r = radius if i % 2 == 0 else inner
        theta = angle + i * (math.pi / 5.0) - math.pi / 2.0
        pts.extend((cx + math.cos(theta) * r, cy + math.sin(theta) * r))
    return pts


def _rect_points(cx, cy, w, h, angle):
    ca, sa = math.cos(angle), math.sin(angle)
    hw, hh = w * 0.5, h * 0.5
    corners = ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    pts = []
    for dx, dy in corners:
        pts.extend((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
    return pts


class CelebrationOverlay:
    """Non-activating click-through confetti and milestone banner overlay on Windows."""

    def __init__(self, root: tk.Tk, width: int, height: int):
        self.root = root
        self.width = max(640, int(width))
        self.height = max(480, int(height))
        self.win = None
        self.canvas = None
        self.queue = deque()
        self.active = False
        self.pieces = []
        self.milestone = None
        self.total_saved_text = ""
        self.started_at = 0.0
        self.last_tick = 0.0
        self.duration = 5.4
        self._after_id = None

    def celebrate(self, milestone, total_saved_seconds: float, voice_enabled: bool = True,
                  overlay_enabled: bool = True, silent: bool = False):
        self.queue.append((milestone, total_saved_seconds, voice_enabled, overlay_enabled, silent))
        if not self.active:
            self._start_next()

    def stop(self):
        self.queue.clear()
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        self._destroy_window()
        self.active = False

    def _destroy_window(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None
            self.canvas = None

    def _create_window(self):
        self._destroy_window()
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.geometry(f"{self.width}x{self.height}+0+0")
        win.attributes("-topmost", True)
        if sys.platform == "win32":
            win.attributes("-transparentcolor", CELEBRATION_CHROMA)
        win.configure(bg=CELEBRATION_CHROMA)
        canvas = tk.Canvas(win, width=self.width, height=self.height, bg=CELEBRATION_CHROMA, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        win.update_idletasks()
        if sys.platform == "win32":
            try:
                user32 = ctypes.windll.user32
                user32.GetParent.argtypes = [ctypes.c_void_p]
                user32.GetParent.restype = ctypes.c_void_p
                user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
                user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
                hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
                style = user32.GetWindowLongW(hwnd, -20)
                # WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
                user32.SetWindowLongW(hwnd, -20, style | 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000)
            except Exception:
                pass
        self.win = win
        self.canvas = canvas

    def _spawn_pieces(self):
        self.pieces = []
        origins = (
            (self.width * 0.22, -14.0, 1.0),
            (self.width * 0.50, -18.0, 0.0),
            (self.width * 0.78, -14.0, -1.0),
        )
        for i in range(115):
            ox, oy, bias = origins[i % len(origins)]
            self.pieces.append(
                {
                    "x": ox + random.uniform(-90, 90),
                    "y": oy - random.uniform(0, 140),
                    "vx": random.uniform(-240, 240) + bias * random.uniform(40, 160),
                    "vy": random.uniform(120, 410),
                    "size": random.uniform(7.5, 13.5),
                    "aspect": random.uniform(0.45, 0.85),
                    "angle": random.uniform(0, math.tau),
                    "spin": random.uniform(-7.0, 7.0),
                    "phase": random.uniform(0, math.tau),
                    "wobble": random.uniform(3.5, 7.0),
                    "shape": 2 if i % 9 == 0 else (1 if i % 4 == 0 else 0),
                    "color": CONFETTI_COLORS[i % len(CONFETTI_COLORS)],
                }
            )

    def _start_next(self):
        if not self.queue:
            self._destroy_window()
            self.active = False
            return
        milestone, total_saved, voice_enabled, overlay_enabled, silent = self.queue.popleft()
        self.active = True
        self.milestone = milestone
        self.total_saved_text = format_duration(total_saved)

        if voice_enabled and not silent:
            play_celebration_audio(milestone.voice_line, silent=silent)

        if not overlay_enabled:
            self._after_id = self.root.after(2200, self._start_next)
            return

        try:
            self._create_window()
        except Exception:
            self.active = False
            return

        self._spawn_pieces()
        self.started_at = time.perf_counter()
        self.last_tick = self.started_at
        self._tick()

    def _tick(self):
        if not self.active or self.canvas is None:
            return
        now = time.perf_counter()
        dt = min(0.05, max(0.008, now - self.last_tick))
        self.last_tick = now
        elapsed = now - self.started_at
        if elapsed >= self.duration:
            self._start_next()
            return

        drag = 0.62 ** dt
        for p in self.pieces:
            p["vx"] *= drag
            p["vy"] = min(p["vy"] + 340.0 * dt, 460.0)
            p["phase"] += p["wobble"] * dt
            sway = math.sin(p["phase"]) * 62.0
            p["x"] += (p["vx"] + sway) * dt
            p["y"] += p["vy"] * dt
            p["angle"] += p["spin"] * dt

        self._draw(elapsed)
        self._after_id = self.root.after(28, self._tick)

    def _draw(self, elapsed: float):
        c = self.canvas
        if c is None:
            return
        c.delete("all")
        for p in self.pieces:
            if p["y"] > self.height + 30:
                continue
            flutter = max(0.25, abs(math.cos(p["phase"] * 1.1)))
            if p["shape"] == 2:
                pts = _star_points(p["x"], p["y"], p["size"] * 0.65, p["angle"])
                c.create_polygon(*pts, fill=p["color"], outline="")
            elif p["shape"] == 1:
                r = p["size"] * 0.4
                c.create_oval(p["x"] - r * flutter, p["y"] - r, p["x"] + r * flutter, p["y"] + r,
                              fill=p["color"], outline="")
            else:
                pts = _rect_points(p["x"], p["y"], p["size"] * flutter, p["size"] * p["aspect"], p["angle"])
                c.create_polygon(*pts, fill=p["color"], outline="")

        if self.milestone is None:
            return
        enter = min(1.0, elapsed / 0.36)
        ease_out = 1.0 - (1.0 - enter) ** 3
        bw = min(476, self.width - 40)
        bh = 94
        x0 = (self.width - bw) * 0.5
        y0 = 56.0 - (1.0 - ease_out) * 34.0
        x1, y1 = x0 + bw, y0 + bh

        # Crisp floating banner card (chroma-key safe, no alpha halos)
        c.create_rectangle(x0, y0, x1, y1, fill="#0F172A", outline="#F59E0B", width=3)
        mx, my = x0 + 46, (y0 + y1) * 0.5
        c.create_oval(mx - 26, my - 26, mx + 26, my + 26, fill="#451A03", outline="#FACC15", width=2)
        c.create_text(mx, my, text=self.milestone.badge, fill="#FDE047", font=("TkDefaultFont", 12, "bold"))

        tx = x0 + 88
        c.create_text(tx, y0 + 20, anchor="w", text="WAYMARK MILESTONE UNLOCKED",
                      fill="#FCD34D", font=("TkDefaultFont", 8, "bold"))
        c.create_text(tx, y0 + 44, anchor="w", text=self.milestone.title,
                      fill="#FFFFFF", font=("TkDefaultFont", 14, "bold"))
        c.create_text(tx, y0 + 70, anchor="w",
                      text=f"{self.milestone.subtitle}  ·  Saved: {self.total_saved_text}",
                      fill="#CBD5E1", font=("TkDefaultFont", 9))


class TimeSavedMixin:
    def _time_saved_badge_text(self):
        rec = self.time_saved.record
        saved = format_duration(rec["totalSavedSeconds"], compact=True)
        nxt = self.time_saved.next_milestone()
        if nxt is not None:
            pct = int(round(nxt["progress"] * 100))
            return f"★ Saved {saved} · Next {nxt['milestone'].badge} ({pct}%)"
        return f"★ Saved {saved} · All milestones unlocked"

    def _trigger_celebration(self, milestone, force_overlay: bool = False, silent: bool = False):
        rec = self.time_saved.record
        self.celebration.celebrate(
            milestone=milestone,
            total_saved_seconds=rec["totalSavedSeconds"],
            voice_enabled=rec.get("celebrationVoice", True),
            overlay_enabled=True if force_overlay else rec.get("celebrationOverlay", True),
            silent=silent,
        )

    def on_time_saved(self):
        if self.state["mode"] != "idle":
            return
        win = tk.Toplevel(self.root)
        win.title(f"Waymark {self.app_version} · Time Saved & Milestones")
        win.geometry("620x560")
        win.resizable(False, False)
        win.configure(bg="#0F172A")
        win.attributes("-topmost", True)
        win.transient(self.root)
        win.grab_set()

        body = tk.Frame(win, bg="#0F172A", padx=16, pady=14)
        body.pack(fill="both", expand=True)

        # Hero summary card
        hero = tk.Frame(body, bg="#1E293B", highlightbackground="#334155", highlightthickness=1, padx=14, pady=12)
        hero.pack(fill="x")
        hero_left = tk.Frame(hero, bg="#1E293B")
        hero_left.pack(side="left", fill="x", expand=True)
        tk.Label(hero_left, text="TOTAL MANUAL TIME SAVED", bg="#1E293B", fg="#94A3B8",
                 font=("TkDefaultFont", 8, "bold")).pack(anchor="w")
        hero_total = tk.Label(hero_left, text="0s", bg="#1E293B", fg="#FDE047",
                              font=("TkDefaultFont", 22, "bold"))
        hero_total.pack(anchor="w")
        hero_detail = tk.Label(hero_left, text="", bg="#1E293B", fg="#CBD5E1", font=("TkDefaultFont", 9))
        hero_detail.pack(anchor="w")

        hero_right = tk.Frame(hero, bg="#1E293B")
        hero_right.pack(side="right")
        hero_runs = tk.Label(hero_right, text="", bg="#1E293B", fg="#F8FAFC", font=("TkDefaultFont", 10, "bold"))
        hero_runs.pack(anchor="e")
        hero_steps = tk.Label(hero_right, text="", bg="#1E293B", fg="#94A3B8", font=("TkDefaultFont", 8))
        hero_steps.pack(anchor="e")

        # Period breakdown cards
        periods_frame = tk.Frame(body, bg="#0F172A")
        periods_frame.pack(fill="x", pady=(10, 0))
        period_widgets = {}
        for col, (key, title) in enumerate((("today", "Today"), ("week", "Last 7 Days"),
                                            ("month", "Last 30 Days"), ("all", "All Time"))):
            card = tk.Frame(periods_frame, bg="#1E293B", highlightbackground="#334155", highlightthickness=1, padx=10, pady=8)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 0))
            periods_frame.columnconfigure(col, weight=1)
            tk.Label(card, text=title, bg="#1E293B", fg="#94A3B8", font=("TkDefaultFont", 8)).pack(anchor="w")
            val = tk.Label(card, text="0s", bg="#1E293B", fg="#FFFFFF", font=("TkDefaultFont", 12, "bold"))
            val.pack(anchor="w")
            sub = tk.Label(card, text="Worked 0s", bg="#1E293B", fg="#94A3B8", font=("TkDefaultFont", 8))
            sub.pack(anchor="w")
            period_widgets[key] = (val, sub)

        # Loaded flow estimate strip
        estimate_lbl = tk.Label(body, text="", bg="#172554", fg="#BFDBFE", font=("TkDefaultFont", 8),
                                anchor="w", padx=10, pady=5)
        estimate_lbl.pack(fill="x", pady=(10, 0))

        # Milestones header & cards
        ms_header = tk.Frame(body, bg="#0F172A")
        ms_header.pack(fill="x", pady=(10, 4))
        tk.Label(ms_header, text="Milestones", bg="#0F172A", fg="#FFFFFF",
                 font=("TkDefaultFont", 10, "bold")).pack(side="left")

        def preview_celebration():
            progress = self.time_saved.milestone_progress()
            unlocked = [p["milestone"] for p in progress if p["isUnlocked"]]
            target = unlocked[-1] if unlocked else MILESTONES[0]
            self._trigger_celebration(target, force_overlay=True)

        tk.Button(ms_header, text="Preview celebration", command=preview_celebration,
                  bg="#1F2937", fg="#FDE047", relief="flat", padx=8, pady=2,
                  font=("TkDefaultFont", 8, "bold")).pack(side="right")

        ms_frame = tk.Frame(body, bg="#0F172A")
        ms_frame.pack(fill="x")
        ms_cards = {}
        for col, m in enumerate(MILESTONES):
            card = tk.Frame(ms_frame, bg="#1E293B", highlightbackground="#334155", highlightthickness=1, padx=10, pady=8)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0))
            ms_frame.columnconfigure(col, weight=1)
            top = tk.Frame(card, bg="#1E293B")
            top.pack(fill="x")
            badge = tk.Label(top, text=m.badge, bg="#334155", fg="#E2E8F0",
                             font=("TkDefaultFont", 9, "bold"), padx=6, pady=1)
            badge.pack(side="left")
            pct_lbl = tk.Label(top, text="0%", bg="#1E293B", fg="#94A3B8", font=("TkDefaultFont", 8))
            pct_lbl.pack(side="right")
            replay_btn = tk.Button(top, text="Replay", command=lambda target=m: self._trigger_celebration(target, force_overlay=True),
                                   bg="#451A03", fg="#FDE047", relief="flat", padx=6, pady=0, font=("TkDefaultFont", 8))
            tk.Label(card, text=m.short_label, bg="#1E293B", fg="#FFFFFF",
                     font=("TkDefaultFont", 9, "bold")).pack(anchor="w", pady=(5, 3))
            bar = tk.Canvas(card, height=7, bg="#334155", highlightthickness=0)
            bar.pack(fill="x")
            status = tk.Label(card, text="", bg="#1E293B", fg="#94A3B8", font=("TkDefaultFont", 8))
            status.pack(anchor="w", pady=(4, 0))
            ms_cards[m.id] = (card, badge, pct_lbl, replay_btn, bar, status)

        # Recent activity
        tk.Label(body, text="Recent Runs", bg="#0F172A", fg="#FFFFFF",
                 font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(10, 4))
        sessions_list = tk.Listbox(body, height=6, bg="#1E293B", fg="#E2E8F0",
                                   selectbackground="#334155", relief="flat",
                                   highlightthickness=1, highlightbackground="#334155",
                                   font=("TkDefaultFont", 8))
        sessions_list.pack(fill="both", expand=True)

        # Footer toggles & actions
        footer = tk.Frame(body, bg="#0F172A")
        footer.pack(fill="x", pady=(10, 0))
        voice_var = tk.BooleanVar(win, value=self.time_saved.record.get("celebrationVoice", True))
        overlay_var = tk.BooleanVar(win, value=self.time_saved.record.get("celebrationOverlay", True))
        tk.Checkbutton(
            footer, text="Voice & chime", variable=voice_var,
            command=lambda: self.time_saved.set_celebration_voice(voice_var.get()),
            bg="#0F172A", fg="#CBD5E1", selectcolor="#1E293B", activebackground="#0F172A",
            activeforeground="#FFFFFF", font=("TkDefaultFont", 8),
        ).pack(side="left")
        tk.Checkbutton(
            footer, text="Confetti overlay", variable=overlay_var,
            command=lambda: self.time_saved.set_celebration_overlay(overlay_var.get()),
            bg="#0F172A", fg="#CBD5E1", selectcolor="#1E293B", activebackground="#0F172A",
            activeforeground="#FFFFFF", font=("TkDefaultFont", 8),
        ).pack(side="left", padx=(8, 0))

        def reset_stats():
            if messagebox.askyesno(
                "Reset time-saved history",
                "Clear saved time totals, daily history, recent runs, and unlocked milestones on this PC?",
                parent=win,
            ):
                self.time_saved.reset()
                refresh()
                self._apply_ui()

        tk.Button(footer, text="Close", command=win.destroy, bg="#1D4ED8", fg="#FFFFFF",
                  relief="flat", padx=12, pady=4, font=("TkDefaultFont", 8, "bold")).pack(side="right")
        reset_btn = tk.Button(footer, text="Reset stats…", command=reset_stats, bg="#1F2937", fg="#FCA5A5",
                              relief="flat", padx=10, pady=4, font=("TkDefaultFont", 8))
        reset_btn.pack(side="right", padx=(0, 8))

        def refresh():
            rec = self.time_saved.record
            saved = rec["totalSavedSeconds"]
            worked = rec["totalWorkSeconds"]
            hero_total.config(text=format_duration(saved))
            if worked >= 0.5 and saved > 0:
                pace = f"{saved / worked:.2f}× vs manual pace"
            else:
                pace = "Run a workflow to measure pace"
            hero_detail.config(text=f"Waymark worked {format_duration(worked)}  ·  {pace}")
            runs = rec["totalRuns"]
            steps = rec["totalSteps"]
            hero_runs.config(text=f"{runs} {'run' if runs == 1 else 'runs'}")
            hero_steps.config(text=f"{steps} {'step' if steps == 1 else 'steps'} automated")

            summaries = {
                "today": self.time_saved.summary(days=1),
                "week": self.time_saved.summary(days=7),
                "month": self.time_saved.summary(days=30),
                "all": self.time_saved.summary(days=None),
            }
            for key, (val_lbl, sub_lbl) in period_widgets.items():
                b = summaries[key]
                val_lbl.config(text=format_duration(b["savedSeconds"], compact=True))
                sub_lbl.config(text=f"Worked {format_duration(b['workSeconds'], compact=True)}")

            if self.take and self.take.get("clicks"):
                one = estimate_run_human_seconds(self.take["clicks"], 1)
                total_est = estimate_run_human_seconds(self.take["clicks"], self.repeat_count)
                estimate_lbl.config(
                    text=f"Loaded flow: ~{format_duration(one)}/run  ·  {self.repeat_count}× saves ~{format_duration(total_est)} of manual effort"
                )
            else:
                estimate_lbl.config(text="Record or load a flow to see estimated manual time saved per run.")

            win.update_idletasks()
            for item in self.time_saved.milestone_progress():
                m = item["milestone"]
                card, badge, pct_lbl, replay_btn, bar, status = ms_cards[m.id]
                unlocked = item["isUnlocked"]
                card.config(highlightbackground="#F59E0B" if unlocked else "#334155")
                badge.config(bg="#451A03" if unlocked else "#334155",
                             fg="#FDE047" if unlocked else "#E2E8F0")
                if unlocked:
                    pct_lbl.pack_forget()
                    if not replay_btn.winfo_manager():
                        replay_btn.pack(side="right")
                    status.config(text="Unlocked!", fg="#FCD34D")
                else:
                    replay_btn.pack_forget()
                    if not pct_lbl.winfo_manager():
                        pct_lbl.pack(side="right")
                    pct_lbl.config(text=f"{int(round(item['progress'] * 100))}%")
                    status.config(text=f"{format_duration(item['remainingSeconds'], compact=True)} to go", fg="#94A3B8")
                bar.delete("all")
                bw = max(120, bar.winfo_width())
                fill_w = max(4, int(bw * item["progress"])) if item["progress"] > 0 else 0
                if fill_w > 0:
                    bar.create_rectangle(0, 0, fill_w, 7, fill="#F59E0B" if unlocked else "#3B82F6", outline="")

            sessions_list.delete(0, "end")
            if not rec["sessions"]:
                sessions_list.insert("end", "  Complete a replay run to record time saved (Test mode does not count).")
            else:
                for s in rec["sessions"]:
                    rep_str = f"{s['reps']}× · " if s["reps"] > 0 else ""
                    sessions_list.insert(
                        "end",
                        f"  {s['profileName']}   ·   {rep_str}{s['steps']} steps   ·   worked {format_duration(s['workSeconds'])}   →   +{format_duration(s['savedSeconds'])} saved",
                    )

            reset_btn.config(state="normal" if (steps > 0 or saved > 0) else "disabled")

        win.bind("<Escape>", lambda _e: win.destroy())
        refresh()
