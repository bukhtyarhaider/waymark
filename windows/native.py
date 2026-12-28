"""Small Windows helpers. Clipboard contents remain owned by the target apps."""
import ctypes
import os
import sys
import time


def clipboard_sequence():
    return ctypes.windll.user32.GetClipboardSequenceNumber() if sys.platform == 'win32' else 0


def foreground_window():
    if sys.platform != 'win32':
        return 0
    fn = ctypes.windll.user32.GetForegroundWindow
    fn.restype = ctypes.c_void_p
    return fn()


def is_own_window(hwnd):
    if not hwnd or sys.platform != 'win32':
        return False
    pid = ctypes.c_ulong()
    fn = ctypes.windll.user32.GetWindowThreadProcessId
    fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    fn(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


def activate(hwnd):
    if hwnd and sys.platform == 'win32':
        fn = ctypes.windll.user32.SetForegroundWindow
        fn.argtypes = [ctypes.c_void_p]
        if not fn(hwnd):
            raise RuntimeError('Could not restore target window; focus it and try again')


# Tag our own SendInput events so playback monitoring can distinguish them from
# external input. This does not suppress input or alter Windows security flags.
WAYMARK_INPUT_TAG = 0x574D4152


class _MouseInput(ctypes.Structure):
    _fields_ = [('dx', ctypes.c_int32), ('dy', ctypes.c_int32), ('mouseData', ctypes.c_uint32),
                ('dwFlags', ctypes.c_uint32), ('time', ctypes.c_uint32), ('dwExtraInfo', ctypes.c_size_t)]


class _KeyboardInput(ctypes.Structure):
    _fields_ = [('wVk', ctypes.c_uint16), ('wScan', ctypes.c_uint16), ('dwFlags', ctypes.c_uint32),
                ('time', ctypes.c_uint32), ('dwExtraInfo', ctypes.c_size_t)]


class _HardwareInput(ctypes.Structure):
    _fields_ = [('uMsg', ctypes.c_uint32), ('wParamL', ctypes.c_uint16), ('wParamH', ctypes.c_uint16)]


class _InputUnion(ctypes.Union):
    _fields_ = [('mi', _MouseInput), ('ki', _KeyboardInput), ('hi', _HardwareInput)]


class _Input(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint32), ('data', _InputUnion)]


_input_library = None


def _send_mouse(flags, x=0, y=0, data=0, tag=WAYMARK_INPUT_TAG):
    event = _Input(0, _InputUnion(mi=_MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, tag)))
    # ctypes.windll caches shared function objects. Mutating its SendInput
    # prototype would break pynput's keyboard INPUT type in this same process.
    global _input_library
    if _input_library is None:
        _input_library = ctypes.WinDLL('user32', use_last_error=True)
    send = _input_library.SendInput
    send.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Input), ctypes.c_int]
    send.restype = ctypes.c_uint32
    if send(1, ctypes.byref(event), ctypes.sizeof(_Input)) != 1:
        raise RuntimeError('Windows did not accept pointer input; check the target app permissions')


def post_pointer(point, tag=WAYMARK_INPUT_TAG):
    if sys.platform != 'win32':
        return False
    metrics = ctypes.windll.user32.GetSystemMetrics
    left, top, width, height = (metrics(i) for i in (76, 77, 78, 79))
    x = round((point[0] - left) * 65535 / max(1, width - 1))
    y = round((point[1] - top) * 65535 / max(1, height - 1))
    _send_mouse(0x0001 | 0x8000 | 0x4000, max(0, min(65535, x)), max(0, min(65535, y)), tag=tag)
    return True


def post_button(name, pressed):
    if sys.platform != 'win32':
        return False
    flags = {'left': (0x0002, 0x0004), 'right': (0x0008, 0x0010), 'middle': (0x0020, 0x0040)}
    _send_mouse(flags[name][0 if pressed else 1])
    return True


def post_scroll(dx, dy):
    if sys.platform != 'win32':
        return False
    if dy:
        _send_mouse(0x0800, data=round(dy * 120))
    if dx:
        _send_mouse(0x1000, data=round(dx * 120))
    return True


def display_scale():
    if sys.platform == 'win32':
        try:
            return ctypes.windll.user32.GetDpiForSystem() / 96
        except AttributeError:
            pass
    return 1.0


def _send_keys(events):
    """events: (virtual key, scan code or UTF-16 unit, flags)"""
    global _input_library
    if _input_library is None:
        _input_library = ctypes.WinDLL('user32', use_last_error=True)
    batch = (_Input * len(events))(*(_Input(1, _InputUnion(ki=_KeyboardInput(key, scan, flags, 0, WAYMARK_INPUT_TAG)))
                                     for key, scan, flags in events))
    send = _input_library.SendInput
    send.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Input), ctypes.c_int]
    send.restype = ctypes.c_uint32
    if send(len(events), batch, ctypes.sizeof(_Input)) != len(events):
        raise RuntimeError('Windows did not accept the keys')


def send_key(scan, pressed, extended=False):
    """One physical key by its place on the keyboard."""
    _send_keys([(0, scan, 0x0008 | (0 if pressed else 0x0002) | (0x0001 if extended else 0))])


def type_text(text):
    """Types any script without touching the clipboard."""
    data = text.encode('utf-16-le')
    units = [int.from_bytes(data[i:i + 2], 'little') for i in range(0, len(data), 2)]
    for start in range(0, len(units), 16):
        _send_keys([(0, unit, 0x0004 | up) for unit in units[start:start + 16] for up in (0, 0x0002)])
        time.sleep(0.008)
