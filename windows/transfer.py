"""Explicit flow file transfer and app information UI."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
import webbrowser

import look
from workflows import atomic_json, read_flow, flow_document


class TransferMixin:
    def on_import_flow(self, parent=None):
        if self.state['mode'] != 'idle':
            return
        parent = parent or self.root
        path = filedialog.askopenfilename(parent=parent, title='Import a job',
                    filetypes=[('Waymark flows', '*.json')])
        if not path:
            return
        try:
            name, take, model = read_flow(path)
            profiles, _ = self.profiles.list()
            names = {p['name'] for p in profiles}
            original, suffix = name, 2
            while name in names:
                name = f'{original[:185]} ({suffix})'
                suffix += 1
            # Store a new identity; importing never replaces an existing profile or starts playback.
            profile = self.profiles.save(name, take, {**self.model, **model})
            self.take = take
            self.model = {**self.model, **model}
            self.active_profile_id, self.active_profile_name = profile['id'], name
            if hasattr(self, '_save_ui_state'):
                self._save_ui_state()
            self.on_clear_lines()
            self._set_state(status='Imported', sub='Check its areas before the first round.')
            try:
                atomic_json(self.take_path, take)
            except OSError:
                self._set_state(sub='Saved under Jobs, but I could not remember it as the latest one.')
            return profile
        except (OSError, ValueError, TypeError, KeyError) as exc:
            messagebox.showerror('Import a job', str(exc), parent=parent)

    def on_export_flow(self, profile=None, parent=None):
        if self.state['mode'] != 'idle':
            return
        parent = parent or self.root
        take = profile['take'] if profile else self.take
        if not take:
            messagebox.showinfo('Export a job', 'Record or load a job first.', parent=parent)
            return
        name = profile['name'] if profile else (self.active_profile_name or 'Unsaved job')
        model = profile.get('model', {}) if profile else self.model
        safe_name = ''.join(c if c.isalnum() or c in ' -_' else '_' for c in name)[:80] or 'Waymark job'
        path = filedialog.asksaveasfilename(parent=parent, title='Export a job · may contain typed or clipboard text',
                    initialfile=safe_name + '.waymark.json', defaultextension='.json',
                    filetypes=[('Waymark flow', '*.json')])
        if not path:
            return
        try:
            atomic_json(path, flow_document(name, take, model, self.app_version))
            self._set_state(status='Exported', sub=f'Packed as {Path(path).name}.')
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror('Export a job', str(exc), parent=parent)

    def on_about(self):
        if self.state['mode'] != 'idle':
            return
        win = tk.Toplevel(self.root)
        win.title('About Waymark')
        win.resizable(False, False)
        win.attributes('-topmost', True)
        win.transient(self.root)
        win.grab_set()
        px = look.px
        c = tk.Canvas(win, width=px(420), height=px(250), bg=look.MAT, highlightthickness=0)
        c.pack()
        c.create_image(0, 0, anchor='nw', image=look.mat(px(420), px(250)))
        c.create_image(px(84), px(104), image=look.picture('loop/calm', 164))
        for y, text, size, ink, kind in ((26, 'Loop', 30, look.TEAL, 'dots'), (66, f'runs Waymark {self.app_version}', 13, look.TEXT, 'bold'),
                (90, 'He watches a job once, repeats it as often as you like, and counts the time you got back.', 12, look.SOFT, 'text'),
                (148, 'Everything stays on this PC.', 12, look.MUTE, 'text'),
                (167, f'Developed by {self.app_info["developerName"]}', 12, look.MUTE, 'text')):
            c.create_text(px(172), px(y), anchor='nw', text=text, fill=ink, font=look.font(size, kind), width=px(228))

        def meet():
            win.destroy()
            self.on_welcome()
        x = 18
        for text, command, width in (('Meet Loop again', meet, 124), ('Project and support', lambda: webbrowser.open(self.app_info['projectURL']), 146),
                                     ('Close', win.destroy, 64)):
            c.create_window(px(x), px(206), anchor='nw', window=look.pill(c, text, command, width, focus=True))
            x += width + 8
        win.bind('<Escape>', lambda _e: win.destroy())
        look.frame_window(win)
