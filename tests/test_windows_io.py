import ctypes
import sys

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Windows API")
def test_input_struct_matches_windows_abi():
    from yeddin.infrastructure.win_input import INPUT

    assert ctypes.sizeof(INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows API")
def test_started_with_python_it_still_has_its_own_name():
    import winreg

    from yeddin.core.session import name_on_windows
    from yeddin.ui.app import ICON

    name_on_windows(ICON)
    given = ctypes.c_wchar_p()
    assert ctypes.WinDLL("shell32").GetCurrentProcessExplicitAppUserModelID(ctypes.byref(given)) == 0
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{given.value}") as key:
        assert winreg.QueryValueEx(key, "DisplayName")[0] == "Yeddin"
        assert winreg.QueryValueEx(key, "IconUri")[0] == str(ICON)
