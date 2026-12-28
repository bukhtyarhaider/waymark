import array
import http.server
import json
import os
import sys
import tempfile
import threading
import types
from pathlib import Path
from unittest import TestCase, mock

WINDOWS = str(Path(__file__).resolve().parents[1] / 'windows')


class DictationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        """The checks run without a display and without the packages the app needs."""
        cls.before = dict(sys.modules)
        tk = types.ModuleType('tkinter')
        tk.Tk, tk.messagebox = object, types.ModuleType('tkinter.messagebox')
        sys.path.insert(0, WINDOWS)
        for name in ('family', 'look', 'native', 'ears', 'dictation', 'roman'):
            sys.modules.pop(name, None)
        with mock.patch.dict(sys.modules, {'tkinter': tk, 'tkinter.messagebox': tk.messagebox}):
            import dictation
            import ears
            import roman
        cls.dictation, cls.ears, cls.roman = dictation, ears, roman

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(WINDOWS)
        for name in ('family', 'look', 'native', 'ears', 'dictation', 'roman'):
            sys.modules.pop(name, None)
            if name in cls.before:
                sys.modules[name] = cls.before[name]

    def play(self, *events):
        key, down = self.dictation.HoldKey(), dict(event='down', plain=True)
        words = dict(down=down, cmd=dict(event='down'), esc=dict(event='other', escape=True))
        return [key.handle(**words.get(event, dict(event=event))) for event in events]

    def test_key_follows_the_same_rules_as_on_the_mac(self):
        self.assertEqual(self.play('down', 'up'), ['swallow', 'tap'])
        self.assertEqual(self.play('down', 'held', 'cmd', 'up'), ['swallow', 'listen', 'swallow', 'finish'])
        self.assertEqual(self.play('down', 'other', 'up'), ['swallow', 'tap_first', 'pass'])
        self.assertEqual(self.play('down', 'held', 'esc', 'up'), ['swallow', 'listen', 'cancel', 'pass'])
        self.assertEqual(self.play('down', 'held', 'other', 'up'), ['swallow', 'listen', 'pass', 'finish'])
        self.assertEqual(self.play('cmd', 'up', 'held', 'other'), ['pass'] * 4)

    def test_wording(self):
        tidy = self.dictation.tidy
        self.assertEqual(tidy(' Um, hello there.\n Uh, the umbrella is, um, mine. ', 'english'), 'Hello there. The umbrella is, mine.')
        self.assertEqual(tidy('uh-huh, yes', 'english'), 'Uh-huh, yes')
        self.assertEqual(tidy('[BLANK_AUDIO]', 'english'), '')
        self.assertEqual(tidy('मुझे कल जाना है।', 'roman'), 'Mujhe kal jana hai.')
        self.assertEqual(tidy('Mujhe kal office jana hai', 'roman'), 'Mujhe kal office jana hai')
        self.assertEqual(tidy('مجھے کل جانا ہے', 'urdu'), 'مجھے کل جانا ہے')

    def test_roman_spelling(self):
        for hindi, roman in {'नमस्ते सारा, कल की मीटिंग कैंसिल हो गई है।': 'namaste sara, kal ki meeting cancel ho gayi hai.',
                             'मुझे यह काम आज ही खत्म करना है': 'mujhe yeh kaam aaj hi khatm karna hai', 'क्या तुम्हें ठीक लगा?': 'kya tumhe theek laga?',
                             'समझना बदलना ज़िंदगी लड़का सड़क संभव': 'samajhna badalna zindagi larka sarak sambhaw',
                             'please check ५० रुपये': 'please check 50 rupye', 'ज्ञान बच्चा': 'gyaan bacha'}.items():
            self.assertEqual(self.roman.romanize(hindi), roman)

    def test_settings_are_off_by_default_and_ignore_nonsense(self):
        settings = self.ears.settings
        self.assertEqual(settings(None), dict(on=False, language='english', model='best'))
        self.assertEqual(settings(dict(on=1, language='klingon', model='../x')), dict(on=False, language='english', model='best'))
        self.assertEqual(settings(dict(on=True, language='roman', model='small')), dict(on=True, language='roman', model='small'))

    def test_the_app_does_not_import_the_listener(self):
        code = (Path(WINDOWS) / 'ears.py').read_text(encoding='utf-8') + (Path(WINDOWS) / 'waymark.py').read_text(encoding='utf-8')
        self.assertEqual([line for line in code.splitlines() if 'import' in line and ('dictation import' in line or 'import dictation' in line)],
                         ['            from dictation import Dictation'])

    def test_engine_request_and_level(self):
        got = {}

        class Server(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got['body'] = self.rfile.read(int(self.headers['Content-Length']))
                answer = json.dumps(dict(text=' Hello\n there')).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *_args):
                pass
        server = http.server.HTTPServer(('127.0.0.1', 0), Server)
        threading.Thread(target=server.handle_request, daemon=True).start()
        engine = self.dictation.Engine('none', 'none')
        engine.port = server.server_port
        samples = array.array('h', [1000, -1000] * 8000)
        with mock.patch.object(engine, 'wake'):
            self.assertEqual(engine.write_down(samples, 'roman'), ' Hello\n there')
        server.server_close()
        self.assertIn(b'name="language"\r\n\r\nhi\r\n', got['body'])
        self.assertIn(b'RIFF', got['body'])
        self.assertIn(samples.tobytes(), got['body'])
        level = self.dictation.level
        self.assertEqual(level(array.array('h', [0] * 800)), 0)
        self.assertTrue(0.4 < level(samples) < 0.7)

    def test_a_wrong_download_is_thrown_away(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / 'source', os.path.join(folder, 'model.bin')
            source.write_bytes(b'x' * 1000)
            import hashlib
            good, size = hashlib.sha256(b'x' * 1000).hexdigest(), []
            with self.assertRaises(RuntimeError):
                self.dictation.fetch(source.as_uri(), target, '0' * 64, size.append, lambda: False)
            with self.assertRaises(InterruptedError):
                self.dictation.fetch(source.as_uri(), target, good, size.append, lambda: True)
            self.assertEqual(os.listdir(folder), ['source'])
            self.dictation.fetch(source.as_uri(), target, good, size.append, lambda: False)
            self.assertEqual(sorted(os.listdir(folder)), ['model.bin', 'source'])
