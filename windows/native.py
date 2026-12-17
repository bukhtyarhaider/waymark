"""Small Windows helpers. Clipboard contents remain owned by the target apps."""
import ctypes
import os
import sys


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
