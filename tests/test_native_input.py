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
        with patch.object(native, '_input_library', user32):
            native._send_mouse(0x8001, 100, 200)
            native._send_mouse(0x0800, data=-120)
        self.assertEqual(observed[0], (1, ctypes.sizeof(native._Input), 0, 0x8001, 0, native.WAYMARK_INPUT_TAG))
        self.assertEqual(observed[1][4], 0xFFFFFF88)

    def test_sender_does_not_mutate_keyboard_library_prototype(self):
        shared = types.SimpleNamespace(SendInput=Mock())
        shared.SendInput.argtypes = ['keyboard INPUT']
        private = types.SimpleNamespace(SendInput=Mock(return_value=1))
        with patch.object(native, '_input_library', None), \
                patch.object(native.ctypes, 'windll', types.SimpleNamespace(user32=shared), create=True), \
                patch.object(native.ctypes, 'WinDLL', return_value=private, create=True) as dll:
            native._send_mouse(1)
        dll.assert_called_once_with('user32', use_last_error=True)
        self.assertEqual(shared.SendInput.argtypes, ['keyboard INPUT'])
        private.SendInput.assert_called_once()

    def test_rejected_input_is_reported(self):
        user32 = types.SimpleNamespace(SendInput=Mock(return_value=0))
        with patch.object(native, '_input_library', user32):
            with self.assertRaisesRegex(RuntimeError, 'did not accept'):
                native._send_mouse(1)
