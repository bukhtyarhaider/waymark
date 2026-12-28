"""Dictation for Windows: hold `, talk, let go. Imported only while it is switched on (see ears.py)."""
import array
import ctypes
import hashlib
import http.client
import io
import json
import math
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import uuid
import wave
import zipfile

import family
import look
from ears import MODELS
from look import px
from native import WAYMARK_INPUT_TAG, send_key, type_text

RATE = 16000
GRAVE = 0x29  # the scan code of the key under Esc, whatever the layout prints on it
MODEL_URL = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/'
ENGINE_URL = 'https://github.com/ggml-org/whisper.cpp/releases/download/v1.9.2/whisper-bin-x64.zip'
ENGINE_SHA = '49dcc16de826f20bd53d44f947a1ae49dfa81f86cad67a64d80820cb192d674a'
# Whisper follows the script of the words before. Without a hint it is free to answer Hindi speech in Urdu script.
# Urdu needs none, and with one it sometimes repeats the hint.
HINTS = {'roman': 'Assalam o alaikum, main theek hoon. Aap kaise hain? Mujhe kal office jana hai.',
         'hindi': 'नमस्ते, मैं ठीक हूँ। यह हिंदी में लिखा है।'}
IDLE_SECONDS = 300  # the model leaves memory after this long without a word


class HoldKey:
    """Decides what the ` key means: a short tap still types it, holding it means "listen". See macos/Sources/HoldKey.swift."""
    DELAY = 0.22

    def __init__(self):
        self.state = 'idle'

    def handle(self, event, plain=False, escape=False):
        state = self.state
        if state == 'idle':
            if event == 'down' and plain:
                self.state = 'waiting'
                return 'swallow'
            return 'pass'
        if event == 'down':
            return 'swallow'  # the key repeats while it is held
        if state == 'waiting':
            self.state = 'talking' if event == 'held' else 'idle'
            return {'held': 'listen', 'up': 'tap', 'other': 'tap_first'}[event]
        if event == 'up' or event == 'other' and escape:
            self.state = 'idle'
            return 'finish' if event == 'up' else 'cancel'
        return 'pass' if event == 'other' else 'swallow'


def tidy(text, language):
    """Small repairs before the words are typed."""
    if language == 'roman':
        from roman import romanize
        text = romanize(text)
    if language == 'english':
        def drop(match):
            return match[1].upper() if match[0][0].isupper() else match[1]
        text = re.sub(r"(?<![\w'’-])(?:u+m+|u+h+m*|e+r+m+)(?![\w'’-])[,.…]*\s*(\w?)", drop, text, flags=re.I)
    text = re.sub(r'\[[A-Z_ ]+\]|\((?:music|silence|applause)[^)]*\)', '', text, flags=re.I)  # notes Whisper makes about noises
    text = re.sub(r'\s*,\s*$', '', ' '.join(text.split()))
    return text[:1].upper() + text[1:]


def level(samples):
    """0 is silence, 1 is loud. Speech sits between about -50 and -15 dB."""
    if not samples:
        return 0.0
    rms = math.sqrt(sum(v * v for v in samples) / len(samples)) / 32768
    return max(0.0, min(1.0, (20 * math.log10(max(rms, 1e-6)) + 50) / 35))


def wav_bytes(samples):
    out = io.BytesIO()
    with wave.open(out, 'wb') as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(RATE)
        sound.writeframes(samples.tobytes())
    return out.getvalue()


