"""Global Hotkey Manager for controlling playback while inside Roblox.

Only listens for the configured application hotkeys (never records or logs
general user keyboard activity).
"""

from __future__ import annotations

import logging
from typing import Callable, Dict, Optional

from pynput import keyboard

logger = logging.getLogger("RobloxAutoPiano.HotkeyManager")

DEFAULT_HOTKEYS: Dict[str, str] = {
    "play": "<f4>",
    "pause_resume": "<f5>",
    "stop": "<f6>",
    "restart": "<f7>",
    "emergency_stop": "<f8>",
    "speed_up": "<f9>",
    "speed_down": "<f10>",
}


def normalize_hotkey_str(key_str: str) -> str:
    """Convert user-friendly hotkey text (e.g. 'F4' or '<f4>') to pynput format."""
    cleaned = key_str.strip().lower()
    if not cleaned:
        return ""
    if cleaned.startswith("<") and cleaned.endswith(">"):
        return cleaned
    if cleaned.startswith("f") and cleaned[1:].isdigit():
        return f"<{cleaned}>"
    return cleaned


def display_hotkey_str(pynput_key: str) -> str:
    """Convert '<f4>' to 'F4' for display."""
    s = pynput_key.strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    return s.upper()


class HotkeyManager:
    """Manages global keyboard shortcuts using pynput.keyboard.GlobalHotKeys."""

    def __init__(self) -> None:
        self._listener: Optional[keyboard.GlobalHotKeys] = None
        self._bindings: Dict[str, str] = dict(DEFAULT_HOTKEYS)
        self._callbacks: Dict[str, Callable[[], None]] = {}

    def set_callbacks(self, callbacks: Dict[str, Callable[[], None]]) -> None:
        self._callbacks = dict(callbacks)

    def update_bindings(self, bindings: Dict[str, str]) -> None:
        merged = dict(DEFAULT_HOTKEYS)
        for action, key_str in bindings.items():
            norm = normalize_hotkey_str(key_str)
            if norm:
                merged[action] = norm
        self._bindings = merged
        self.restart()

    def get_bindings(self) -> Dict[str, str]:
        return dict(self._bindings)

    def start(self) -> None:
        self.stop()
        hotkey_map: Dict[str, Callable[[], None]] = {}
        for action, key_combo in self._bindings.items():
            cb = self._callbacks.get(action)
            if cb and key_combo:
                hotkey_map[key_combo] = cb

        if not hotkey_map:
            return

        try:
            self._listener = keyboard.GlobalHotKeys(hotkey_map)
            self._listener.daemon = True
            self._listener.start()
            logger.info("Global hotkeys registered: %s", {k: display_hotkey_str(v) for k, v in self._bindings.items()})
        except Exception as exc:
            logger.exception("Failed to register global hotkeys: %s", exc)

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def restart(self) -> None:
        self.start()
