"""Check GitHub Releases and offer a verified installer for newer versions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from PyQt6.QtCore import QObject, QSettings, QTemporaryFile, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QMessageBox, QProgressDialog

from . import __version__

RELEASE_PAGE = "https://github.com/magicbf/Lumina/releases"
LATEST_RELEASE = "https://api.github.com/repos/magicbf/Lumina/releases/latest"
INSTALLER_NAME = "Lumina-Setup.exe"
MAX_INSTALLER_BYTES = 500 * 1024**2
MAX_METADATA_BYTES = 1024**2
AUTO_UPDATE = "autoCheckForUpdates"
PENDING_INSTALLER = "downloadedInstaller"


@dataclass(frozen=True)
class Release:
    version: str
    page: str
    download: str = ""
    digest: str = ""
    size: int = 0


def _version(tag: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"(?:v|Lumina_Setup_v)?(\d{1,8})\.(\d{1,8})(?:\.(\d{1,8}))?", tag)
    if not match:
        return None
    return (int(match[1]), int(match[2]), int(match[3] or 0))


def newer_release(data: dict, installed: str = __version__) -> Release | None:
    tag = data.get("tag_name")
    current = _version(installed)
    version = _version(tag) if isinstance(tag, str) else None
    if not version or not current or version <= current or data.get("draft") or data.get("prerelease"):
        return None

    encoded = quote(tag, safe="")
    page = f"{RELEASE_PAGE}/tag/{encoded}"
    expected_url = f"{RELEASE_PAGE}/download/{encoded}/{INSTALLER_NAME}"
    label = ".".join(map(str, version))
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict) or asset.get("name") != INSTALLER_NAME:
            continue
        digest = str(asset.get("digest") or "").lower()
        size = asset.get("size")
        if (
            asset.get("browser_download_url") == expected_url
            and re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
            and type(size) is int
            and 0 < size <= MAX_INSTALLER_BYTES
        ):
            return Release(label, page, expected_url, digest[7:], size)
    return Release(label, page)


def _installed_folder() -> Path | None:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    from .setup.ops import registered_installation

    folder = registered_installation()
    return folder if folder and Path(sys.executable).parent.resolve() == folder else None


class UpdateController(QObject):
    available_changed = pyqtSignal(bool)

    def __init__(self, window, settings: QSettings) -> None:
        super().__init__(window)
        self._window = window
        self._settings = settings
        self._cleanup_installer()
        self._network = QNetworkAccessManager(self)
        self._check_reply: QNetworkReply | None = None
        self._download_reply: QNetworkReply | None = None
        self._manual = False
        self._stopping = False
        self._release: Release | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(6 * 60 * 60 * 1000)
        self._timer.timeout.connect(self.check)
        if self.automatic:
            self._timer.start()
            QTimer.singleShot(2000, self._check_if_enabled)

    @property
    def automatic(self) -> bool:
        return self._settings.value(AUTO_UPDATE, True, type=bool)

    def set_automatic(self, enabled: bool) -> None:
        self._settings.setValue(AUTO_UPDATE, enabled)
        if enabled:
            self._timer.start()
            self.check()
        else:
            self._timer.stop()
            if self._check_reply is not None and not self._manual:
                self._check_reply.abort()

    def _check_if_enabled(self) -> None:
        if self.automatic:
            self.check()

    def _cleanup_installer(self) -> None:
        value = self._settings.value(PENDING_INSTALLER, "", type=str)
        if not value:
            return
        path = Path(value)
        if path.parent == Path(tempfile.gettempdir()) and re.fullmatch(r"Lumina-Update-[\w-]+\.exe", path.name):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                return
        self._settings.remove(PENDING_INSTALLER)

    def stop(self) -> None:
        self._stopping = True
        self._timer.stop()
        for reply in (self._check_reply, self._download_reply):
            if reply is not None:
                reply.abort()

    @staticmethod
    def _request(url: str, accept: bytes) -> QNetworkRequest:
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", f"Lumina/{__version__}".encode("ascii"))
        request.setRawHeader(b"Accept", accept)
        request.setTransferTimeout(15000)
        return request

    def check(self, manual: bool = False) -> None:
        if self._stopping:
            return
        if self._download_reply is not None:
            return
        if self._check_reply is not None:
            self._manual |= manual
            return
        self._manual = manual
        request = self._request(LATEST_RELEASE, b"application/vnd.github+json")
        request.setRawHeader(b"X-GitHub-Api-Version", b"2022-11-28")
        reply = self._network.get(request)
        self._check_reply = reply
        reply.setReadBufferSize(MAX_METADATA_BYTES + 1)

        def limit_metadata() -> None:
            if reply.bytesAvailable() > MAX_METADATA_BYTES:
                reply.abort()

        reply.readyRead.connect(limit_metadata)
        reply.finished.connect(lambda: self._checked(reply))

    def _checked(self, reply: QNetworkReply) -> None:
        self._check_reply = None
        manual, self._manual = self._manual, False
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = reply.error()
        data = bytes(reply.readAll()) if reply.isOpen() else b""
        reply.deleteLater()
        if self._stopping:
            return
        try:
            if status == 404:
                release = None
            elif error == QNetworkReply.NetworkError.NoError and len(data) <= MAX_METADATA_BYTES:
                release = newer_release(json.loads(data))
            else:
                raise ValueError("unavailable")
        except (ValueError, TypeError, AttributeError):
            if manual:
                QMessageBox.warning(self._window, "Lumina updates",
                                    "Couldn’t check GitHub for updates. Try again in a moment.")
            return

        self._release = release
        self.available_changed.emit(release is not None)
        if manual:
            if release:
                self.offer_update()
            else:
                QMessageBox.information(self._window, "Lumina updates",
                                        f"You're up to date. Lumina {__version__} is installed.")

    def offer_update(self) -> None:
        release = self._release
        if release is None or self._download_reply is not None:
            return
        folder = _installed_folder()
        box = QMessageBox(self._window)
        box.setWindowTitle("Lumina updates")
        box.setText(f"Lumina {release.version} is available.")
        box.setInformativeText(
            "Lumina will close once the installer is ready."
            if release.download and folder
            else "Open the GitHub release to get the new version."
        )
        notes = box.addButton("View release", QMessageBox.ButtonRole.ActionRole)
        install = None
        if release.download and folder:
            install = box.addButton("Download & install", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is notes:
            QDesktopServices.openUrl(QUrl(release.page))
        elif install is not None and clicked is install:
            self._download(release, folder)
        box.deleteLater()

    def _download(self, release: Release, folder: Path) -> None:
        pattern = str(Path(tempfile.gettempdir()) / "Lumina-Update-XXXXXX.exe")
        installer = QTemporaryFile(pattern, self)
        if not installer.open():
            installer.deleteLater()
            QMessageBox.warning(self._window, "Lumina updates", "Couldn’t save the installer.")
            return

        progress = QProgressDialog("Downloading the Lumina update…", "Cancel",
                                   0, release.size, self._window)
        progress.setWindowTitle("Lumina updates")
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        request = self._request(release.download, b"application/octet-stream")
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.UserVerifiedRedirectPolicy)
        reply = self._network.get(request)
        self._download_reply = reply
        reply.setReadBufferSize(512 * 1024)
        sha256 = hashlib.sha256()
        saved = 0
        cancelled = False
        write_failed = False

        def verify_redirect(url: QUrl) -> None:
            if url.scheme() == "https" and url.host() in {
                "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            }:
                reply.redirectAllowed.emit()
            else:
                reply.abort()

        def drain() -> None:
            nonlocal saved, write_failed
            chunk = bytes(reply.readAll()) if reply.isOpen() else b""
            if not chunk or cancelled or write_failed:
                return
            saved += len(chunk)
            if saved > release.size or installer.write(chunk) != len(chunk):
                write_failed = True
                if reply.isRunning():
                    reply.abort()
                return
            sha256.update(chunk)
            progress.setValue(saved)

        def cancel() -> None:
            nonlocal cancelled
            cancelled = True
            reply.abort()

        def finished() -> None:
            drain()
            self._download_reply = None
            progress.hide()
            progress.deleteLater()
            reply.deleteLater()
            if self._stopping or cancelled:
                installer.deleteLater()
                return
            if (write_failed or reply.error() != QNetworkReply.NetworkError.NoError
                    or saved != release.size or sha256.hexdigest() != release.digest
                    or not installer.flush()):
                installer.deleteLater()
                QMessageBox.warning(self._window, "Lumina updates",
                                    "Couldn’t verify the installer. Try downloading the update again.")
                return

            path = installer.fileName()
            installer.close()
            try:
                environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
                subprocess.Popen([path, "--update", str(folder)], cwd=str(folder),
                                 env=environment, close_fds=True)
            except OSError:
                installer.deleteLater()
                QMessageBox.warning(self._window, "Lumina updates", "Couldn’t open Lumina Setup.")
                return
            installer.setAutoRemove(False)
            self._settings.setValue(PENDING_INSTALLER, path)
            self._settings.sync()
            installer.deleteLater()
            self._window.close()

        progress.canceled.connect(cancel)
        reply.redirected.connect(verify_redirect)
        reply.readyRead.connect(drain)
        reply.finished.connect(finished)
        progress.show()
