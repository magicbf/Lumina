"""Lumina's single image-viewer window."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QByteArray, QEvent, QPoint, QSettings, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import native
from .canvas import ImageCanvas
from .formats import IMAGE_FILTER, IMAGE_SUFFIXES
from .icons import IconButton, LogoMark, PillButton
from .theme import ACCENT, SURFACE
from .ui import AboutDialog, Divider, DropOverlay, ElideLabel, add_action, make_menu
from .updates import UpdateController


class ViewerHeader(QFrame):
    def mousePressEvent(self, event) -> None:  # noqa: N802
        window = self.window()
        if event.button() == Qt.MouseButton.LeftButton and not window.isFullScreen():
            handle = window.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        window = self.window()
        if event.button() == Qt.MouseButton.LeftButton and not window.isFullScreen():
            window._toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowMinMaxButtonsHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Lumina")
        self.setMinimumSize(580, 360)
        self.resize(1060, 690)
        self.setAcceptDrops(True)
        self._settings = QSettings("Lumina", "LuminaViewer")
        self._paths: list[Path] = []
        self._index = -1
        self._was_maximized = False

        self.updates = UpdateController(self, self._settings)
        self._build_ui()
        self._bind_shortcuts()
        saved = self._settings.value("viewerGeometry")
        if isinstance(saved, QByteArray):
            self.restoreGeometry(saved)
        native.apply_dark_window(self)
        native.set_border_colour(self, SURFACE)

    def start(self, target: str | None = None) -> None:
        if target and self.open_paths([Path(target)]):
            return
        self.show()
        if target:
            self._welcome_hint.setText("No image found. Choose an image to open.")

    def _build_ui(self) -> None:
        self._shell = QFrame()
        self._shell.setObjectName("viewerShell")
        self.setCentralWidget(self._shell)
        layout = QVBoxLayout(self._shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._header = self._build_header()
        layout.addWidget(self._header)

        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_welcome())
        self._pages.addWidget(self._build_stage())
        layout.addWidget(self._pages, 1)
        self._footer = self._build_footer()
        self._footer.hide()
        layout.addWidget(self._footer)
        self._size_grip = QSizeGrip(self._shell)
        self._drop = DropOverlay(self)

    def _build_header(self) -> QWidget:
        header = ViewerHeader()
        header.setObjectName("viewerHeader")
        header.setFixedHeight(64)
        row = QHBoxLayout(header)
        row.setContentsMargins(24, 0, 19, 0)
        row.setSpacing(11)
        row.addWidget(LogoMark(20, opacity=0.65))
        brand = QLabel("Lumina")
        brand.setObjectName("viewerBrand")
        row.addWidget(brand)

        self._title_rule = Divider()
        self._title_rule.hide()
        row.addWidget(self._title_rule)
        title_block = QWidget()
        title_block.setFixedHeight(35)
        titles = QVBoxLayout(title_block)
        titles.setContentsMargins(3, 0, 0, 0)
        titles.setSpacing(1)
        self._name = ElideLabel()
        self._name.setObjectName("viewerFilename")
        self._folder = ElideLabel()
        self._folder.setObjectName("viewerSecondary")
        titles.addWidget(self._name)
        titles.addWidget(self._folder)
        row.addWidget(title_block, 1, Qt.AlignmentFlag.AlignVCenter)

        self._update_button = PillButton("Update available", height=33, variant="accent")
        self._update_button.clicked.connect(self.updates.offer_update)
        self._update_button.hide()
        self.updates.available_changed.connect(self._update_button.setVisible)
        row.addWidget(self._update_button)
        self._options = PillButton("Options", chevron=True, height=33)
        self._options.clicked.connect(self._show_options)
        row.addWidget(self._options)
        self._minimize = IconButton("min", size=34, tooltip="Minimize")
        self._minimize.clicked.connect(self.showMinimized)
        row.addWidget(self._minimize)
        self._maximize = IconButton("max", size=34, tooltip="Maximize")
        self._maximize.clicked.connect(self._toggle_maximized)
        row.addWidget(self._maximize)
        self._close = IconButton("close", size=36, danger=True, tooltip="Close Lumina (Esc)")
        self._close.clicked.connect(self.close)
        row.addWidget(self._close)
        return header

    def _build_welcome(self) -> QWidget:
        welcome = QWidget()
        column = QVBoxLayout(welcome)
        column.setContentsMargins(24, 26, 24, 26)
        column.setSpacing(12)
        center = Qt.AlignmentFlag.AlignHCenter
        column.addStretch(1)
        column.addWidget(LogoMark(92), 0, center)
        title = QLabel("Open an image")
        title.setObjectName("welcomeTitle")
        column.addWidget(title, 0, center)
        self._welcome_hint = QLabel("Drop an image here or choose a file.")
        self._welcome_hint.setObjectName("welcomeHint")
        column.addWidget(self._welcome_hint, 0, center)
        column.addSpacing(10)
        choose = PillButton("Choose image", icon="image", height=43, font_px=14, variant="accent")
        choose.clicked.connect(self.open_image)
        column.addWidget(choose, 0, center)
        column.addStretch(1)
        return welcome

    def _build_stage(self) -> QWidget:
        stage = QWidget()
        row = QHBoxLayout(stage)
        row.setContentsMargins(20, 17, 20, 16)
        row.setSpacing(16)
        middle = Qt.AlignmentFlag.AlignVCenter
        previous, self._prev = self._arrow("chevron-left", "Previous image (Left)", -1)
        row.addWidget(previous, 0, middle)

        image_area = QWidget()
        surface = QGridLayout(image_area)
        surface.setContentsMargins(0, 0, 0, 0)
        self.canvas = ImageCanvas(image_area)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.canvas.imageLoaded.connect(self._refresh_info)
        self.canvas.zoomChanged.connect(self._zoom_changed)
        surface.addWidget(self.canvas, 0, 0)
        self._image_message = QLabel()
        self._image_message.setObjectName("imageMessage")
        self._image_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_message.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        surface.addWidget(self._image_message, 0, 0, Qt.AlignmentFlag.AlignCenter)
        row.addWidget(image_area, 1)

        following, self._next = self._arrow("chevron-right", "Next image (Right)", 1)
        row.addWidget(following, 0, middle)
        return stage

    def _arrow(self, icon: str, hint: str, direction: int) -> tuple[QFrame, IconButton]:
        frame = QFrame()
        frame.setObjectName("edgeControl")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(2, 2, 2, 2)
        button = IconButton(icon, size=47, icon_size=24, radius=11, color=ACCENT, tooltip=hint)
        button.clicked.connect(lambda: self._step(direction))
        layout.addWidget(button)
        return frame, button

    def _build_footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("viewerFooter")
        footer.setFixedHeight(63)
        row = QHBoxLayout(footer)
        row.setContentsMargins(24, 0, 22, 0)
        row.setSpacing(10)

        info = QHBoxLayout()
        info.setSpacing(9)
        self._format = QLabel()
        self._format.setObjectName("viewerFormat")
        self._details = ElideLabel()
        self._details.setObjectName("viewerSecondary")
        info.addWidget(self._format, 0, Qt.AlignmentFlag.AlignVCenter)
        info.addWidget(self._details, 1)
        row.addLayout(info, 1)

        position = QHBoxLayout()
        position.setSpacing(9)
        self._position = QLabel()
        self._position.setObjectName("viewerPosition")
        position.addWidget(self._position)
        self._progress = QProgressBar()
        self._progress.setObjectName("viewerProgress")
        self._progress.setTextVisible(False)
        self._progress.setAccessibleName("Position in image sequence")
        self._progress.setFixedSize(55, 3)
        position.addWidget(self._progress)
        row.addLayout(position)

        right = QHBoxLayout()
        right.setSpacing(4)
        right.addStretch()
        for glyph, hint, action in (
            ("minus", "Zoom out (-)", lambda: self.canvas.zoom_by(0.8)),
            (None, "Zoom level", self._show_zoom_menu),
            ("plus", "Zoom in (+)", lambda: self.canvas.zoom_by(1.25)),
            ("fit", "Fit to window (0)", self.canvas.fit),
        ):
            if glyph is None:
                self._zoom = PillButton("100%", height=29, tooltip=hint)
                self._zoom.setFixedWidth(61)
                button = self._zoom
            else:
                button = IconButton(glyph, size=32, tooltip=hint)
            button.clicked.connect(action)
            right.addWidget(button)
        row.addLayout(right, 1)
        return footer

    def _bind_shortcuts(self) -> None:
        for key, action in (
            ("Escape", self.close),
            ("Ctrl+Q", self.close),
            ("Ctrl+O", self.open_image),
            ("Left", lambda: self._step(-1)),
            ("Right", lambda: self._step(1)),
            ("F11", self.toggle_fullscreen),
            ("0", self.canvas.fit),
            ("1", self.canvas.actual_size),
            ("+", lambda: self.canvas.zoom_by(1.25)),
            ("=", lambda: self.canvas.zoom_by(1.25)),
            ("-", lambda: self.canvas.zoom_by(0.8)),
        ):
            QShortcut(QKeySequence(key), self).activated.connect(action)

    def open_image(self) -> None:
        start = str(self._paths[self._index].parent) if self._paths else str(Path.home() / "Pictures")
        selected, _ = QFileDialog.getOpenFileName(self, "Open an image", start, IMAGE_FILTER)
        if selected:
            self.open_paths([Path(selected)])

    def open_paths(self, paths: list[Path]) -> bool:
        if not paths:
            return False
        paths = [path.absolute() for path in paths]
        first = paths[0]
        if len(paths) == 1:
            directory = first if first.is_dir() else first.parent
            try:
                paths = [
                    path for path in directory.iterdir()
                    if path.suffix.lower() in IMAGE_SUFFIXES and path.is_file()
                ]
            except OSError:
                paths = []
            if first.is_file():
                if first not in paths:
                    paths.append(first)
            elif paths and first.is_dir():
                first = min(paths, key=lambda path: path.name.casefold())
            else:
                return False
        else:
            paths = [path for path in paths if path.is_file()]
            if not paths:
                return False
            first = paths[0]
        had_image = bool(self._paths)
        self._paths = sorted(dict.fromkeys(paths), key=lambda path: path.name.casefold())
        if not had_image:
            self._shell.setProperty("viewing", True)
            self._shell.style().unpolish(self._shell)
            self._shell.style().polish(self._shell)
            self._shell.update()
        self._pages.setCurrentIndex(1)
        self._footer.show()
        self._title_rule.show()
        self._show_image(self._paths.index(first))
        if not had_image and not self.isFullScreen():
            self.toggle_fullscreen()
        return True

    def _show_image(self, index: int, step: int = 1) -> None:
        self._index = index
        path = self._paths[index]
        self.setWindowTitle(f"{path.name} — Lumina")
        self._name.set_full_text(path.name)
        self._name.setToolTip(path.name)
        self._folder.set_full_text(path.parent.name or str(path.parent))
        self._folder.setToolTip(str(path.parent))
        self._format.setText(path.suffix[1:].upper())
        total = len(self._paths)
        self._position.setText(f"{index + 1} of {total}")
        self._progress.setRange(0, total)
        self._progress.setValue(index + 1)
        self._progress.setVisible(total > 1)
        self._prev.setEnabled(index > 0)
        self._next.setEnabled(index + 1 < total)
        neighbours = [index + step, index - step, index + step * 2]
        prefetch = [str(self._paths[i]) for i in neighbours if 0 <= i < total]
        self.canvas.set_image(str(path), prefetch=prefetch)
        self._refresh_info()

    def _step(self, direction: int) -> None:
        index = self._index + direction
        if 0 <= index < len(self._paths):
            self._show_image(index, direction)

    def _refresh_info(self, *_args) -> None:
        if self._index < 0:
            return
        state = self.canvas.state()
        self._image_message.setText(
            "Lumina couldn’t open this image." if state == "failed" else "Loading image…"
        )
        self._image_message.setVisible(state in ("loading", "failed"))
        width, height = self.canvas.source_size()
        detail = f"{width:,} × {height:,}" if width and height else ""
        try:
            size = self._paths[self._index].stat().st_size
            scaled = f"{size / 1024**2:.1f} MB" if size >= 1024**2 else f"{size / 1024:.1f} KB"
            detail = "   /   ".join(filter(None, (detail, scaled)))
        except OSError:
            pass
        self._details.set_full_text(detail)
        self._details.setToolTip(detail)
        self._zoom_changed(self.canvas.zoom_percent())

    def _zoom_changed(self, percent: int) -> None:
        self._zoom.setText(f"{percent}%")
        self._zoom.setEnabled(self.canvas.state() == "ready")

    def _show_zoom_menu(self) -> None:
        menu = make_menu(self)
        add_action(menu, "Fit to window", self.canvas.fit)
        add_action(menu, "Actual size", self.canvas.actual_size)
        menu.addSeparator()
        for value in (50, 100, 200, 400):
            add_action(menu, f"{value}%", lambda _checked, n=value: self.canvas.set_zoom_percent(n))
        menu.exec(self._zoom.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 6)))
        menu.deleteLater()

    def _show_options(self) -> None:
        menu = make_menu(self)
        add_action(menu, "Open image…", self.open_image, shortcut="Ctrl+O")
        add_action(menu, "Exit full screen" if self.isFullScreen() else "Full screen",
                   self.toggle_fullscreen, shortcut="F11")
        if self._paths:
            menu.addSeparator()
            path = str(self._paths[self._index])
            add_action(menu, "Copy file path", lambda: QApplication.clipboard().setText(path))
            add_action(menu, "Show in Explorer", lambda: native.reveal_in_explorer(path))
        menu.addSeparator()
        automatic = menu.addAction("Automatically check for updates")
        automatic.setCheckable(True)
        automatic.setChecked(self.updates.automatic)
        automatic.toggled.connect(self.updates.set_automatic)
        add_action(menu, "Check for updates…", lambda: self.updates.check(manual=True))
        add_action(menu, "About Lumina", lambda: AboutDialog(self).exec())
        menu.exec(self._options.mapToGlobal(self._options.rect().bottomLeft()))
        menu.deleteLater()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._was_maximized = self.isMaximized()
            self._settings.setValue("viewerGeometry", self.saveGeometry())
            self.showFullScreen()

    def _toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "_maximize"):
            self._minimize.setVisible(not self.isFullScreen())
            self._maximize.setVisible(not self.isFullScreen())
            maximized = self.isMaximized()
            label = "Restore" if maximized else "Maximize"
            self._maximize.set_icon("restore" if maximized else "max")
            self._maximize.setToolTip(label)
            self._maximize.setAccessibleName(label)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_size_grip"):
            grip = self._size_grip
            grip.move(self.width() - grip.width(), self.height() - grip.height())

    @staticmethod
    def _dropped_paths(mime) -> list[Path]:
        return [Path(url.toLocalFile()) for url in mime.urls()
                if url.isLocalFile() and Path(url.toLocalFile()).is_file()]

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._dropped_paths(event.mimeData()):
            self._drop.setGeometry(self.rect())
            self._drop.show()
            self._drop.raise_()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._drop.hide()

    def dropEvent(self, event) -> None:  # noqa: N802
        self._drop.hide()
        paths = self._dropped_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.open_paths(paths) if self.isVisible() else None)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.isFullScreen():
            self._settings.setValue("viewerGeometry", self.saveGeometry())
        self.canvas.release()
        self.updates.stop()
        super().closeEvent(event)
