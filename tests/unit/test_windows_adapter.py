"""Native sleep boundary is tested without suspending this computer."""

import sys
from unittest.mock import MagicMock, call, patch

import pytest

from atlas.os_adapter.windows import WindowsOSAdapter


@pytest.mark.parametrize("success", [True, False])
def test_sleep_checks_native_result(success: bool) -> None:
    library = MagicMock()
    library.SetSuspendState.return_value = int(success)
    api, security, constants = MagicMock(), MagicMock(), MagicMock()
    api.GetLastError.return_value = 0
    constants.TOKEN_ADJUST_PRIVILEGES, constants.TOKEN_QUERY = 32, 8
    constants.SE_PRIVILEGE_ENABLED = 2
    with (
        patch.dict(
            sys.modules, {"win32api": api, "win32security": security, "win32con": constants}
        ),
        patch("ctypes.WinDLL", return_value=library) as loader,
        patch("ctypes.windll.PowrProf.SetSuspendState", library.SetSuspendState),
    ):
        if success:
            WindowsOSAdapter().sleep()
        else:
            with pytest.raises(OSError):
                WindowsOSAdapter().sleep()
    library.SetSuspendState.assert_called_once_with(False, False, False)
    loader.assert_called_once_with("PowrProf.dll", use_last_error=True)
    security.OpenProcessToken.assert_called_once_with(api.GetCurrentProcess.return_value, 40)
    assert security.AdjustTokenPrivileges.call_count == 2
    token = security.OpenProcessToken.return_value
    assert security.AdjustTokenPrivileges.call_args_list == [
        call(token, False, [(security.LookupPrivilegeValue.return_value, 2)]),
        call(token, False, security.AdjustTokenPrivileges.return_value),
    ]
    security.OpenProcessToken.return_value.Close.assert_called_once()


def test_privilege_failure_prevents_sleep() -> None:
    library, api, security, constants = MagicMock(), MagicMock(), MagicMock(), MagicMock()
    security.AdjustTokenPrivileges.side_effect = OSError("Privilege not assigned")
    with (
        patch.dict(
            sys.modules, {"win32api": api, "win32security": security, "win32con": constants}
        ),
        patch("ctypes.WinDLL", return_value=library),
        patch("ctypes.windll.PowrProf.SetSuspendState", library.SetSuspendState),
        pytest.raises(OSError),
    ):
        WindowsOSAdapter().sleep()
    assert not library.SetSuspendState.called
    security.OpenProcessToken.return_value.Close.assert_called_once()
