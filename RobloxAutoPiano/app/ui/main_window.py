"""Main Desktop Window for Roblox Auto Piano Player (PySide6)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.hotkey_manager import (
    DEFAULT_HOTKEYS,
    HotkeyManager,
    display_hotkey_str,
)
from app.core.keyboard_controller import KeyboardController
from app.core.piano_parser import (
    EventType,
    ParseResult,
    PianoSheetParser,
    TempoSettings,
)
from app.core.playback_engine import PlaybackEngine, PlaybackProgress, PlaybackState
from app.core.roblox_detector import RobloxDetector, RobloxStatus
from app.services.midi_importer import MidiImporterService
from app.services.sheetmusicgo import SHEETMUSICGO_HOME, SheetMusicGoService
from app.services.song_library import SongLibraryService, SongRecord
from app.ui.theme import DARK_THEME_QSS
from app.ui.virtual_piano import VirtualPianoWidget

logger = logging.getLogger("RobloxAutoPiano.UI")


def format_mm_ss(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    return f"{sec // 60:02d}:{sec % 60:02d}"


class PlaybackBridge(QObject):
    """Thread-safe signal bridge from PlaybackEngine & HotkeyManager to Qt UI."""

    stateChanged = Signal(object)
    progressUpdated = Signal(object)
    countdownTick = Signal(int)
    errorOccurred = Signal(str)
    finished = Signal()
    hotkeyAction = Signal(str)


class SongEditDialog(QDialog):
    """Dialog for adding or editing a song in the library."""

    def __init__(self, parent: QWidget, song: Optional[SongRecord] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Song" if song else "Add Song")
        self.setMinimumWidth(520)
        self._song = song

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.title_edit = QLineEdit(song.title if song else "")
        self.artist_edit = QLineEdit(song.artist if song else "")
        self.url_edit = QLineEdit(song.source_url if song else "")
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(20, 300)
        self.bpm_spin.setValue(song.bpm if song else 120)
        self.fav_check = QCheckBox("Mark as Favorite")
        self.fav_check.setChecked(song.is_favorite if song else False)

        self.notes_edit = QPlainTextEdit(song.notes if song else "")
        self.notes_edit.setMinimumHeight(180)

        form.addRow("Title:", self.title_edit)
        form.addRow("Artist:", self.artist_edit)
        form.addRow("Source URL:", self.url_edit)
        form.addRow("BPM:", self.bpm_spin)
        form.addRow("", self.fav_check)
        form.addRow("Piano Notes:", self.notes_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def build_record(self) -> SongRecord:
        base = self._song
        return SongRecord(
            id=base.id if base else None,
            title=self.title_edit.text().strip() or "Untitled Song",
            artist=self.artist_edit.text().strip(),
            source_url=self.url_edit.text().strip(),
            notes=self.notes_edit.toPlainText(),
            bpm=self.bpm_spin.value(),
            speed=base.speed if base else 1.0,
            note_duration=base.note_duration if base else 0.08,
            note_delay=base.note_delay if base else 0.14,
            chord_delay=base.chord_delay if base else 0.0,
            rest_duration=base.rest_duration if base else 0.15,
            space_delay=base.space_delay if base else 0.10,
            hyphen_delay=base.hyphen_delay if base else 0.20,
            newline_delay=base.newline_delay if base else 0.25,
            is_favorite=self.fav_check.isChecked(),
        )


class MainWindow(QMainWindow):
    """Primary desktop application window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Roblox Auto Piano Player")
        self.resize(1260, 820)
        self.setMinimumSize(1020, 680)
        self.setStyleSheet(DARK_THEME_QSS)

        # Core services & engines
        self.library = SongLibraryService()
        self.parser = PianoSheetParser()
        self.detector = RobloxDetector()
        self.keyboard = KeyboardController()
        self.engine = PlaybackEngine(self.keyboard, self.detector)
        self.hotkeys = HotkeyManager()
        self.smg_service = SheetMusicGoService()
        self.midi_service = MidiImporterService()

        self._current_song_id: Optional[int] = None
        self._last_parse: ParseResult = ParseResult()
        self._roblox_status: RobloxStatus = self.detector.detect()
        self._nav_buttons: List[QPushButton] = []
        self._page_anim: Optional[QPropertyAnimation] = None

        # Thread-safe bridge
        self.bridge = PlaybackBridge(self)
        self.bridge.stateChanged.connect(self._on_playback_state)
        self.bridge.progressUpdated.connect(self._on_playback_progress)
        self.bridge.countdownTick.connect(self._on_countdown_tick)
        self.bridge.errorOccurred.connect(self._on_playback_error)
        self.bridge.finished.connect(self._on_playback_finished)
        self.bridge.hotkeyAction.connect(self._handle_hotkey_action)

        self.engine.on_state_change = lambda st: self.bridge.stateChanged.emit(st)
        self.engine.on_progress = lambda pr: self.bridge.progressUpdated.emit(pr)
        self.engine.on_countdown = lambda sec: self.bridge.countdownTick.emit(sec)
        self.engine.on_error = lambda msg: self.bridge.errorOccurred.emit(msg)
        self.engine.on_finished = lambda: self.bridge.finished.emit()

        self._build_ui()
        self._load_settings_into_ui()
        self._register_hotkeys()
        self._refresh_library_table()
        self._refresh_dashboard()
        self._reparse_editor()

        # Poll Roblox status every 750ms
        self._roblox_timer = QTimer(self)
        self._roblox_timer.setInterval(750)
        self._roblox_timer.timeout.connect(self._poll_roblox_status)
        self._roblox_timer.start()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(230)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(16, 20, 16, 16)
        sb_layout.setSpacing(6)

        logo = QLabel("🎹 Roblox Auto Piano")
        logo.setObjectName("AppLogo")
        sub = QLabel("Desktop Player & Sheet Studio")
        sub.setObjectName("AppSubtitle")
        sb_layout.addWidget(logo)
        sb_layout.addWidget(sub)
        sb_layout.addSpacing(16)

        nav_items = [
            ("Dashboard", 0),
            ("Song Browser", 1),
            ("Auto Piano Player", 2),
            ("Song Library", 3),
            ("MIDI Importer", 4),
            ("Settings", 5),
            ("Help", 6),
        ]
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setProperty("class", "NavButton")
            btn.setProperty("active", idx == 0)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, i=idx: self._switch_page(i))
            sb_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_layout.addStretch()

        self.sb_roblox_badge = QLabel("Roblox: Checking...")
        self.sb_roblox_badge.setProperty("class", "BadgeWarn")
        self.sb_roblox_badge.setAlignment(Qt.AlignCenter)
        sb_layout.addWidget(self.sb_roblox_badge)

        main_layout.addWidget(sidebar)

        # Content Stack with Opacity Effect for smooth page transitions
        self.stack = QStackedWidget()
        self._stack_opacity = QGraphicsOpacityEffect(self.stack)
        self.stack.setGraphicsEffect(self._stack_opacity)
        self._stack_opacity.setOpacity(1.0)

        self.stack.addWidget(self._build_dashboard_page())
        self.stack.addWidget(self._build_browser_page())
        self.stack.addWidget(self._build_player_page())
        self.stack.addWidget(self._build_library_page())
        self.stack.addWidget(self._build_midi_page())
        self.stack.addWidget(self._build_settings_page())
        self.stack.addWidget(self._build_help_page())

        main_layout.addWidget(self.stack, 1)

    def _switch_page(self, index: int) -> None:
        if self.stack.currentIndex() == index:
            return
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self.stack.setCurrentIndex(index)
        if index == 0:
            self._refresh_dashboard()
        elif index == 3:
            self._refresh_library_table()

        anim = QPropertyAnimation(self._stack_opacity, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start()
        self._page_anim = anim

    def _make_card(self) -> QFrame:
        card = QFrame()
        card.setProperty("class", "Card")
        return card

    # ------------------------------------------------------------------
    # Page 0: Dashboard
    # ------------------------------------------------------------------
    def _build_dashboard_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Dashboard")
        title.setProperty("class", "SectionTitle")
        layout.addWidget(title)

        # Stats Row
        stats_row = QHBoxLayout()
        stats_row.setSpacing(14)

        self.dash_roblox_card = self._make_card()
        r_lay = QVBoxLayout(self.dash_roblox_card)
        r_lay.setContentsMargins(16, 14, 16, 14)
        r_lbl = QLabel("Roblox Connection")
        r_lbl.setProperty("class", "CardTitle")
        self.dash_roblox_status = QLabel("Not Detected")
        self.dash_roblox_status.setProperty("class", "BadgeErr")
        self.dash_roblox_detail = QLabel("Launch Roblox Player and open a piano game.")
        self.dash_roblox_detail.setProperty("class", "Muted")
        r_lay.addWidget(r_lbl)
        r_lay.addWidget(self.dash_roblox_status)
        r_lay.addWidget(self.dash_roblox_detail)
        stats_row.addWidget(self.dash_roblox_card, 2)

        self.dash_songs_val = QLabel("0")
        self.dash_favs_val = QLabel("0")
        for caption, val_lbl in [("Saved Songs", self.dash_songs_val), ("Favorites", self.dash_favs_val)]:
            c = self._make_card()
            cl = QVBoxLayout(c)
            cl.setContentsMargins(16, 14, 16, 14)
            t = QLabel(caption)
            t.setProperty("class", "CardTitle")
            val_lbl.setStyleSheet("font-size: 28px; font-weight: 700; color: #60A5FA;")
            cl.addWidget(t)
            cl.addWidget(val_lbl)
            stats_row.addWidget(c, 1)

        layout.addLayout(stats_row)

        # Quick Actions
        qa_card = self._make_card()
        qa_lay = QHBoxLayout(qa_card)
        qa_lay.setContentsMargins(16, 14, 16, 14)
        qa_lay.setSpacing(10)

        btn_player = QPushButton("Open Auto Piano Player")
        btn_player.setProperty("class", "Primary")
        btn_player.clicked.connect(lambda: self._switch_page(2))
        btn_smg = QPushButton("Open SheetMusicGo")
        btn_smg.clicked.connect(self.smg_service.open_sheetmusicgo)
        btn_midi = QPushButton("Import MIDI File")
        btn_midi.clicked.connect(lambda: self._switch_page(4))
        btn_test_kbd = QPushButton("Test Keyboard (1 3 5 8)")
        btn_test_kbd.clicked.connect(self._run_keyboard_test)

        qa_lay.addWidget(btn_player)
        qa_lay.addWidget(btn_smg)
        qa_lay.addWidget(btn_midi)
        qa_lay.addWidget(btn_test_kbd)
        qa_lay.addStretch()
        layout.addWidget(qa_card)

        # Recently Played
        rec_card = self._make_card()
        rec_lay = QVBoxLayout(rec_card)
        rec_lay.setContentsMargins(16, 14, 16, 14)
        rec_lbl = QLabel("Recently Played Songs")
        rec_lbl.setProperty("class", "CardTitle")
        rec_lay.addWidget(rec_lbl)

        self.dash_recent_table = QTableWidget(0, 4)
        self.dash_recent_table.setHorizontalHeaderLabels(["Title", "BPM", "Play Count", "Action"])
        self.dash_recent_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.dash_recent_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.dash_recent_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        rec_lay.addWidget(self.dash_recent_table)

        layout.addWidget(rec_card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 1: Song Browser (SheetMusicGo)
    # ------------------------------------------------------------------
    def _build_browser_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        title = QLabel("Song Browser — SheetMusicGo")
        title.setProperty("class", "SectionTitle")
        layout.addWidget(title)

        info_card = self._make_card()
        info_lay = QVBoxLayout(info_card)
        info_lay.setContentsMargins(16, 14, 16, 14)
        info_lbl = QLabel(
            f"Official Source: {SHEETMUSICGO_HOME}\n"
            "Search for a song on SheetMusicGo, copy the song page URL or copy the piano notes directly. "
            "If SheetMusicGo blocks automated fetching (robots.txt / Cloudflare), paste the copied notes below."
        )
        info_lbl.setWordWrap(True)
        info_lbl.setProperty("class", "Muted")
        info_lay.addWidget(info_lbl)

        btn_row = QHBoxLayout()
        btn_open = QPushButton("Open SheetMusicGo in Browser")
        btn_open.setProperty("class", "Primary")
        btn_open.clicked.connect(self.smg_service.open_sheetmusicgo)

        self.browser_search_input = QLineEdit()
        self.browser_search_input.setPlaceholderText("Search song name (e.g. River Flows in You)...")
        btn_search = QPushButton("Search Song")
        btn_search.clicked.connect(lambda: self.smg_service.search_song(self.browser_search_input.text()))

        btn_row.addWidget(btn_open)
        btn_row.addWidget(self.browser_search_input, 1)
        btn_row.addWidget(btn_search)
        info_lay.addLayout(btn_row)
        layout.addWidget(info_card)

        # URL Import Card
        url_card = self._make_card()
        url_lay = QVBoxLayout(url_card)
        url_lay.setContentsMargins(16, 14, 16, 14)
        url_lbl = QLabel("Import Song URL")
        url_lbl.setProperty("class", "CardTitle")
        url_lay.addWidget(url_lbl)

        u_row = QHBoxLayout()
        self.browser_url_input = QLineEdit()
        self.browser_url_input.setPlaceholderText("https://www.sheetmusicgo.com/en/robloxpiano/...")
        btn_import_url = QPushButton("Import URL")
        btn_import_url.setProperty("class", "Primary")
        btn_import_url.clicked.connect(self._import_from_browser_url)
        u_row.addWidget(self.browser_url_input, 1)
        u_row.addWidget(btn_import_url)
        url_lay.addLayout(u_row)

        self.browser_status_lbl = QLabel("")
        self.browser_status_lbl.setWordWrap(True)
        self.browser_status_lbl.setProperty("class", "Muted")
        url_lay.addWidget(self.browser_status_lbl)
        layout.addWidget(url_card)

        # Manual Paste Card
        paste_card = self._make_card()
        paste_lay = QVBoxLayout(paste_card)
        paste_lay.setContentsMargins(16, 14, 16, 14)
        p_lbl = QLabel("Paste Piano Notes (Manual Fallback)")
        p_lbl.setProperty("class", "CardTitle")
        paste_lay.addWidget(p_lbl)

        self.browser_paste_title = QLineEdit()
        self.browser_paste_title.setPlaceholderText("Song Title (optional)")
        self.browser_paste_notes = QPlainTextEdit()
        self.browser_paste_notes.setPlaceholderText("Paste copied Roblox piano notes here (e.g. [8f] u o s [5a]--)...")
        paste_lay.addWidget(self.browser_paste_title)
        paste_lay.addWidget(self.browser_paste_notes, 1)

        p_btns = QHBoxLayout()
        btn_send_player = QPushButton("Send to Auto Piano Player")
        btn_send_player.setProperty("class", "Success")
        btn_send_player.clicked.connect(self._send_browser_paste_to_player)
        btn_import_txt = QPushButton("Import TXT File")
        btn_import_txt.clicked.connect(self._import_txt_to_player)
        p_btns.addWidget(btn_send_player)
        p_btns.addWidget(btn_import_txt)
        p_btns.addStretch()
        paste_lay.addLayout(p_btns)

        layout.addWidget(paste_card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 2: Auto Piano Player
    # ------------------------------------------------------------------
    def _build_player_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        # Top Bar: Title + URL + Import + Roblox Status
        top_card = self._make_card()
        top_lay = QGridLayout(top_card)
        top_lay.setContentsMargins(14, 12, 14, 12)
        top_lay.setSpacing(8)

        self.player_title_input = QLineEdit()
        self.player_title_input.setPlaceholderText("Song Title...")
        self.player_url_input = QLineEdit()
        self.player_url_input.setPlaceholderText("SheetMusicGo URL (optional)...")
        btn_url_import = QPushButton("Import")
        btn_url_import.setProperty("class", "Primary")
        btn_url_import.clicked.connect(self._import_from_player_url)

        self.player_roblox_badge = QLabel("Roblox: Not Detected")
        self.player_roblox_badge.setProperty("class", "BadgeErr")

        top_lay.addWidget(QLabel("Song:"), 0, 0)
        top_lay.addWidget(self.player_title_input, 0, 1)
        top_lay.addWidget(QLabel("URL:"), 0, 2)
        top_lay.addWidget(self.player_url_input, 0, 3)
        top_lay.addWidget(btn_url_import, 0, 4)
        top_lay.addWidget(self.player_roblox_badge, 0, 5)
        top_lay.setColumnStretch(1, 2)
        top_lay.setColumnStretch(3, 3)
        layout.addWidget(top_card)

        # Middle: Piano Sheet Editor + Parse Diagnostics
        editor_card = self._make_card()
        ed_lay = QVBoxLayout(editor_card)
        ed_lay.setContentsMargins(14, 10, 14, 10)
        ed_lay.setSpacing(6)

        ed_hdr = QHBoxLayout()
        ed_lbl = QLabel("Piano Sheet Editor")
        ed_lbl.setProperty("class", "CardTitle")
        self.parse_stats_lbl = QLabel("Events: 0 | Notes: 0 | Chords: 0 | Rests: 0 | Est: 00:00")
        self.parse_stats_lbl.setProperty("class", "Muted")
        btn_load_txt = QPushButton("Import TXT")
        btn_load_txt.clicked.connect(self._import_txt_to_player)
        btn_save_lib = QPushButton("Save to Library")
        btn_save_lib.clicked.connect(self._save_current_to_library)
        ed_hdr.addWidget(ed_lbl)
        ed_hdr.addStretch()
        ed_hdr.addWidget(self.parse_stats_lbl)
        ed_hdr.addWidget(btn_load_txt)
        ed_hdr.addWidget(btn_save_lib)
        ed_lay.addLayout(ed_hdr)

        self.sheet_editor = QPlainTextEdit()
        self.sheet_editor.setObjectName("SheetEditor")
        self.sheet_editor.setPlaceholderText(
            "Enter or paste Roblox piano notes here...\n"
            "Example: [8f] u o s [5a]-- fgh fg[5h]"
        )
        self.sheet_editor.textChanged.connect(self._reparse_editor)
        ed_lay.addWidget(self.sheet_editor, 1)

        self.parse_errors_lbl = QLabel("")
        self.parse_errors_lbl.setWordWrap(True)
        self.parse_errors_lbl.setStyleSheet("color: #F87171; font-size: 12px;")
        self.parse_errors_lbl.setVisible(False)
        ed_lay.addWidget(self.parse_errors_lbl)

        layout.addWidget(editor_card, 1)

        # Virtual Piano + Live Readout
        vp_card = self._make_card()
        vp_lay = QVBoxLayout(vp_card)
        vp_lay.setContentsMargins(14, 10, 14, 10)
        vp_lay.setSpacing(6)

        readout_row = QHBoxLayout()
        self.lbl_current_note = QLabel("Current: —")
        self.lbl_current_note.setStyleSheet("font-weight: 700; color: #60A5FA;")
        self.lbl_next_note = QLabel("Next: —")
        self.lbl_notes_played = QLabel("Played: 0")
        self.lbl_remaining_time = QLabel("Remaining: 00:00")
        self.lbl_playback_state = QLabel("State: IDLE")
        self.lbl_playback_state.setProperty("class", "BadgeWarn")

        readout_row.addWidget(self.lbl_current_note)
        readout_row.addSpacing(12)
        readout_row.addWidget(self.lbl_next_note)
        readout_row.addSpacing(12)
        readout_row.addWidget(self.lbl_notes_played)
        readout_row.addSpacing(12)
        readout_row.addWidget(self.lbl_remaining_time)
        readout_row.addStretch()
        readout_row.addWidget(self.lbl_playback_state)
        vp_lay.addLayout(readout_row)

        self.virtual_piano = VirtualPianoWidget()
        self.virtual_piano.keyClicked.connect(lambda k: self.keyboard.press_note(k, duration=0.05))
        vp_lay.addWidget(self.virtual_piano)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        vp_lay.addWidget(self.progress_bar)

        layout.addWidget(vp_card)

        # Tempo & Playback Controls
        ctrl_card = self._make_card()
        ctrl_lay = QVBoxLayout(ctrl_card)
        ctrl_lay.setContentsMargins(14, 12, 14, 12)
        ctrl_lay.setSpacing(10)

        tempo_row = QHBoxLayout()
        # BPM
        tempo_row.addWidget(QLabel("BPM:"))
        self.bpm_slider = QSlider(Qt.Horizontal)
        self.bpm_slider.setRange(20, 300)
        self.bpm_slider.setValue(120)
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(20, 300)
        self.bpm_spin.setValue(120)
        self.bpm_slider.valueChanged.connect(self.bpm_spin.setValue)
        self.bpm_spin.valueChanged.connect(self.bpm_slider.setValue)
        self.bpm_spin.valueChanged.connect(self._on_tempo_ui_changed)
        tempo_row.addWidget(self.bpm_slider, 2)
        tempo_row.addWidget(self.bpm_spin)

        # Speed
        tempo_row.addSpacing(12)
        tempo_row.addWidget(QLabel("Speed:"))
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(25, 300)
        self.speed_slider.setValue(100)
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.25, 3.0)
        self.speed_spin.setSingleStep(0.05)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setValue(1.0)
        self.speed_slider.valueChanged.connect(lambda v: self.speed_spin.setValue(v / 100.0))
        self.speed_spin.valueChanged.connect(lambda v: self.speed_slider.setValue(int(round(v * 100))))
        self.speed_spin.valueChanged.connect(self._on_tempo_ui_changed)
        tempo_row.addWidget(self.speed_slider, 2)
        tempo_row.addWidget(self.speed_spin)

        # Countdown & Start Index & Loop
        tempo_row.addSpacing(12)
        tempo_row.addWidget(QLabel("Countdown:"))
        self.countdown_combo = QComboBox()
        self.countdown_combo.addItems(["3s", "5s", "10s"])
        tempo_row.addWidget(self.countdown_combo)

        tempo_row.addWidget(QLabel("Start #:") )
        self.start_pos_spin = QSpinBox()
        self.start_pos_spin.setRange(0, 999999)
        self.start_pos_spin.setValue(0)
        tempo_row.addWidget(self.start_pos_spin)

        self.loop_check = QCheckBox("Loop")
        self.loop_check.toggled.connect(self.engine.set_loop)
        tempo_row.addWidget(self.loop_check)

        tempo_row.addSpacing(8)
        tempo_row.addWidget(QLabel("Style:"))
        self.style_combo = QComboBox()
        self.style_combo.addItems(["Expressive", "Ballad", "Virtuoso", "Mechanical"])
        self.style_combo.setToolTip(
            "Expressive: Concert pianist flow with smart runs & subtle chord roll\n"
            "Ballad: Warm legato hold & gentle arpeggiation\n"
            "Virtuoso: Crisp articulation & rapid runs\n"
            "Mechanical: Exact robotic timing"
        )
        self.style_combo.currentIndexChanged.connect(self._on_tempo_ui_changed)
        tempo_row.addWidget(self.style_combo)

        self.sustain_check = QCheckBox("Sustain")
        self.sustain_check.setToolTip("Auto-pedal Spacebar on chord changes (for Roblox pianos with Space sustain)")
        self.sustain_check.toggled.connect(self._on_tempo_ui_changed)
        tempo_row.addWidget(self.sustain_check)
        ctrl_lay.addLayout(tempo_row)

        # Action Buttons
        btn_row = QHBoxLayout()
        self.btn_play = QPushButton("▶ Play (F4)")
        self.btn_play.setProperty("class", "Success")
        self.btn_play.clicked.connect(self.play_current_sheet)

        self.btn_pause = QPushButton("⏸ Pause / Resume (F5)")
        self.btn_pause.clicked.connect(self.engine.toggle_pause)

        self.btn_stop = QPushButton("⏹ Stop (F6)")
        self.btn_stop.clicked.connect(self.engine.stop)

        self.btn_restart = QPushButton("↻ Restart (F7)")
        self.btn_restart.clicked.connect(self._restart_playback)

        self.btn_estop = QPushButton("🛑 EMERGENCY STOP (F8)")
        self.btn_estop.setProperty("class", "Danger")
        self.btn_estop.clicked.connect(self.engine.emergency_stop)

        btn_row.addWidget(self.btn_play)
        btn_row.addWidget(self.btn_pause)
        btn_row.addWidget(self.btn_stop)
        btn_row.addWidget(self.btn_restart)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_estop)
        ctrl_lay.addLayout(btn_row)

        layout.addWidget(ctrl_card)
        return page

    # ------------------------------------------------------------------
    # Page 3: Song Library
    # ------------------------------------------------------------------
    def _build_library_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        title = QLabel("Song Library")
        title.setProperty("class", "SectionTitle")
        layout.addWidget(title)

        bar = QHBoxLayout()
        self.lib_search = QLineEdit()
        self.lib_search.setPlaceholderText("Search songs by title, artist, or URL...")
        self.lib_search.textChanged.connect(self._refresh_library_table)

        self.lib_filter = QComboBox()
        self.lib_filter.addItems(["All Songs", "Favorites", "Recently Played"])
        self.lib_filter.currentIndexChanged.connect(self._refresh_library_table)

        btn_add = QPushButton("+ Add Song")
        btn_add.setProperty("class", "Primary")
        btn_add.clicked.connect(self._add_song_dialog)
        btn_imp_txt = QPushButton("Import TXT")
        btn_imp_txt.clicked.connect(self._import_txt_to_library)
        btn_imp_json = QPushButton("Import JSON")
        btn_imp_json.clicked.connect(self._import_json_to_library)
        btn_exp_json = QPushButton("Export JSON")
        btn_exp_json.clicked.connect(self._export_library_json)

        bar.addWidget(self.lib_search, 1)
        bar.addWidget(self.lib_filter)
        bar.addWidget(btn_add)
        bar.addWidget(btn_imp_txt)
        bar.addWidget(btn_imp_json)
        bar.addWidget(btn_exp_json)
        layout.addLayout(bar)

        self.lib_table = QTableWidget(0, 6)
        self.lib_table.setHorizontalHeaderLabels(["Fav", "Title", "Artist", "BPM", "Plays", "Actions"])
        self.lib_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.lib_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.lib_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self.lib_table, 1)
        return page

    # ------------------------------------------------------------------
    # Page 4: MIDI Importer
    # ------------------------------------------------------------------
    def _build_midi_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        title = QLabel("MIDI Importer")
        title.setProperty("class", "SectionTitle")
        layout.addWidget(title)

        card = self._make_card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.midi_path_edit = QLineEdit()
        self.midi_path_edit.setPlaceholderText("Select a .mid or .midi file...")
        btn_browse = QPushButton("Browse MIDI")
        btn_browse.clicked.connect(self._browse_midi)
        top.addWidget(self.midi_path_edit, 1)
        top.addWidget(btn_browse)
        lay.addLayout(top)

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Transpose (semitones):"))
        self.midi_transpose_spin = QSpinBox()
        self.midi_transpose_spin.setRange(-24, 24)
        self.midi_transpose_spin.setValue(0)
        opts.addWidget(self.midi_transpose_spin)

        opts.addWidget(QLabel("Chord Window (ms):"))
        self.midi_window_spin = QSpinBox()
        self.midi_window_spin.setRange(5, 150)
        self.midi_window_spin.setValue(35)
        opts.addWidget(self.midi_window_spin)

        btn_convert = QPushButton("Convert MIDI")
        btn_convert.setProperty("class", "Primary")
        btn_convert.clicked.connect(self._convert_midi)
        opts.addWidget(btn_convert)
        opts.addStretch()
        lay.addLayout(opts)

        self.midi_info_lbl = QLabel("No MIDI loaded.")
        self.midi_info_lbl.setProperty("class", "Muted")
        lay.addWidget(self.midi_info_lbl)

        self.midi_preview_edit = QPlainTextEdit()
        self.midi_preview_edit.setObjectName("SheetEditor")
        self.midi_preview_edit.setPlaceholderText("Converted Roblox piano notes will appear here...")
        lay.addWidget(self.midi_preview_edit, 1)

        actions = QHBoxLayout()
        btn_to_player = QPushButton("Send to Auto Piano Player")
        btn_to_player.setProperty("class", "Success")
        btn_to_player.clicked.connect(self._send_midi_to_player)
        btn_save_midi = QPushButton("Save to Library")
        btn_save_midi.clicked.connect(self._save_midi_to_library)
        actions.addWidget(btn_to_player)
        actions.addWidget(btn_save_midi)
        actions.addStretch()
        lay.addLayout(actions)

        layout.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 5: Settings
    # ------------------------------------------------------------------
    def _build_settings_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        title = QLabel("Settings")
        title.setProperty("class", "SectionTitle")
        layout.addWidget(title)

        # Timing Defaults
        t_card = self._make_card()
        t_form = QFormLayout(t_card)
        t_form.setContentsMargins(16, 14, 16, 14)

        self.set_note_dur = QDoubleSpinBox()
        self.set_note_dur.setRange(0.01, 1.0)
        self.set_note_dur.setSingleStep(0.01)
        self.set_note_dur.setValue(0.08)

        self.set_note_delay = QDoubleSpinBox()
        self.set_note_delay.setRange(0.01, 2.0)
        self.set_note_delay.setSingleStep(0.01)
        self.set_note_delay.setValue(0.18)

        self.set_chord_delay = QDoubleSpinBox()
        self.set_chord_delay.setRange(0.0, 0.2)
        self.set_chord_delay.setSingleStep(0.005)
        self.set_chord_delay.setDecimals(3)
        self.set_chord_delay.setValue(0.0)

        self.set_rest_dur = QDoubleSpinBox()
        self.set_rest_dur.setRange(0.01, 2.0)
        self.set_rest_dur.setSingleStep(0.01)
        self.set_rest_dur.setValue(0.18)

        self.set_space_delay = QDoubleSpinBox()
        self.set_space_delay.setRange(0.0, 2.0)
        self.set_space_delay.setSingleStep(0.01)
        self.set_space_delay.setValue(0.12)

        self.set_hyphen_delay = QDoubleSpinBox()
        self.set_hyphen_delay.setRange(0.0, 2.0)
        self.set_hyphen_delay.setSingleStep(0.01)
        self.set_hyphen_delay.setValue(0.24)

        self.set_newline_delay = QDoubleSpinBox()
        self.set_newline_delay.setRange(0.0, 3.0)
        self.set_newline_delay.setSingleStep(0.01)
        self.set_newline_delay.setValue(0.25)

        self.set_bpm_scaling = QCheckBox("Scale delays automatically with BPM")
        self.set_bpm_scaling.setChecked(True)

        t_form.addRow(QLabel("Timing & Rhythm Settings"))
        t_form.addRow("Note Duration (s):", self.set_note_dur)
        t_form.addRow("Note Delay (s):", self.set_note_delay)
        t_form.addRow("Chord Delay (s):", self.set_chord_delay)
        t_form.addRow("Rest Duration (s):", self.set_rest_dur)
        t_form.addRow("Space Delay (s):", self.set_space_delay)
        t_form.addRow("Hyphen Delay (s):", self.set_hyphen_delay)
        t_form.addRow("New Line Delay (s):", self.set_newline_delay)
        t_form.addRow("", self.set_bpm_scaling)
        layout.addWidget(t_card)

        # Hotkeys
        hk_card = self._make_card()
        hk_form = QFormLayout(hk_card)
        hk_form.setContentsMargins(16, 14, 16, 14)
        hk_form.addRow(QLabel("Global Hotkeys (e.g. F4, F5, <ctrl>+p)"))

        self.hk_inputs: Dict[str, QLineEdit] = {}
        labels = {
            "play": "Play:",
            "pause_resume": "Pause / Resume:",
            "stop": "Stop:",
            "restart": "Restart:",
            "emergency_stop": "Emergency Stop:",
            "speed_up": "Increase Speed:",
            "speed_down": "Decrease Speed:",
        }
        for key, lbl in labels.items():
            inp = QLineEdit(display_hotkey_str(DEFAULT_HOTKEYS[key]))
            self.hk_inputs[key] = inp
            hk_form.addRow(lbl, inp)
        layout.addWidget(hk_card)

        # Safety & Roblox Integration
        sf_card = self._make_card()
        sf_lay = QVBoxLayout(sf_card)
        sf_lay.setContentsMargins(16, 14, 16, 14)
        sf_lay.addWidget(QLabel("Safety & Roblox Integration"))

        self.set_req_focus = QCheckBox("Require Roblox window focus during playback (Recommended)")
        self.set_req_focus.setChecked(True)
        self.set_auto_pause = QCheckBox("Auto-Pause when focus leaves Roblox")
        self.set_auto_pause.setChecked(True)
        self.set_auto_stop = QCheckBox("Auto-Stop when Roblox Player is closed")
        self.set_auto_stop.setChecked(True)

        sf_lay.addWidget(self.set_req_focus)
        sf_lay.addWidget(self.set_auto_pause)
        sf_lay.addWidget(self.set_auto_stop)

        btn_row = QHBoxLayout()
        btn_save_settings = QPushButton("Save Settings")
        btn_save_settings.setProperty("class", "Primary")
        btn_save_settings.clicked.connect(self._save_settings_from_ui)
        btn_test_kbd = QPushButton("Test Keyboard Output")
        btn_test_kbd.clicked.connect(self._run_keyboard_test)
        btn_row.addWidget(btn_save_settings)
        btn_row.addWidget(btn_test_kbd)
        btn_row.addStretch()
        sf_lay.addLayout(btn_row)
        layout.addWidget(sf_card)

        layout.addStretch()
        scroll.setWidget(page)
        return scroll

    # ------------------------------------------------------------------
    # Page 6: Help
    # ------------------------------------------------------------------
    def _build_help_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        title = QLabel("Panduan Penggunaan (Help)")
        title.setProperty("class", "SectionTitle")
        layout.addWidget(title)

        card = self._make_card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        help_text = QPlainTextEdit()
        help_text.setReadOnly(True)
        help_text.setPlainText(
            "ROBLOX AUTO PIANO PLAYER — PANDUAN CEPAT\n\n"
            "1. Menghubungkan ke Roblox\n"
            "   • Buka Roblox Player dan masuk ke game piano yang mengizinkan otomatisasi.\n"
            "   • Aplikasi akan otomatis mendeteksi Roblox (status: Detected).\n"
            "   • Pastikan jendela Roblox aktif/fokus saat countdown selesai agar tuts piano ditekan.\n\n"
            "2. Memasukkan Not Lagu\n"
            "   • Buka menu Song Browser untuk membuka SheetMusicGo, mencari lagu, atau menempel not secara manual.\n"
            "   • Anda juga dapat mengimpor file .txt atau file MIDI (.mid/.midi) melalui MIDI Importer.\n\n"
            "3. Format Not yang Didukung\n"
            "   • Not berurutan: 8 0 w t atau fgh\n"
            "   • Chord (bersamaan): [8f], [5a], fg[5h]\n"
            "   • Huruf kapital (Shift): P p P\n"
            "   • Jeda: spasi, tanda hubung (-), multi-jeda (--), dan baris baru.\n\n"
            "4. Global Hotkeys (Saat di dalam Roblox)\n"
            "   • F4 : Play\n"
            "   • F5 : Pause / Resume\n"
            "   • F6 : Stop\n"
            "   • F7 : Restart\n"
            "   • F8 : Emergency Stop (langsung menghentikan & melepas semua tuts)\n"
            "   • F9 : Percepat Speed (+0.10x)\n"
            "   • F10: Perlambat Speed (-0.10x)\n\n"
            "5. Keamanan\n"
            "   • Aplikasi menggunakan input keyboard Windows standar (SendInput), tanpa inject/exploit.\n"
            "   • Jika fokus berpindah dari Roblox, playback otomatis Pause dan semua tombol dilepaskan."
        )
        lay.addWidget(help_text)
        layout.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------
    # Logic & Event Handlers
    # ------------------------------------------------------------------
    def _current_tempo(self) -> TempoSettings:
        cd_text = self.countdown_combo.currentText().replace("s", "")
        cd_val = int(cd_text) if cd_text.isdigit() else 3
        return TempoSettings(
            bpm=self.bpm_spin.value(),
            speed=self.speed_spin.value(),
            note_duration=self.set_note_dur.value(),
            note_delay=self.set_note_delay.value(),
            chord_delay=self.set_chord_delay.value(),
            rest_duration=self.set_rest_dur.value(),
            space_delay=self.set_space_delay.value(),
            hyphen_delay=self.set_hyphen_delay.value(),
            newline_delay=self.set_newline_delay.value(),
            countdown_seconds=cd_val,
            use_bpm_scaling=self.set_bpm_scaling.isChecked(),
            pianist_style=self.style_combo.currentText().lower(),
            humanize=(self.style_combo.currentText().lower() != "mechanical"),
            smart_runs=(self.style_combo.currentText().lower() != "mechanical"),
            auto_sustain=self.sustain_check.isChecked(),
        )

    def _on_tempo_ui_changed(self) -> None:
        tempo = self._current_tempo()
        self.engine.update_tempo(tempo)
        self._update_parse_stats_label()

    def _reparse_editor(self) -> None:
        text = self.sheet_editor.toPlainText()
        self._last_parse = self.parser.parse(text)
        self._update_parse_stats_label()

        msgs: List[str] = []
        for err in self._last_parse.errors[:5]:
            msgs.append(f"Error — {err.format()}")
        for warn in self._last_parse.warnings[:3]:
            msgs.append(f"Compatibility — Line {warn.line}, Col {warn.column}: {warn.message}")

        if msgs:
            self.parse_errors_lbl.setText("\n".join(msgs))
            self.parse_errors_lbl.setVisible(True)
        else:
            self.parse_errors_lbl.setVisible(False)

    def _update_parse_stats_label(self) -> None:
        est = self._last_parse.estimate_duration(self._current_tempo())
        self.parse_stats_lbl.setText(
            f"Events: {self._last_parse.total_events} | "
            f"Notes: {self._last_parse.note_count} | "
            f"Chords: {self._last_parse.chord_count} | "
            f"Rests: {self._last_parse.rest_count} | "
            f"Errors: {self._last_parse.error_count} | "
            f"Est: {format_mm_ss(est)}"
        )

    def play_current_sheet(self) -> None:
        if self.engine.state == PlaybackState.PAUSED:
            if self.set_req_focus.isChecked():
                self.detector.focus_roblox()
            self.engine.resume()
            return
        self._reparse_editor()
        if not self._last_parse.events:
            QMessageBox.warning(self, "Empty Sheet", "Please enter or import piano notes first.")
            return
        if not self._last_parse.is_valid:
            res = QMessageBox.question(
                self,
                "Syntax Errors Found",
                f"There are {self._last_parse.error_count} syntax error(s). Play valid events anyway?",
            )
            if res != QMessageBox.Yes:
                return

        self.engine.require_roblox_focus = self.set_req_focus.isChecked()
        self.engine.auto_pause_on_focus_loss = self.set_auto_pause.isChecked()
        self.engine.auto_stop_on_roblox_close = self.set_auto_stop.isChecked()

        tempo = self._current_tempo()
        started = self.engine.start(
            self._last_parse.events,
            tempo=tempo,
            start_index=self.start_pos_spin.value(),
            loop=self.loop_check.isChecked(),
        )
        if started and self._current_song_id is not None:
            self.library.record_played(self._current_song_id)

    def _restart_playback(self) -> None:
        self._reparse_editor()
        if not self._last_parse.events:
            return
        self.engine.stop()
        self.engine.start(
            self._last_parse.events,
            tempo=self._current_tempo(),
            start_index=0,
            loop=self.loop_check.isChecked(),
        )

    def _on_playback_state(self, state: PlaybackState) -> None:
        self.lbl_playback_state.setText(f"State: {state.value}")
        if state == PlaybackState.PLAYING:
            self.lbl_playback_state.setProperty("class", "BadgeOk")
        elif state in (PlaybackState.COUNTDOWN, PlaybackState.PAUSED):
            self.lbl_playback_state.setProperty("class", "BadgeWarn")
        else:
            self.lbl_playback_state.setProperty("class", "BadgeErr")
            self.virtual_piano.clear_active_keys()
        self.lbl_playback_state.style().unpolish(self.lbl_playback_state)
        self.lbl_playback_state.style().polish(self.lbl_playback_state)

    def _on_countdown_tick(self, sec: int) -> None:
        if sec > 0:
            self.lbl_playback_state.setText(f"Starting in {sec}s...")
        else:
            self.lbl_playback_state.setText("State: PLAYING")

    def _on_playback_progress(self, prog: PlaybackProgress) -> None:
        pct = int(((prog.current_index + 1) / max(1, prog.total_events)) * 100)
        self.progress_bar.setValue(pct)
        cur_txt = prog.current_event.display if prog.current_event else "—"
        nxt_txt = prog.next_event.display if prog.next_event else "End"
        self.lbl_current_note.setText(f"Current: {cur_txt}")
        self.lbl_next_note.setText(f"Next: {nxt_txt}")
        self.lbl_notes_played.setText(f"Played: {prog.notes_played}")
        self.lbl_remaining_time.setText(f"Remaining: {format_mm_ss(prog.remaining_seconds)}")

        if prog.current_event and prog.current_event.event_type in (EventType.NOTE, EventType.CHORD):
            self.virtual_piano.set_active_keys(prog.current_event.keys)

    def _on_playback_error(self, msg: str) -> None:
        logger.warning("Playback notice: %s", msg)
        self.statusBar().showMessage(msg, 6000)

    def _on_playback_finished(self) -> None:
        self.progress_bar.setValue(100)
        self.virtual_piano.clear_active_keys()
        self.statusBar().showMessage("Playback finished.", 4000)

    def _poll_roblox_status(self) -> None:
        self._roblox_status = self.detector.detect()
        lbl = self._roblox_status.status_label
        if self._roblox_status.unsupported_reason:
            badge_cls = "BadgeErr"
        elif self._roblox_status.is_focused:
            badge_cls = "BadgeOk"
        elif self._roblox_status.is_detected:
            badge_cls = "BadgeWarn"
        else:
            badge_cls = "BadgeErr"

        for widget, prefix in (
            (self.sb_roblox_badge, "Roblox: "),
            (self.player_roblox_badge, "Roblox: "),
            (self.dash_roblox_status, ""),
        ):
            widget.setText(f"{prefix}{lbl}")
            widget.setProperty("class", badge_cls)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

        if self._roblox_status.is_detected:
            self.dash_roblox_detail.setText(
                f"Window: {self._roblox_status.window_title or 'Roblox'} (PID: {self._roblox_status.pid})"
            )
        else:
            self.dash_roblox_detail.setText("Launch Roblox Player and open a piano game.")

    def _run_keyboard_test(self) -> None:
        QMessageBox.information(
            self,
            "Keyboard Test",
            "After clicking OK, focus Notepad or a text field within 2 seconds to test keys '1 3 5 8'.",
        )
        QTimer.singleShot(2000, self._execute_keyboard_test)

    def _execute_keyboard_test(self) -> None:
        ok = self.keyboard.test_keyboard("1 3 5 8")
        if ok:
            self.statusBar().showMessage("Keyboard test sent: 1 3 5 8", 4000)
        else:
            self.detector.mark_unsupported("Synthetic keyboard input blocked by OS/target.")
            QMessageBox.warning(self, "Unsupported", "Windows/target rejected synthetic keyboard input.")

    # ------------------------------------------------------------------
    # SheetMusicGo & Imports
    # ------------------------------------------------------------------
    def _import_from_browser_url(self) -> None:
        url = self.browser_url_input.text().strip()
        res = self.smg_service.import_from_url(url)
        if res.success:
            self.browser_status_lbl.setText(f"Imported '{res.title}' successfully!")
            self._load_notes_into_player(res.title, res.notes, res.source_url, res.bpm)
            self._switch_page(2)
        else:
            self.browser_status_lbl.setText(res.message)
            QMessageBox.information(self, "SheetMusicGo Import", res.message)

    def _import_from_player_url(self) -> None:
        url = self.player_url_input.text().strip()
        res = self.smg_service.import_from_url(url)
        if res.success:
            self._load_notes_into_player(res.title, res.notes, res.source_url, res.bpm)
        else:
            QMessageBox.information(self, "SheetMusicGo Import", res.message)

    def _send_browser_paste_to_player(self) -> None:
        notes = self.browser_paste_notes.toPlainText()
        if not notes.strip():
            QMessageBox.warning(self, "Empty Notes", "Please paste piano notes first.")
            return
        title = self.browser_paste_title.text().strip() or "Pasted Song"
        self._load_notes_into_player(title, notes, self.browser_url_input.text().strip(), None)
        self._switch_page(2)

    def _load_notes_into_player(
        self,
        title: str,
        notes: str,
        source_url: str = "",
        bpm: Optional[int] = None,
        song_id: Optional[int] = None,
    ) -> None:
        self._current_song_id = song_id
        self.player_title_input.setText(title)
        self.player_url_input.setText(source_url)
        self.sheet_editor.setPlainText(notes)
        if bpm is not None:
            self.bpm_spin.setValue(max(20, min(300, bpm)))
        self._reparse_editor()

    def _import_txt_to_player(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Import Piano Sheet TXT", "", "Text Files (*.txt);;All Files (*)")
        if not path_str:
            return
        rec = self.library.import_txt(Path(path_str))
        self._load_notes_into_player(rec.title, rec.notes)
        self._switch_page(2)

    def _save_current_to_library(self) -> None:
        notes = self.sheet_editor.toPlainText()
        if not notes.strip():
            QMessageBox.warning(self, "Empty Sheet", "Cannot save an empty piano sheet.")
            return
        tempo = self._current_tempo()
        rec = SongRecord(
            id=self._current_song_id,
            title=self.player_title_input.text().strip() or "Untitled Song",
            artist="",
            source_url=self.player_url_input.text().strip(),
            notes=notes,
            bpm=tempo.bpm,
            speed=tempo.speed,
            note_duration=tempo.note_duration,
            note_delay=tempo.note_delay,
            chord_delay=tempo.chord_delay,
            rest_duration=tempo.rest_duration,
            space_delay=tempo.space_delay,
            hyphen_delay=tempo.hyphen_delay,
            newline_delay=tempo.newline_delay,
        )
        if self._current_song_id is not None and self.library.get_song(self._current_song_id):
            self.library.update_song(rec)
        else:
            self._current_song_id = self.library.add_song(rec)
        self._refresh_library_table()
        self._refresh_dashboard()
        self.statusBar().showMessage("Song saved to local library.", 4000)

    # ------------------------------------------------------------------
    # Song Library Actions
    # ------------------------------------------------------------------
    def _refresh_library_table(self) -> None:
        search = self.lib_search.text() if hasattr(self, "lib_search") else ""
        flt = self.lib_filter.currentText() if hasattr(self, "lib_filter") else "All Songs"
        songs = self.library.list_songs(
            search=search,
            favorites_only=(flt == "Favorites"),
            recent_only=(flt == "Recently Played"),
        )
        self.lib_table.setRowCount(len(songs))
        for row_idx, s in enumerate(songs):
            fav_btn = QPushButton("★" if s.is_favorite else "☆")
            fav_btn.clicked.connect(lambda _c=False, sid=s.id: self._toggle_fav(sid))
            self.lib_table.setCellWidget(row_idx, 0, fav_btn)
            self.lib_table.setItem(row_idx, 1, QTableWidgetItem(s.title))
            self.lib_table.setItem(row_idx, 2, QTableWidgetItem(s.artist))
            self.lib_table.setItem(row_idx, 3, QTableWidgetItem(str(s.bpm)))
            self.lib_table.setItem(row_idx, 4, QTableWidgetItem(str(s.play_count)))

            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(2, 2, 2, 2)
            act_l.setSpacing(4)
            b_load = QPushButton("Load")
            b_load.setProperty("class", "Primary")
            b_load.clicked.connect(lambda _c=False, rec=s: self._load_song_record(rec))
            b_edit = QPushButton("Edit")
            b_edit.clicked.connect(lambda _c=False, rec=s: self._edit_song_dialog(rec))
            b_exp = QPushButton("TXT")
            b_exp.clicked.connect(lambda _c=False, rec=s: self._export_song_txt(rec))
            b_del = QPushButton("Del")
            b_del.setProperty("class", "Danger")
            b_del.clicked.connect(lambda _c=False, sid=s.id: self._delete_song(sid))
            for b in (b_load, b_edit, b_exp, b_del):
                act_l.addWidget(b)
            self.lib_table.setCellWidget(row_idx, 5, act_w)

    def _refresh_dashboard(self) -> None:
        all_songs = self.library.list_songs()
        favs = [s for s in all_songs if s.is_favorite]
        recent = self.library.list_songs(recent_only=True)
        self.dash_songs_val.setText(str(len(all_songs)))
        self.dash_favs_val.setText(str(len(favs)))

        self.dash_recent_table.setRowCount(len(recent))
        for idx, s in enumerate(recent):
            self.dash_recent_table.setItem(idx, 0, QTableWidgetItem(s.title))
            self.dash_recent_table.setItem(idx, 1, QTableWidgetItem(str(s.bpm)))
            self.dash_recent_table.setItem(idx, 2, QTableWidgetItem(str(s.play_count)))
            btn = QPushButton("Open in Player")
            btn.setProperty("class", "Primary")
            btn.clicked.connect(lambda _c=False, rec=s: self._load_song_record(rec))
            self.dash_recent_table.setCellWidget(idx, 3, btn)

    def _load_song_record(self, rec: SongRecord) -> None:
        self._load_notes_into_player(rec.title, rec.notes, rec.source_url, rec.bpm, song_id=rec.id)
        self.speed_spin.setValue(rec.speed)
        self._switch_page(2)

    def _toggle_fav(self, song_id: Optional[int]) -> None:
        if song_id is not None:
            self.library.toggle_favorite(song_id)
            self._refresh_library_table()
            self._refresh_dashboard()

    def _add_song_dialog(self) -> None:
        dlg = SongEditDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.library.add_song(dlg.build_record())
            self._refresh_library_table()
            self._refresh_dashboard()

    def _edit_song_dialog(self, rec: SongRecord) -> None:
        dlg = SongEditDialog(self, rec)
        if dlg.exec() == QDialog.Accepted:
            self.library.update_song(dlg.build_record())
            self._refresh_library_table()
            self._refresh_dashboard()

    def _delete_song(self, song_id: Optional[int]) -> None:
        if song_id is None:
            return
        if QMessageBox.question(self, "Delete Song", "Delete this song from library?") == QMessageBox.Yes:
            self.library.delete_song(song_id)
            self._refresh_library_table()
            self._refresh_dashboard()

    def _import_txt_to_library(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Import TXT", "", "Text Files (*.txt)")
        if not path_str:
            return
        rec = self.library.import_txt(Path(path_str))
        self.library.add_song(rec)
        self._refresh_library_table()
        self._refresh_dashboard()

    def _import_json_to_library(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Import JSON", "", "JSON Files (*.json)")
        if not path_str:
            return
        for rec in self.library.import_json(Path(path_str)):
            self.library.add_song(rec)
        self._refresh_library_table()
        self._refresh_dashboard()

    def _export_library_json(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(self, "Export Library JSON", "songs.json", "JSON Files (*.json)")
        if not path_str:
            return
        self.library.export_json(self.library.list_songs(), Path(path_str))
        self.statusBar().showMessage(f"Exported library to {path_str}", 4000)

    def _export_song_txt(self, rec: SongRecord) -> None:
        path_str, _ = QFileDialog.getSaveFileName(self, "Export Song TXT", f"{rec.title}.txt", "Text Files (*.txt)")
        if not path_str:
            return
        self.library.export_txt(rec, Path(path_str))
        self.statusBar().showMessage(f"Exported {rec.title}.txt", 4000)

    # ------------------------------------------------------------------
    # MIDI Importer Actions
    # ------------------------------------------------------------------
    def _browse_midi(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Select MIDI File", "", "MIDI Files (*.mid *.midi)")
        if path_str:
            self.midi_path_edit.setText(path_str)
            self._convert_midi()

    def _convert_midi(self) -> None:
        path_str = self.midi_path_edit.text().strip()
        if not path_str or not Path(path_str).exists():
            QMessageBox.warning(self, "Invalid File", "Please choose a valid .mid or .midi file.")
            return
        try:
            res = self.midi_service.import_midi(
                Path(path_str),
                transpose_semitones=self.midi_transpose_spin.value(),
                chord_window_ms=float(self.midi_window_spin.value()),
            )
            self.midi_preview_edit.setPlainText(res.notes)
            self.midi_info_lbl.setText(
                f"Title: {res.title} | Estimated BPM: {res.bpm} | "
                f"Notes: {res.total_midi_notes} | Tracks: {res.tracks_count} | "
                f"Octave-Clamped: {res.out_of_range_clamped}"
            )
            self._last_midi_bpm = res.bpm
            self._last_midi_title = res.title
        except Exception as exc:
            QMessageBox.critical(self, "MIDI Error", f"Failed to parse MIDI: {exc}")

    def _send_midi_to_player(self) -> None:
        notes = self.midi_preview_edit.toPlainText()
        if not notes.strip():
            return
        title = getattr(self, "_last_midi_title", Path(self.midi_path_edit.text()).stem or "MIDI Song")
        bpm = getattr(self, "_last_midi_bpm", 120)
        self._load_notes_into_player(title, notes, bpm=bpm)
        self._switch_page(2)

    def _save_midi_to_library(self) -> None:
        notes = self.midi_preview_edit.toPlainText()
        if not notes.strip():
            return
        title = getattr(self, "_last_midi_title", Path(self.midi_path_edit.text()).stem or "MIDI Song")
        bpm = getattr(self, "_last_midi_bpm", 120)
        self.library.add_song(SongRecord(id=None, title=title, artist="", source_url="", notes=notes, bpm=bpm))
        self._refresh_library_table()
        self._refresh_dashboard()
        self.statusBar().showMessage(f"Saved '{title}' to library.", 4000)

    # ------------------------------------------------------------------
    # Settings & Hotkeys
    # ------------------------------------------------------------------
    def _load_settings_into_ui(self) -> None:
        s = self.library.get_all_settings()
        if "note_duration" in s:
            self.set_note_dur.setValue(float(s["note_duration"]))
        if "note_delay" in s:
            self.set_note_delay.setValue(float(s["note_delay"]))
        if "chord_delay" in s:
            self.set_chord_delay.setValue(float(s["chord_delay"]))
        if "rest_duration" in s:
            self.set_rest_dur.setValue(float(s["rest_duration"]))
        if "space_delay" in s:
            self.set_space_delay.setValue(float(s["space_delay"]))
        if "hyphen_delay" in s:
            self.set_hyphen_delay.setValue(float(s["hyphen_delay"]))
        if "newline_delay" in s:
            self.set_newline_delay.setValue(float(s["newline_delay"]))
        if "bpm_scaling" in s:
            self.set_bpm_scaling.setChecked(s["bpm_scaling"] == "1")
        if "req_focus" in s:
            self.set_req_focus.setChecked(s["req_focus"] == "1")
        if "auto_pause" in s:
            self.set_auto_pause.setChecked(s["auto_pause"] == "1")
        if "auto_stop" in s:
            self.set_auto_stop.setChecked(s["auto_stop"] == "1")

        for action, inp in self.hk_inputs.items():
            val = s.get(f"hk_{action}", DEFAULT_HOTKEYS[action])
            inp.setText(display_hotkey_str(val))

    def _save_settings_from_ui(self) -> None:
        self.library.set_setting("note_duration", str(self.set_note_dur.value()))
        self.library.set_setting("note_delay", str(self.set_note_delay.value()))
        self.library.set_setting("chord_delay", str(self.set_chord_delay.value()))
        self.library.set_setting("rest_duration", str(self.set_rest_dur.value()))
        self.library.set_setting("space_delay", str(self.set_space_delay.value()))
        self.library.set_setting("hyphen_delay", str(self.set_hyphen_delay.value()))
        self.library.set_setting("newline_delay", str(self.set_newline_delay.value()))
        self.library.set_setting("bpm_scaling", "1" if self.set_bpm_scaling.isChecked() else "0")
        self.library.set_setting("req_focus", "1" if self.set_req_focus.isChecked() else "0")
        self.library.set_setting("auto_pause", "1" if self.set_auto_pause.isChecked() else "0")
        self.library.set_setting("auto_stop", "1" if self.set_auto_stop.isChecked() else "0")

        new_bindings: Dict[str, str] = {}
        for action, inp in self.hk_inputs.items():
            self.library.set_setting(f"hk_{action}", inp.text().strip())
            new_bindings[action] = inp.text().strip()

        self.hotkeys.update_bindings(new_bindings)
        self.engine.update_tempo(self._current_tempo())
        self.statusBar().showMessage("Settings & hotkeys saved.", 4000)

    def _register_hotkeys(self) -> None:
        callbacks = {
            action: (lambda act=action: self.bridge.hotkeyAction.emit(act))
            for action in DEFAULT_HOTKEYS
        }
        self.hotkeys.set_callbacks(callbacks)
        bindings = {
            action: inp.text().strip() for action, inp in self.hk_inputs.items()
        }
        self.hotkeys.update_bindings(bindings)

    def _handle_hotkey_action(self, action: str) -> None:
        if action == "play":
            self.play_current_sheet()
        elif action == "pause_resume":
            self.engine.toggle_pause()
        elif action == "stop":
            self.engine.stop()
        elif action == "restart":
            self._restart_playback()
        elif action == "emergency_stop":
            self.engine.emergency_stop()
        elif action == "speed_up":
            self.speed_spin.setValue(min(3.0, round(self.speed_spin.value() + 0.10, 2)))
        elif action == "speed_down":
            self.speed_spin.setValue(max(0.25, round(self.speed_spin.value() - 0.10, 2)))

    def closeEvent(self, event) -> None:
        self.engine.emergency_stop()
        self.hotkeys.stop()
        super().closeEvent(event)
