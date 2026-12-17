"""Profile library and explicit, transactional step/area editing."""
import copy
import tkinter as tk
from tkinter import messagebox, simpledialog
from workflows import atomic_json, step_summary


class LibraryMixin:
    def on_save_profile(self):
        if self.state['mode'] != 'idle' or not self.take:
            return
        name = simpledialog.askstring('Save profile', 'Profile name:', initialvalue=self.active_profile_name or 'New workflow', parent=self.root)
        if not name:
            return
        try:
            profile = self.profiles.save(name, self.take, self.model)
            self.active_profile_id = profile['id']
            self.active_profile_name = name
            self._set_state(status='Saved', sub=f'{name} · {len(self.take["clicks"])} steps')
        except (OSError, ValueError) as exc:
            messagebox.showerror('Save profile', str(exc), parent=self.root)

    def on_library(self):
        if self.state['mode'] != 'idle':
            return
        win = tk.Toplevel(self.root)
        win.title('Waymark · Profile library')
        win.geometry('650x440')
        win.attributes('-topmost', True)
        win.transient(self.root)
        win.grab_set()
        listing = tk.Listbox(win, exportselection=False)
        listing.pack(fill='both', expand=True, padx=12, pady=12)
        info = tk.Label(win, text='', anchor='w', wraplength=620)
        info.pack(fill='x', padx=12)
        profiles = []

        def refresh():
            profiles[:], errors = self.profiles.list()
            listing.delete(0, 'end')
            for profile in profiles:
                listing.insert('end', f'{profile["name"]}   ·   {len(profile["take"]["clicks"])} steps')
            info.config(text=f'{len(profiles)} profiles' + (f' · {len(errors)} unreadable files left untouched' if errors else ''))

        def selected():
            selection = listing.curselection()
            return profiles[selection[0]] if selection else None

        def load():
            profile = selected()
            if not profile:
                return
            try:
                atomic_json(self.take_path, profile['take'])
            except OSError as exc:
                messagebox.showerror('Load profile', str(exc), parent=win)
                return
            self.take = copy.deepcopy(profile['take'])
            self.model = {**self.model, **profile.get('model', {})}
            self.active_profile_id, self.active_profile_name = profile['id'], profile['name']
            self._set_state(status='Loaded', sub=f'{profile["name"]} · {len(self.take["clicks"])} steps')
            self.on_clear_lines()
            win.destroy()

        def rename():
            profile = selected()
            if not profile:
                return
            name = simpledialog.askstring('Rename profile', 'Name:', initialvalue=profile['name'], parent=win)
            if name:
                try:
                    self.profiles.save(name, profile['take'], profile['model'], profile['id'])
                    if self.active_profile_id == profile['id']:
                        self.active_profile_name = name
                    refresh()
                except (OSError, ValueError) as exc:
                    messagebox.showerror('Rename profile', str(exc), parent=win)

        def delete():
            profile = selected()
            if profile and messagebox.askyesno('Delete profile', f'Delete “{profile["name"]}”? The current take is kept.', parent=win):
                try:
                    self.profiles.delete(profile['id'])
                    if self.active_profile_id == profile['id']:
                        self.active_profile_id = None
                        self.active_profile_name = None
                    refresh()
                except OSError as exc:
                    messagebox.showerror('Delete profile', str(exc), parent=win)

        def import_flow():
            self.on_import_flow(parent=win)
            refresh()

        def export_flow():
            profile = selected()
            if profile:
                self.on_export_flow(profile=profile, parent=win)
            else:
                info.config(text='Select a profile to export')

        buttons = tk.Frame(win)
        buttons.pack(fill='x', padx=12, pady=12)
        for title, command in [('Load', load), ('Import', import_flow), ('Export', export_flow), ('Rename', rename), ('Delete', delete), ('Close', win.destroy)]:
            tk.Button(buttons, text=title, command=command).pack(side='left', padx=4)
        listing.bind('<Double-Button-1>', lambda e: load())
        refresh()

    def on_steps(self):
        if self.state['mode'] != 'idle' or not self.take:
            return
        draft = copy.deepcopy(self.take)
        undo = []
        win = tk.Toplevel(self.root)
        win.title('Waymark · Steps and areas')
        win.geometry('700x500')
        win.attributes('-topmost', True)
        win.transient(self.root)
        win.grab_set()
        tk.Label(win, text='Select a click, then Mark area. Only mark a region where every point is safe.', wraplength=660).pack(padx=12, pady=8)
        listing = tk.Listbox(win, exportselection=False)
        listing.pack(fill='both', expand=True, padx=12)
        detail = tk.Label(win, text='', anchor='w', wraplength=660)
        detail.pack(fill='x', padx=12, pady=8)

        def refresh(index=0):
            listing.delete(0, 'end')
            for i, step in enumerate(draft['clicks'], 1):
                listing.insert('end', step_summary(step, i) + f'   ·   {step["t"] / 1000:.2f}s')
            listing.selection_set(index)
            describe()

        def selected():
            selection = listing.curselection()
            return selection[0] if selection else None

        def describe(event=None):
            index = selected()
            if index is None:
                return
            step = draft['clicks'][index]
            area = (step.get('markedArea') or {}).get('selection')
            detail.config(text=(f'Area: x={area["x"]:.0f}, y={area["y"]:.0f}, {area["width"]:.0f} × {area["height"]:.0f}' if area else 'No marked area. Clicks land at their exact recorded position.'))

        def mark():
            index = selected()
            if index is None:
                return
            step = draft['clicks'][index]
            if (step.get('kind') or 'click') != 'click' or step.get('dragEndX') is not None:
                detail.config(text='Areas are available for clicks. Keyboard, clipboard and drag steps keep their recorded action.')
                return
            win.grab_release()
            win.withdraw()
            self.root.withdraw()
            picker = tk.Toplevel(self.root)
            picker.overrideredirect(True)
            picker.geometry(f'{self.screen_w}x{self.screen_h}+0+0')
            picker.attributes('-topmost', True)
            picker.attributes('-alpha', 0.35)
            canvas = tk.Canvas(picker, bg='#123456', highlightthickness=0, cursor='crosshair')
            canvas.pack(fill='both', expand=True)
            canvas.create_text(30, 30, anchor='nw', fill='white', text='Drag a safe click area · Escape cancels', font=('TkDefaultFont', 18, 'bold'))
            anchor = []
            rectangle = []

            def finish():
                picker.grab_release()
                picker.destroy()
                self.root.deiconify()
                win.deiconify()
                win.grab_set()
                refresh(index)

            def begin(event):
                anchor[:] = [event.x, event.y]
                if rectangle:
                    canvas.delete(rectangle.pop())
                rectangle.append(canvas.create_rectangle(event.x, event.y, event.x, event.y, outline='white', width=4))

            def motion(event):
                if anchor:
                    canvas.coords(rectangle[0], *anchor, event.x, event.y)

            def release(event):
                if not anchor:
                    return
                x, y = min(anchor[0], event.x), min(anchor[1], event.y)
                w, h = abs(event.x - anchor[0]), abs(event.y - anchor[1])
                if w <= 3 or h <= 3:
                    return
                sx, sy = draft['screenW'] / self.screen_w, draft['screenH'] / self.screen_h
                undo.append(copy.deepcopy(draft['clicks']))
                step['markedArea'] = {'selection': dict(x=x * sx, y=y * sy, width=w * sx, height=h * sy)}
                finish()

            canvas.bind('<ButtonPress-1>', begin)
            canvas.bind('<B1-Motion>', motion)
            canvas.bind('<ButtonRelease-1>', release)
            picker.bind('<Escape>', lambda e: finish())
            picker.protocol('WM_DELETE_WINDOW', finish)
            picker.grab_set()
            picker.focus_force()

        def remove():
            index = selected()
            if index is not None:
                undo.append(copy.deepcopy(draft['clicks']))
                draft['clicks'][index].pop('markedArea', None)
                refresh(index)

        def revert():
            if undo:
                draft['clicks'] = undo.pop()
                refresh()

        def save():
            try:
                if self.active_profile_id:
                    self.profiles.save(self.active_profile_name, draft, self.model, self.active_profile_id)
                atomic_json(self.take_path, draft)
                self.take = draft
                self._set_state(status='Saved', sub='Steps and areas saved' + (f' · {self.active_profile_name}' if self.active_profile_id else ' · use Save for a named profile'))
                win.destroy()
            except (OSError, ValueError) as exc:
                messagebox.showerror('Save areas', str(exc), parent=win)

        buttons = tk.Frame(win)
        buttons.pack(fill='x', padx=12, pady=12)
        for title, command in [('Mark / redraw area', mark), ('Remove area', remove), ('Undo', revert), ('Save changes', save), ('Cancel', win.destroy)]:
            tk.Button(buttons, text=title, command=command).pack(side='left', padx=3)
        listing.bind('<<ListboxSelect>>', describe)
        refresh()
