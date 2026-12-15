"""Regression coverage for the Windows installer handoff."""

import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import QEventLoop, QSettings, QTimer, QUrl
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from lumina import updates
from lumina.update_files import remove_after_setup


@unittest.skipUnless(sys.platform == "win32", "Windows executable sharing rules")
class InstallerHandoffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_verified_download_can_start_as_a_windows_process(self):
        with tempfile.TemporaryDirectory() as working:
            folder = Path(working)
            settings = QSettings(str(folder / "updater.ini"), QSettings.Format.IniFormat)
            settings.setValue(updates.AUTO_UPDATE, False)
            window = QWidget()
            controller = updates.UpdateController(window, settings)
            source = Path(os.environ["SystemRoot"]) / "System32" / "where.exe"
            payload = source.read_bytes()
            release = updates.Release(
                "2.2.0", updates.RELEASE_PAGE, QUrl.fromLocalFile(str(source)).toString(),
                hashlib.sha256(payload).hexdigest(), len(payload),
            )
            loop = QEventLoop()
            timeout = QTimer()
            timeout.setSingleShot(True)
            timeout.timeout.connect(loop.quit)
            real_popen = subprocess.Popen
            launches = []

            def launch(args, **options):
                # Launch the downloaded bytes for real to catch Windows file locks.
                # where.exe is a harmless native executable that never installs anything.
                with real_popen([args[0], "/q", "where.exe"], **options) as process:
                    launches.append((args, process.wait(timeout=5)))
                QTimer.singleShot(0, loop.quit)

            def failed(*args):
                QTimer.singleShot(0, loop.quit)

            with (patch.object(updates.tempfile, "gettempdir", return_value=str(folder)),
                  patch.object(updates.subprocess, "Popen", side_effect=launch),
                  patch.object(controller, "_launch_failed", side_effect=failed) as launch_failed,
                  patch.object(QMessageBox, "warning", side_effect=failed) as warning):
                try:
                    controller._download(release, folder)
                    timeout.start(10000)
                    loop.exec()
                    launch_failed.assert_not_called()
                    warning.assert_not_called()
                    self.assertEqual(len(launches), 1)
                    args, code = launches[0]
                    self.assertEqual(code, 0)
                    self.assertEqual(args[1:], ["--update", str(folder)])
                    self.assertEqual(settings.value(updates.PENDING_INSTALLER), args[0])
                    controller._cleanup_installer()
                    self.assertFalse(Path(args[0]).exists())
                    self.assertFalse(list(folder.glob("Lumina-Update-*.part")))
                finally:
                    timeout.stop()
                    controller.stop()

    def test_cleanup_waits_for_windows_to_release_the_installer(self):
        with tempfile.TemporaryDirectory() as working:
            folder = Path(working)
            installer = folder / "Lumina-Update-cleanup.exe"
            manual = folder / "Lumina-Setup.exe"
            installer.touch()
            manual.touch()
            with (patch.object(updates.tempfile, "gettempdir", return_value=str(folder)),
                  installer.open("rb") as setup_file):
                self.assertFalse(remove_after_setup(str(installer), timeout=0))
                self.assertTrue(installer.exists())
                unlock = threading.Timer(0.1, setup_file.close)
                unlock.start()
                try:
                    self.assertTrue(remove_after_setup(str(installer), timeout=5))
                finally:
                    unlock.join()
                self.assertFalse(installer.exists())
                self.assertFalse(remove_after_setup(str(manual), timeout=0))
                self.assertTrue(manual.exists())


if __name__ == "__main__":
    unittest.main()