class Microphone:
    """The default Windows microphone through waveIn, 16 kHz mono."""
    BLOCK = RATE // 20

    class Format(ctypes.Structure):
        _pack_ = 1
        _fields_ = [('tag', ctypes.c_uint16), ('channels', ctypes.c_uint16), ('rate', ctypes.c_uint32), ('bytes', ctypes.c_uint32),
                    ('align', ctypes.c_uint16), ('bits', ctypes.c_uint16), ('extra', ctypes.c_uint16)]

    class Header(ctypes.Structure):
        pass
    Header._fields_ = [('data', ctypes.c_void_p), ('length', ctypes.c_uint32), ('recorded', ctypes.c_uint32), ('user', ctypes.c_size_t),
                       ('flags', ctypes.c_uint32), ('loops', ctypes.c_uint32), ('next', ctypes.c_void_p), ('reserved', ctypes.c_size_t)]

    def __init__(self, on_level):
        self.samples, self.on_level = array.array('h'), on_level
        self.stopping, self.error = threading.Event(), None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        winmm = ctypes.WinDLL('winmm')
        handle, size = ctypes.c_void_p(), ctypes.sizeof(self.Header)
        winmm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32]
        for name in ('waveInPrepareHeader', 'waveInUnprepareHeader', 'waveInAddBuffer'):
            getattr(winmm, name).argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        for name in ('waveInStart', 'waveInReset', 'waveInClose'):
            getattr(winmm, name).argtypes = [ctypes.c_void_p]
        wanted = self.Format(1, 1, RATE, RATE * 2, 2, 16, 0)
        self.error = winmm.waveInOpen(ctypes.byref(handle), 0xFFFFFFFF, ctypes.byref(wanted), 0, 0, 0) or None
        if self.error:
            return
        blocks = []
        for _ in range(6):
            data = (ctypes.c_int16 * self.BLOCK)()
            header = self.Header(ctypes.addressof(data), ctypes.sizeof(data))
            winmm.waveInPrepareHeader(handle, ctypes.byref(header), size)
            winmm.waveInAddBuffer(handle, ctypes.byref(header), size)
            blocks.append((data, header))
        winmm.waveInStart(handle)
        turn = 0
        while not self.stopping.is_set():
            data, header = blocks[turn]
            if not header.flags & 1:  # WHDR_DONE
                time.sleep(0.01)
                continue
            part = array.array('h', bytes(data)[:header.recorded])
            self.samples.extend(part)
            self.on_level(level(part))
            winmm.waveInAddBuffer(handle, ctypes.byref(header), size)
            turn = (turn + 1) % len(blocks)
        winmm.waveInReset(handle)  # hands back what the current block has so far
        for n in range(len(blocks)):
            data, header = blocks[(turn + n) % len(blocks)]
            if header.recorded:
                self.samples.extend(array.array('h', bytes(data)[:header.recorded]))
            winmm.waveInUnprepareHeader(handle, ctypes.byref(header), size)
        winmm.waveInClose(handle)

    def stop(self):
        self.stopping.set()
        self.thread.join(2)
        return self.samples


def _tie_to_us(process):
    """Windows ends the engine when Waymark ends, also after a crash."""
    class Limits(ctypes.Structure):
        _fields_ = [('times', ctypes.c_int64 * 2), ('flags', ctypes.c_uint32), ('sizes', ctypes.c_size_t * 2), ('count', ctypes.c_uint32),
                    ('affinity', ctypes.c_size_t), ('classes', ctypes.c_uint32 * 2), ('io', ctypes.c_uint64 * 6), ('memory', ctypes.c_size_t * 4)]
    kernel = ctypes.WinDLL('kernel32')
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = kernel.CreateJobObjectW(None, None)
    limits = Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(limits), ctypes.sizeof(limits))
    kernel.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(int(process._handle)))
    return job  # stays open for as long as Waymark runs


