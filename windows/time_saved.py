"""Track Waymark active work time, estimated human time saved, and milestones."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import threading

try:
    from family import CREW, progress
    from workflows import atomic_json
except ImportError:
    from windows.family import CREW, progress
    from windows.workflows import atomic_json

MAX_RECORDED_GAP_SECONDS = 15.0
REP_RESET_OVERHEAD_SECONDS = 0.55
MAX_DAILY_ENTRIES = 400
MAX_SESSIONS = 30


@dataclass(frozen=True)
class Milestone:
    id: str
    threshold_seconds: float
    badge: str
    short_label: str
    title: str
    subtitle: str
    voice_line: str


MILESTONES = (
    Milestone(
        id="first_minute",
        threshold_seconds=60.0,
        badge="1m",
        short_label="1 Minute",
        title="First minute saved",
        subtitle="My first one on my own.",
        voice_line="That's one minute saved. My first one on my own. Somebody tell Zoop.",
    ),
    Milestone(
        id="first_hour",
        threshold_seconds=3600.0,
        badge="1h",
        short_label="1 Hour",
        title="First hour saved",
        subtitle="An hour you never had to click.",
        voice_line="One whole hour saved. I'd call home about it, but I'm on the clock.",
    ),
    Milestone(
        id="first_day",
        threshold_seconds=86400.0,
        badge="24h",
        short_label="24 Hours",
        title="A whole day saved",
        subtitle="Go outside. I'll hold the cursor.",
        voice_line="Twenty-four hours. I saved you a whole day. Go outside. I'll hold the cursor.",
    ),
)

MILESTONES_BY_ID = {m.id: m for m in MILESTONES}


def _finite_nonneg(value) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    return num if math.isfinite(num) and num > 0 else 0.0


def _nonneg_int(value) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, num)


def estimate_step_human_seconds(steps, index: int, rep: int = 1) -> float:
    """Estimate manual human time for step `index` on 1-based repetition `rep`.

    Blends HCI KLM-GOMS / Fitts's Law step baselines with actual recorded human
    gaps (capped per gap so recording pauses do not distort totals) plus gentle
    repetition context-switch and fatigue overhead.
    """
    if not steps or index < 0 or index >= len(steps):
        return 0.0
    step = steps[index]
    prev = steps[index - 1] if index > 0 else None
    kind = step.get("kind") or "click"

    if kind == "click":
        if prev is not None:
            dist = math.hypot(step["x"] - prev["x"], step["y"] - prev["y"])
            reach = min(1.40, max(0.25, 0.20 + 0.16 * math.log2(dist / 40.0 + 1.0)))
        else:
            reach = 0.65
        if step.get("dragEndX") is not None and step.get("dragEndY") is not None:
            drag_dist = math.hypot(step["dragEndX"] - step["x"], step["dragEndY"] - step["y"])
            drag_move = min(2.20, max(0.45, 0.35 + 0.18 * math.log2(drag_dist / 30.0 + 1.0)))
            klm = max(1.45, reach + drag_move + 0.45)
        else:
            klm = reach + 0.50
    elif kind in ("copy", "cut", "paste"):
        klm = 0.70
    elif kind == "clipboardWait":
        klm = 0.65
    elif kind == "key":
        mods = step.get("modifiers") or []
        key_info = step.get("key") or {}
        if mods or "name" in key_info:
            klm = 0.50
        else:
            klm = 0.30
    elif kind == "scroll":
        klm = 0.60
    else:
        klm = 0.55

    if prev is not None:
        prev_end = prev.get("endT", prev["t"])
        recorded_gap = min(MAX_RECORDED_GAP_SECONDS, max(0.0, (step["t"] - prev_end) / 1000.0))
    else:
        recorded_gap = min(MAX_RECORDED_GAP_SECONDS, max(0.0, step["t"] / 1000.0))
    recorded_drag = 0.0
    if step.get("endT") is not None:
        recorded_drag = min(MAX_RECORDED_GAP_SECONDS, max(0.0, (step["endT"] - step["t"]) / 1000.0))

    base = max(klm, recorded_gap + recorded_drag)
    cycle_reset = REP_RESET_OVERHEAD_SECONDS if (index == 0 and rep > 1) else 0.0
    fatigue = 1.0 + min(0.15, max(0.0, (rep - 1)) * 0.015)
    return (base + cycle_reset) * fatigue


def estimate_run_human_seconds(steps, repeats: int = 1) -> float:
    if not steps or repeats <= 0:
        return 0.0
    # Every round takes the same base time. Only the reset and the fatigue grow, so count the steps once.
    base = sum(estimate_step_human_seconds(steps, idx) for idx in range(len(steps)))
    return sum((base + (REP_RESET_OVERHEAD_SECONDS if rep else 0.0)) * (1.0 + min(0.15, rep * 0.015)) for rep in range(repeats))


def format_duration(seconds: float, compact: bool = False) -> str:
    total = max(0, int(round(_finite_nonneg(seconds))))
    if total < 60:
        return f"{total}s"
    days = total // 86400
    hours = (total % 86400) // 3600
    mins = (total % 3600) // 60
    secs = total % 60
    if days > 0:
        if compact:
            return f"{days}d {hours}h" if hours > 0 else f"{days}d"
        if hours > 0 and mins > 0:
            return f"{days}d {hours}h {mins}m"
        if hours > 0:
            return f"{days}d {hours}h"
        if mins > 0:
            return f"{days}d {mins}m"
        return f"{days}d"
    if hours > 0:
        return f"{hours}h {mins}m" if mins > 0 else f"{hours}h"
    if compact:
        return f"{mins}m {secs}s" if (secs > 0 and mins < 10) else f"{mins}m"
    return f"{mins}m {secs}s" if secs > 0 else f"{mins}m"


def _default_record():
    return {
        "schema": "waymark-time-saved",
        "version": 1,
        "totalSavedSeconds": 0.0,
        "totalWorkSeconds": 0.0,
        "totalRuns": 0,
        "totalSteps": 0,
        "celebrationVoice": True,
        "celebrationOverlay": True,
        "unlockedMilestones": {},
        "daily": {},
        "sessions": [],
        "jobs": {},  # by saved job id
        "postcards": {},  # brother id: day it arrived
        "postcardsRead": [],
    }


def _bucket(data=None):
    data = data if isinstance(data, dict) else {}
    return {
        "savedSeconds": _finite_nonneg(data.get("savedSeconds", 0.0)),
        "workSeconds": _finite_nonneg(data.get("workSeconds", 0.0)),
        "runs": _nonneg_int(data.get("runs", 0)),
        "steps": _nonneg_int(data.get("steps", 0)),
    }


def _sanitize_record(data):
    record = _default_record()
    if not isinstance(data, dict):
        return record
    record["totalSavedSeconds"] = _finite_nonneg(data.get("totalSavedSeconds", 0.0))
    record["totalWorkSeconds"] = _finite_nonneg(data.get("totalWorkSeconds", 0.0))
    record["totalRuns"] = _nonneg_int(data.get("totalRuns", 0))
    record["totalSteps"] = _nonneg_int(data.get("totalSteps", 0))
    if isinstance(data.get("celebrationVoice"), bool):
        record["celebrationVoice"] = data["celebrationVoice"]
    if isinstance(data.get("celebrationOverlay"), bool):
        record["celebrationOverlay"] = data["celebrationOverlay"]
    if isinstance(data.get("unlockedMilestones"), dict):
        record["unlockedMilestones"] = {
            str(k): str(v) for k, v in data["unlockedMilestones"].items() if k in MILESTONES_BY_ID
        }
    if isinstance(data.get("daily"), dict):
        daily = {}
        for day_key, bucket in data["daily"].items():
            if isinstance(day_key, str) and isinstance(bucket, dict):
                daily[day_key] = _bucket(bucket)
        record["daily"] = daily
    if isinstance(data.get("sessions"), list):
        sessions = []
        for item in data["sessions"][:MAX_SESSIONS]:
            if isinstance(item, dict):
                sessions.append(
                    {
                        "finishedAt": str(item.get("finishedAt", "")),
                        "profileName": str(item.get("profileName", "Unsaved"))[:120],
                        "reps": _nonneg_int(item.get("reps", 0)),
                        "steps": _nonneg_int(item.get("steps", 0)),
                        "workSeconds": _finite_nonneg(item.get("workSeconds", 0.0)),
                        "savedSeconds": _finite_nonneg(item.get("savedSeconds", 0.0)),
                    }
                )
        record["sessions"] = sessions
    if isinstance(data.get("jobs"), dict):
        record["jobs"] = {str(key): _bucket(job) for key, job in data["jobs"].items() if isinstance(job, dict)}
    if isinstance(data.get("postcards"), dict):
        record["postcards"] = {str(key): str(day) for key, day in data["postcards"].items()}
    if isinstance(data.get("postcardsRead"), list):
        record["postcardsRead"] = [key for key in data["postcardsRead"] if isinstance(key, str)]
    return record


class TimeSavedStore:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.record = self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return _sanitize_record(data)
        except (OSError, ValueError, TypeError):
            return _default_record()

    def save(self):
        with self._lock:
            try:
                atomic_json(self.path, self.record)
            except OSError:
                pass

    def record_progress(self, work_seconds: float, human_seconds: float, runs: int, steps: int, now=None):
        safe_work = _finite_nonneg(work_seconds)
        safe_human = _finite_nonneg(human_seconds)
        safe_runs = _nonneg_int(runs)
        safe_steps = _nonneg_int(steps)
        if not (safe_work or safe_human or safe_runs or safe_steps):
            return []
        dt = now or datetime.now().astimezone()
        day_key = dt.strftime("%Y-%m-%d")
        stamp = dt.astimezone(timezone.utc).isoformat()
        with self._lock:
            self.record["totalWorkSeconds"] += safe_work
            self.record["totalSavedSeconds"] += safe_human
            self.record["totalRuns"] += safe_runs
            self.record["totalSteps"] += safe_steps

            bucket = self.record["daily"].setdefault(day_key, _bucket())
            bucket["workSeconds"] += safe_work
            bucket["savedSeconds"] += safe_human
            bucket["runs"] += safe_runs
            bucket["steps"] += safe_steps
            self._prune_daily()

            unlocked = []
            for milestone in MILESTONES:
                if (
                    milestone.id not in self.record["unlockedMilestones"]
                    and self.record["totalSavedSeconds"] >= milestone.threshold_seconds
                ):
                    self.record["unlockedMilestones"][milestone.id] = stamp
                    unlocked.append(milestone)
            self.deliver_postcards(dt, saving=False)
            self.save()
            return unlocked

    def deliver_postcards(self, now=None, saving=True):
        """Put every card that has been earned in the mailbox, also those from before there was one."""
        dt = now or datetime.now(timezone.utc)
        with self._lock:
            due = [b["id"] for b in CREW if b["id"] not in self.record["postcards"] and progress(b, self.record) >= 1]
            for key in due:
                self.record["postcards"][key] = dt.astimezone(timezone.utc).isoformat()
            if due and saving:
                self.save()

    def mark_postcard_read(self, key):
        with self._lock:
            if key in self.record["postcards"] and key not in self.record["postcardsRead"]:
                self.record["postcardsRead"].append(key)
                self.save()

    def append_session(self, profile_name: str, reps: int, steps: int, work_seconds: float, saved_seconds: float, now=None,
                       job_id=None):
        safe_steps = _nonneg_int(steps)
        if safe_steps <= 0:
            return
        dt = now or datetime.now(timezone.utc)
        entry = {
            "finishedAt": dt.astimezone(timezone.utc).isoformat(),
            "profileName": (profile_name or "Unsaved")[:120],
            "reps": _nonneg_int(reps),
            "steps": safe_steps,
            "workSeconds": _finite_nonneg(work_seconds),
            "savedSeconds": _finite_nonneg(saved_seconds),
        }
        with self._lock:
            self.record["sessions"].insert(0, entry)
            self.record["sessions"] = self.record["sessions"][:MAX_SESSIONS]
            if job_id:
                job = self.record["jobs"].setdefault(job_id, _bucket())
                for key, value in (("savedSeconds", entry["savedSeconds"]), ("workSeconds", entry["workSeconds"]),
                                   ("runs", entry["reps"]), ("steps", safe_steps)):
                    job[key] += value
            self.save()

    def set_celebration_voice(self, enabled: bool):
        with self._lock:
            self.record["celebrationVoice"] = bool(enabled)
            self.save()

    def set_celebration_overlay(self, enabled: bool):
        with self._lock:
            self.record["celebrationOverlay"] = bool(enabled)
            self.save()

    def reset(self):
        with self._lock:
            voice = self.record.get("celebrationVoice", True)
            overlay = self.record.get("celebrationOverlay", True)
            self.record = _default_record()
            self.record["celebrationVoice"] = voice
            self.record["celebrationOverlay"] = overlay
            self.save()

    def summary(self, days=None, today=None):
        with self._lock:
            if days is None:
                return {
                    "savedSeconds": self.record["totalSavedSeconds"],
                    "workSeconds": self.record["totalWorkSeconds"],
                    "runs": self.record["totalRuns"],
                    "steps": self.record["totalSteps"],
                }
            ref = today or date.today()
            total = {"savedSeconds": 0.0, "workSeconds": 0.0, "runs": 0, "steps": 0}
            for offset in range(max(1, int(days))):
                key = (ref - timedelta(days=offset)).isoformat()
                bucket = self.record["daily"].get(key)
                if bucket:
                    total["savedSeconds"] += bucket["savedSeconds"]
                    total["workSeconds"] += bucket["workSeconds"]
                    total["runs"] += bucket["runs"]
                    total["steps"] += bucket["steps"]
            return total

    def milestone_progress(self):
        with self._lock:
            saved = self.record["totalSavedSeconds"]
            unlocked_map = self.record["unlockedMilestones"]
            result = []
            for m in MILESTONES:
                unlocked_at = unlocked_map.get(m.id)
                progress = 1.0 if unlocked_at else min(1.0, max(0.0, saved / m.threshold_seconds))
                remaining = 0.0 if unlocked_at else max(0.0, m.threshold_seconds - saved)
                result.append(
                    {
                        "milestone": m,
                        "unlockedAt": unlocked_at,
                        "isUnlocked": unlocked_at is not None,
                        "progress": progress,
                        "remainingSeconds": remaining,
                    }
                )
            return result

    def next_milestone(self):
        for item in self.milestone_progress():
            if not item["isUnlocked"]:
                return item
        return None

    def _prune_daily(self):
        daily = self.record["daily"]
        if len(daily) <= MAX_DAILY_ENTRIES:
            return
        for key in sorted(daily.keys())[: len(daily) - MAX_DAILY_ENTRIES]:
            del daily[key]
