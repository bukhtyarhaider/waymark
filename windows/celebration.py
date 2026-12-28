"""Click-through confetti celebration overlay, fanfare and voice for Windows."""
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
import wave

try:
    import look
    from family import CREW
    from time_saved import format_duration
except ImportError:
    from windows import look
    from windows.family import CREW
    from windows.time_saved import format_duration

CELEBRATION_CHROMA = "#01FF01"
CONFETTI_COLORS = (look.TEAL, look.GLOW, look.HOME, *(brother["color"] for brother in CREW))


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

        self.pieces = []
        if look.wants_motion():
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
        px = look.px
        bw, bh = px(500), px(112)
        x0 = round((self.width - bw) * 0.5)
        y0 = round(px(74) - (1.0 - ease_out) * px(34))
        # Colour-keyed windows have no soft edges, so the card and Loop get hard ones.
        c.create_image(x0, y0, anchor="nw", image=look.rounded(bw, bh, px(28), look.MAT, look.TEAL, px(2), hard=True))
        hop = abs(math.sin(elapsed * 5.2)) * px(7) if look.wants_motion() else 0
        c.create_image(x0 + px(2), y0 - px(38) - hop, anchor="nw", image=look.picture("loop/cheer", 172, cut=look.MAT))
        tx = x0 + px(176)
        for top, text, color, face in ((16, self.milestone.title, look.TEXT, look.font(19, "bold")),
                                       (43, self.milestone.subtitle, look.SOFT, look.font(12.5)),
                                       (64, self.total_saved_text, look.TEAL, look.font(26, "dots"))):
            c.create_text(tx, y0 + px(top), anchor="nw", text=text, fill=color, font=face)


class TimeSavedMixin:
    def _trigger_celebration(self, milestone, force_overlay: bool = False, silent: bool = False):
        rec = self.time_saved.record
        self.celebration.celebrate(
            milestone=milestone,
            total_saved_seconds=rec["totalSavedSeconds"],
            voice_enabled=rec.get("celebrationVoice", True),
            overlay_enabled=True if force_overlay else rec.get("celebrationOverlay", True),
            silent=silent,
        )
