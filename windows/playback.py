"""Playback preferences and a DPI-aware detector for external pointer intent."""
from collections import deque
import json
import math
from pathlib import Path
import threading

SPEEDS = (0.75, 1.0, 1.25, 1.5)
SENSITIVITIES = {'strict': (6, 0.035), 'balanced': (18, 0.08), 'tolerant': (32, 0.12)}


class PlaybackPaused(Exception):
    def __init__(self, remaining=None):
        self.remaining = remaining


def preferences(path):
    result = {'speed': 1.0, 'sensitivity': 'balanced'}
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('speed') in SPEEDS:
            result['speed'] = float(data['speed'])
        if data.get('sensitivity') in SENSITIVITIES:
            result['sensitivity'] = data['sensitivity']
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return result


def motion_frames(frames, speed=1.0, duration=None):
    """Scale travel only. Explicit drag duration always remains in wall time."""
    if speed not in SPEEDS:
        raise ValueError('Unsupported playback speed')
    if duration is not None:
        scale = max(duration, 0.05) / sum(frame[2] for frame in frames)
    else:
        scale = 1 / speed
    return [(x, y, dt * scale) for x, y, dt in frames]


class MotionGuard:
    def __init__(self, sensitivity='balanced', dpi_scale=1.0):
        self.distance, self.duration = SENSITIVITIES[sensitivity]
        self.scale = max(0.5, dpi_scale)
        self.samples = deque()
        self.lock = threading.Lock()

    def reset(self):
        with self.lock:
            self.samples.clear()

    def observe(self, dx, dy, now):
        dx, dy = dx / self.scale, dy / self.scale
        with self.lock:
            self.samples.append((now, dx, dy))
            while self.samples and now - self.samples[0][0] > 0.25:
                self.samples.popleft()
            distance = math.hypot(sum(s[1] for s in self.samples), sum(s[2] for s in self.samples))
            elapsed = now - self.samples[0][0]
            return distance >= self.distance * 2.5 or (distance >= self.distance and elapsed >= self.duration)
