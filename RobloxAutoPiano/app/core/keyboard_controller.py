"""Windows Keyboard Controller using Win32 SendInput with scan codes.

Provides low-latency, game-compatible keyboard input for Roblox Piano,
supporting Shift-modified keys, simultaneous chords, rate limiting,
and guaranteed key release on stop/error.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import threading
import time
from typing import Callable, Iterable, Optional, Set

from app.core.piano_parser import base_key_for_char, requires_shift

logger = logging.getLogger("RobloxAutoPiano.KeyboardController")

# Win32 SendInput constants
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
VK_SHIFT = 0x10
VK_SPACE = 0x20
VK_LSHIFT = 0xA0
MAPVK_VK_TO_VSC = 0


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_input",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_input", _INPUT_UNION),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
user32.VkKeyScanW.restype = wintypes.SHORT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT


class SyntheticInputBlockedError(RuntimeError):
    """Raised when Windows / target application rejects SendInput."""


class KeyboardController:
    """Thread-safe Windows keyboard controller with active-key tracking."""

    def __init__(
        self,
        dry_run: bool = False,
        min_event_interval: float = 0.002,
        on_send_callback: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.dry_run = dry_run
        self.min_event_interval = max(0.0, min_event_interval)
        self.on_send_callback = on_send_callback
        self._lock = threading.Lock()
        self._pressed_vks: Set[int] = set()
        self._last_send_time = 0.0
        self.input_supported = True

    def _char_to_vk_and_shift(self, ch: str) -> tuple[int, bool]:
        """Resolve a character into (virtual_key_code, needs_shift)."""
        if not ch:
            return 0, False
        base = base_key_for_char(ch)
        shift = requires_shift(ch)
        res = user32.VkKeyScanW(base)
        if res == -1:
            # Fallback to original char
            res = user32.VkKeyScanW(ch)
            if res == -1:
                return 0, shift
        vk = res & 0xFF
        vk_shift = bool((res >> 8) & 1)
        return vk, (shift or vk_shift)

    def _send_vk(self, vk: int, key_up: bool = False) -> bool:
        """Send a single VK + hardware scancode event via Win32 SendInput."""
        if vk <= 0:
            return False

        if self.dry_run:
            if self.on_send_callback:
                self.on_send_callback("up" if key_up else "down", hex(vk))
            return True

        # Rate-limit input bursts
        now = time.perf_counter()
        elapsed = now - self._last_send_time
        if elapsed < self.min_event_interval:
            time.sleep(self.min_event_interval - elapsed)

        scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
        flags = KEYEVENTF_KEYUP if key_up else 0

        extra = ctypes.c_ulong(0)
        inp = INPUT(
            type=INPUT_KEYBOARD,
            ki=KEYBDINPUT(
                wVk=vk,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=ctypes.pointer(extra),
            ),
        )
        sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        self._last_send_time = time.perf_counter()

        if sent == 0:
            err = ctypes.get_last_error()
            logger.error("SendInput failed for vk=0x%X (winerror=%s)", vk, err)
            self.input_supported = False
            return False

        self.input_supported = True
        if self.on_send_callback:
            self.on_send_callback("up" if key_up else "down", hex(vk))
        return True

    def press_note(self, ch: str, duration: float = 0.08) -> None:
        """Press and release a single piano key (handling Shift if needed)."""
        vk, need_shift = self._char_to_vk_and_shift(ch)
        if vk == 0:
            logger.warning("Cannot map character %r to virtual key.", ch)
            return

        with self._lock:
            if need_shift:
                if self._send_vk(VK_LSHIFT, key_up=False):
                    self._pressed_vks.add(VK_LSHIFT)
                time.sleep(0.002)

            if self._send_vk(vk, key_up=False):
                self._pressed_vks.add(vk)

        if duration > 0:
            time.sleep(duration)

        with self._lock:
            self._send_vk(vk, key_up=True)
            self._pressed_vks.discard(vk)
            if need_shift:
                time.sleep(0.002)
                self._send_vk(VK_LSHIFT, key_up=True)
                self._pressed_vks.discard(VK_LSHIFT)

    def press_chord(
        self,
        keys: Iterable[str],
        duration: float = 0.08,
        chord_delay: float = 0.0,
    ) -> None:
        """Press a chord simultaneously, safely separating Shift and non-Shift groups."""
        key_list = list(keys)
        if not key_list:
            return

        unshifted = [k for k in key_list if not requires_shift(k)]
        shifted = [k for k in key_list if requires_shift(k)]

        # If mixed Shift states, play unshifted group first (tiny micro-gap) then shifted group
        if unshifted and shifted:
            self._press_same_shift_group(unshifted, need_shift=False, duration=duration, chord_delay=chord_delay)
            time.sleep(0.004)
            self._press_same_shift_group(shifted, need_shift=True, duration=duration, chord_delay=chord_delay)
        elif shifted:
            self._press_same_shift_group(shifted, need_shift=True, duration=duration, chord_delay=chord_delay)
        else:
            self._press_same_shift_group(unshifted, need_shift=False, duration=duration, chord_delay=chord_delay)

    def _press_same_shift_group(
        self,
        keys: list[str],
        need_shift: bool,
        duration: float,
        chord_delay: float,
    ) -> None:
        vks: list[int] = []
        for k in keys:
            vk, _ = self._char_to_vk_and_shift(k)
            if vk:
                vks.append(vk)

        if not vks:
            return

        with self._lock:
            if need_shift:
                if self._send_vk(VK_LSHIFT, key_up=False):
                    self._pressed_vks.add(VK_LSHIFT)
                time.sleep(0.002)

            for idx, vk in enumerate(vks):
                if self._send_vk(vk, key_up=False):
                    self._pressed_vks.add(vk)
                if chord_delay > 0 and idx < len(vks) - 1:
                    time.sleep(chord_delay)

        if duration > 0:
            time.sleep(duration)

        with self._lock:
            for vk in reversed(vks):
                self._send_vk(vk, key_up=True)
                self._pressed_vks.discard(vk)
            if need_shift:
                time.sleep(0.002)
                self._send_vk(VK_LSHIFT, key_up=True)
                self._pressed_vks.discard(VK_LSHIFT)

    def set_sustain(self, held: bool) -> None:
        """Hold or release the Roblox Piano sustain pedal (Spacebar)."""
        with self._lock:
            if held:
                if VK_SPACE not in self._pressed_vks:
                    if self._send_vk(VK_SPACE, key_up=False):
                        self._pressed_vks.add(VK_SPACE)
            else:
                if VK_SPACE in self._pressed_vks:
                    self._send_vk(VK_SPACE, key_up=True)
                    self._pressed_vks.discard(VK_SPACE)

    def release_all(self) -> None:
        """Immediately release all keys currently tracked as pressed."""
        with self._lock:
            for vk in list(self._pressed_vks):
                if vk != VK_LSHIFT:
                    self._send_vk(vk, key_up=True)
            if VK_LSHIFT in self._pressed_vks:
                self._send_vk(VK_LSHIFT, key_up=True)
            # Also ensure Shift is released even if untracked
            self._send_vk(VK_LSHIFT, key_up=True)
            self._pressed_vks.clear()

    def test_keyboard(self, sample_notes: str = "1 3 5 8") -> bool:
        """Send a short test sequence to verify keyboard output works."""
        try:
            for ch in sample_notes.split():
                self.press_note(ch, duration=0.06)
                time.sleep(0.08)
            return self.input_supported
        except Exception as exc:
            logger.exception("Keyboard test failed: %s", exc)
            self.release_all()
            return False
