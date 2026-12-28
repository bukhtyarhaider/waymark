from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from zipfile import ZipFile

import build
from windows.motion import generate_segment


class DesktopChecks(TestCase):
    def test_versions(self):
        with TemporaryDirectory() as tmp, mock.patch.object(build, "VERSION_FILE", Path(tmp) / "VERSION"):
            build.VERSION_FILE.write_text("1.2.3")
            self.assertEqual(build.version(), "1.2.3")
            self.assertEqual(build.version("patch"), "1.2.4")
            self.assertEqual(build.version("minor"), "1.3.0")
            self.assertEqual(build.version("major"), "2.0.0")
            build.VERSION_FILE.write_text("invalid")
            with self.assertRaises(SystemExit):
                build.version()

    def test_windows_kit(self):
        with TemporaryDirectory() as tmp, mock.patch.object(build, "OUT", Path(tmp)):
            build.windows_kit(build.version())
            with ZipFile(next(Path(tmp).glob("*.zip"))) as kit:
                self.assertIsNone(kit.testzip())
                self.assertEqual(kit.read("Waymark/VERSION").decode().strip(), build.version())
                self.assertIn("Waymark/Build-Windows.bat", kit.namelist())
                self.assertIn("Waymark/windows/installer.iss", kit.namelist())
                self.assertIn("Waymark/windows/scan.ps1", kit.namelist())
                self.assertEqual([path for path in kit.namelist() if path.endswith(".json")], ["Waymark/APP_INFO.json", "Waymark/assets/family.json"])
                for name in ["loop/calm.png", "loop/listen.png", "loop/app.ico", "loop/setup.bmp", "crew/zoop.png", "fonts/Doto-ExtraBold.ttf", "fonts/Doto-OFL.txt"]:
                    self.assertIn("Waymark/assets/" + name, kit.namelist())
                for name in ["waymark", "motion", "workflows", "native", "library", "smoke", "transfer", "playback", "time_saved", "celebration", "family", "look", "desk", "ears", "dictation", "roman"]:
                    path = f"Waymark/windows/{name}.py"
                    compile(kit.read(path), path, "exec")

    def test_windows_motion(self):
        for style in ("smarter", "rigid", "learned", "explore"):
            frames = generate_segment((20, 30), (320, 100), {}, style, 1024, 768)
            self.assertTrue(all(frame[2] > 0 for frame in frames))
            self.assertAlmostEqual(frames[-1][0], 320)
            self.assertAlmostEqual(frames[-1][1], 100)
