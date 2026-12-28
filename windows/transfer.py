"""Explicit flow file transfer and app information UI."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
import webbrowser

from workflows import atomic_json, read_flow, flow_document



class TransferMixin:
    def on_import_flow(self, parent=None):
        if self.state['mode'] != 'idle':
            return
        parent = parent or self.root
        path = filedialog.askopenfilename(parent=parent, title='Import Waymark flow',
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
            self._set_state(status='Imported', sub=f'{name} · {len(take["clicks"])} steps · review before Start')
            try:
                atomic_json(self.take_path, take)
            except OSError:
                self._set_state(sub=f'{name} saved in Library; could not update the latest take')
            return profile
        except (OSError, ValueError, TypeError, KeyError) as exc:
            messagebox.showerror('Import flow', str(exc), parent=parent)

    def on_export_flow(self, profile=None, parent=None):
        if self.state['mode'] != 'idle':
            return
        parent = parent or self.root
        take = profile['take'] if profile else self.take
        if not take:
            messagebox.showinfo('Export flow', 'Record or load a flow first.', parent=parent)
            return
        name = profile['name'] if profile else (self.active_profile_name or 'Unsaved flow')
        model = profile.get('model', {}) if profile else self.model
        safe_name = ''.join(c if c.isalnum() or c in ' -_' else '_' for c in name)[:80] or 'Waymark flow'
        path = filedialog.asksaveasfilename(parent=parent, title='Export flow · may contain typed or clipboard text',
                    initialfile=safe_name + '.waymark.json', defaultextension='.json',
                    filetypes=[('Waymark flow', '*.json')])
        if not path:
            return
        try:
            atomic_json(path, flow_document(name, take, model, self.app_version))
            self._set_state(status='Exported', sub=f'{name} · saved {Path(path).name}')
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror('Export flow', str(exc), parent=parent)

    def on_about(self):
        if self.state['mode'] != 'idle':
            return
        win = tk.Toplevel(self.root)
        win.title('About Waymark')
        win.resizable(False, False)
        win.attributes('-topmost', True)
        win.transient(self.root)
        win.grab_set()
        tk.Label(win, text=f'Waymark {self.app_version}', font=('TkDefaultFont', 15, 'bold')).pack(padx=24, pady=(22, 8))
        tk.Label(win, text=f'Developed by {self.app_info["developerName"]}').pack(padx=24, pady=5)
        tk.Label(win, text='Desktop workflow recorder · Windows\nFlows are stored locally.').pack(padx=24, pady=8)
        tk.Button(win, text='Project / Support', command=lambda: webbrowser.open(self.app_info['projectURL'])).pack(padx=24, pady=6)
        tk.Button(win, text='Close', command=win.destroy).pack(padx=24, pady=(6, 20))
