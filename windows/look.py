"""Loop's place on Windows: a teal desk mat at night. Colours, type, pictures and rounded controls for Tk."""
import ctypes
import sys
import tkinter as tk

try:
    from family import ASSETS
except ImportError:
    from windows.family import ASSETS

MAT, CARD, UP, LINE = '#0d1819', '#142325', '#1d3134', '#2b4447'
TEXT, SOFT, MUTE, TEAL, INK = '#f2f0eb', '#c3d0d0', '#9cb0b1', '#39c6c2', '#04201f'
GLOW, HOME, HOME_INK, REC, REC_INK, WARN, WARN_INK = '#b9f3ff', '#ff8160', '#2b0c00', '#ff6a5c', '#2b0500', '#f3bd57', '#2b1a00'
PAPER, PAPER_INK = '#ece5d6', '#2a211a'
DEEP_TEAL, DEEP_RED, SLATE = '#0c8f8c', '#e0483a', '#5b7f81'  # drawn over other apps, readable on white

_scale = 1.0
_families = {}
_images = {}


def px(value):
    return round(value * _scale)


def setup(root):
    """Read the display scale and load the dotted display face for this process only."""
    global _scale
    from tkinter import font as tkfont
    # The desk is the tallest window, so its 640 units plus title and task bar must fit the screen.
    _scale = max(1.0, min(root.winfo_fpixels('1i') / 96, (root.winfo_screenheight() - 90) / 640))
    if sys.platform == 'win32':
        try:
            ctypes.windll.gdi32.AddFontResourceExW(str(ASSETS / 'fonts' / 'Doto-ExtraBold.ttf'), 0x10, 0)  # FR_PRIVATE
        except Exception:
            pass
    have = set(tkfont.families(root))
    for key, choices in dict(dots=('Doto Black ExtraBold', 'Doto Black', 'Doto', 'Consolas', 'Menlo'), text=('Segoe UI', 'Helvetica Neue'),
                             bold=('Segoe UI Semibold', 'Helvetica Neue'), hand=('Segoe Print', 'Noteworthy', 'Segoe UI'),
                             icon=('Segoe Fluent Icons', 'Segoe MDL2 Assets')).items():
        _families[key] = next((name for name in choices if name in have), 'TkDefaultFont')


def font(size, kind='text'):
    family = _families.get(kind, 'TkDefaultFont')
    heavy = kind == 'bold' and family != 'Segoe UI Semibold' or kind == 'dots' and not family.startswith('Doto')
    return (family, -px(size), 'bold') if heavy else (family, -px(size))


def mix(color, other, amount):
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (color, other))
    return '#%02x%02x%02x' % tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def _keep(key, make):
    if key not in _images:
        from PIL import ImageTk
        _images[key] = ImageTk.PhotoImage(make())
    return _images[key]


