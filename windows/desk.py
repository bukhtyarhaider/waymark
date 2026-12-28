"""Loop's desk on Windows: the time sheet, the family wall, and the first meeting."""
import tkinter as tk
from tkinter import messagebox

import family
import look
from look import px, font, picture, rounded
from time_saved import MILESTONES, estimate_run_human_seconds, format_duration

WIDTH, HEIGHT = 700, 640


def _bar(c, x, y, width, share, tag):
    c.create_image(px(x), px(y), anchor='nw', image=rounded(px(width), px(5), px(5) / 2, look.UP), tags=tag)
    if share > 0:
        c.create_image(px(x), px(y), anchor='nw', image=rounded(max(px(5), px(width * share)), px(5), px(5) / 2, look.TEAL), tags=tag)


class DeskMixin:
    def _job_names(self):
        return {p['id']: p['name'] for p in self.profiles.list()[0]}

    def on_time_saved(self):
        self._open_desk('sheet')

    def on_family_wall(self):
        self._open_desk('wall')

    def _open_desk(self, page):
        if self.state['mode'] != 'idle':
            return
        win = tk.Toplevel(self.root)
        win.title("Loop's desk")
        win.resizable(False, False)
        win.attributes('-topmost', True)
        win.transient(self.root)
        c = tk.Canvas(win, width=px(WIDTH), height=px(HEIGHT), bg=look.MAT, highlightthickness=0)
        c.pack()
        c.create_image(0, 0, anchor='nw', image=look.mat(px(WIDTH), px(HEIGHT)))
        view = dict(page=page, card=None)
        names = self._job_names()
        extras = []

        def text(x, y, words, size=12.5, ink=look.TEXT, kind='text', anchor='nw', width=0, **more):
            return c.create_text(px(x), px(y), text=words, fill=ink, font=font(size, kind), anchor=anchor, width=px(width),
                                 tags=('page',) + tuple(more.get('tags', ())))

        def box(x, y, w, h, fill=look.CARD, outline=look.LINE, radius=16, line=1, tags=()):
            c.create_image(px(x), px(y), anchor='nw', tags=('page',) + tuple(tags),
                           image=rounded(px(w), px(h), px(radius), fill, outline, px(line)))

        def put(widget, x, y, anchor='nw'):
            extras.append(widget)
            c.create_window(px(x), px(y), window=widget, anchor=anchor, tags='page')

        def button(words, command, width, x, y, anchor='nw', **style):
            put(look.pill(c, words, command, width, focus=True, **style), x, y, anchor)

        def draw():
            c.delete('page')
            while extras:
                extras.pop().destroy()
            record = self.time_saved.record
            new = len(family.unread(record))
            wall = view['page'] == 'wall'
            button('Time sheet', lambda: go('sheet'), 92, 18, 16, fill=look.CARD if wall else look.TEAL, ink=look.MUTE if wall else look.INK)
            button(f'Family wall · {new} new' if new else 'Family wall', lambda: go('wall'), 140 if new else 98, 118, 16,
                   fill=look.HOME if wall else look.CARD, ink=look.HOME_INK if wall else look.MUTE)
            button('Close', win.destroy, 64, WIDTH - 18, 16, 'ne')
            (draw_wall if wall else draw_sheet)(record)

        def go(page):
            view['page'] = page
            if page == 'wall':
                read(view['card'] or first_card())
            else:
                draw()

        def rows(x, y, title, empty, items):
            box(x, y, 327, 156)
            text(x + 12, y + 10, title, 13, kind='bold')
            if not items:
                text(x + 12, y + 34, empty, 12, look.MUTE, width=300)
                return
            step = 24
            inner = tk.Canvas(c, width=px(311), height=px(115), bg=look.CARD, highlightthickness=0,
                              scrollregion=(0, 0, px(311), px(step * len(items))), yscrollincrement=px(step))
            for n, (name, runs, saved) in enumerate(items):
                middle = px(n * step + step / 2)
                inner.create_text(px(4), middle, anchor='w', text=look.fit(name, 12.5, 170), fill=look.TEXT, font=font(12.5))
                inner.create_text(px(236), middle, anchor='e', text=runs, fill=look.MUTE, font=font(11.5))
                inner.create_text(px(304), middle, anchor='e', text=saved, fill=look.TEAL, font=font(12.5, 'bold'))
            if step * len(items) > 115:
                inner.bind('<MouseWheel>', lambda e: inner.yview_scroll(-1 if e.delta > 0 else 1, 'units'))
            put(inner, x + 8, y + 34)

        def draw_sheet(record):
            saved, worked = record['totalSavedSeconds'], record['totalWorkSeconds']
            periods = [('Today', self.time_saved.summary(1)), ('Last 7 days', self.time_saved.summary(7)),
                       ('Last 30 days', self.time_saved.summary(30)), ('Since I moved out', self.time_saved.summary())]
            box(18, 56, 664, 130, radius=22)
            c.create_image(px(28), px(48), anchor='nw', image=picture('loop/cheer' if periods[0][1]['runs'] else 'loop/calm', 146), tags='page')
            text(190, 74, 'I saved you', ink=look.MUTE)
            text(188, 92, format_duration(saved), 46, look.TEAL, 'dots')
            text(190, 150, f'It took me {format_duration(worked)}, {saved / worked:.1f}× your pace. '
                 f'{family.count(record["totalRuns"], "run")}, {family.count(record["totalSteps"], "step")}.'
                 if worked >= 0.5 and saved > 0 else "Give me a job and I'll start the clock.", ink=look.MUTE)
            for n, (title, part) in enumerate(periods):
                x = 18 + n * 168.5
                box(x, 198, 158.5, 80)
                text(x + 12, 207, title, 11.5, look.MUTE)
                text(x + 12, 224, format_duration(part['savedSeconds'], True), 18, kind='bold')
                text(x + 12, 252, family.count(part['runs'], 'run'), 11.5, look.MUTE)
            if self.take and self.take.get('clicks'):
                one, all_ = (format_duration(estimate_run_human_seconds(self.take['clicks'], n)) for n in (1, self.repeat_count))
                hint = f'The loaded job takes about {one} by hand, so {family.count(self.repeat_count, "round")} save about {all_}.'
            else:
                hint = 'Load a job and I tell you here what it saves.'
            text(18, 290, hint, 12, look.SOFT)
            for n, item in enumerate(self.time_saved.milestone_progress()):
                x, m = 18 + n * 225, item['milestone']
                box(x, 318, 214, 82)
                text(x + 12, 328, m.title, 12.5, kind='bold')
                _bar(c, x + 12, 352, 190, item['progress'], 'page')
                text(x + 12, 370, look.fit(m.subtitle, 11.5, 190) if item['isUnlocked'] else
                     format_duration(item['remainingSeconds'], True) + ' to go', 11.5, look.MUTE)
                if item['isUnlocked']:
                    link = text(x + 202, 329, 'Replay', 11.5, look.TEAL, anchor='ne')
                    c.tag_bind(link, '<ButtonRelease-1>', lambda _e, m=m: self._trigger_celebration(m, force_overlay=True))
            jobs = [(name, family.count(s['runs'], 'run'), format_duration(s['savedSeconds'], True)) for name, s in family.top_jobs(record, names)]
            shifts = [(s['profileName'], family.count(s['reps'], 'run') if s['reps'] else family.count(s['steps'], 'step'),
                       '+' + format_duration(s['savedSeconds'], True)) for s in record['sessions']]
            rows(18, 412, 'Jobs I know best', "Save a job and run it. I'll keep count of what each one saves you.", jobs)
            rows(355, 412, 'Latest shifts', "No shifts yet. Test runs don't count.", shifts)
            for x, label, key, save in ((14, 'Voice and chime', 'celebrationVoice', self.time_saved.set_celebration_voice),
                                        (150, 'Confetti', 'celebrationOverlay', self.time_saved.set_celebration_overlay)):
                on = tk.BooleanVar(win, value=record.get(key, True))
                check = tk.Checkbutton(c, text=label, variable=on, command=lambda on=on, save=save: save(on.get()))
                check.on = on
                look.dress(check)
                put(check, x, 588)
            button('Preview celebration', preview, 144, 590, 588, 'ne')
            button('Reset…', reset, 82, 682, 588, 'ne', ink=look.REC)

        def preview():
            done = [i['milestone'] for i in self.time_saved.milestone_progress() if i['isUnlocked']]
            self._trigger_celebration(done[-1] if done else MILESTONES[0], force_overlay=True)

        def reset():
            if messagebox.askyesno('Start the time sheet over?', 'This clears the saved time, shifts, milestones and postcards on this PC. '
                                   'Your jobs stay.', parent=win):
                self.time_saved.reset()
                view['card'] = None
                draw()

        def first_card():
            record = self.time_saved.record
            arrived = family.unread(record) or [b for b in family.CREW if b['id'] in record['postcards']] or family.CREW
            return arrived[0]['id'] if arrived else None

        def read(key):
            view['card'] = key
            self.time_saved.mark_postcard_read(key)
            draw()

        def draw_wall(record):
            text(18, 58, 'My brothers at Zoop & Co. write when I get something done.', ink=look.SOFT)
            text(682, 52, f'{len(record["postcards"])} of {len(family.CREW)}', 20, look.HOME, 'dots', 'ne')
            new = {b['id'] for b in family.unread(record)}
            for n, brother in enumerate(family.CREW):
                x, y, tag = 18 + n % 5 * 134.8, 86 + n // 5 * 126, 'b-' + brother['id']
                here, chosen = brother['id'] in record['postcards'], brother['id'] == view['card']
                box(x, y, 124.8, 117, look.mix(look.CARD, brother['color'], 0.13) if here else look.CARD,
                    brother['color'] if chosen else look.LINE, 14, 2 if chosen else 1, (tag,))
                c.create_image(px(x + 62.4), px(y + 43), image=picture('crew/' + brother['id'], 72, locked=not here), tags=('page', tag))
                text(x + 62.4, y + 80, brother['name'], 12, look.TEXT if here else look.MUTE, 'bold', 'n', tags=(tag,))
                text(x + 62.4, y + 96, brother['role'] if here else family.condition(brother), 11, look.MUTE, anchor='n', tags=(tag,))
                if brother['id'] in new:
                    c.create_image(px(x + 108), px(y + 9), anchor='nw', image=rounded(px(8), px(8), px(4), look.HOME), tags='page')
                c.tag_bind(tag, '<ButtonRelease-1>', lambda _e, key=brother['id']: read(key))
            brother = next((b for b in family.CREW if b['id'] == view['card']), None)
            if brother:
                day = record['postcards'].get(brother['id'])
                box(18, 466, 664, 112, look.PAPER if day else look.CARD, None if day else look.LINE, 8)
                if day:
                    c.create_text(px(36), px(522), anchor='w', text=brother['postcard'], fill=look.PAPER_INK, font=font(16, 'hand'),
                                  width=px(486), tags='page')
                    c.create_line(px(540), px(480), px(540), px(564), fill=look.mix(look.PAPER, look.PAPER_INK, .2), tags='page')
                    c.create_image(px(609), px(500), image=picture('crew/' + brother['id'], 58), tags='page')
                    text(609, 532, brother['name'], 12, look.PAPER_INK, 'bold', 'n')
                    text(609, 550, f'{family.condition(brother)} · {family.day(day)}', 11, look.mix(look.PAPER_INK, look.PAPER, .2), anchor='n')
                else:
                    text(36, 500, f'Nothing from {brother["name"]} yet.', 14, kind='bold')
                    text(36, 524, f'The card comes at {family.condition(brother)}. {int(family.progress(brother, record) * 100)}% of the way.', ink=look.MUTE)
            text(18, 596, "Write home puts this week's report on your clipboard.", 12, look.MUTE)
            button('Write home', write_home, 100, 682, 590, 'ne', fill=look.HOME, ink=look.HOME_INK)

        def write_home():
            win.clipboard_clear()
            win.clipboard_append(family.letter(self.time_saved.record, self.time_saved.summary(7), names))
            look.restyle(extras[-1], text='Copied')

        go(page)
        win.bind('<Escape>', lambda _e: win.destroy())
        look.frame_window(win)
        win.grab_set()
        return win

    def on_welcome(self):
        """The first meeting: who Loop is, and what he needs."""
        if self.state['mode'] != 'idle':
            return
        win = tk.Toplevel(self.root)
        win.title('Meet Loop')
        win.resizable(False, False)
        win.attributes('-topmost', True)
        c = tk.Canvas(win, width=px(700), height=px(476), bg=look.MAT, highlightthickness=0)
        c.pack()
        c.create_image(0, 0, anchor='nw', image=look.mat(px(700), px(476)))
        c.create_image(px(136), px(190), image=picture('loop/calm', 250))
        for n, brother in enumerate(family.CREW[:7]):
            c.create_image(px(49 + n * 29), px(400), image=picture('crew/' + brother['id'], 38))
        c.create_text(px(136), px(434), text='The others, back at Zoop & Co.', fill=look.MUTE, font=font(11.5))
        c.create_text(px(268), px(20), anchor='nw', text="Hi, I'm Loop.", fill=look.TEAL, font=font(34, 'dots'))
        y = 72
        for part in family.LOOP['story']:
            item = c.create_text(px(268), px(y), anchor='nw', text=part, width=px(408), fill=look.SOFT, font=font(13))
            y = c.bbox(item)[3] / px(100) * 100 + 9
        steps = [('Know what I write down', 'While recording I note clicks and every key you press. So no passwords, please.'),
                 ('Show me once', 'Press Record, do the job the way you always do, press Done.'),
                 ('Go do something better', 'Press Start. I repeat it, count the time you got back, and pause the moment you take the mouse.')]
        top, y, items = y + 4, y + 16, []
        for title, words in steps:
            items.append(c.create_text(px(284), px(y), anchor='nw', text=title, fill=look.TEXT, font=font(13, 'bold')))
            items.append(c.create_text(px(284), px(y + 18), anchor='nw', text=words, width=px(376), fill=look.MUTE, font=font(12)))
            y = c.bbox(items[-1])[3] / px(100) * 100 + 10
        c.tag_lower(c.create_image(px(268), px(top), anchor='nw', image=rounded(px(408), px(y - top + 2), px(16), look.CARD, look.LINE)), items[0])
        c.create_text(px(268), px(y + 32), anchor='w', text='Everything stays on this PC.', fill=look.MUTE, font=font(11.5))
        go = look.pill(c, "Let's work", win.destroy, 96, 32, look.TEAL, look.INK, focus=True)
        c.create_window(px(676), px(y + 32), anchor='e', window=go)
        c.config(height=px(max(456, y + 62)))
        win.bind('<Escape>', lambda _e: win.destroy())
        look.frame_window(win)
        go.focus_set()
        self.met_loop = True
        self._save_ui_state()
        return win
