"""Roblox Player process, window, and focus detector for Windows."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Optional

import psutil

try:
    import win32gui
    import win32process
except ImportError:  # pragma: no cover
    win32gui = None
    win32process = None

logger = logging.getLogger("RobloxAutoPiano.RobloxDetector")

ROBLOX_PROCESS_NAMES = {
    "robloxplayerbeta.exe",
    "robloxplayer.exe",
    "robloxstudiobeta.exe",
}


@dataclass(frozen=True)
class RobloxStatus:
    """Snapshot of the current Roblox Player detection state."""

    process_running: bool
    window_found: bool
    is_focused: bool
    window_title: str = ""
    pid: Optional[int] = None
    hwnd: Optional[int] = None
    unsupported_reason: Optional[str] = None

    @property
    def status_label(self) -> str:
        if self.unsupported_reason:
            return "Unsupported"
        if not self.process_running and not self.window_found:
            return "Not Detected"
        if self.window_found and self.is_focused:
            return "Detected (Focused)"
        if self.window_found:
            return "Detected (Unfocused)"
        return "Detected (No Window)"

    @property
    def is_detected(self) -> bool:
        return self.process_running or self.window_found


class RobloxDetector:
    """Detects running Roblox Player processes and window focus state."""

    def __init__(self) -> None:
        self._unsupported_reason: Optional[str] = None

    def mark_unsupported(self, reason: str) -> None:
        self._unsupported_reason = reason

    def clear_unsupported(self) -> None:
        self._unsupported_reason = None

    def _find_roblox_pids(self) -> set[int]:
        pids: set[int] = set()
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name in ROBLOX_PROCESS_NAMES:
                    pids.add(proc.info["pid"])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return pids

    def detect(self) -> RobloxStatus:
        """Inspect running processes and visible Windows to determine Roblox state."""
        pids = self._find_roblox_pids()
        process_running = len(pids) > 0

        if win32gui is None or win32process is None:
            return RobloxStatus(
                process_running=process_running,
                window_found=False,
                is_focused=False,
                unsupported_reason="pywin32 is unavailable on this environment.",
            )

        matched_hwnd: Optional[int] = None
        matched_title = ""
        matched_pid: Optional[int] = None

        def _enum_cb(hwnd: int, _extra: object) -> bool:
            nonlocal matched_hwnd, matched_title, matched_pid
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd) or ""
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid in pids or title.strip().lower() == "roblox":
                matched_hwnd = hwnd
                matched_title = title
                matched_pid = pid
                return False
            return True

        try:
            win32gui.EnumWindows(_enum_cb, None)
        except Exception as exc:
            logger.debug("EnumWindows interrupted or failed: %s", exc)

        foreground_hwnd = win32gui.GetForegroundWindow()
        is_focused = bool(matched_hwnd and foreground_hwnd == matched_hwnd)

        return RobloxStatus(
            process_running=process_running or (matched_hwnd is not None),
            window_found=matched_hwnd is not None,
            is_focused=is_focused,
            window_title=matched_title,
            pid=matched_pid or (next(iter(pids), None)),
            hwnd=matched_hwnd,
            unsupported_reason=self._unsupported_reason,
        )

    def focus_roblox(self) -> bool:
        """Bring the Roblox window to the foreground if detected."""
        if win32gui is None:
            return False
        status = self.detect()
        if not status.hwnd:
            return False
        if status.is_focused:
            return True
        try:
            # SW_RESTORE = 9 if minimized
            if win32gui.IsIconic(status.hwnd):
                win32gui.ShowWindow(status.hwnd, 9)
            win32gui.SetForegroundWindow(status.hwnd)
            return True
        except Exception as exc:
            logger.debug("Could not focus Roblox window: %s", exc)
            return False
