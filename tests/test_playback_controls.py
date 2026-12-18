import math
from pathlib import Path
import random
import tempfile
import unittest

from windows.motion import generate_segment
from windows.playback import MotionGuard, motion_frames, preferences
from windows.workflows import atomic_json


class PlaybackControls(unittest.TestCase):
    def test_speed_changes_travel_but_not_drag_duration(self):
        frames = [(10, 20, .1), (30, 40, .2)]
        for speed in (.75, 1, 1.25, 1.5):
            scaled = motion_frames(frames, speed)
            self.assertAlmostEqual(sum(f[2] for f in scaled), .3 / speed)
            self.assertEqual([(f[0], f[1]) for f in scaled], [(10, 20), (30, 40)])
            self.assertAlmostEqual(sum(f[2] for f in motion_frames(frames, speed, duration=1.2)), 1.2)

    def test_preferences_roundtrip_and_invalid_file_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preferences.json'
            self.assertEqual(preferences(path), dict(speed=1.0, sensitivity='balanced'))
            atomic_json(path, dict(speed=1.5, sensitivity='tolerant'))
            self.assertEqual(preferences(path), dict(speed=1.5, sensitivity='tolerant'))
            path.write_text('{broken')
            self.assertEqual(preferences(path)['speed'], 1)

    def test_balanced_rejects_jitter_but_detects_deliberate_movement(self):
        guard = MotionGuard()
        for i in range(100):
            self.assertFalse(guard.observe(3 if i % 2 else -3, 1 if i % 2 else -1, i * .01))
        guard.reset()
        for i in range(4):
            triggered = guard.observe(6, 0, i * .04)
        self.assertTrue(triggered)
        guard.reset()
        self.assertTrue(guard.observe(100, 0, 1))

    def test_dpi_scaling_and_sensitivity(self):
        a, b = MotionGuard('balanced', 1), MotionGuard('balanced', 2)
        for i in range(4):
            self.assertEqual(a.observe(6, 0, i * .04), b.observe(12, 0, i * .04))
        strict, tolerant = MotionGuard('strict'), MotionGuard('tolerant')
        strict.observe(5, 0, 0)
        tolerant.observe(5, 0, 0)
        self.assertTrue(strict.observe(5, 0, .05))
        self.assertFalse(tolerant.observe(5, 0, .05))

    def test_smart_movement_varies_but_lands_exactly(self):
        totals, paths, shapes = set(), set(), []
        state = random.getstate()
        try:
            for seed in range(25):
                random.seed(seed)
                frames = generate_segment((20, 30), (720, 460), {}, 'smarter', 1000, 800)
                self.assertEqual(frames[-1][:2], (720, 460))
                self.assertTrue(all(0 <= x < 1000 and 0 <= y < 800 and 0 < dt < 1 for x, y, dt in frames))
                totals.add(round(sum(f[2] for f in frames), 3))
                paths.add(tuple((round(x), round(y)) for x, y, _ in frames))
                # A run must include acceleration/deceleration, not constant velocity.
                speeds = [math.dist(frames[i][:2], frames[i-1][:2]) / frames[i][2] for i in range(1, len(frames))]
                shapes.append(max(speeds) > min(speeds) * 2)
            self.assertGreater(len(totals), 20)
            self.assertEqual(len(paths), 25)
            self.assertTrue(all(shapes))
        finally:
            random.setstate(state)
