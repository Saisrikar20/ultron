"""Lightweight Windows game controller detector (XInput + winmm) that triggers an action on connect."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
import time
from typing import Any, Callable


class _XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class _XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", _XINPUT_GAMEPAD)]


class _JOYINFOEX(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("dwXpos", wintypes.DWORD),
        ("dwYpos", wintypes.DWORD),
        ("dwZpos", wintypes.DWORD),
        ("dwRpos", wintypes.DWORD),
        ("dwUpos", wintypes.DWORD),
        ("dwVpos", wintypes.DWORD),
        ("dwButtons", wintypes.DWORD),
        ("dwButtonNumber", wintypes.DWORD),
        ("dwPOV", wintypes.DWORD),
        ("dwReserved1", wintypes.DWORD),
        ("dwReserved2", wintypes.DWORD),
    ]


_XINPUT_DLL = None
for _dll_name in ("XInput1_4.dll", "XInput9_1_0.dll", "xinput1_3.dll"):
    try:
        _XINPUT_DLL = ctypes.WinDLL(_dll_name)
        break
    except OSError:
        continue


def get_connected_controllers() -> list[dict[str, Any]]:
    """Detect currently connected XInput or DirectInput/winmm game controllers."""
    found: list[dict[str, Any]] = []
    if _XINPUT_DLL is not None:
        for slot in range(4):
            state = _XINPUT_STATE()
            if _XINPUT_DLL.XInputGetState(slot, ctypes.byref(state)) == 0:
                found.append({"backend": "xinput", "slot": slot, "name": f"XInput Controller #{slot + 1}"})

    if not found:
        winmm = ctypes.windll.winmm
        num = min(int(winmm.joyGetNumDevs()), 16)
        for slot in range(num):
            info = _JOYINFOEX()
            info.dwSize = ctypes.sizeof(_JOYINFOEX)
            info.dwFlags = 0xFF
            if winmm.joyGetPosEx(slot, ctypes.byref(info)) == 0:
                found.append({"backend": "winmm", "slot": slot, "name": f"Game Controller #{slot + 1}"})
    return found


def start_controller_watcher(
    on_connect: Callable[[list[dict[str, Any]]], None],
    poll_interval: float = 1.5,
    trigger_on_initial: bool = True,
    cooldown_sec: float = 10.0,
) -> threading.Event:
    """Poll in the background and invoke on_connect once whenever a controller becomes connected."""
    stop_event = threading.Event()

    def _loop() -> None:
        was_connected = False if trigger_on_initial else bool(get_connected_controllers())
        miss_streak = 0
        last_trigger = 0.0
        while not stop_event.wait(poll_interval):
            try:
                ctrls = get_connected_controllers()
                if ctrls:
                    miss_streak = 0
                    if not was_connected and (time.time() - last_trigger) >= cooldown_sec:
                        was_connected = True
                        last_trigger = time.time()
                        threading.Thread(target=on_connect, args=(ctrls,), daemon=True).start()
                    else:
                        was_connected = True
                else:
                    if was_connected:
                        miss_streak += 1
                        if miss_streak >= 2:
                            was_connected = False
                            miss_streak = 0
            except Exception:
                continue

    threading.Thread(target=_loop, daemon=True, name="ultron-controller-watcher").start()
    return stop_event
