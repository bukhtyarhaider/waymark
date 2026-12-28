"""Packaged Windows smoke check against a separate, disposable Tk target."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from workflows import atomic_json
from native import activate, foreground_window


def input_fixture(folder):
    folder = Path(folder)
    root = tk.Tk()
    root.title('Waymark input test · temporary')
    root.geometry('550x240+40+40')
    source = tk.Entry(root)
    source.pack(fill='x', padx=30, pady=25)
    source.insert(0, 'Waymark clipboard test')
    destination = tk.Entry(root)
    destination.pack(fill='x', padx=30, pady=10)
    track = tk.Canvas(root, height=44, bg='#dbeafe', highlightthickness=0)
    track.pack(fill='x', padx=30, pady=6)
    track.create_text(12, 22, anchor='w', text='Drag test')
    drag_state = {'armed': False, 'drops': 0}
    def press(event):
        drag_state['armed'] = 85 <= event.x <= 115
    def release(event):
        if drag_state['armed'] and 290 <= event.x <= 310:
            drag_state['drops'] += 1
        drag_state['armed'] = False
    track.bind('<ButtonPress-1>', press)
    track.bind('<ButtonRelease-1>', release)
    root.update()
    root.focus_force()
    source.focus_set()
    root.update()
    atomic_json(folder / 'ready.json', dict(hwnd=foreground_window(),
                source=[source.winfo_rootx() + 60, source.winfo_rooty() + 10],
                destination=[destination.winfo_rootx() + 60, destination.winfo_rooty() + 10],
                pickup=[track.winfo_rootx() + 100, track.winfo_rooty() + 22],
                drop=[track.winfo_rootx() + 300, track.winfo_rooty() + 22]))

    def tick():
        if (folder / 'reset').exists():
            (folder / 'reset').unlink()
            destination.delete(0, 'end')
            drag_state['drops'] = 0
        atomic_json(folder / 'result.json', dict(text=destination.get(), drops=drag_state['drops']))
        root.after(30, tick)
    tick()
    root.mainloop()


def check_dictation(app, folder, target, pump, read):
    """The real key hook, popup and typing. The microphone and the speech model are stand-ins."""
    if app.ears is not None or 'dictation' in sys.modules:
        raise RuntimeError('Dictation was loaded although it is off')
    import array
    import dictation
    from pynput import mouse
    from native import send_key
    said = {'text': 'Uh, hello from Loop. کل ملتے ہیں'}

    class Microphone:
        error = None

        def __init__(self, on_level):
            on_level(0.8)

        def stop(self):
            return array.array('h', [900] * dictation.RATE)

    class Engine:
        process = None

        def wake(self):
            pass

        def write_down(self, samples, language):
            return said['text']

        def sleep(self):
            pass

    def prepare(self):
        self.engine, self.ready = Engine(), True
        self.calls.put(self._arm)

    def clean():
        (folder / 'reset').touch()
        pump(0.2)
        activate(target['hwnd'])
        app.mouse_ctrl.position = target['destination']
        app.mouse_ctrl.click(mouse.Button.left)
        pump(0.2)

    def expect(text, what):
        deadline = time.monotonic() + 5
        while read('result.json')['text'] != text and time.monotonic() < deadline:
            pump(0.05)
        if read('result.json')['text'] != text:
            raise RuntimeError(f"{what}: {read('result.json')['text']!r} instead of {text!r}")

    dictation.Microphone, dictation.Dictation._prepare = Microphone, prepare
    send_tagged = dictation.WAYMARK_INPUT_TAG
    try:
        app.start_ears()
        pump(0.6)
        if app.ears.listener is None or not app.ears.listener.is_alive():
            raise RuntimeError('The dictation key hook did not start')
        dictation.WAYMARK_INPUT_TAG = -1  # let the hook take our own test keys for real ones
        clean()
        send_key(dictation.GRAVE, True)
        pump(0.6)
        if app.ears.popup is None or app.ears.popup.moment != 'listening':
            raise RuntimeError('Loop did not come up to listen')
        if foreground_window() != target['hwnd']:
            raise RuntimeError('The dictation popup took the focus')
        send_key(dictation.GRAVE, False)
        expect('Hello from Loop. کل ملتے ہیں', 'Dictated text')
        pump(1.8)
        if app.ears.popup.moment is not None:
            raise RuntimeError('Loop did not leave after writing')
        dictation.WAYMARK_INPUT_TAG = send_tagged
    finally:
        dictation.WAYMARK_INPUT_TAG = send_tagged
        app.stop_ears()
    if app.ears is not None:
        raise RuntimeError('Dictation did not switch off')
    clean()
    print('Dictation key, popup, typing and switch checks passed', flush=True)


def run(app):
    os.environ["WAYMARK_SILENT"] = "1"
    from pynput import keyboard, mouse
    app.toggle_collapse()
    app.toggle_collapse()
    app.root.update()
    field = app.repeat_field
    field.delete(0, "end")
    field.insert(0, "500")
    for invalid in ("501", "0", "-1", "2.5", "abc", "1000"):
        field.delete(0, "end")
        field.insert(0, invalid)
        if field.get() or app.repeat_count != 500:
            raise RuntimeError("Repeat entry validation failed")
    app.adjust_repeat(1)
    if field.get() != "500":
        raise RuntimeError("Repeat limit failed")
    app.adjust_repeat(-1)
    if field.get() != "499":
        raise RuntimeError("Repeat decrement failed")
    field.delete(0, "end")
    field.insert(0, "1")
    if not app.overlay.enabled:
        raise RuntimeError('Windows click-through overlay is unavailable')
    import look
    if not look.font(12, 'dots')[0].startswith('Doto'):
        raise RuntimeError('The dotted font did not load')
    app.on_save_profile = lambda: None
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        command = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, os.path.abspath(sys.argv[0])]
        child = subprocess.Popen(command + ['--input-fixture', str(folder)])
        try:
            def pump(seconds):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    app.root.update()
                    time.sleep(0.01)

            def read(name):
                path = folder / name
                return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

            deadline = time.monotonic() + 10
            while not (folder / 'ready.json').exists():
                if time.monotonic() > deadline or child.poll() is not None:
                    raise RuntimeError('Input fixture did not start')
                pump(0.05)
            target = read('ready.json')
            activate(target['hwnd'])
            pump(0.15)
            app._start_recording()
            app.mouse_ctrl.position = target['source']
            app.mouse_ctrl.click(mouse.Button.left)
            pump(0.15)
            with app.keyboard_ctrl.pressed(keyboard.Key.ctrl):
                app.keyboard_ctrl.tap('a')
            pump(0.1)
            with app.keyboard_ctrl.pressed(keyboard.Key.ctrl):
                app.keyboard_ctrl.tap('c')
            pump(0.25)
            app.mouse_ctrl.position = target['destination']
            app.mouse_ctrl.click(mouse.Button.left)
            pump(0.15)
            with app.keyboard_ctrl.pressed(keyboard.Key.ctrl):
                app.keyboard_ctrl.tap('v')
            pump(0.25)
            app.keyboard_ctrl.tap(keyboard.Key.tab)
            pump(0.1)
            app.mouse_ctrl.position = target['pickup']
            app.mouse_ctrl.press(mouse.Button.left)
            try:
                pump(0.12)
                app.mouse_ctrl.position = target['drop']
                pump(0.15)
            finally:
                app.mouse_ctrl.release(mouse.Button.left)
            pump(0.15)
            app._stop_recording()
            if not any(step.get('dragEndX') is not None for step in app.take['clicks']):
                raise RuntimeError('Recording missed drag and drop')
            kinds = [step.get('kind') for step in app.take['clicks']]
            if not all(kind in kinds for kind in ['click', 'key', 'copy', 'paste']):
                raise RuntimeError(f'Input recording missed actions: {kinds}')
            if read('result.json') != {'text': 'Waymark clipboard test', 'drops': 1}:
                raise RuntimeError('Native clipboard recording fixture failed')
            from workflows import flow_document, read_flow
            exported = folder / 'native-flow.waymark.json'
            atomic_json(exported, flow_document('Smoke test', app.take, app.model, app.app_version))
            imported_name, imported_take, imported_model = read_flow(exported)
            if imported_take != app.take or imported_model != app.model:
                raise RuntimeError('Native flow file roundtrip failed')
            profile = app.profiles.save(imported_name, imported_take, imported_model)
            assert any(p['id'] == profile['id'] for p in app.profiles.list()[0])
            marked_step = app.take['clicks'][0]
            marked_step['markedArea'] = {'selection': dict(x=marked_step['x'] - 8,
                y=marked_step['y'] - 6, width=16, height=12)}
            for command in [app.on_library, app.on_steps, app.on_time_saved, app.on_family_wall, app.on_welcome, app.on_about]:
                command()
                app.root.update()
                for widget in app.root.winfo_children():
                    if isinstance(widget, tk.Toplevel) and widget is not app.overlay.win:
                        if widget.title() == 'Waymark · Steps and areas':
                            modes = {control.cget('text'): control for child in widget.winfo_children()
                                     for control in child.winfo_children() if isinstance(control, tk.Radiobutton)}
                            if len(app.overlay.review_items) != 1 or not app.overlay.review_items[0][3]:
                                raise RuntimeError('Selected area was not shown')
                            modes['Show all areas'].invoke()
                            if not any(item[2] for item in app.overlay.review_items):
                                raise RuntimeError('All areas view did not show drag endpoints')
                            modes['Marked areas'].invoke()
                            if len(app.overlay.review_items) != 1 or not app.overlay.review_items[0][3]:
                                raise RuntimeError('Marked areas filter did not show the saved box')
                            modes['Hide markers'].invoke()
                            if app.overlay.review_items:
                                raise RuntimeError('Hidden markers remained visible')
                        widget.destroy()
            marked_step.pop('markedArea', None)
            (folder / 'reset').touch()
            pump(0.15)
            activate(target['hwnd'])
            app.stop_event.clear()
            app.pause_event.set()
            app._set_state(mode='running')
            worker = threading.Thread(target=app._replay_worker, args=(app.take, app.model, 'rigid', 1))
            worker.start()
            deadline = time.monotonic() + 20
            while worker.is_alive() and time.monotonic() < deadline:
                pump(0.05)
            if worker.is_alive():
                app.stop_event.set()
                app.pause_event.set()
                worker.join(timeout=5)
                raise RuntimeError('Native replay timed out')
            pump(0.15)
            if app.state['status'] != 'Done · 1/1' or read('result.json') != {'text': 'Waymark clipboard test', 'drops': 1}:
                raise RuntimeError(f'Native replay failed: {app.state}')
            # Exercise the settings and actual low-level event filter. Our tagged
            # motion must not pause itself; small external jitter is tolerated,
            # deliberate external motion pauses and resumes the same flow.
            app._save_preferences(speed=1.5, sensitivity='balanced')
            saved = json.loads(Path(app.preferences_path).read_text(encoding='utf-8'))
            if saved != {'speed': 1.5, 'sensitivity': 'balanced'}:
                raise RuntimeError('Playback preferences did not persist')
            (folder / 'reset').touch()
            pump(0.15)
            activate(target['hwnd'])
            app.playback_window = target['hwnd']
            app.stop_event.clear()
            app.pause_event.set()
            app._set_state(mode='running')
            app.ov_active = []
            worker = threading.Thread(target=app._replay_worker, args=(app.take, app.model, 'smarter', 1), daemon=True)
            worker.start()
            deadline = time.monotonic() + 8
            while len(app.ov_active) < 2 and time.monotonic() < deadline:
                pump(0.01)
            if len(app.ov_active) < 2:
                raise RuntimeError('Smart playback did not start moving')
            from native import post_pointer
            x, y = app.mouse_ctrl.position
            post_pointer((x + 2, y + 1), tag=0)
            pump(0.035)
            if app.input_stats['external'] == 0:
                raise RuntimeError(f'External mouse test event was not delivered: {app.input_stats}')
            if app.state['mode'] == 'paused':
                raise RuntimeError('Small pointer jitter incorrectly paused playback')
            for _ in range(8):
                if app.state['mode'] == 'paused':
                    break
                x, y = app.mouse_ctrl.position
                post_pointer((x + 10, y), tag=0)
                pump(0.04)
            if app.state['mode'] != 'paused':
                raise RuntimeError(f'External pointer movement did not pause playback: {app.state}; events={app.input_stats}')
            pump(0.1)
            app.on_run_or_pause()
            deadline = time.monotonic() + 25
            while worker.is_alive() and time.monotonic() < deadline:
                pump(0.05)
            if worker.is_alive():
                app.stop_event.set()
                app.pause_event.set()
                worker.join(timeout=5)
                raise RuntimeError('Resume after pointer interference timed out')
            pump(0.15)
            if app.state['status'] != 'Done · 1/1' or read('result.json') != {'text': 'Waymark clipboard test', 'drops': 1}:
                raise RuntimeError(f'Pause/resume replay failed: {app.state}')
            if app.time_saved.record['totalSteps'] == 0 or app.time_saved.record['totalSavedSeconds'] <= 0:
                raise RuntimeError(f'Time saved was not recorded during replay: {app.time_saved.record}')
            if not app.time_saved.record['sessions']:
                raise RuntimeError('Time saved session history was empty after replay')
            if 'zoop' not in app.time_saved.record['postcards']:
                raise RuntimeError(f'The first run brought no postcard: {app.time_saved.record}')
            from time_saved import MILESTONES
            app._trigger_celebration(MILESTONES[0], force_overlay=True, silent=True)
            # Look before pumping: on a slow PC one update() can last as long as the whole animation.
            if not app.celebration.active or app.celebration.canvas is None:
                raise RuntimeError('Celebration overlay did not start')
            pump(0.1)
            app.celebration.stop()
            print('Smart movement, speed persistence, jitter tolerance, time saved and celebration checks passed', flush=True)
            check_dictation(app, folder, target, pump, read)
            app.profiles.delete(profile['id'])
            print('Windows native record/copy/paste/replay and Library/Areas checks passed', flush=True)
        finally:
            child.terminate()
            child.wait(timeout=5)
