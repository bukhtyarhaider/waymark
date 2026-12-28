"""The dictation switch on Loop's card. Everything that listens is in dictation.py, imported only when switched on."""
import os
import shutil
import tkinter as tk
from tkinter import messagebox

import family
import look

LANGUAGES = {'english': 'English', 'roman': 'Roman Urdu and Hindi', 'urdu': 'اردو, Urdu script', 'hindi': 'हिन्दी, Hindi script'}
# name: (menu text, file, bytes, sha256)
MODELS = {
    'best': ('Better, 574 MB', 'ggml-large-v3-turbo-q5_0.bin', 574_041_195, '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2'),
    'small': ('Lighter and faster, 190 MB', 'ggml-small-q5_1.bin', 190_085_487, 'ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb'),
}


def settings(data):
    """Only values this version knows. Off unless it was switched on."""
    data = data if isinstance(data, dict) else {}
    return dict(on=data.get('on') is True,
                language=data.get('language') if data.get('language') in LANGUAGES else 'english',
                model=data.get('model') if data.get('model') in MODELS else 'best')


class EarsMixin:
    ears = None  # a dictation.Dictation while it is on

    def _ears_folder(self):
        return os.path.join(os.path.dirname(self.ui_state_path), 'ears')

    def start_ears(self, announce=False):
        if self.ears is None:
            from dictation import Dictation
            self.ears = Dictation(self, self._ears_folder(), self.dictation['language'], self.dictation['model'], announce)
        self.paint_ears()

    def stop_ears(self):
        ears, self.ears = self.ears, None
        if ears is not None:
            ears.close()
        self.paint_ears()

    def paint_ears(self):
        button = getattr(self, 'ears_btn', None)
        if button is not None:
            look.restyle(button, ink=look.MUTE if self.ears is None else look.TEAL if self.ears.ready else look.WARN)

    def on_toggle_ears(self):
        on = self.ears is None
        if on:
            _, name, size, _ = MODELS[self.dictation['model']]
            if not os.path.exists(os.path.join(self._ears_folder(), name)) and not messagebox.askyesno(
                    'Get my ears?', f'I need a speech model once: {name}, {size / 1e6:.0f} MB from huggingface.co, and the program that '
                    'runs it, whisper.cpp, 8 MB from github.com.\n\nAfter that I listen without the internet, and what you say stays on this PC.',
                    parent=self.root):
                on = False
        self.dictation['on'] = on
        self._save_ui_state()
        if on:
            self.start_ears(announce=True)
        elif self.ears is not None:
            self.stop_ears()
            self._set_state(sub='Dictation is off. Nothing of it is running.')

    def _set_dictation(self, **change):
        if all(self.dictation[key] == value for key, value in change.items()) and self.ears:
            return
        self.dictation.update(change)
        self._save_ui_state()
        if self.ears is not None and 'language' in change:
            self.ears.language = change['language']
            return
        self.stop_ears()
        self.on_toggle_ears()

    def on_delete_models(self):
        folder = self._ears_folder()
        if messagebox.askyesno('Delete my ears?', 'This removes the speech model and its engine from this PC. '
                               'Switching dictation on downloads them again.', parent=self.root):
            self.dictation['on'] = False
            self._save_ui_state()
            self.stop_ears()
            shutil.rmtree(folder, ignore_errors=True)
            self._set_state(sub='The speech model is gone.' if not os.path.exists(folder) else 'Some files are still in use. Try again in a moment.')

    def on_ears_menu(self):
        if self.state['mode'] != 'idle':
            return
        menu = tk.Menu(self.root, tearoff=False)

        def add(label, command, on=False):
            menu.add_command(label=('✓ ' if on else '') + label, command=command)
        menu.add_command(label='Hold ` and talk. Let go, and I type it.', state='disabled')
        add('Dictation', self.on_toggle_ears, self.ears is not None)
        menu.add_separator()
        menu.add_command(label='I write', state='disabled')
        for key, label in LANGUAGES.items():
            add(label, lambda value=key: self._set_dictation(language=value), key == self.dictation['language'])
        menu.add_separator()
        menu.add_command(label='Speech model', state='disabled')
        for key, (label, *_rest) in MODELS.items():
            add(label, lambda value=key: self._set_dictation(model=value), key == self.dictation['model'])
        if os.path.isdir(self._ears_folder()):
            add('Delete the downloaded model…', self.on_delete_models)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def ears_news(self, text, mood=None):
        """Called by the dictation from the Tk thread."""
        self.paint_ears()
        if self.state['mode'] == 'idle':
            self._set_state(sub=text)
            if mood:
                self.loop_line = family.line(mood, self.loop_line)
