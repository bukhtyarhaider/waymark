"""The jobs Loop knows, and explicit, transactional step/area editing."""
import copy
import math
import tkinter as tk
from tkinter import messagebox, simpledialog
import look
from look import px
from family import count
from time_saved import format_duration
from workflows import atomic_json, step_summary


def draw_review(canvas, items, handles=False):
    for index, start, end, box, selected in items:
        color = look.DEEP_TEAL if selected else look.SLATE
        if box:
            canvas.create_rectangle(*box, outline=color, width=3)
            l, t, r, b = box
            label = (l + 12, t - 10 if t >= 20 else t + 12)
            if handles and selected:
                for x, y in ((l, t), (r, t), (l, b), (r, b)):
                    canvas.create_rectangle(x-4, y-4, x+4, y+4, fill='white', outline=color)
        else:
            label = start
        if end:
            canvas.create_line(*start, *end, fill=color, width=3, arrow=tk.LAST)
        for (x, y), text in [(label, str(index))] + ([(end, 'Drop')] if end else []):
            radius = 17 if text == 'Drop' else 11
            canvas.create_oval(x-radius, y-10, x+radius, y+10, fill=look.MAT, outline=color)
            canvas.create_text(x, y, text=text, fill='white', font=('TkDefaultFont', 8, 'bold'))


