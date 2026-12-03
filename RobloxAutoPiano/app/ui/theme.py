"""Modern dark black/navy/blue QSS theme for Roblox Auto Piano Player."""

DARK_THEME_QSS = """
QMainWindow, QWidget {
    background-color: #070B14;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

/* Sidebar */
#Sidebar {
    background-color: #0B1120;
    border-right: 1px solid #1E293B;
}

#AppLogo {
    color: #F8FAFC;
    font-size: 16px;
    font-weight: 700;
    padding: 4px 0px;
}

#AppSubtitle {
    color: #64748B;
    font-size: 11px;
}

QPushButton.NavButton {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 10px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}

QPushButton.NavButton:hover {
    background-color: #131C31;
    color: #F8FAFC;
}

QPushButton.NavButton[active="true"] {
    background-color: #1D4ED8;
    color: #FFFFFF;
    font-weight: 600;
}

/* Cards */
QFrame.Card {
    background-color: #0F172A;
    border: 1px solid #1E293B;
    border-radius: 12px;
}

QLabel.SectionTitle {
    color: #F8FAFC;
    font-size: 18px;
    font-weight: 700;
}

QLabel.CardTitle {
    color: #CBD5E1;
    font-size: 13px;
    font-weight: 600;
}

QLabel.Muted {
    color: #94A3B8;
    font-size: 12px;
}

/* Status Badges */
QLabel.BadgeOk {
    background-color: rgba(16, 185, 129, 0.16);
    color: #34D399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    border-radius: 8px;
    padding: 4px 10px;
    font-weight: 600;
}

QLabel.BadgeWarn {
    background-color: rgba(245, 158, 11, 0.16);
    color: #FBBF24;
    border: 1px solid rgba(245, 158, 11, 0.35);
    border-radius: 8px;
    padding: 4px 10px;
    font-weight: 600;
}

QLabel.BadgeErr {
    background-color: rgba(239, 68, 68, 0.16);
    color: #F87171;
    border: 1px solid rgba(239, 68, 68, 0.35);
    border-radius: 8px;
    padding: 4px 10px;
    font-weight: 600;
}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #090F1D;
    color: #F1F5F9;
    border: 1px solid #1E293B;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #2563EB;
}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #3B82F6;
}

QPlainTextEdit#SheetEditor {
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 13px;
    line-height: 1.5;
}

/* Buttons */
QPushButton {
    background-color: #1E293B;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #283548;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #172033;
}

QPushButton:disabled {
    background-color: #0F172A;
    color: #475569;
    border-color: #1E293B;
}

QPushButton.Primary {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
}

QPushButton.Primary:hover {
    background-color: #3B82F6;
}

QPushButton.Success {
    background-color: #059669;
    border: 1px solid #10B981;
    color: #FFFFFF;
}

QPushButton.Success:hover {
    background-color: #10B981;
}

QPushButton.Danger {
    background-color: #DC2626;
    border: 1px solid #EF4444;
    color: #FFFFFF;
}

QPushButton.Danger:hover {
    background-color: #EF4444;
}

/* Sliders */
QSlider::groove:horizontal {
    height: 6px;
    background: #1E293B;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #3B82F6;
    border: 2px solid #93C5FD;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
}

QSlider::sub-page:horizontal {
    background: #2563EB;
    border-radius: 3px;
}

/* ProgressBar */
QProgressBar {
    background-color: #0B1120;
    border: 1px solid #1E293B;
    border-radius: 6px;
    text-align: center;
    color: #E2E8F0;
    height: 14px;
    font-size: 11px;
}

QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #38BDF8);
    border-radius: 5px;
}

/* Tables */
QTableWidget {
    background-color: #0B1120;
    border: 1px solid #1E293B;
    border-radius: 10px;
    gridline-color: #1E293B;
    selection-background-color: #1D4ED8;
}

QHeaderView::section {
    background-color: #0F172A;
    color: #94A3B8;
    border: none;
    border-bottom: 1px solid #1E293B;
    padding: 8px;
    font-weight: 600;
}

QScrollBar:vertical {
    background: #070B14;
    width: 10px;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: #1E293B;
    border-radius: 5px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #334155;
}
"""
