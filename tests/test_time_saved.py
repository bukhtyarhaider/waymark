from collections import deque
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

from windows import family
from windows.time_saved import (
    MILESTONES,
    TimeSavedStore,
    estimate_run_human_seconds,
    estimate_step_human_seconds,
    format_duration,
)
from windows.celebration import make_fanfare_wav


class TimeSavedLogicTests(unittest.TestCase):
    def test_format_duration(self):
        self.assertEqual(format_duration(0), "0s")
        self.assertEqual(format_duration(42.4), "42s")
        self.assertEqual(format_duration(60), "1m")
        self.assertEqual(format_duration(75), "1m 15s")
        self.assertEqual(format_duration(3600), "1h")
        self.assertEqual(format_duration(3720), "1h 2m")
        self.assertEqual(format_duration(86400), "1d")
        self.assertEqual(format_duration(90060), "1d 1h 1m")
        self.assertEqual(format_duration(90060, compact=True), "1d 1h")

    def test_human_time_estimation_and_gap_cap(self):
        steps = [
            dict(x=100, y=100, t=0, kind="click"),
            dict(x=500, y=400, t=800, kind="click"),
            dict(x=500, y=400, t=1200, kind="copy"),
            dict(x=500, y=400, t=1400, kind="key", key={"char": "a"}, modifiers=[]),
            dict(x=500, y=400, t=1600, kind="key", key={"name": "enter"}, modifiers=["ctrl"]),
            dict(x=500, y=400, t=1800, kind="scroll", dx=0, dy=-3),
            dict(x=200, y=200, t=60000, kind="click", dragEndX=600, dragEndY=200, endT=60600),
        ]
        self.assertAlmostEqual(estimate_step_human_seconds(steps, 0, 1), 1.15, places=2)
        s1 = estimate_step_human_seconds(steps, 1, 1)
        self.assertTrue(1.0 < s1 < 2.0)
        self.assertAlmostEqual(estimate_step_human_seconds(steps, 2, 1), 0.70, places=2)
        self.assertAlmostEqual(estimate_step_human_seconds(steps, 3, 1), 0.30, places=2)
        self.assertAlmostEqual(estimate_step_human_seconds(steps, 4, 1), 0.50, places=2)
        self.assertAlmostEqual(estimate_step_human_seconds(steps, 5, 1), 0.60, places=2)
        # 58s gap capped at 15s + 0.6s drag duration = 15.6s
        self.assertAlmostEqual(estimate_step_human_seconds(steps, 6, 1), 15.6, places=2)

        rep1 = estimate_run_human_seconds(steps, 1)
        rep2 = estimate_run_human_seconds(steps, 2)
        self.assertGreater(rep2, rep1 * 2.0)

    def test_store_periods_milestones_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "time-saved.json"
            path.write_text("{broken", encoding="utf-8")
            store = TimeSavedStore(path)
            self.assertEqual(store.record["totalSavedSeconds"], 0.0)
            self.assertEqual(store.next_milestone()["milestone"].id, "first_minute")

            ref = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
            d45 = ref - timedelta(days=45)
            d15 = ref - timedelta(days=15)
            d3 = ref - timedelta(days=3)

            self.assertEqual(store.record_progress(12, 20, 1, 4, now=d45), [])
            self.assertEqual(store.record_progress(10, 15, 1, 3, now=d15), [])
            self.assertEqual(store.record_progress(10, 15, 1, 3, now=d3), [])
            self.assertEqual(store.record["unlockedMilestones"], {})

            # Cross 1 minute
            unlocked = store.record_progress(9, 15, 1, 3, now=ref)
            self.assertEqual([m.id for m in unlocked], ["first_minute"])
            self.assertEqual(store.next_milestone()["milestone"].id, "first_hour")

            # Period breakdowns
            today = date(2026, 12, 28)
            self.assertAlmostEqual(store.summary(days=1, today=today)["savedSeconds"], 15.0)
            self.assertAlmostEqual(store.summary(days=7, today=today)["savedSeconds"], 30.0)
            self.assertAlmostEqual(store.summary(days=30, today=today)["savedSeconds"], 45.0)
            self.assertAlmostEqual(store.summary(days=None, today=today)["savedSeconds"], 65.0)

            # Does not re-trigger first_minute
            self.assertEqual(store.record_progress(5, 10, 1, 2, now=ref), [])

            # Cross 1 hour
            u2 = store.record_progress(2400, 3600, 20, 100, now=ref)
            self.assertEqual([m.id for m in u2], ["first_hour"])
            self.assertEqual(store.next_milestone()["milestone"].id, "first_day")

            # Cross 24 hours (1 day)
            u3 = store.record_progress(50000, 83000, 400, 2000, now=ref)
            self.assertEqual([m.id for m in u3], ["first_day"])
            self.assertIsNone(store.next_milestone())

            # Sessions capped at 30, newest first
            for i in range(1, 36):
                store.append_session(f"Flow {i}", 2, 8, 5.0, 9.0, now=ref)
            self.assertEqual(len(store.record["sessions"]), 30)
            self.assertEqual(store.record["sessions"][0]["profileName"], "Flow 35")

            # Roundtrip & toggles preserved on reset
            store.set_celebration_voice(False)
            store.set_celebration_overlay(True)
            reloaded = TimeSavedStore(path)
            self.assertFalse(reloaded.record["celebrationVoice"])
            self.assertEqual(len(reloaded.record["unlockedMilestones"]), 3)
            self.assertAlmostEqual(reloaded.record["totalSavedSeconds"], store.record["totalSavedSeconds"])

            reloaded.reset()
            self.assertEqual(reloaded.record["totalSavedSeconds"], 0.0)
            self.assertEqual(reloaded.record["unlockedMilestones"], {})
            self.assertFalse(reloaded.record["celebrationVoice"])

    def test_jobs_postcards_and_letter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "time-saved.json"
            store = TimeSavedStore(path)
            now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
            self.assertIn("Nothing to report yet", family.letter(store.record, store.summary(7), {}))
            store.record_progress(30, 90, 1, 100, now=now)
            self.assertEqual([b["id"] for b in family.unread(store.record)], ["zoop", "sift"])
            store.mark_postcard_read("zoop")
            store.mark_postcard_read("patch")  # not earned, so there is nothing to read
            store.append_session("Invoices", 1, 100, 30, 90, now=now, job_id="a")
            store.append_session("Invoices", 2, 200, 60, 180, now=now, job_id="a")
            store.append_session("Unsaved", 1, 5, 2, 4, now=now)

            again = TimeSavedStore(path)
            self.assertEqual([b["id"] for b in family.unread(again.record)], ["sift"])
            self.assertEqual(again.record["jobs"], {"a": dict(savedSeconds=270.0, workSeconds=90.0, runs=3, steps=300)})
            self.assertEqual(family.top_jobs(again.record, {}), [])  # deleted jobs are not listed
            letter = family.letter(again.record, again.summary(7, today=date(2026, 12, 28)), {"a": "Invoices"})
            self.assertEqual(letter, "Dear all,\n\nThis week I did 1 run and 100 steps. That is 1m 30s of clicking nobody had to do.\n"
                             'The job I know best is "Invoices": 3 runs, 4m 30s saved.\nSince I moved out: 1m 30s saved in 1 run.\n\n'
                             "2 postcards on the wall. There is room for more.\n\nLoop")

            # A record from before there were postcards gets the ones it earned.
            path.write_text('{"totalRuns": 10, "totalSteps": 99, "jobs": 3, "postcardsRead": [1]}', encoding="utf-8")
            old = TimeSavedStore(path)
            old.deliver_postcards(now)
            self.assertEqual(sorted(old.record["postcards"]), ["docred", "zoop"])
            old.reset()
            self.assertEqual((old.record["postcards"], old.record["jobs"]), ({}, {}))

    def test_family_story_is_complete(self):
        moods = "ready empty access recording running paused testing done stuck stopped mail ears listening writing unheard poke homesick".split()
        for mood in moods:
            self.assertTrue(family.line(mood), mood)
        self.assertNotEqual(family.line("empty", family.LOOP["lines"]["empty"][0]), family.LOOP["lines"]["empty"][0])
        self.assertEqual(len({b["id"] for b in family.CREW}), 15)
        for brother in family.CREW:
            self.assertTrue((family.ASSETS / "crew" / (brother["id"] + ".png")).is_file())
            self.assertTrue(brother["postcard"] and brother["at"] > 0 and brother["metric"] in ("runs", "steps", "saved"))

    def test_fanfare_wav_generation(self):
        wav = make_fanfare_wav()
        self.assertGreater(len(wav), 44000)
        self.assertEqual(wav[:4], b"RIFF")
        self.assertEqual(wav[8:12], b"WAVE")
        # Verify non-silent PCM payload
        samples = struct.unpack("<200h", wav[44:444])
        self.assertTrue(any(abs(s) > 100 for s in samples))


class ReplayTimeSavedIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        fake = types.ModuleType("pynput")
        fake.mouse = types.SimpleNamespace(Button=Enum("Button", "left right middle"), Listener=Mock())
        fake.keyboard = types.SimpleNamespace(
            Key=types.SimpleNamespace(ctrl="ctrl", esc="esc"), Listener=Mock(), KeyCode=Mock()
        )
        tk_stub = types.ModuleType("tkinter")
        tk_stub.Tk = object
        tk_stub.filedialog = Mock()
        tk_stub.messagebox = Mock()
        tk_stub.simpledialog = Mock()
        cls.patches = [
            patch.dict(sys.modules, {"pynput": fake, "tkinter": tk_stub}),
            patch.dict("os.environ", {"LOCALAPPDATA": cls.temp.name}),
            patch.object(sys, "path", [str(Path("windows").resolve())] + sys.path),
        ]
        for item in cls.patches:
            item.start()
        spec = importlib.util.spec_from_file_location("waymark_timesaved_test", "windows/waymark.py")
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        for name in ("post_pointer", "post_button", "post_scroll"):
            p = patch.object(cls.module, name, return_value=False)
            p.start()
            cls.patches.append(p)

    @classmethod
    def tearDownClass(cls):
        for item in reversed(cls.patches):
            item.stop()
        cls.temp.cleanup()

    def _app(self, store_path):
        app = self.module.WaymarkFloatingApp.__new__(self.module.WaymarkFloatingApp)
        app.lock = threading.Lock()
        app.stop_event = threading.Event()
        app.pause_event = threading.Event()
        app.pause_event.set()
        app.screen_w, app.screen_h = 1000, 800
        app.mouse_ctrl = Mock()
        app.mouse_ctrl.position = (100, 200)
        app.keyboard_ctrl = Mock()
        app.win_bounds = (800, 600, 950, 750)
        app.run_counter = 0
        app.state = dict(mode="running")
        app._sleep_interruptible = Mock(return_value=True)
        def fake_move(dst, *args, **kwargs):
            app.mouse_ctrl.position = dst
            return True
        app._move_pointer = Mock(side_effect=fake_move)
        app.time_saved = self.module.TimeSavedStore(store_path)
        app.celebration_queue = deque()
        app.active_profile_name = "Daily Invoice"
        app.active_profile_id = "job-1"
        return app

    def test_replay_records_time_and_enqueues_milestone(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(Path(tmp) / "time-saved.json")
            # Seed 58s saved so a single run crosses the 60s milestone
            app.time_saved.record_progress(40.0, 58.0, 10, 30)
            take = dict(
                screenW=1000,
                screenH=800,
                platform="win32",
                points=[],
                clicks=[
                    dict(x=100, y=200, t=0, kind="click"),
                    dict(x=400, y=200, t=2000, kind="click"),
                ],
            )
            with patch.object(self.module, "is_own_window", return_value=False):
                app._replay_worker(take, {}, "rigid", 1)
            self.assertEqual(app.state["status"], "Done · 1/1")
            self.assertIn("saved ~", app.state["sub"])
            self.assertGreaterEqual(app.time_saved.record["totalSavedSeconds"], 60.0)
            self.assertEqual([m.id for m in app.celebration_queue], ["first_minute"])
            self.assertEqual(len(app.time_saved.record["sessions"]), 1)
            self.assertEqual(app.time_saved.record["sessions"][0]["profileName"], "Daily Invoice")
            self.assertEqual(app.time_saved.record["sessions"][0]["steps"], 2)
            self.assertEqual(app.time_saved.record["jobs"]["job-1"]["runs"], 1)
            self.assertIn("zoop", app.time_saved.record["postcards"])

    def test_partial_stop_records_only_completed_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(Path(tmp) / "time-saved.json")
            clicks_done = []
            def click_side_effect(*args):
                clicks_done.append(1)
                if len(clicks_done) == 1:
                    # Stop right after step 1 completes
                    app.stop_event.set()
            app.mouse_ctrl.click.side_effect = click_side_effect
            take = dict(
                screenW=1000,
                screenH=800,
                platform="win32",
                points=[],
                clicks=[
                    dict(x=100, y=200, t=0, kind="click"),
                    dict(x=400, y=200, t=2000, kind="click"),
                ],
            )
            with patch.object(self.module, "is_own_window", return_value=False):
                app._replay_worker(take, {}, "rigid", 2)
            # Step 1 was cancelled on its trailing _sleep_interruptible or completed depending on order;
            # verify no unexecuted steps were counted and store remains consistent.
            self.assertLessEqual(app.time_saved.record["totalSteps"], 1)
            self.assertEqual(app.time_saved.record["totalRuns"], 0)

    def test_ui_state_roundtrip_and_defensive_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(Path(tmp) / "time-saved.json")
            app.ui_state_path = str(Path(tmp) / "ui-state.json")
            app.profiles = self.module.ProfileStore(Path(tmp) / "profiles")
            app.model = {}
            app.take = None
            app.active_profile_id = None
            app.active_profile_name = None
            # Defensive even if style_index is not yet set
            app._save_ui_state()
            app.style_index = 2  # explore
            profile = app.profiles.save("Saved Task", dict(screenW=1000, screenH=800, platform="win32", points=[], clicks=[dict(x=10, y=10, t=0)]), {})
            app.active_profile_id = profile["id"]
            app._save_ui_state()

            restored = self._app(Path(tmp) / "time-saved.json")
            restored.ui_state_path = app.ui_state_path
            restored.profiles = app.profiles
            restored.model = {}
            restored.take = None
            restored.style_index = 0
            restored.active_profile_id = None
            restored.active_profile_name = None
            restored._load_ui_state()
            self.assertEqual(restored.style_index, 2)
            self.assertEqual(restored.active_profile_id, profile["id"])
            self.assertEqual(restored.active_profile_name, "Saved Task")


if __name__ == "__main__":
    unittest.main()