class Engine:
    """whisper.cpp's own small server, on this PC only. Its memory comes back when the process ends."""

    def __init__(self, program, model):
        self.program, self.model = program, model
        self.process, self.port, self.lock = None, 0, threading.Lock()

    def wake(self):
        """Loads the model. Safe to call again while it runs."""
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                return
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                self.port = probe.getsockname()[1]
            threads = max(2, min(8, (os.cpu_count() or 4) - 2))
            self.process = subprocess.Popen(
                [self.program, '-m', self.model, '--host', '127.0.0.1', '--port', str(self.port), '-t', str(threads), '-sns', '-nt'],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.path.dirname(self.program),
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if sys.platform == 'win32':
                try:
                    self.job = _tie_to_us(self.process)
                except Exception:
                    pass
            process = self.process
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            code = process.poll()
            if code is not None:
                if code & 0xFFFFFFFF == 0xC0000135:  # a DLL is missing
                    raise RuntimeError('Windows needs the Microsoft Visual C++ Redistributable (x64) before I can listen.')
                raise RuntimeError(f'The speech engine stopped (code {code}).')
            try:
                with socket.create_connection(('127.0.0.1', self.port), 0.5):
                    return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError('The speech engine did not start.')

    def write_down(self, samples, language):
        self.wake()
        seconds = len(samples) / RATE
        fields = dict(response_format='json', temperature='0.0', suppress_nst='true',
                      language={'english': 'en', 'urdu': 'ur'}.get(language, 'hi'),
                      # The model looks at 30 s windows. A shorter one is enough for a short sentence, and quicker.
                      audio_ctx=str(1500 if seconds > 14 else 768), prompt=HINTS.get(language, ''))
        mark = uuid.uuid4().hex
        body = b''.join(f'--{mark}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode() for key, value in fields.items())
        body += (f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="talk.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode()
        body += wav_bytes(samples) + f'\r\n--{mark}--\r\n'.encode()
        link = http.client.HTTPConnection('127.0.0.1', self.port, timeout=180)
        try:
            link.request('POST', '/inference', body, {'Content-Type': f'multipart/form-data; boundary={mark}'})
            answer = json.loads(link.getresponse().read().decode('utf-8', 'replace'))
        finally:
            link.close()
        if 'text' not in answer:
            raise RuntimeError(answer.get('error', 'The speech engine gave no answer.'))
        return answer['text']

    def sleep(self):
        with self.lock:
            process, self.process = self.process, None
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(5)


def fetch(url, target, sha, progress, stopped):
    """Downloads to a side file and keeps it only when it is exactly the file we know."""
    part, digest = target + '.part', hashlib.sha256()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30) as source, open(part, 'wb') as out:
            while True:
                if stopped():
                    raise InterruptedError
                data = source.read(1 << 18)
                if not data:
                    break
                out.write(data)
                digest.update(data)
                progress(len(data))
        if digest.hexdigest() != sha:
            raise RuntimeError('The download is not the file I expected, so I threw it away.')
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.remove(part)


def find_program(folder):
    for base, _, files in os.walk(folder):
        if 'whisper-server.exe' in files:
            return os.path.join(base, 'whisper-server.exe')
    return None


class Popup:
    """Loop hops up from the bottom of the screen with a paw at his ear. He never takes the focus or a click."""
    KEY, WIDTH, HEIGHT = '#01FF02', 380, 222

    def __init__(self, root):
        self.win = win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.configure(bg=self.KEY)
        self.canvas = c = tk.Canvas(win, width=px(self.WIDTH), height=px(self.HEIGHT), bg=self.KEY, highlightthickness=0)
        c.pack()
        win.attributes('-topmost', True)
        if sys.platform == 'win32':
            win.attributes('-transparentcolor', self.KEY)
            look.click_through(win)
        ear_x, ear_y = 128, 62
        self.waves = []
        for n in range(3):
            r = 18 + n * 15
            self.waves.append(c.create_arc(px(ear_x - r), px(ear_y - r), px(ear_x + r), px(ear_y + r), start=132, extent=82, style='arc', width=px(5)))
        self.loop = c.create_image(px(202), px(94))
        c.create_image(px(20), px(158), anchor='nw', image=look.rounded(px(340), px(50), px(25), look.CARD, look.LINE, px(1), hard=True))
        self.bars = [c.create_line(0, 0, 0, 0, fill=look.TEAL, width=px(4), capstyle='round') for _ in range(5)]
        self.label = c.create_text(px(88), px(183), anchor='w', font=look.font(13.5, 'bold'), fill=look.TEXT)
        self.motion, self.loud, self.moment, self.line = look.wants_motion(), [0.0] * 5, None, ''
        self.since = self.entered = 0.0

    def show(self, moment, words=''):
        now = time.monotonic()
        if self.moment is None:
            self.entered = now
            self.win.geometry(f'+{(self.win.winfo_screenwidth() - px(self.WIDTH)) // 2}+{self.win.winfo_screenheight() - px(self.HEIGHT + 58)}')
            self.win.deiconify()
            self.win.attributes('-topmost', True)
        self.moment, self.since, self.loud = moment, now, [0.0] * 5
        if moment != 'written':
            words = self.line = family.line(moment, self.line)
        self.canvas.itemconfig(self.label, text=look.fit(words, 13.5, 250, 'bold'), fill=look.MUTE if moment == 'listening' else look.TEXT)
        for wave_item in self.waves:
            self.canvas.itemconfig(wave_item, state='normal' if moment == 'listening' else 'hidden')
        self.draw()

    def level(self, value):
        if self.moment == 'listening':
            self.loud = self.loud[1:] + [value]

    def draw(self):
        """One frame. Called about 30 times a second while he is up."""
        if self.moment is None:
            return
        c, now = self.canvas, time.monotonic()
        pose = dict(listening='listen', writing='focus', written='cheer', unheard='calm')[self.moment]
        turn, lift = 0, 0
        if self.motion:
            if self.moment == 'listening':
                turn = round(4.5 + 1.5 * math.sin((now - self.since) * 2.8))  # his head leans towards the paw
            elif self.moment == 'writing':
                turn = round(1.6 * math.sin(now * 7.5))
            elif self.moment == 'written':
                lift = abs(math.sin(now * 5.2)) * 6
            t = now - self.entered
            lift -= 90 * math.exp(-t * 9) * math.cos(t * 13) if t < 0.7 else 0
        elif self.moment == 'listening':
            turn = 4
        c.itemconfig(self.loop, image=look.picture('loop/' + pose, 168, cut=look.MAT, turn=turn))
        c.coords(self.loop, px(202), px(94 - lift))
        # The newest sound sits at the outer arc and travels to the ear.
        for n, item in enumerate(self.waves):
            c.itemconfig(item, outline=look.mix('#24595c', look.GLOW, self.loud[2 + n]), width=px(4 + 2 * self.loud[2 + n]))
        for n, item in enumerate(self.bars):
            x, y, h = 42 + n * 7, 183, self.loud[n] * 11
            if self.moment == 'writing' and self.motion:
                y -= 4 * math.sin(now * 9 - n * 0.7)
            c.coords(item, px(x), px(y - h), px(x), px(y + h) + 1)

    def hide(self):
        if self.moment is not None:
            self.moment = None
            self.win.withdraw()

    def close(self):
        self.win.destroy()


class Dictation:
    def __init__(self, app, folder, language, model, announce=False):
        self.app, self.folder, self.language = app, folder, language
        _, name, self.model_size, self.model_sha = MODELS[model]
        self.model_path = os.path.join(folder, name)
        self.ready, self.closed, self.announce = False, False, announce
        self.key, self.lock, self.hold = HoldKey(), threading.Lock(), None
        self.busy, self.microphone, self.popup, self.engine = False, None, None, None
        self.leave_at, self.last_use, self.began, self.loud = None, time.monotonic(), 0.0, 0.0
        self.calls = queue.Queue()   # work for the Tk thread
        self.hands = queue.Queue()   # keys to press, in order
        self.listener = None
        threading.Thread(target=self._press_keys, daemon=True).start()
        threading.Thread(target=self._prepare, daemon=True).start()
        self._tick()

    # Getting ready

    def _news(self, text, mood=None):
        self.calls.put(lambda: self.app.ears_news(text, mood))

    def _prepare(self):
        try:
            os.makedirs(self.folder, exist_ok=True)
            engine = os.path.join(self.folder, 'engine')
            if not find_program(engine):
                archive = os.path.join(self.folder, 'engine.zip')
                self._news('Getting the speech engine…')
                fetch(ENGINE_URL, archive, ENGINE_SHA, lambda size: None, lambda: self.closed)
                with zipfile.ZipFile(archive) as pack:
                    pack.extractall(engine)
                os.remove(archive)
            if not os.path.exists(self.model_path):
                got, shown = 0, -1

                def progress(size):
                    nonlocal got, shown
                    got += size
                    part = int(got * 100 / self.model_size)
                    if part != shown:
                        shown = part
                        self._news(f'Getting my ears. {min(part, 100)}%')
                fetch(MODEL_URL + os.path.basename(self.model_path), self.model_path, self.model_sha, progress, lambda: self.closed)
            program = find_program(engine)
            if not program:
                raise RuntimeError('The speech engine is not in the download.')
            self.engine = Engine(program, self.model_path)
            self.engine.wake()
            if self.closed:
                self.engine.sleep()
                return
            self.last_use, self.ready = time.monotonic(), True
            self.calls.put(self._arm)
            self._news('Hold ` and talk. Let go, and I type it where your cursor is.' if self.announce else None, 'ears' if self.announce else None)
        except InterruptedError:
            pass
        except Exception as exc:
            self._news(f'Dictation: {exc}', 'stuck')

    def _arm(self):
        from pynput import keyboard
        if self.listener is None and not self.closed:
            self.listener = keyboard.Listener(win32_event_filter=self._filter)
            self.listener.start()

    # The key. This runs inside the Windows keyboard hook, so it only decides and leaves the work to others.

    def _filter(self, message, data):
        if data.dwExtraInfo == WAYMARK_INPUT_TAG:
            return False
        down = message in (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
        if data.scanCode == GRAVE:
            step = dict(event='down' if down else 'up', plain=self.may_listen() and not self._modifiers())
        elif down:
            step = dict(event='other', escape=data.vkCode == 0x1B)
        else:
            return False
        with self.lock:
            action = self.key.handle(**step)
            if not self._act(action, data):
                self.listener.suppress_event()
        return False

    def may_listen(self):
        return self.ready and not self.busy and self.app.state['mode'] == 'idle'

    @staticmethod
    def _modifiers():
        return any(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def _act(self, action, data=None):
        """True when the app in front should get the key."""
        if action != 'swallow' and self.hold:
            self.hold.cancel()
            self.hold = None
        if action == 'pass':
            return True
        if action == 'swallow' and self.key.state == 'waiting' and not self.hold:
            self.hold = threading.Timer(HoldKey.DELAY, self._held)
            self.hold.daemon = True
            self.hold.start()
        elif action in ('tap', 'tap_first'):
            self.hands.put(('key', GRAVE, False))
            if action == 'tap_first':  # the other key waits behind the character it followed
                self.hands.put(('down', data.scanCode, bool(data.flags & 1)))
        elif action == 'listen':
            self.began, self.busy = time.monotonic(), True
            self.calls.put(self._listen)
        elif action == 'finish':
            self.calls.put(self._finish)
        elif action == 'cancel':
            self.calls.put(self._cancel)
        return False

    def _held(self):
        with self.lock:
            if self.key.state == 'waiting':
                self.hold = None
                self._act(self.key.handle('held'))

    def _press_keys(self):
        while True:
            job = self.hands.get()
            if job is None:
                return
            kind, what, extended = job
            try:
                if kind == 'text':
                    type_text(what)
                else:
                    send_key(what, True, extended)
                    if kind == 'key':
                        send_key(what, False, extended)
            except Exception as exc:
                self._news(f'I could not type here: {exc}', 'stuck')

    # One sentence, on the Tk thread

    def _listen(self):
        self.leave_at, self.loud = None, 0.0
        if self.popup is None:
            self.popup = Popup(self.app.root)
        self.popup.show('listening')
        self.microphone = Microphone(self._hear)
        threading.Thread(target=self._wake_quietly, daemon=True).start()

    def _hear(self, value):
        self.loud = max(self.loud, value)
        self.calls.put(lambda: self.popup and self.popup.level(value))

    def _wake_quietly(self):
        try:
            self.engine.wake()  # it may have gone to sleep, so it loads while you talk
        except Exception:
            pass  # write_down meets the same problem and reports it

    def _finish(self):
        if self.microphone is None:
            return
        self.popup.show('writing')
        microphone, self.microphone = self.microphone, None

        def work():
            text, trouble = '', None
            try:
                time.sleep(0.18)  # the tail of the last word
                samples = microphone.stop()
                if microphone.error:
                    trouble = 'I find no microphone. Check it under Windows Settings, Privacy, Microphone.'
                elif len(samples) > RATE * 0.35 and self.loud > 0.12:  # Whisper invents words for silence
                    text = tidy(self.engine.write_down(samples, self.language), self.language)
            except Exception as exc:
                trouble = f'Dictation: {exc}'
            self.calls.put(lambda: self._written(text, trouble))
        threading.Thread(target=work, daemon=True).start()

    def _written(self, text, trouble):
        self.busy, self.last_use = False, time.monotonic()
        if trouble:
            self.app.ears_news(trouble, 'stuck')
        if text:
            self.hands.put(('text', text, False))
        if self.popup:
            self.popup.show('written' if text else 'unheard', text)
        self.leave_at = time.monotonic() + 1.5

    def _cancel(self):
        microphone, self.microphone = self.microphone, None
        if microphone:
            threading.Thread(target=microphone.stop, daemon=True).start()
        self.busy = False
        if self.popup:
            self.popup.hide()

    def _tick(self):
        if self.closed:
            return
        while True:
            try:
                call = self.calls.get_nowait()
            except queue.Empty:
                break
            call()
            if self.closed:
                return
        now = time.monotonic()
        up = self.popup is not None and self.popup.moment is not None
        if up:
            if self.leave_at and now > self.leave_at and not self.busy:
                self.popup.hide()
            else:
                self.popup.draw()
        if self.microphone and now - self.began > 120:  # a release can get lost, for instance on the lock screen
            with self.lock:
                self._act(self.key.handle('up'))
        if self.engine and self.engine.process and not self.busy and now - self.last_use > IDLE_SECONDS:
            threading.Thread(target=self.engine.sleep, daemon=True).start()
            self.last_use = now
        self.app.root.after(30, self._tick)

    def close(self):
        self.closed, self.ready = True, False
        self.hands.put(None)
        if self.hold:
            self.hold.cancel()
        if self.listener is not None:
            self.listener.stop()
        if self.microphone:
            self.microphone.stopping.set()
        if self.popup:
            self.popup.close()
            self.popup = None
        if self.engine:
            self.engine.sleep()