def picture(name, size, locked=False, cut=None, turn=0):
    """A picture from assets, already in screen pixels. `cut` hardens its edge for colour-keyed windows, `turn` tilts it."""
    size = px(size)

    def make():
        from PIL import Image, ImageEnhance
        image = Image.open(ASSETS / (name + '.png')).convert('RGBA').resize((size, size), Image.LANCZOS)
        if turn:
            image = image.rotate(turn, Image.BICUBIC)
        if locked:
            alpha = image.getchannel('A').point(lambda v: v * 38 // 100)
            image = ImageEnhance.Brightness(ImageEnhance.Color(image).enhance(0)).enhance(0.88)
            image.putalpha(alpha)
        if cut:
            mask = image.getchannel('A').point(lambda v: 255 if v > 150 else 0)
            image = Image.alpha_composite(Image.new('RGBA', image.size, cut), image)
            image.putalpha(mask)
        return image
    return _keep((name, size, locked, cut, turn), make)


def rounded(width, height, radius, fill, outline=None, line=1, square='', hard=False):
    """A smooth rounded box in screen pixels. `square` names corners that stay sharp: tl, tr, br, bl."""
    def make():
        from PIL import Image, ImageDraw
        k = 4
        image = Image.new('RGBA', (width * k, height * k), (0, 0, 0, 0))
        corners = tuple(name not in square for name in ('tl', 'tr', 'br', 'bl'))
        ImageDraw.Draw(image).rounded_rectangle((0, 0, width * k - 1, height * k - 1), min(radius, height / 2) * k, fill=fill,
                                                outline=outline, width=line * k if outline else 0, corners=corners)
        image = image.resize((width, height), Image.LANCZOS)
        if hard:
            image.putalpha(image.getchannel('A').point(lambda v: 255 if v > 127 else 0))
        return image
    return _keep(('box', width, height, radius, fill, outline, line, square, hard), make)


def mat(width, height, border=False):
    def make():
        from PIL import Image, ImageDraw
        image = Image.new('RGB', (width, height), MAT)
        draw = ImageDraw.Draw(image)
        dot, step = mix(MAT, TEAL, 0.17), px(18)
        for x in range(step // 2, width, step):
            for y in range(step // 2, height, step):
                draw.rectangle((x, y, x + px(1) - 1, y + px(1) - 1), fill=dot)
        if border:
            draw.rectangle((0, 0, width - 1, height - 1), outline=LINE)
        return image
    return _keep(('mat', width, height, border), make)


def pill(parent, text, command, width, height=28, fill=UP, ink=TEXT, behind=MAT, size=12, focus=False, quiet=False):
    """A round button. `restyle(button, ...)` changes it; `button.enabled` greys it out and blocks clicks."""
    b = tk.Canvas(parent, width=px(width), height=px(height), bg=behind, highlightthickness=0, bd=0,
                  cursor='hand2', takefocus=1 if focus else 0)
    b.words, b.fill, b.ink, b.behind, b.enabled, b.over, b.command = text, fill, ink, behind, True, False, command
    b.face = font(size, 'text' if quiet else 'bold')

    def paint(_event=None):
        fill_now, ink_now = b.fill, b.ink
        if not b.enabled:
            fill_now, ink_now = mix(b.fill, b.behind, 0.6), mix(b.ink, b.behind, 0.65)
        elif b.over:
            fill_now = UP if b.fill == b.behind else mix(b.fill, '#ffffff', 0.13)
        b.delete('all')
        w, h = px(width), px(height)
        ring = TEXT if focus and b.focus_displayof() is b else None
        b.create_image(0, 0, anchor='nw', image=rounded(w, h, h / 2, fill_now, ring, 2))
        b.create_text(w / 2, h / 2, text=b.words, fill=ink_now, font=b.face, width=0)
    b.paint = paint

    def hover(on):
        b.over = on
        paint()

    def click(event):
        if b.enabled and 0 <= event.x < b.winfo_width() and 0 <= event.y < b.winfo_height():
            b.command()
    b.bind('<Enter>', lambda _e: hover(True))
    b.bind('<Leave>', lambda _e: hover(False))
    b.bind('<ButtonRelease-1>', click)
    if focus:
        b.bind('<FocusIn>', paint)
        b.bind('<FocusOut>', paint)
        for key in ('<Return>', '<space>'):
            b.bind(key, lambda _e: b.command() if b.enabled else None)
    paint()
    return b


def restyle(b, text=None, fill=None, ink=None, enabled=None):
    new = (b.words if text is None else text, b.fill if fill is None else fill, b.ink if ink is None else ink,
           b.enabled if enabled is None else enabled)
    if new != (b.words, b.fill, b.ink, b.enabled):
        b.words, b.fill, b.ink, b.enabled = new
        b.config(cursor='hand2' if b.enabled else 'arrow')
        b.paint()


def fit(text, size, width, kind='text'):
    """Shorten a text with an ellipsis so that it stays on one line."""
    from tkinter import font as tkfont
    face, limit = tkfont.Font(font=font(size, kind)), px(width)
    if face.measure(text) <= limit:
        return text
    while text and face.measure(text + '…') > limit:
        text = text[:-1]
    return text.rstrip() + '…'


def frame_window(win, corners=False):
    """Dark title bar, and round corners for the borderless card on Windows 11."""
    if sys.platform != 'win32':
        return
    try:
        win.update_idletasks()
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes, user32.GetParent.restype = [ctypes.c_void_p], ctypes.c_void_p
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        for attribute, value in ((20, 1),) + (((33, 2),) if corners else ()):
            setting = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attribute, ctypes.byref(setting), 4)
    except Exception:
        pass


def click_through(win):
    """A window that never takes a click or the focus."""
    win.update_idletasks()
    user32 = ctypes.windll.user32
    user32.GetParent.argtypes, user32.GetParent.restype = [ctypes.c_void_p], ctypes.c_void_p
    user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
    # WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000)


def wants_motion():
    """False when Windows is set to show no animations."""
    if sys.platform != 'win32':
        return True
    value = ctypes.c_int(1)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)
    except Exception:
        pass
    return bool(value.value)


def dress(widget):
    """Give the plain Tk controls of a window Loop's colours."""
    kind = widget.winfo_class()
    if kind in ('Toplevel', 'Frame'):
        widget.config(bg=MAT)
    elif kind == 'Label':
        widget.config(bg=MAT, fg=SOFT, font=font(12))
    elif kind == 'Listbox':
        widget.config(bg=CARD, fg=TEXT, font=font(13), selectbackground=TEAL, selectforeground=INK, relief='flat', bd=0,
                      highlightthickness=1, highlightbackground=LINE, highlightcolor=TEAL, activestyle='none')
    elif kind in ('Radiobutton', 'Checkbutton'):
        widget.config(bg=MAT, fg=SOFT, selectcolor=UP, activebackground=MAT, activeforeground=TEXT, font=font(12))
    elif kind == 'Button':
        widget.config(bg=UP, fg=TEXT, activebackground=TEAL, activeforeground=INK, disabledforeground=SLATE, relief='flat', bd=0,
                      padx=px(11), pady=px(5), font=font(12, 'bold'), cursor='hand2')
    for child in widget.winfo_children():
        dress(child)
    if kind == 'Toplevel':
        frame_window(widget)
