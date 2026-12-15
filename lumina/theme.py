"""Palette and Qt styles shared by the viewer and installer."""

from __future__ import annotations

from string import Template

from PyQt6.QtGui import QFontDatabase

INK = "#09141D"
SURFACE = "#101C27"
SURFACE_ALT = "#162632"
ELEVATED = "#1C303D"
TEXT = "#F0F6F5"
TEXT_DIM = "#B3C5C9"
TEXT_FAINT = "#829CA4"
ACCENT = "#9FE0CC"
ACCENT_BRIGHT = "#C4F5E4"
ACCENT_DEEP = "#77BAAC"
APRICOT = "#FFC394"
DANGER = "#FF9C96"

UI_FALLBACKS = (
    "Segoe UI Variable Text",
    "Segoe UI",
    "Inter",
    "Noto Sans",
)


def pick_ui_font() -> str:
    available = set(QFontDatabase.families())
    return next((family for family in UI_FALLBACKS if family in available), "Sans Serif")


_QSS = Template(
    """
QWidget {
    color: $TEXT;
    font-family: "$FAMILY";
    font-size: 13px;
}
QLabel { background: transparent; }
QFrame#viewerShell {
    background: qradialgradient(cx: 0.5, cy: 0.44, fx: 0.5, fy: 0.44, radius: 0.78,
                                stop: 0 #152733, stop: 0.62 $INK, stop: 1 #070F17);
}
QFrame#viewerShell[viewing="true"] {
    background: rgba(0, 0, 0, 128);
}
QFrame#viewerHeader {
    background: $SURFACE;
    border-bottom: 1px solid #263D47;
}
QFrame#viewerFooter {
    background: $SURFACE;
    border-top: 1px solid #263D47;
}
QFrame#vsep { background: #35505B; border: 0; }
QFrame#edgeControl {
    background: $SURFACE;
    border: 1px solid #304A56;
    border-radius: 14px;
}
QLabel#viewerBrand { color: $TEXT_DIM; font-size: 14px; font-weight: 600; }
QLabel#viewerFilename { font-size: 14px; font-weight: 600; }
QLabel#viewerSecondary { color: $TEXT_DIM; font-size: 11px; }
QLabel#viewerPosition { color: $TEXT; font-size: 12px; }
QLabel#viewerFormat {
    color: $ACCENT;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 6px;
    background: #1D333B;
    border-radius: 4px;
}
QProgressBar#viewerProgress {
    background: #35505B;
    border: none;
    border-radius: 1px;
}
QProgressBar#viewerProgress::chunk { background: $ACCENT; border-radius: 1px; }
QLabel#welcomeTitle { font-size: 36px; font-weight: 600; }
QLabel#welcomeHint { font-size: 14px; color: $TEXT_DIM; }
QLabel#imageMessage {
    color: $TEXT_DIM;
    background: $SURFACE;
    border: 1px solid #304A56;
    border-radius: 9px;
    padding: 10px 16px;
}
QMenu {
    background-color: $SURFACE_ALT;
    border: 1px solid #35505B;
    border-radius: 9px;
    padding: 6px;
}
QMenu::item { padding: 8px 26px 8px 26px; border-radius: 5px; }
QMenu::item:selected { background: #2A484F; color: $TEXT; }
QMenu::item:disabled { color: $TEXT_FAINT; }
QMenu::separator { height: 1px; background: #35505B; margin: 5px 8px; }
QMenu::indicator { width: 14px; height: 14px; }
QMenu::indicator:checked { background: $ACCENT; border-radius: 3px; }
QMenu::indicator:unchecked { border: 1px solid $TEXT_FAINT; border-radius: 3px; }
QDialog { background: $SURFACE_ALT; }
QDialog QPushButton {
    background: $ELEVATED;
    border: 1px solid #3C5865;
    border-radius: 6px;
    padding: 7px 12px;
}
QDialog QPushButton:hover, QDialog QPushButton:focus { border-color: $ACCENT; }
QToolTip {
    background: $ELEVATED;
    color: $TEXT;
    border: 1px solid #3C5865;
    padding: 5px 8px;
    font-size: 12px;
}
"""
)


def base_qss(family: str | None = None) -> str:
    return _QSS.substitute(
        FAMILY=family or pick_ui_font(),
        INK=INK,
        SURFACE=SURFACE,
        SURFACE_ALT=SURFACE_ALT,
        ELEVATED=ELEVATED,
        TEXT=TEXT,
        TEXT_DIM=TEXT_DIM,
        TEXT_FAINT=TEXT_FAINT,
        ACCENT=ACCENT,
    )
