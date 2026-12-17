import copy
from collections import namedtuple
from enum import Enum
import importlib.util
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from windows.workflows import ProfileStore, landing, validate_take, read_flow


def take(steps=None):
    return dict(screenW=1000, screenH=800, platform='win32', points=[],
                clicks=steps or [dict(x=100, y=200, t=0)])


class WorkflowChecks(unittest.TestCase):
    def test_legacy_and_mixed_steps(self):
        validate_take(take())
        steps = [dict(x=100, y=200, t=0, button='right'),
                 dict(x=100, y=200, t=250, kind='copy'),
                 dict(x=100, y=200, t=500, kind='paste'),
                 dict(x=100, y=200, t=600, kind='key', key={'name': 'enter'}),
                 dict(x=100, y=200, t=900, dragEndX=300, dragEndY=250, endT=1100)]
        validate_take(take(steps))
        for invalid in [dict(kind='unknown'), dict(x=float('nan')), dict(dragEndX=300),
                        dict(markedArea={'selection': dict(x=0, y=0, width=-1, height=10)}),
                        dict(kind='key', key={'name': 'invalid'}), dict(button='invalid')]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_take(take([{**steps[0], **invalid}]))
        with self.assertRaises(ValueError):
            validate_take({**take(), 'platform': 'darwin'})

    def test_profile_round_trip_and_corrupt_file_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(tmp)
            profile = store.save('Dispatch', take(), {'medianSpeedPxS': 500})
            modified = copy.deepcopy(profile['take'])
            modified['clicks'][0]['markedArea'] = {'selection': dict(x=50, y=100, width=80, height=50)}
            store.save('Renamed', modified, profile['model'], profile['id'])
            bad = Path(tmp) / 'bad.json'
            bad.write_text('broken')
            profiles, errors = store.list()
            self.assertEqual(len(profiles), 1)
            self.assertEqual(profiles[0]['name'], 'Renamed')
            self.assertEqual(profiles[0]['take'], modified)
            self.assertEqual(len(errors), 1)
            self.assertTrue(bad.exists())
            with self.assertRaises(ValueError):
                store.delete('../other')
            store.delete(profile['id'])
            self.assertEqual(store.list()[0], [])

    def test_exact_clicks_and_scaled_area_stay_inside(self):
        step = dict(x=100, y=200)
        for _ in range(50):
            self.assertEqual(landing(step, 2, 2, 2000, 1600), (200, 400))
        step['markedArea'] = {'selection': dict(x=20, y=30, width=40, height=60)}
        for _ in range(100):
            x, y = landing(step, 2, 2, 2000, 1600)
            self.assertTrue(40 < x < 120 and 60 < y < 180)
        with self.assertRaises(ValueError):
            landing(step, 2, 2, 2000, 1600, blocked=lambda x, y: True)


class ReplayChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Load the real controller without input hooks or a desktop dependency.
        cls.temp = tempfile.TemporaryDirectory()
        fake = types.ModuleType('pynput')
        fake.mouse = types.SimpleNamespace(Button=Enum('Button', 'left right middle'), Listener=Mock())
        fake.keyboard = types.SimpleNamespace(Key=types.SimpleNamespace(ctrl='ctrl', esc='esc'),
                                             Listener=Mock(), KeyCode=Mock())
        # Controller tests exercise input/state logic without importing native Tk.
        # GitHub's macOS Python may omit _tkinter; native UI is checked by the Windows EXE.
        tk_stub = types.ModuleType('tkinter')
        tk_stub.Tk = object
        tk_stub.filedialog = Mock()
        tk_stub.messagebox = Mock()
        tk_stub.simpledialog = Mock()
        cls.patches = [patch.dict(sys.modules, {'pynput': fake, 'tkinter': tk_stub}),
                       patch.dict('os.environ', {'LOCALAPPDATA': cls.temp.name}),
                       patch.object(sys, 'path', [str(Path('windows').resolve())] + sys.path)]
        for item in cls.patches:
            item.start()
        spec = importlib.util.spec_from_file_location('waymark_controller_test', 'windows/waymark.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        for name in ('post_pointer', 'post_button', 'post_scroll'):
            native_patch = patch.object(cls.module, name, return_value=False)
            native_patch.start()
            cls.patches.append(native_patch)

    @classmethod
    def tearDownClass(cls):
        for item in reversed(cls.patches):
            item.stop()
        cls.temp.cleanup()

    def app(self):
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
        app.state = dict(mode='running')
        app._sleep_interruptible = Mock(return_value=True)
        app._move_pointer = Mock(return_value=True)
        return app

    def test_import_export_creates_new_profiles_and_keeps_current_on_failure(self):
        app = self.app()
        app.state['mode'] = 'idle'
        app.root = Mock()
        app.app_version = '1.2.0'
        app.model = {}
        app.take = take()
        app.active_profile_name = 'Existing'
        app.active_profile_id = 'existing-id'
        app.on_clear_lines = Mock()
        transfer = sys.modules['transfer']
        with tempfile.TemporaryDirectory() as folder:
            app.profiles = ProfileStore(Path(folder) / 'profiles')
            app.take_path = str(Path(folder) / 'recent.json')
            bad = Path(folder) / 'bad.json'
            bad.write_text('{}')
            original = app.take
            with patch.object(transfer.filedialog, 'askopenfilename', return_value=str(bad)):
                app.on_import_flow()
            self.assertIs(app.take, original)
            self.assertEqual(app.active_profile_id, 'existing-id')
            with patch.object(transfer.filedialog, 'askopenfilename', return_value='tests/fixtures/windows-flow.json'):
                first = app.on_import_flow()
                second = app.on_import_flow()
            self.assertNotEqual(first['id'], second['id'])
            self.assertEqual(second['name'], 'Sample flow (2)')
            self.assertEqual(len(app.profiles.list()[0]), 2)
            self.assertEqual(app.state['mode'], 'idle')
            exported = Path(folder) / 'export.waymark.json'
            with patch.object(transfer.filedialog, 'asksaveasfilename', return_value=str(exported)):
                app.on_export_flow(profile=first)
            self.assertEqual(read_flow(exported), (first['name'], first['take'], first['model']))

    def test_pause_after_click_does_not_click_again(self):
        app = self.app()
        original_execute = app._execute_step
        paused = []
        def execute(step, context, *args):
            result = original_execute(step, context, *args)
            if not paused:
                paused.append(True)
                app.pause_event.clear()
                raise self.module.PlaybackPaused()
            return result
        app._execute_step = execute
        def resume(*args):
            app.pause_event.set()
            return True
        app._wait_for_resume = Mock(side_effect=resume)
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take(), {}, 'rigid', 1)
        app.mouse_ctrl.click.assert_called_once()
        app._wait_for_resume.assert_called_once()
        self.assertEqual(app.state['status'], 'Done · 1/1')

    def test_pause_while_waiting_for_cut_does_not_repeat_cut(self):
        app = self.app()
        app._shortcut = Mock()
        calls = []
        def clipboard(baseline, context):
            if not calls:
                calls.append(True)
                app.pause_event.clear()
                raise self.module.PlaybackPaused()
            return True
        app._wait_clipboard = clipboard
        def resume(*args):
            app.pause_event.set()
            return True
        app._wait_for_resume = Mock(side_effect=resume)
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take([dict(x=100, y=200, t=0, kind='cut')]), {}, 'rigid', 1)
        app._shortcut.assert_called_once_with('x', ['ctrl'])
        self.assertEqual(app.state['status'], 'Done · 1/1')

    def test_drag_pause_releases_before_explicit_retry(self):
        app = self.app()
        app._move_pointer = Mock(side_effect=[True, self.module.PlaybackPaused(), True, True])
        def resume(index, total, context):
            self.assertTrue(context['retry_drag'])
            app.mouse_ctrl.release.assert_called_once()
            app.pause_event.set()
            return True
        app._wait_for_resume = Mock(side_effect=resume)
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take([dict(x=100, y=200, t=0, dragEndX=300, dragEndY=400)]), {}, 'rigid', 1)
        self.assertEqual(app.mouse_ctrl.press.call_count, 2)
        self.assertEqual(app.mouse_ctrl.release.call_count, 2)
        self.assertEqual(app.state['status'], 'Done · 1/1')

    def test_input_filter_ignores_tagged_own_input(self):
        app = self.app()
        app.motion_guard = self.module.MotionGuard()
        app.input_last = (100, 200)
        data = types.SimpleNamespace(pt=types.SimpleNamespace(x=600, y=400), flags=1,
                                     dwExtraInfo=self.module.WAYMARK_INPUT_TAG)
        self.assertTrue(app._pointer_filter(0x0200, data))
        self.assertEqual(app.state['mode'], 'running')
        data.flags, data.dwExtraInfo = 0, 0
        app._pointer_filter(0x0201, data)
        self.assertEqual(app.state['mode'], 'paused')
        self.assertFalse(app.pause_event.is_set())

    def test_resume_restores_pointer_and_counts_down_without_clicking(self):
        app = self.app()
        app.state.update(mode='paused', current_rep=1, total_reps=1)
        app.motion_guard = self.module.MotionGuard()
        app.resume_position = (120, 220)
        app.playback_window = 123
        app.playback_speed = 1.5
        with patch.object(self.module, 'activate') as activate:
            self.assertTrue(app._wait_for_resume(2, 8, {}))
        activate.assert_called_once_with(123)
        self.assertEqual(app.mouse_ctrl.position, (120, 220))
        app.mouse_ctrl.click.assert_not_called()
        self.assertEqual([call.args[0] for call in app._sleep_interruptible.call_args_list], [1, 1, 1])
        self.assertEqual(app.state['mode'], 'running')

    def test_explicit_restart_replays_from_first_step(self):
        app = self.app()
        original_execute = app._execute_step
        paused = []
        def execute(step, context, *args):
            result = original_execute(step, context, *args)
            if not paused:
                paused.append(True)
                raise self.module.PlaybackPaused()
            return result
        app._execute_step = execute
        def restart(*args):
            app.restart_requested.set()
            app.pause_event.set()
            return True
        app._wait_for_resume = Mock(side_effect=restart)
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take([dict(x=100, y=200, t=0), dict(x=100, y=200, t=1000)]), {}, 'rigid', 1)
        self.assertEqual(app.mouse_ctrl.click.call_count, 3)
        self.assertEqual(app.state['status'], 'Done · 1/1')

    def test_stop_while_paused_does_not_restore_or_resume(self):
        app = self.app()
        app.stop_event.set()
        with patch.object(self.module, 'activate') as activate:
            self.assertFalse(app._wait_for_resume(0, 1, {}))
        activate.assert_not_called()
        app.mouse_ctrl.click.assert_not_called()

    def test_record_keyboard_shortcuts_and_right_click(self):
        app = self.app()
        app.rec_lock = threading.RLock()
        app.modifiers = set()
        app.model = {}
        app.on_save_profile = Mock()
        names = ['ctrl_l', 'ctrl_r', 'shift', 'shift_r', 'alt_l', 'alt_r', 'cmd_l', 'cmd_r', 'alt_gr']
        keys = types.SimpleNamespace(**{name: name for name in names})
        Code = namedtuple('Code', 'vk char')
        with tempfile.TemporaryDirectory() as tmp:
            app.take_path = str(Path(tmp) / 'take.json')
            with patch.object(self.module.keyboard, 'Key', keys), \
                    patch.object(self.module.mouse, 'Listener', create=True) as listener, \
                    patch.object(self.module, 'foreground_window', return_value=0), \
                    patch.object(self.module, 'is_own_window', return_value=False), \
                    patch.object(self.module, 'clipboard_sequence', return_value=7), \
                    patch.object(self.module.sys, 'platform', 'win32'):
                self.module.keyboard.Listener.reset_mock()
                app._start_recording()
                callbacks = self.module.keyboard.Listener.call_args.kwargs
                callbacks['on_press']('ctrl_l')
                callbacks['on_press'](Code(67, '\x03'))
                callbacks['on_release']('ctrl_l')
                callbacks['on_press'](Code(86, 'v'))
                mouse_callbacks = listener.call_args.kwargs
                mouse_callbacks['on_click'](100, 200, self.module.mouse.Button.right, True)
                mouse_callbacks['on_click'](100, 200, self.module.mouse.Button.right, False)
                app._stop_recording()
            self.assertEqual([c['kind'] for c in app.take['clicks']], ['copy', 'key', 'click'])
            self.assertEqual(app.take['clicks'][0]['modifiers'], ['ctrl'])
            self.assertEqual(app.take['clicks'][2]['button'], 'right')
            self.assertTrue(Path(app.take_path).exists())
            app.on_save_profile.assert_called_once()

    def test_clipboard_wait_detects_change_and_times_out(self):
        app = self.app()
        with patch.object(self.module, 'clipboard_sequence', side_effect=[7, 8]):
            self.assertTrue(app._wait_clipboard(7))
        with patch.object(self.module, 'clipboard_sequence', return_value=7):
            with self.assertRaisesRegex(RuntimeError, 'Clipboard did not change'):
                app._wait_clipboard(7)
        app._sleep_interruptible = Mock(return_value=False)
        with patch.object(self.module, 'clipboard_sequence', return_value=7):
            self.assertFalse(app._wait_clipboard(7))

    def test_replay_order_and_recorded_wait(self):
        app = self.app()
        steps = [dict(x=100, y=200, t=0, kind='click'),
                 dict(x=100, y=200, t=2000, kind='copy'),
                 dict(x=100, y=200, t=3000, kind='paste')]
        actions = []
        app.mouse_ctrl.click.side_effect = lambda *a: actions.append('click')
        app._shortcut = lambda key, modifiers: actions.append(key)
        app._wait_clipboard = Mock(return_value=True)
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take(steps), {}, 'smarter', 1)
        self.assertEqual(actions, ['click', 'c', 'v'])
        self.assertEqual(app._wait_clipboard.call_count, 1)
        self.assertTrue(any(call.args[0] > 1.5 for call in app._sleep_interruptible.call_args_list))
        self.assertEqual(app.state['mode'], 'idle')
        self.assertEqual(app.state['status'], 'Done · 1/1')

    def test_clipboard_failure_stops_before_paste(self):
        app = self.app()
        app._shortcut = Mock()
        app._wait_clipboard = Mock(side_effect=RuntimeError('Clipboard timed out'))
        steps = [dict(x=100, y=200, t=i * 100, kind=kind) for i, kind in enumerate(['copy', 'paste'])]
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take(steps), {}, 'rigid', 1)
        self.assertEqual(app._shortcut.call_count, 1)
        self.assertIn('timed out', app.state['sub'])

    def test_cancelled_drag_releases_button(self):
        app = self.app()
        app._move_pointer = Mock(side_effect=[True, False])
        steps = [dict(x=100, y=200, t=0, dragEndX=300, dragEndY=400, endT=500)]
        with patch.object(self.module, 'is_own_window', return_value=False):
            app._replay_worker(take(steps), {}, 'rigid', 1)
        app.mouse_ctrl.press.assert_called_once_with(self.module.mouse.Button.left)
        app.mouse_ctrl.release.assert_called_once_with(self.module.mouse.Button.left)
        self.assertEqual(app.state['mode'], 'idle')

    def test_shortcut_error_releases_modifiers(self):
        app = self.app()
        app.keyboard_ctrl.press.side_effect = [None, RuntimeError('input failed')]
        with self.assertRaises(RuntimeError):
            app._shortcut('v', ['ctrl'])
        app.keyboard_ctrl.release.assert_called_with('ctrl')


if __name__ == '__main__':
    unittest.main()
