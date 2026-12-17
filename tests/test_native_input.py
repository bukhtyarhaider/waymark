import ctypes
import types
import unittest
from unittest.mock import Mock, patch
from windows import native


class NativeInput(unittest.TestCase):
    def test_mouse_input_abi_and_tag_are_preserved(self):
        self.assertEqual(ctypes.sizeof(native._Input), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        observed = []
        def send(count, pointer, size):
            event = ctypes.cast(pointer, ctypes.POINTER(native._Input)).contents
            observed.append((count, size, event.type, event.data.mi.dwFlags, event.data.mi.mouseData, event.data.mi.dwExtraInfo))
            return 1
        user32 = types.SimpleNamespace(SendInput=Mock(side_effect=send))
        with patch.object(native.ctypes, 'windll', types.SimpleNamespace(user32=user32), create=True):
            native._send_mouse(0x8001, 100, 200)
            native._send_mouse(0x0800, data=-120)
        self.assertEqual(observed[0], (1, ctypes.sizeof(native._Input), 0, 0x8001, 0, native.WAYMARK_INPUT_TAG))
        self.assertEqual(observed[1][4], 0xFFFFFF88)

    def test_rejected_input_is_reported(self):
        user32 = types.SimpleNamespace(SendInput=Mock(return_value=0))
        with patch.object(native.ctypes, 'windll', types.SimpleNamespace(user32=user32), create=True):
            with self.assertRaisesRegex(RuntimeError, 'did not accept'):
                native._send_mouse(1)
