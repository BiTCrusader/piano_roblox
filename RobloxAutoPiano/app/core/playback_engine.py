"""Multithreaded Auto Playback Engine with perf_counter timing and safety guards."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import logging
import random
import threading
import time
from typing import Callable, List, Optional

from app.core.keyboard_controller import KeyboardController
from app.core.piano_parser import EventType, PianoEvent, TempoSettings
from app.core.roblox_detector import RobloxDetector

logger = logging.getLogger("RobloxAutoPiano.PlaybackEngine")


class PlaybackState(str, Enum):
    IDLE = "IDLE"
    COUNTDOWN = "COUNTDOWN"
    PLAYING = "PLAYING"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"


@dataclass(frozen=True)
class PlaybackProgress:
    current_index: int
    total_events: int
    notes_played: int
    current_event: Optional[PianoEvent]
    next_event: Optional[PianoEvent]
    elapsed_seconds: float
    remaining_seconds: float


class PlaybackEngine:
    """Thread-safe, drift-compensated playback engine for Roblox piano sheets."""

    def __init__(
        self,
        keyboard: KeyboardController,
        detector: Optional[RobloxDetector] = None,
    ) -> None:
        self.keyboard = keyboard
        self.detector = detector

        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()  # set = paused

        self._state = PlaybackState.IDLE
        self._events: List[PianoEvent] = []
        self._tempo = TempoSettings()
        self._loop = False
        self._start_index = 0

        # Safety options
        self.require_roblox_focus = True
        self.auto_pause_on_focus_loss = True
        self.auto_stop_on_roblox_close = True
        self._auto_paused_by_focus = False

        # Callbacks
        self.on_state_change: Optional[Callable[[PlaybackState], None]] = None
        self.on_progress: Optional[Callable[[PlaybackProgress], None]] = None
        self.on_countdown: Optional[Callable[[int], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None
        self.on_finished: Optional[Callable[[], None]] = None

    @property
    def state(self) -> PlaybackState:
        return self._state

    @property
    def tempo(self) -> TempoSettings:
        return self._tempo

    def update_tempo(self, tempo: TempoSettings) -> None:
        """Update tempo/speed in real time during playback."""
        self._tempo = tempo

    def set_loop(self, enabled: bool) -> None:
        self._loop = enabled

    def _set_state(self, new_state: PlaybackState) -> None:
        self._state = new_state
        if self.on_state_change:
            try:
                self.on_state_change(new_state)
            except Exception:
                logger.exception("Error in on_state_change callback")

    def start(
        self,
        events: List[PianoEvent],
        tempo: TempoSettings,
        start_index: int = 0,
        loop: bool = False,
        skip_countdown: bool = False,
    ) -> bool:
        """Start playback if not already running. Returns True if started."""
        if not events:
            if self.on_error:
                self.on_error("No playable events in piano sheet.")
            return False

        with self._lock:
            if self._state in (PlaybackState.COUNTDOWN, PlaybackState.PLAYING, PlaybackState.PAUSED):
                logger.warning("Prevented duplicate playback start while state=%s", self._state)
                return False

            self._events = list(events)
            self._tempo = tempo
            self._loop = loop
            self._start_index = max(0, min(start_index, len(self._events) - 1))
            self._stop_event.clear()
            self._pause_event.clear()

            self._thread = threading.Thread(
                target=self._run_loop,
                args=(skip_countdown,),
                name="AutoPianoPlaybackThread",
                daemon=True,
            )
            self._thread.start()
            return True

    def pause(self) -> None:
        if self._state == PlaybackState.PLAYING:
            self._auto_paused_by_focus = False
            self._pause_event.set()
            self.keyboard.release_all()
            self._set_state(PlaybackState.PAUSED)

    def resume(self) -> None:
        if self._state == PlaybackState.PAUSED:
            self._auto_paused_by_focus = False
            self._pause_event.clear()
            self._set_state(PlaybackState.PLAYING)

    def toggle_pause(self) -> None:
        if self._state == PlaybackState.PLAYING:
            self.pause()
        elif self._state == PlaybackState.PAUSED:
            self.resume()

    def stop(self) -> None:
        """Gracefully stop playback and release all held keys."""
        if self._state == PlaybackState.IDLE:
            return
        self._set_state(PlaybackState.STOPPING)
        self._stop_event.set()
        self._pause_event.clear()
        self.keyboard.release_all()

    def emergency_stop(self) -> None:
        """Immediately halt playback and release all pressed keys."""
        logger.warning("EMERGENCY STOP triggered!")
        self._stop_event.set()
        self._pause_event.clear()
        self.keyboard.release_all()
        self._set_state(PlaybackState.IDLE)

    def restart(self, skip_countdown: bool = False) -> None:
        events = list(self._events)
        tempo = self._tempo
        loop = self._loop
        self.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if events:
            self.start(events, tempo, start_index=0, loop=loop, skip_countdown=skip_countdown)

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep up to `seconds`, returning False if stop was requested."""
        if seconds <= 0:
            return not self._stop_event.is_set()
        end_t = time.perf_counter() + seconds
        while not self._stop_event.is_set():
            remaining = end_t - time.perf_counter()
            if remaining <= 0:
                return True
            time.sleep(min(0.01, remaining))
        return False

    def _wait_while_paused(self) -> bool:
        """Block while paused; returns False if stop was requested."""
        while self._pause_event.is_set() and not self._stop_event.is_set():
            if self.detector:
                status = self.detector.detect()
                if self.auto_stop_on_roblox_close and not status.is_detected:
                    logger.info("Roblox closed while paused; stopping playback.")
                    if self.on_error:
                        self.on_error("Roblox closed. Playback stopped.")
                    return False
                if self._auto_paused_by_focus and status.is_focused:
                    logger.info("Roblox regained focus; auto-resuming playback.")
                    self._auto_paused_by_focus = False
                    self._pause_event.clear()
                    self._set_state(PlaybackState.PLAYING)
                    return True
            time.sleep(0.05)
        return not self._stop_event.is_set()

    def _check_roblox_safety(self) -> bool:
        """Verify Roblox running & focus rules. Returns False if playback must stop."""
        if not self.detector or not self.require_roblox_focus:
            return True

        status = self.detector.detect()
        if self.auto_stop_on_roblox_close and not status.is_detected:
            logger.warning("Roblox Player closed during playback; stopping.")
            self.keyboard.release_all()
            if self.on_error:
                self.on_error("Roblox Player was closed. Playback stopped safely.")
            return False

        if self.auto_pause_on_focus_loss and not status.is_focused:
            logger.info("Roblox lost focus; auto-pausing playback.")
            self.keyboard.release_all()
            self._auto_paused_by_focus = True
            self._pause_event.set()
            self._set_state(PlaybackState.PAUSED)
            if self.on_error:
                self.on_error("Roblox lost focus — playback auto-paused (click Roblox to auto-resume).")
        return True

    def _style_factors(self, tempo: TempoSettings) -> tuple[float, float, float, float]:
        """Return (hold_mult, run_mult, roll_ms, jitter_s) for the selected pianist style."""
        style = tempo.pianist_style
        if style == "mechanical":
            return 1.0, 1.0, 0.0, 0.0
        if style == "ballad":
            return 1.20, 0.95, max(tempo.chord_roll_ms, 10.0), 0.004
        if style == "virtuoso":
            return 0.80, 0.65, min(tempo.chord_roll_ms, 4.0), 0.002
        # Default: "expressive" (Concert Pianist) - natural, lyrical, unhurried
        return 1.0, 0.85, tempo.chord_roll_ms, 0.003

    def _event_duration(self, ev: PianoEvent, tempo: TempoSettings) -> float:
        scale = tempo.bpm_scale()
        hold_mult, run_mult, roll_ms, _ = self._style_factors(tempo)
        is_mechanical = tempo.pianist_style == "mechanical"

        if ev.event_type == EventType.NOTE:
            delay_mult = run_mult if (tempo.smart_runs and ev.adjacent_to_prev) else 1.0
            dur = tempo.note_duration * hold_mult
            return (dur + tempo.note_delay * delay_mult) * scale
        if ev.event_type == EventType.CHORD:
            delay_mult = run_mult if (tempo.smart_runs and ev.adjacent_to_prev) else 1.0
            roll_s = (roll_ms / 1000.0) if (tempo.humanize and len(ev.keys) >= 3 and tempo.chord_delay == 0.0) else tempo.chord_delay
            stagger = roll_s * max(0, len(ev.keys) - 1)
            return (tempo.note_duration * hold_mult + stagger + tempo.note_delay * delay_mult) * scale
        if ev.rest_reason == "space":
            # In pianist styles, space is a subtle beat breath rather than a hard stop
            mult = 1.0 if is_mechanical else 0.45
            return tempo.space_delay * mult * scale
        if ev.rest_reason == "hyphen":
            mult = 1.0 if is_mechanical else 0.80
            return tempo.hyphen_delay * mult * scale
        if ev.rest_reason == "newline":
            # Seamless barline flow in pianist styles (no jarring pause at end of every line)
            return (tempo.newline_delay * scale) if is_mechanical else 0.0
        return tempo.rest_duration * scale

    def _estimate_remaining(self, index: int, tempo: TempoSettings) -> float:
        total = 0.0
        for idx in range(index, len(self._events)):
            total += self._event_duration(self._events[idx], tempo)
        return total

    def _run_loop(self, skip_countdown: bool) -> None:
        try:
            # 1. Countdown phase
            if not skip_countdown and self._tempo.countdown_seconds > 0:
                self._set_state(PlaybackState.COUNTDOWN)
                for sec in range(self._tempo.countdown_seconds, 0, -1):
                    if self._stop_event.is_set():
                        return
                    if self.on_countdown:
                        self.on_countdown(sec)
                    if not self._sleep_interruptible(1.0):
                        return
                if self.on_countdown:
                    self.on_countdown(0)

            # Bring Roblox to foreground automatically if detected and focus is required
            if self.detector and self.require_roblox_focus:
                if hasattr(self.detector, "focus_roblox"):
                    self.detector.focus_roblox()
                    time.sleep(0.05)

            self._set_state(PlaybackState.PLAYING)
            notes_played = 0
            start_wall = time.perf_counter()

            first_pass = True
            while not self._stop_event.is_set():
                begin_idx = self._start_index if first_pass else 0
                first_pass = False
                next_tick = time.perf_counter()

                for idx in range(begin_idx, len(self._events)):
                    if self._stop_event.is_set():
                        break

                    if not self._check_roblox_safety():
                        return

                    if self._pause_event.is_set():
                        if not self._wait_while_paused():
                            return
                        next_tick = time.perf_counter()

                    ev = self._events[idx]
                    next_ev = self._events[idx + 1] if idx + 1 < len(self._events) else None
                    tempo = self._tempo
                    scale = tempo.bpm_scale()

                    if self.on_progress:
                        elapsed = time.perf_counter() - start_wall
                        remaining = self._estimate_remaining(idx, tempo)
                        self.on_progress(
                            PlaybackProgress(
                                current_index=idx,
                                total_events=len(self._events),
                                notes_played=notes_played,
                                current_event=ev,
                                next_event=next_ev,
                                elapsed_seconds=elapsed,
                                remaining_seconds=remaining,
                            )
                        )

                    hold_mult, run_mult, roll_ms, jitter_s = self._style_factors(tempo)
                    is_run = tempo.smart_runs and ev.adjacent_to_prev

                    if ev.event_type == EventType.NOTE:
                        dur = max(0.01, tempo.note_duration * hold_mult * (0.85 if is_run else 1.0) * scale)
                        self.keyboard.press_note(ev.keys[0], duration=dur)
                        if not self.keyboard.input_supported:
                            if self.detector:
                                self.detector.mark_unsupported("Roblox rejected synthetic keyboard input.")
                            if self.on_error:
                                self.on_error("Unsupported: Windows/Roblox rejected synthetic keyboard input.")
                            return
                        notes_played += 1
                        step_total = self._event_duration(ev, tempo)
                    elif ev.event_type == EventType.CHORD:
                        if tempo.auto_sustain:
                            # Cleanly lift and re-press sustain pedal on harmonic chord changes
                            self.keyboard.set_sustain(False)
                            time.sleep(0.004)
                            self.keyboard.set_sustain(True)
                        dur = max(0.01, tempo.note_duration * hold_mult * scale)
                        if tempo.chord_delay > 0:
                            stagger = tempo.chord_delay * scale
                        elif tempo.humanize and len(ev.keys) >= 3 and roll_ms > 0:
                            stagger = (roll_ms / 1000.0) * scale
                        else:
                            stagger = 0.0
                        self.keyboard.press_chord(ev.keys, duration=dur, chord_delay=stagger)
                        if not self.keyboard.input_supported:
                            if self.detector:
                                self.detector.mark_unsupported("Roblox rejected synthetic keyboard input.")
                            if self.on_error:
                                self.on_error("Unsupported: Windows/Roblox rejected synthetic keyboard input.")
                            return
                        notes_played += len(ev.keys)
                        step_total = self._event_duration(ev, tempo)
                    else:
                        if tempo.auto_sustain and ev.rest_reason == "newline":
                            self.keyboard.set_sustain(False)
                        step_total = self._event_duration(ev, tempo)

                    # Drift-compensated wait until next event (with subtle humanize micro-timing)
                    jitter = random.uniform(-jitter_s, jitter_s) if (tempo.humanize and jitter_s > 0) else 0.0
                    next_tick += step_total
                    wait_for = (next_tick + jitter) - time.perf_counter()
                    if wait_for > 0:
                        if not self._sleep_interruptible(wait_for):
                            break
                    else:
                        # Reset drift baseline if system stalled
                        next_tick = time.perf_counter()

                if not self._loop or self._stop_event.is_set():
                    break

            if not self._stop_event.is_set() and self.on_finished:
                self.on_finished()
        except Exception as exc:
            logger.exception("Unhandled error in playback thread: %s", exc)
            if self.on_error:
                self.on_error(f"Playback error: {exc}")
        finally:
            self.keyboard.release_all()
            self._pause_event.clear()
            self._set_state(PlaybackState.IDLE)