class LibraryMixin:
    def on_save_profile(self):
        if self.state['mode'] != 'idle' or not self.take:
            return
        name = simpledialog.askstring('Save this job', 'What do we call this job?', initialvalue=self.active_profile_name or 'New job', parent=self.root)
        if not name:
            return
        try:
            profile = self.profiles.save(name, self.take, self.model)
            self.active_profile_id = profile['id']
            self.active_profile_name = name
            if hasattr(self, '_save_ui_state'):
                self._save_ui_state()
            self._set_state(status='Saved', sub=f'Got it. I know "{name}" now.')
        except (OSError, ValueError) as exc:
            messagebox.showerror('Save this job', str(exc), parent=self.root)

    def _load_job(self, profile, parent=None):
        if self.state['mode'] != 'idle':
            return False
        try:
            atomic_json(self.take_path, profile['take'])
        except OSError as exc:
            messagebox.showerror('Load job', str(exc), parent=parent or self.root)
            return False
        self.take = copy.deepcopy(profile['take'])
        self.model = {**self.model, **profile.get('model', {})}
        self.active_profile_id, self.active_profile_name = profile['id'], profile['name']
        self._save_ui_state()
        self._set_state(status='Ready', sub=None)
        self.on_clear_lines()
        return True

    def on_library(self):
        if self.state['mode'] != 'idle':
            return
        win = tk.Toplevel(self.root)
        win.title('Jobs Loop knows')
        win.geometry(f'{px(650)}x{px(440)}')
        win.attributes('-topmost', True)
        win.transient(self.root)
        win.grab_set()
        listing = tk.Listbox(win, exportselection=False)
        listing.pack(fill='both', expand=True, padx=12, pady=12)
        info = tk.Label(win, text='', anchor='w', wraplength=px(620))
        info.pack(fill='x', padx=12)
        profiles = []

        def refresh():
            profiles[:], errors = self.profiles.list()
            listing.delete(0, 'end')
            for profile in profiles:
                done = self.time_saved.record['jobs'].get(profile['id'])
                listing.insert('end', f'  {profile["name"]}   ·   {count(len(profile["take"]["clicks"]), "step")}' + (
                    f'   ·   {count(done["runs"], "run")}, {format_duration(done["savedSeconds"], True)} saved' if done else ''))
            info.config(text=(count(len(profiles), 'job') if profiles else 'No jobs yet. Record one and save it.') +
                        (f' · {count(len(errors), "unreadable file")} left untouched' if errors else ''))

        def selected():
            selection = listing.curselection()
            return profiles[selection[0]] if selection else None

        def load():
            profile = selected()
            if profile and self._load_job(profile, win):
                win.destroy()

        def rename():
            profile = selected()
            if not profile:
                return
            name = simpledialog.askstring('Rename job', 'Name:', initialvalue=profile['name'], parent=win)
            if name:
                try:
                    self.profiles.save(name, profile['take'], profile['model'], profile['id'])
                    if self.active_profile_id == profile['id']:
                        self.active_profile_name = name
                    refresh()
                except (OSError, ValueError) as exc:
                    messagebox.showerror('Rename job', str(exc), parent=win)

        def delete():
            profile = selected()
            if profile and messagebox.askyesno('Forget this job?', f'Loop forgets “{profile["name"]}”. If it is loaded now, it stays loaded.', parent=win):
                try:
                    self.profiles.delete(profile['id'])
                    if self.active_profile_id == profile['id']:
                        self.active_profile_id = None
                        self.active_profile_name = None
                        if hasattr(self, '_save_ui_state'):
                            self._save_ui_state()
                    refresh()
                except OSError as exc:
                    messagebox.showerror('Delete job', str(exc), parent=win)

        def import_flow():
            self.on_import_flow(parent=win)
            refresh()

        def export_flow():
            profile = selected()
            if profile:
                self.on_export_flow(profile=profile, parent=win)
            else:
                info.config(text='Select a job to export')

        buttons = tk.Frame(win)
        buttons.pack(fill='x', padx=12, pady=12)
        for title, command in [('Load', load), ('Import', import_flow), ('Export', export_flow), ('Rename', rename), ('Delete', delete), ('Close', win.destroy)]:
            tk.Button(buttons, text=title, command=command).pack(side='left', padx=4)
        listing.bind('<Double-Button-1>', lambda e: load())
        win.bind('<Escape>', lambda e: win.destroy())
        look.dress(win)
        buttons.winfo_children()[0].config(bg=look.TEAL, fg=look.INK)
        refresh()

    def on_steps(self):
        if self.state['mode'] != 'idle' or not self.take:
            return
        draft = copy.deepcopy(self.take)
        undo = []
        win = tk.Toplevel(self.root)
        win.title('Waymark · Steps and areas')
        win.geometry(f'{px(740)}x{px(480)}+24+48')
        win.attributes('-topmost', True)
        win.transient(self.root)
        win.grab_set()
        modes = tk.Frame(win)
        modes.pack(fill='x', padx=12, pady=8)
        view = tk.StringVar(win, value='Selected')
        for value, label in [('Selected', 'Selected step'), ('All', 'Show all areas'), ('Marked areas', 'Marked areas'), ('Hidden', 'Hide markers')]:
            tk.Radiobutton(modes, text=label, variable=view, value=value, command=lambda: preview()).pack(side='left')
        listing = tk.Listbox(win, exportselection=False)
        listing.pack(fill='both', expand=True, padx=12)
        detail = tk.Label(win, text='', anchor='w', wraplength=px(700))
        detail.pack(fill='x', padx=12, pady=8)

        def refresh(index=0):
            listing.delete(0, 'end')
            for i, step in enumerate(draft['clicks'], 1):
                listing.insert('end', '  ' + step_summary(step, i) + f'   ·   {step["t"] / 1000:.2f}s')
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
            is_pointer = (step.get('kind') or 'click') == 'click'
            is_drag = step.get('dragEndX') is not None
            edit_btn.config(text='Edit drag' if is_drag else ('Adjust area' if area else 'Mark area'),
                            state='normal' if is_pointer else 'disabled')
            redraw_btn.config(state='normal' if area and not is_drag else 'disabled')
            remove_btn.config(state='normal' if area else 'disabled')
            undo_btn.config(state='normal' if undo else 'disabled')
            count = sum(bool(step.get('markedArea')) for step in draft['clicks'])
            hint = ('Drag the pickup or drop marker in Edit drag.' if is_drag else
                    'Use Adjust area to move the box or resize its corners.' if area else
                    'Mark a box where every point is safe to click.' if is_pointer else
                    'This action has no click area.')
            detail.config(text=f'{count} marked · {hint}')
            preview()

        def screen_items():
            index = selected()
            mode = view.get()
            if mode == 'Hidden':
                return []
            items = []
            sx, sy = self.screen_w / draft['screenW'], self.screen_h / draft['screenH']
            for i, step in enumerate(draft['clicks']):
                if (step.get('kind') or 'click') != 'click' or (mode == 'Selected' and i != index):
                    continue
                area = (step.get('markedArea') or {}).get('selection')
                if mode == 'Marked areas' and not area:
                    continue
                start = (step['x'] * sx, step['y'] * sy)
                end = (step['dragEndX'] * sx, step['dragEndY'] * sy) if step.get('dragEndX') is not None else None
                box = (area['x'] * sx, area['y'] * sy, (area['x'] + area['width']) * sx,
                       (area['y'] + area['height']) * sy) if area else None
                items.append((i + 1, start, end, box, i == index))
            return items

        def preview():
            self.overlay.review_items = screen_items()
            self.dirty_overlay = True

        def edit(action='adjust'):
            index = selected()
            if index is None:
                return
            step = draft['clicks'][index]
            if (step.get('kind') or 'click') != 'click':
                return
            sx, sy = self.screen_w / draft['screenW'], self.screen_h / draft['screenH']
            area = (step.get('markedArea') or {}).get('selection')
            is_drag = step.get('dragEndX') is not None
            if is_drag:
                action = 'drag'
            elif not area:
                action = 'draw'
            if view.get() == 'Hidden':
                view.set('Selected')
            win.grab_release()
            win.withdraw()
            self.root.withdraw()
            picker = tk.Toplevel()
            picker.overrideredirect(True)
            picker.geometry(f'{self.screen_w}x{self.screen_h}+0+0')
            picker.attributes('-topmost', True)
            picker.attributes('-alpha', 0.65)
            canvas = tk.Canvas(picker, bg=look.MAT, highlightthickness=0)
            canvas.pack(fill='both', expand=True)
            hint = {'draw': 'Drag a box around the target',
                    'adjust': 'Drag the box to move it, or drag a corner to resize',
                    'drag': 'Drag either numbered endpoint to adjust the pickup or drop'}[action]
            session = {}
            original_box = (area['x'] * sx, area['y'] * sy, (area['x'] + area['width']) * sx,
                            (area['y'] + area['height']) * sy) if area else None
            original_points = [(step['x'] * sx, step['y'] * sy)]
            if is_drag:
                original_points.append((step['dragEndX'] * sx, step['dragEndY'] * sy))

            def paint(box=original_box, points=original_points):
                canvas.delete('all')
                draw_review(canvas, [item for item in screen_items() if not item[-1]])
                draw_review(canvas, [(index + 1, points[0], points[1] if is_drag else None, box, True)], handles=True)
                canvas.create_text(20, 18, anchor='nw', fill='white',
                                   text=f'Step {index + 1} · {hint} · Esc cancels',
                                   font=look.font(16, 'bold'))

            def finish(event=None):
                picker.destroy()
                self.root.deiconify()
                win.deiconify()
                win.grab_set()
                refresh(index)

            def point(event):
                return (max(0, min(event.x, self.screen_w - 1)), max(0, min(event.y, self.screen_h - 1)))

            def begin(event):
                x, y = point(event)
                if action == 'drag':
                    nearest = min(range(2), key=lambda n: math.dist((x, y), original_points[n]))
                    if math.dist((x, y), original_points[nearest]) <= 20:
                        session['endpoint'] = nearest
                    return
                if action == 'draw':
                    session['anchor'] = (x, y)
                    return
                l, t, r, b = original_box
                corners = [(l, t), (r, t), (l, b), (r, b)]
                nearest = min(range(4), key=lambda n: math.dist((x, y), corners[n]))
                if math.dist((x, y), corners[nearest]) <= 14:
                    session['anchor'] = corners[3 - nearest]
                elif l <= x <= r and t <= y <= b:
                    session['move'] = (x, y)

            def geometry(event):
                x, y = point(event)
                if 'anchor' in session:
                    ax, ay = session['anchor']
                    return min(x, ax), min(y, ay), max(x, ax), max(y, ay)
                if 'move' in session:
                    l, t, r, b = original_box
                    ax, ay = session['move']
                    l = min(max(0, l + x - ax), self.screen_w - 1 - (r - l))
                    t = min(max(0, t + y - ay), self.screen_h - 1 - (b - t))
                    return l, t, l + r - original_box[0], t + b - original_box[1]
                return None

            def motion(event):
                if 'endpoint' in session:
                    points = original_points.copy()
                    points[session['endpoint']] = point(event)
                    paint(points=points)
                elif box := geometry(event):
                    paint(box=box)

            def release(event):
                if 'endpoint' in session:
                    x, y = point(event)
                    keys = ('x', 'y') if session['endpoint'] == 0 else ('dragEndX', 'dragEndY')
                    undo.append((index, copy.deepcopy(step)))
                    step.update({keys[0]: x / sx, keys[1]: y / sy})
                else:
                    box = geometry(event)
                    if not box:
                        return
                    l, t, r, b = box
                    if r - l < 6 or b - t < 6 or (r-l)/sx <= 2 or (b-t)/sy <= 2:
                        session.clear()
                        paint()
                        return
                    undo.append((index, copy.deepcopy(step)))
                    step['markedArea'] = {'selection': dict(x=l/sx, y=t/sy, width=(r-l)/sx, height=(b-t)/sy)}
                finish()

            paint()
            canvas.bind('<ButtonPress-1>', begin)
            canvas.bind('<B1-Motion>', motion)
            canvas.bind('<ButtonRelease-1>', release)
            picker.bind('<Escape>', finish)
            picker.protocol('WM_DELETE_WINDOW', finish)
            picker.update_idletasks()
            picker.grab_set()
            picker.focus_force()

        def remove():
            index = selected()
            if index is not None:
                undo.append((index, copy.deepcopy(draft['clicks'][index])))
                draft['clicks'][index].pop('markedArea', None)
                refresh(index)

        def revert():
            if undo:
                index, old = undo.pop()
                draft['clicks'][index] = old
                refresh(index)

        def save():
            try:
                if self.active_profile_id:
                    self.profiles.save(self.active_profile_name, draft, self.model, self.active_profile_id)
                atomic_json(self.take_path, draft)
                self.take = draft
                self._set_state(status='Saved', sub='I know where I may click now.' if self.active_profile_id else 'Areas noted. Save as keeps this job under Jobs.')
                close()
            except (OSError, ValueError) as exc:
                messagebox.showerror('Save areas', str(exc), parent=win)

        def clear_preview():
            self.overlay.review_items = []
            self.dirty_overlay = True

        def close():
            win.destroy()

        buttons = tk.Frame(win)
        buttons.pack(fill='x', padx=12, pady=12)
        edit_btn = tk.Button(buttons, command=edit)
        redraw_btn = tk.Button(buttons, text='Redraw', command=lambda: edit('draw'))
        remove_btn = tk.Button(buttons, text='Remove', command=remove)
        undo_btn = tk.Button(buttons, text='Undo', command=revert)
        for button in (edit_btn, redraw_btn, remove_btn, undo_btn,
                       tk.Button(buttons, text='Cancel', command=close),
                       tk.Button(buttons, text='Save changes', command=save)):
            button.pack(side='left', padx=3)
        listing.bind('<<ListboxSelect>>', describe)
        listing.bind('<Double-Button-1>', lambda event: edit())
        win.protocol('WM_DELETE_WINDOW', close)
        win.bind('<Escape>', lambda event: close())
        win.bind('<Destroy>', lambda event: clear_preview() if event.widget is win else None)
        look.dress(win)
        buttons.winfo_children()[-1].config(bg=look.TEAL, fg=look.INK)
        refresh()
