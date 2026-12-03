"""Piano Sheet Parser and Tokenizer for Roblox Auto Piano Player.

Supports:
- Digits 0-9, lowercase a-z, uppercase A-Z, and Roblox piano symbols
- Single notes with or without spaces (e.g., `8 0 w t`, `fgh`)
- Chords in square brackets (e.g., `[8f]`, `[5a]`, `fg[5h]`)
- Rests via spaces, hyphens (`-`, `--`), and newlines
- Modifier conflict detection for chords mixing shifted and unshifted keys
- Detailed parse errors with 1-based line and column positions
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


# Standard 61-key Roblox Piano layout (36 white keys + 25 black keys)
WHITE_KEYS = "1234567890qwertyuiopasdfghjklzxcvbnm"
BLACK_KEYS = "!@$%^*()QWETYIOPSDGHJLZCVB"
ROBLOX_PIANO_KEYS = WHITE_KEYS + BLACK_KEYS

# Additional shifted/unshifted keyboard symbols that may appear in sheets
SHIFTED_SYMBOL_TO_BASE = {
    "!": "1",
    "@": "2",
    "#": "3",
    "$": "4",
    "%": "5",
    "^": "6",
    "&": "7",
    "*": "8",
    "(": "9",
    ")": "0",
    "_": "-",
    "+": "=",
    "{": "[",
    "}": "]",
    "|": "\\",
    ":": ";",
    '"': "'",
    "<": ",",
    ">": ".",
    "?": "/",
    "~": "`",
}

UNSHIFTED_EXTRA_SYMBOLS = set("=\\;',./`")
SUPPORTED_NOTE_CHARS = (
    set(WHITE_KEYS)
    | set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    | set(SHIFTED_SYMBOL_TO_BASE.keys())
    | UNSHIFTED_EXTRA_SYMBOLS
)


class EventType(str, Enum):
    NOTE = "NOTE"
    CHORD = "CHORD"
    REST = "REST"


@dataclass(frozen=True)
class TempoSettings:
    """Timing and tempo configuration for playback and duration estimation."""

    bpm: int = 120
    speed: float = 1.0
    note_duration: float = 0.08
    note_delay: float = 0.18
    chord_delay: float = 0.0
    rest_duration: float = 0.18
    space_delay: float = 0.12
    hyphen_delay: float = 0.24
    newline_delay: float = 0.25
    countdown_seconds: int = 3
    use_bpm_scaling: bool = True
    pianist_style: str = "expressive"  # expressive, ballad, virtuoso, mechanical
    humanize: bool = True
    smart_runs: bool = True
    chord_roll_ms: float = 8.0
    auto_sustain: bool = False

    def bpm_scale(self) -> float:
        """Scale factor relative to 120 BPM and 1.0x speed."""
        safe_bpm = max(20, min(300, self.bpm))
        safe_speed = max(0.25, min(3.0, self.speed))
        bpm_factor = (120.0 / safe_bpm) if self.use_bpm_scaling else 1.0
        return bpm_factor / safe_speed


@dataclass(frozen=True)
class PianoEvent:
    """A single parsed musical event (NOTE, CHORD, or REST)."""

    event_type: EventType
    keys: tuple[str, ...] = ()
    rest_reason: str = ""  # "space", "hyphen", "newline"
    line: int = 1
    column: int = 1
    has_modifier_conflict: bool = False
    conflict_reason: Optional[str] = None
    adjacent_to_prev: bool = False

    @property
    def display(self) -> str:
        if self.event_type == EventType.NOTE:
            return self.keys[0] if self.keys else ""
        if self.event_type == EventType.CHORD:
            return "[" + "".join(self.keys) + "]"
        if self.rest_reason == "space":
            return "␣"
        if self.rest_reason == "hyphen":
            return "-"
        if self.rest_reason == "newline":
            return "↵"
        return "REST"


@dataclass(frozen=True)
class ParseError:
    """Represents a syntax or character error in a piano sheet."""

    message: str
    line: int
    column: int
    character: str = ""

    def format(self) -> str:
        return f"Line {self.line}, Col {self.column}: {self.message}"


@dataclass(frozen=True)
class CompatibilityWarning:
    """Represents a chord modifier conflict warning."""

    message: str
    line: int
    column: int
    chord: str


@dataclass
class ParseResult:
    """Complete output of parsing a piano sheet."""

    events: List[PianoEvent] = field(default_factory=list)
    errors: List[ParseError] = field(default_factory=list)
    warnings: List[CompatibilityWarning] = field(default_factory=list)

    @property
    def total_events(self) -> int:
        return len(self.events)

    @property
    def note_count(self) -> int:
        return sum(1 for e in self.events if e.event_type == EventType.NOTE)

    @property
    def chord_count(self) -> int:
        return sum(1 for e in self.events if e.event_type == EventType.CHORD)

    @property
    def rest_count(self) -> int:
        return sum(1 for e in self.events if e.event_type == EventType.REST)

    @property
    def error_count(self) -> int:
        return len(self.errors)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    def estimate_duration(self, tempo: TempoSettings) -> float:
        """Estimate total playback duration in seconds."""
        scale = tempo.bpm_scale()
        total = 0.0
        for ev in self.events:
            if ev.event_type == EventType.NOTE:
                total += (tempo.note_duration + tempo.note_delay) * scale
            elif ev.event_type == EventType.CHORD:
                stagger = tempo.chord_delay * max(0, len(ev.keys) - 1)
                total += (tempo.note_duration + stagger + tempo.note_delay) * scale
            elif ev.event_type == EventType.REST:
                if ev.rest_reason == "space":
                    total += tempo.space_delay * scale
                elif ev.rest_reason == "hyphen":
                    total += tempo.hyphen_delay * scale
                elif ev.rest_reason == "newline":
                    total += tempo.newline_delay * scale
                else:
                    total += tempo.rest_duration * scale
        return total


def requires_shift(ch: str) -> bool:
    """Return True if typing this character requires holding Shift."""
    return ch.isupper() or ch in SHIFTED_SYMBOL_TO_BASE


def base_key_for_char(ch: str) -> str:
    """Return the unshifted base key for a character."""
    if ch in SHIFTED_SYMBOL_TO_BASE:
        return SHIFTED_SYMBOL_TO_BASE[ch]
    if ch.isupper():
        return ch.lower()
    return ch


def analyze_chord_modifiers(keys: List[str]) -> tuple[bool, Optional[str]]:
    """Detect whether a chord mixes shifted and unshifted keys or same-base conflicts."""
    if len(keys) <= 1:
        return False, None

    shifted = [k for k in keys if requires_shift(k)]
    unshifted = [k for k in keys if not requires_shift(k)]

    base_map: dict[str, set[bool]] = {}
    for k in keys:
        base = base_key_for_char(k)
        base_map.setdefault(base, set()).add(requires_shift(k))

    same_base_conflicts = [b for b, states in base_map.items() if len(states) > 1]
    if same_base_conflicts:
        return (
            True,
            f"Chord [{''.join(keys)}] mixes shifted and unshifted forms of key '{','.join(same_base_conflicts)}'. "
            "Playback will stagger Shift states automatically.",
        )

    if shifted and unshifted:
        return (
            True,
            f"Chord [{''.join(keys)}] mixes Shift keys ({''.join(shifted)}) with non-Shift keys ({''.join(unshifted)}). "
            "Playback will separate Shift groups to prevent wrong notes.",
        )

    return False, None


class PianoSheetParser:
    """Sequential character-by-character tokenizer and parser for Roblox piano sheets."""

    def parse(self, text: str) -> ParseResult:
        result = ParseResult()
        if not text:
            return result

        # Normalize CRLF / CR to LF while preserving exact lines
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")

        line = 1
        col = 1
        i = 0
        n = len(normalized)
        prev_was_playable = False

        while i < n:
            ch = normalized[i]

            # 1. Newline -> REST(newline)
            if ch == "\n":
                prev_was_playable = False
                result.events.append(
                    PianoEvent(
                        event_type=EventType.REST,
                        rest_reason="newline",
                        line=line,
                        column=col,
                    )
                )
                line += 1
                col = 1
                i += 1
                continue

            # 2. Space or tab -> REST(space)
            if ch in (" ", "\t"):
                prev_was_playable = False
                result.events.append(
                    PianoEvent(
                        event_type=EventType.REST,
                        rest_reason="space",
                        line=line,
                        column=col,
                    )
                )
                col += 1
                i += 1
                continue

            # 3. Hyphen -> REST(hyphen)
            if ch == "-":
                prev_was_playable = False
                result.events.append(
                    PianoEvent(
                        event_type=EventType.REST,
                        rest_reason="hyphen",
                        line=line,
                        column=col,
                    )
                )
                col += 1
                i += 1
                continue

            # 4. Pipe '|' often used as bar separator -> treat as REST(space) or skip?
            # Wait: '|' is Shift+\ on US keyboard, which is in SUPPORTED_NOTE_CHARS.
            # Let's keep '|' as a note if present, or wait: in Roblox piano sheets, '|' is rarely a note
            # unless used as bar line. Wait: prompt says "Simbol keyboard yang didukung piano Roblox."
            # Let's check: '[' starts a chord.
            if ch == "[":
                chord_start_line = line
                chord_start_col = col
                i += 1
                col += 1
                chord_keys: List[str] = []
                closed = False
                unclosed_at_newline = False

                while i < n:
                    c = normalized[i]
                    if c == "]":
                        closed = True
                        i += 1
                        col += 1
                        break
                    if c == "\n":
                        unclosed_at_newline = True
                        result.errors.append(
                            ParseError(
                                message="Unclosed chord '[' before end of line.",
                                line=chord_start_line,
                                column=chord_start_col,
                                character="[",
                            )
                        )
                        break
                    if c == "[":
                        result.errors.append(
                            ParseError(
                                message="Nested '[' is not allowed inside a chord.",
                                line=line,
                                column=col,
                                character="[",
                            )
                        )
                        i += 1
                        col += 1
                        continue
                    if c in (" ", "\t"):
                        # Allow spaces inside chord brackets as visual separators without breaking
                        i += 1
                        col += 1
                        continue
                    if c in SUPPORTED_NOTE_CHARS:
                        chord_keys.append(c)
                    else:
                        result.errors.append(
                            ParseError(
                                message=f"Unsupported character '{c}' inside chord.",
                                line=line,
                                column=col,
                                character=c,
                            )
                        )
                    i += 1
                    col += 1

                if not closed and not unclosed_at_newline:
                    result.errors.append(
                        ParseError(
                            message="Unclosed chord '[' at end of sheet.",
                            line=chord_start_line,
                            column=chord_start_col,
                            character="[",
                        )
                    )

                if closed:
                    if not chord_keys:
                        result.errors.append(
                            ParseError(
                                message="Empty chord '[]' contains no notes.",
                                line=chord_start_line,
                                column=chord_start_col,
                                character="[]",
                            )
                        )
                    else:
                        has_conflict, reason = analyze_chord_modifiers(chord_keys)
                        if has_conflict and reason:
                            result.warnings.append(
                                CompatibilityWarning(
                                    message=reason,
                                    line=chord_start_line,
                                    column=chord_start_col,
                                    chord="[" + "".join(chord_keys) + "]",
                                )
                            )
                        result.events.append(
                            PianoEvent(
                                event_type=EventType.CHORD,
                                keys=tuple(chord_keys),
                                line=chord_start_line,
                                column=chord_start_col,
                                has_modifier_conflict=has_conflict,
                                conflict_reason=reason,
                                adjacent_to_prev=prev_was_playable,
                            )
                        )
                        prev_was_playable = True
                continue

            # 5. Unexpected closing bracket
            if ch == "]":
                result.errors.append(
                    ParseError(
                        message="Unexpected closing ']' without matching '['.",
                        line=line,
                        column=col,
                        character="]",
                    )
                )
                i += 1
                col += 1
                continue

            # 6. Single Note
            if ch in SUPPORTED_NOTE_CHARS:
                result.events.append(
                    PianoEvent(
                        event_type=EventType.NOTE,
                        keys=(ch,),
                        line=line,
                        column=col,
                        adjacent_to_prev=prev_was_playable,
                    )
                )
                prev_was_playable = True
                i += 1
                col += 1
                continue

            # 7. Invalid / unsupported character
            result.errors.append(
                ParseError(
                    message=f"Unsupported character '{ch}' (U+{ord(ch):04X}).",
                    line=line,
                    column=col,
                    character=ch,
                )
            )
            i += 1
            col += 1

        return result
