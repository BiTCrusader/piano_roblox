"""MIDI (.mid / .midi) to Roblox Piano Sheet converter using mido."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import mido

# Chromatic 61-key Roblox Piano mapping: MIDI 36 (C2) .. MIDI 96 (C7)
ROBLOX_61_CHROMATIC = (
    "1!2@34$5%6^7"  # C2..B2 (36..47)
    "8*9(0qQwWeEr"  # C3..B3 (48..59)
    "tTyYuiIoOpPa"  # C4..B4 (60..71)
    "sSdDfgGhHjJk"  # C5..B5 (72..83)
    "lLzZxcCvVbBn"  # C6..B6 (84..95)
    "m"             # C7     (96)
)
MIDI_MIN = 36
MIDI_MAX = 96


@dataclass
class MidiImportResult:
    title: str
    notes: str
    bpm: int
    total_midi_notes: int
    tracks_count: int
    out_of_range_clamped: int


def midi_note_to_roblox_key(note_num: int, transpose_semitones: int = 0) -> tuple[str, bool]:
    """Map a MIDI note number to a Roblox 61-key character, clamping octaves into [36..96]."""
    n = note_num + transpose_semitones
    clamped = False
    while n < MIDI_MIN:
        n += 12
        clamped = True
    while n > MIDI_MAX:
        n -= 12
        clamped = True
    return ROBLOX_61_CHROMATIC[n - MIDI_MIN], clamped


class MidiImporterService:
    """Reads MIDI files and converts them into Roblox piano sheet notation."""

    def import_midi(
        self,
        file_path: Path,
        transpose_semitones: int = 0,
        chord_window_ms: float = 35.0,
        wrap_columns: int = 16,
    ) -> MidiImportResult:
        mid = mido.MidiFile(str(file_path))
        bpm = 120
        tempo_us = 500000  # default 120 BPM
        ticks_per_beat = mid.ticks_per_beat or 480

        # Collect all note_on events with absolute time in seconds
        timed_notes: List[tuple[float, int]] = []
        abs_time = 0.0
        merged = mido.merge_tracks(mid.tracks)
        for msg in merged:
            abs_time += mido.tick2second(msg.time, ticks_per_beat, tempo_us)
            if msg.type == "set_tempo":
                tempo_us = msg.tempo
                bpm = max(20, min(300, round(mido.tempo2bpm(tempo_us))))
            elif msg.type == "note_on" and msg.velocity > 0:
                timed_notes.append((abs_time, msg.note))

        if not timed_notes:
            return MidiImportResult(
                title=file_path.stem,
                notes="",
                bpm=bpm,
                total_midi_notes=0,
                tracks_count=len(mid.tracks),
                out_of_range_clamped=0,
            )

        # Group simultaneous notes within chord_window_ms
        window_s = max(0.005, chord_window_ms / 1000.0)
        groups: List[tuple[float, List[str]]] = []
        clamped_count = 0

        for t, note_num in timed_notes:
            key_char, was_clamped = midi_note_to_roblox_key(note_num, transpose_semitones)
            if was_clamped:
                clamped_count += 1
            if groups and (t - groups[-1][0]) <= window_s:
                if key_char not in groups[-1][1]:
                    groups[-1][1].append(key_char)
            else:
                groups.append((t, [key_char]))

        # Format tokens with spaces/hyphens based on inter-onset intervals
        beat_sec = 60.0 / bpm
        tokens: List[str] = []
        for idx, (t, keys) in enumerate(groups):
            if idx > 0:
                dt = t - groups[idx - 1][0]
                if dt >= beat_sec * 1.5:
                    tokens.append("--")
                elif dt >= beat_sec * 0.75:
                    tokens.append("-")
                elif dt >= beat_sec * 0.30:
                    tokens.append(" ")
            token = keys[0] if len(keys) == 1 else "[" + "".join(keys) + "]"
            tokens.append(token)

        # Wrap lines cleanly
        lines: List[str] = []
        current_line: List[str] = []
        count_notes = 0
        for tok in tokens:
            current_line.append(tok)
            if tok not in (" ", "-", "--"):
                count_notes += 1
                if count_notes >= wrap_columns:
                    lines.append("".join(current_line).strip())
                    current_line = []
                    count_notes = 0
        if current_line:
            lines.append("".join(current_line).strip())

        return MidiImportResult(
            title=file_path.stem,
            notes="\n".join(lines),
            bpm=bpm,
            total_midi_notes=len(timed_notes),
            tracks_count=len(mid.tracks),
            out_of_range_clamped=clamped_count,
        )
