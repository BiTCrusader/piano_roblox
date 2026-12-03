"""Interactive 61-key Virtual Piano widget synchronized with PlaybackEngine."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget

from app.core.piano_parser import WHITE_KEYS

# Black keys positioned after specific white key indices (0..35)
# Pattern per octave: C#(0), D#(1), [skip E(2)], F#(3), G#(4), A#(5), [skip B(6)]
BLACK_KEY_LAYOUT: List[Tuple[int, str]] = [
    # Octave 2 (1..7)
    (0, "!"), (1, "@"), (3, "$"), (4, "%"), (5, "^"),
    # Octave 3 (8..r)
    (7, "*"), (8, "("), (10, "Q"), (11, "W"), (12, "E"),
    # Octave 4 (t..a)
    (14, "T"), (15, "Y"), (17, "I"), (18, "O"), (19, "P"),
    # Octave 5 (s..k)
    (21, "S"), (22, "D"), (24, "G"), (25, "H"), (26, "J"),
    # Octave 6 (l..n)
    (28, "L"), (29, "Z"), (31, "C"), (32, "V"), (33, "B"),
]


class VirtualPianoWidget(QWidget):
    """Draws 36 white keys and 25 black keys with real-time press animations."""

    keyClicked = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(135)
        self.setMaximumHeight(175)
        self._active_keys: Set[str] = set()
        self._key_rects: Dict[str, QRectF] = {}
        self._decay_timer = QTimer(self)
        self._decay_timer.setInterval(240)
        self._decay_timer.setSingleShot(True)
        self._decay_timer.timeout.connect(self.clear_active_keys)

    def set_active_keys(self, keys: Iterable[str], auto_clear_ms: int = 240) -> None:
        self._active_keys = set(keys)
        self.update()
        if auto_clear_ms > 0:
            self._decay_timer.start(auto_clear_ms)

    def clear_active_keys(self) -> None:
        if self._active_keys:
            self._active_keys.clear()
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            pos = event.position()
            # Check black keys first (on top)
            for _, bk in BLACK_KEY_LAYOUT:
                rect = self._key_rects.get(bk)
                if rect and rect.contains(pos):
                    self.set_active_keys([bk], auto_clear_ms=200)
                    self.keyClicked.emit(bk)
                    return
            for wk in WHITE_KEYS:
                rect = self._key_rects.get(wk)
                if rect and rect.contains(pos):
                    self.set_active_keys([wk], auto_clear_ms=200)
                    self.keyClicked.emit(wk)
                    return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        pad = 6.0
        usable_w = max(100.0, w - 2 * pad)
        usable_h = max(80.0, h - 2 * pad)

        num_white = len(WHITE_KEYS)  # 36
        white_w = usable_w / num_white
        black_w = white_w * 0.62
        black_h = usable_h * 0.60

        self._key_rects.clear()

        # Draw white keys
        font_white = QFont("Segoe UI", max(7, int(white_w * 0.34)))
        font_white.setBold(True)
        painter.setFont(font_white)

        for idx, wk in enumerate(WHITE_KEYS):
            x = pad + idx * white_w
            is_active = wk in self._active_keys
            y_offset = 3.0 if is_active else 0.0
            rect = QRectF(x + 0.8, pad + y_offset, white_w - 1.6, usable_h - y_offset)
            self._key_rects[wk] = rect

            if is_active:
                grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                grad.setColorAt(0.0, QColor("#60A5FA"))
                grad.setColorAt(1.0, QColor("#2563EB"))
                painter.setBrush(grad)
                painter.setPen(QPen(QColor("#93C5FD"), 1.5))
            else:
                grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                grad.setColorAt(0.0, QColor("#F8FAFC"))
                grad.setColorAt(1.0, QColor("#CBD5E1"))
                painter.setBrush(grad)
                painter.setPen(QPen(QColor("#1E293B"), 1.0))

            painter.drawRoundedRect(rect, 4.0, 4.0)

            painter.setPen(QColor("#FFFFFF") if is_active else QColor("#334155"))
            label_rect = QRectF(rect.x(), rect.bottom() - 20, rect.width(), 18)
            painter.drawText(label_rect, Qt.AlignCenter, wk)

        # Draw black keys
        font_black = QFont("Segoe UI", max(6, int(black_w * 0.40)))
        font_black.setBold(True)
        painter.setFont(font_black)

        for white_idx, bk in BLACK_KEY_LAYOUT:
            x = pad + (white_idx + 1) * white_w - (black_w / 2.0)
            is_active = bk in self._active_keys
            y_offset = 2.5 if is_active else 0.0
            rect = QRectF(x, pad + y_offset, black_w, black_h - y_offset)
            self._key_rects[bk] = rect

            if is_active:
                painter.setBrush(QColor("#38BDF8"))
                painter.setPen(QPen(QColor("#BAE6FD"), 1.5))
            else:
                painter.setBrush(QColor("#0F172A"))
                painter.setPen(QPen(QColor("#334155"), 1.0))

            painter.drawRoundedRect(rect, 3.0, 3.0)

            painter.setPen(QColor("#070B14") if is_active else QColor("#94A3B8"))
            label_rect = QRectF(rect.x(), rect.bottom() - 18, rect.width(), 16)
            painter.drawText(label_rect, Qt.AlignCenter, bk)
