"""Install / uninstall operations (no UI).  Everything is per-user (HKCU).

Kept free of PyQt-widget and Pillow imports so the installer stays small.
"""

from __future__ import annotations

import filecmp
import os
import shutil
import subprocess
import sys
import tempfile
import winreg
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import __version__
from ..image_types import ASSOC_EXTS

APP_NAME = "Lumina"
EXE_NAME = "Lumina.exe"
LEGACY_PROG_ID = "Lumina.Image"
THUMBNAIL_IID = "{E357FCCD-A995-4576-B01F-234630154E96}"
THUMBNAIL_CLSID = "{10FAA219-1089-40F9-A891-2D064AEA742C}"
WIC_THUMBNAIL_CLSID = "{C7657C4A-9F68-40FA-A4DF-96BC08EB3551}"
THUMBNAIL_DLL = "LuminaThumbnail.dll"
PUBLISHER = "Lumina"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Lumina"
CAPABILITIES_KEY = r"Software\Lumina\Capabilities"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

Progress = Callable[[float, str], None]


class SetupError(Exception):
    """A problem worth showing to the user as-is."""


@dataclass
class InstallOptions:
    directory: str
    start_menu: bool = True
    desktop: bool = True
    associate: bool = True
    upgrade: bool = False


# -- locations ---------------------------------------------------------------
def default_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return str(Path(base) / "Programs" / APP_NAME)


def _known_dir(kind: str) -> Path:
    from PyQt6.QtCore import QStandardPaths

    location = {
        "desktop": QStandardPaths.StandardLocation.DesktopLocation,
        "start": QStandardPaths.StandardLocation.ApplicationsLocation,
    }[kind]
    return Path(QStandardPaths.writableLocation(location))


def shortcut_paths() -> dict[str, Path]:
    return {
        "start_menu": _known_dir("start") / f"{APP_NAME}.lnk",
        "desktop": _known_dir("desktop") / f"{APP_NAME}.lnk",
    }


def payload_path() -> Path:
    """The zipped app folder bundled inside Setup.exe."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] / "dist"))
    return root / "payload.zip"


def payload_size(path: Path | None = None) -> int:
    """Uncompressed size of the payload in bytes (0 if missing)."""
    path = path or payload_path()
    try:
        with zipfile.ZipFile(path) as archive:
            return sum(info.file_size for info in archive.infolist())
    except (OSError, zipfile.BadZipFile):
        return 0


def _read(root: int, key: str, name: str | None = None) -> str:
    try:
        with winreg.OpenKey(root, key) as handle:
            return str(winreg.QueryValueEx(handle, name)[0])
    except OSError:
        return ""


def registered_installation() -> Path | None:
    value = _read(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, "InstallLocation")
    if not value:
        return None
    folder = Path(value).resolve()
    return folder if (folder / EXE_NAME).is_file() else None


def upgrade_options(directory: Path) -> InstallOptions:
    if directory.resolve() != registered_installation():
        raise SetupError("This folder is not the registered Lumina installation.")
    associated = _read(winreg.HKEY_CURRENT_USER, CAPABILITIES_KEY, "ApplicationName") == APP_NAME
    return InstallOptions(str(directory), start_menu=False, desktop=False,
                          associate=associated, upgrade=True)


def legacy_associations_present() -> bool:
    user_choices = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"
    return any(_read(winreg.HKEY_CURRENT_USER, rf"{user_choices}\{ext}\UserChoice", "ProgId")
               == LEGACY_PROG_ID for ext in ASSOC_EXTS)


# -- install -----------------------------------------------------------------
def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _make_shortcut(lnk: Path, target: Path, workdir: Path) -> None:
    lnk.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
        f"{_ps_quote(str(lnk))});"
        f"$s.TargetPath={_ps_quote(str(target))};"
        f"$s.WorkingDirectory={_ps_quote(str(workdir))};"
        f"$s.IconLocation={_ps_quote(str(target) + ',0')};"
        "$s.Description='Lumina image viewer';$s.Save()"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0 or not lnk.exists():
        raise SetupError(f"Could not create the shortcut {lnk.name}.")


def _set(
    root: int, key: str, name: str | None, value: str | bytes, kind: int = winreg.REG_SZ
) -> None:
    with winreg.CreateKeyEx(root, key, 0, winreg.KEY_SET_VALUE) as handle:
        winreg.SetValueEx(handle, name, 0, kind, value)


def _notify_shell() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


def _prog_id(ext: str) -> str:
    return f"Lumina.Image.{ext[1:].upper()}"


def _thumbnail_name() -> str:
    return f"LuminaThumbnail-{__version__}.dll"


def register_file_types(exe: Path) -> None:
    """Offer Lumina per extension and attach its image thumbnail provider."""
    hkcu = winreg.HKEY_CURRENT_USER
    classes = r"Software\Classes"
    command = f'"{exe}" "%1"'
    dll = exe.with_name(_thumbnail_name())
    provider = WIC_THUMBNAIL_CLSID
    if dll.is_file():
        server = rf"{classes}\CLSID\{THUMBNAIL_CLSID}\InprocServer32"
        _set(hkcu, server, None, str(dll))
        _set(hkcu, server, "ThreadingModel", "Apartment")
        provider = THUMBNAIL_CLSID

    def register_type(prog_id: str, label: str) -> None:
        key = rf"{classes}\{prog_id}"
        _set(hkcu, key, None, label)
        _set(hkcu, key, "FriendlyTypeName", label)
        _set(hkcu, key, "PerceivedType", "image")
        _set(hkcu, rf"{key}\DefaultIcon", None, f"{exe},0")
        _set(hkcu, rf"{key}\shell\open\command", None, command)
        _set(hkcu, rf"{key}\ShellEx\{THUMBNAIL_IID}", None, provider)

    # Windows protects existing UserChoice records. Keep v1's handler functional
    # until the user picks Lumina again from Default apps.
    if _read(hkcu, rf"{classes}\{LEGACY_PROG_ID}\shell\open\command"):
        register_type(LEGACY_PROG_ID, "Image")

    app_key = rf"{classes}\Applications\{EXE_NAME}"
    _set(winreg.HKEY_CURRENT_USER, rf"{app_key}\shell\open\command", None, command)
    _set(winreg.HKEY_CURRENT_USER, f"{app_key}", "FriendlyAppName", APP_NAME)

    _set(winreg.HKEY_CURRENT_USER, CAPABILITIES_KEY, "ApplicationName", APP_NAME)
    _set(
        winreg.HKEY_CURRENT_USER,
        CAPABILITIES_KEY,
        "ApplicationDescription",
        "A fast, frameless image viewer",
    )
    for ext in ASSOC_EXTS:
        prog_id = _prog_id(ext)
        register_type(prog_id, f"{ext[1:].upper()} image")
        open_with = rf"{classes}\{ext}\OpenWithProgids"
        _delete_value(hkcu, open_with, LEGACY_PROG_ID)
        _set(
            hkcu,
            open_with,
            prog_id,
            b"",
            winreg.REG_NONE,
        )
        _set(hkcu, rf"{CAPABILITIES_KEY}\FileAssociations", ext, prog_id)
        _set(winreg.HKEY_CURRENT_USER, rf"{app_key}\SupportedTypes", ext, "")
    _set(
        winreg.HKEY_CURRENT_USER,
        r"Software\RegisteredApplications",
        APP_NAME,
        CAPABILITIES_KEY,
    )
    _notify_shell()


def _register_uninstall(directory: Path, exe: Path, size_kb: int) -> None:
    values = {
        "DisplayName": APP_NAME,
        "DisplayVersion": __version__,
        "Publisher": PUBLISHER,
        "DisplayIcon": str(exe),
        "InstallLocation": str(directory),
        "UninstallString": f'"{exe}" --uninstall',
        "QuietUninstallString": f'"{exe}" --uninstall --silent',
    }
    for name, value in values.items():
        _set(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, name, value)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_SET_VALUE) as h:
        winreg.SetValueEx(h, "EstimatedSize", 0, winreg.REG_DWORD, int(size_kb))
        winreg.SetValueEx(h, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(h, "NoRepair", 0, winreg.REG_DWORD, 1)


def _replace_app(stage: Path, directory: Path) -> None:
    """Replace the program files together, restoring the old files if a move fails."""
    roots = ("_internal", EXE_NAME, _thumbnail_name())
    backup = Path(tempfile.mkdtemp(prefix=".lumina-backup-", dir=directory.parent))
    moved: list[str] = []
    backups: list[str] = []
    try:
        for name in roots:
            incoming, target = stage / name, directory / name
            if not incoming.exists():
                continue
            if (name == _thumbnail_name() and target.is_file()
                    and filecmp.cmp(incoming, target, shallow=False)):
                continue
            if target.exists():
                target.rename(backup / name)
                backups.append(name)
            incoming.rename(target)
            moved.append(name)
    except OSError as error:
        try:
            for name in reversed(moved):
                (directory / name).rename(stage / name)
            for name in reversed(backups):
                (backup / name).rename(directory / name)
        except OSError as rollback_error:
            raise SetupError(f"Setup could not restore the previous files. The backup is at {backup}.") from rollback_error
        backup.rmdir()
        raise SetupError("Could not replace the app files. Close Lumina and try again.") from error
    shutil.rmtree(backup, ignore_errors=True)


def install(
    options: InstallOptions,
    progress: Progress = lambda fraction, text: None,
    payload: Path | None = None,
) -> Path:
    """Copy the app, create shortcuts and registry entries.  Returns the exe."""
    payload = payload or payload_path()
    if not payload.is_file():
        raise SetupError("The installer is missing its application files.")
    directory = Path(options.directory).expanduser()
    exe = directory / EXE_NAME
    if options.upgrade and directory.resolve() != registered_installation():
        raise SetupError("This folder is not the registered Lumina installation.")

    progress(0.0, "Preparing…")
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SetupError(f"Cannot create {directory}:\n{error.strerror or error}") from error

    from PyQt6.QtCore import QLockFile

    lock = QLockFile(str(directory / ".lumina-install.lock"))
    if not lock.tryLock():
        raise SetupError("Lumina Setup is already working in this folder.")
    try:
        _install_payload(payload, directory, options, progress)
    finally:
        lock.unlock()
    return exe


def _install_payload(payload: Path, directory: Path, options: InstallOptions, progress: Progress) -> None:
    exe = directory / EXE_NAME
    try:
        with tempfile.TemporaryDirectory(prefix=".lumina-stage-", dir=directory.parent) as temp:
            stage = Path(temp).resolve()
            with zipfile.ZipFile(payload) as archive:
                members = archive.infolist()
                total = max(1, sum(member.file_size for member in members))
                done = 0
                for member in members:
                    relative = Path(member.filename)
                    if (relative.is_absolute() or any(":" in part for part in relative.parts)
                            or ".." in relative.parts):
                        raise SetupError("The installer contains an invalid file path.")
                    target = stage / relative
                    if member.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as source, target.open("wb") as sink:
                        shutil.copyfileobj(source, sink, 1024 * 256)
                    done += member.file_size
                    progress(0.82 * done / total, f"Preparing {relative.name}")
            if not ((stage / EXE_NAME).is_file() and (stage / "_internal").is_dir()):
                raise SetupError("The installer is missing its application files.")
            if (stage / THUMBNAIL_DLL).is_file():
                (stage / THUMBNAIL_DLL).rename(stage / _thumbnail_name())
            progress(0.87, "Installing application files…")
            _replace_app(stage, directory)
    except (OSError, zipfile.BadZipFile) as error:
        raise SetupError(f"Could not prepare the new Lumina files:\n{error}") from error

    progress(0.90, "Creating shortcuts…")
    paths = shortcut_paths()
    if options.start_menu:
        _make_shortcut(paths["start_menu"], exe, directory)
    if options.desktop:
        _make_shortcut(paths["desktop"], exe, directory)

    progress(0.95, "Registering with Windows…")
    if options.associate:
        register_file_types(exe)
    _register_uninstall(directory, exe, total // 1024)
    progress(1.0, "Done")


# -- uninstall ---------------------------------------------------------------
def _delete_tree(root: int, key: str) -> None:
    try:
        with winreg.OpenKey(root, key, 0, winreg.KEY_ALL_ACCESS) as handle:
            while True:
                try:
                    child = winreg.EnumKey(handle, 0)
                except OSError:
                    break
                _delete_tree(root, rf"{key}\{child}")
        winreg.DeleteKey(root, key)
    except OSError:
        pass


def _delete_value(root: int, key: str, name: str) -> None:
    try:
        with winreg.OpenKey(root, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.DeleteValue(handle, name)
    except OSError:
        pass


def uninstall(
    directory: Path,
    remove_settings: bool = False,
    progress: Progress = lambda fraction, text: None,
) -> None:
    """Remove shortcuts, registry entries and (after we exit) the app folder."""
    progress(0.1, "Removing shortcuts…")
    for path in shortcut_paths().values():
        try:
            path.unlink()
        except OSError:
            pass

    progress(0.35, "Removing Windows registration…")
    hkcu = winreg.HKEY_CURRENT_USER
    for ext in ASSOC_EXTS:
        open_with = rf"Software\Classes\{ext}\OpenWithProgids"
        _delete_value(hkcu, open_with, _prog_id(ext))
        _delete_value(hkcu, open_with, LEGACY_PROG_ID)
        _delete_tree(hkcu, rf"Software\Classes\{_prog_id(ext)}")
    _delete_tree(hkcu, rf"Software\Classes\{LEGACY_PROG_ID}")
    _delete_tree(hkcu, rf"Software\Classes\CLSID\{THUMBNAIL_CLSID}")
    _delete_tree(hkcu, rf"Software\Classes\Applications\{EXE_NAME}")
    _delete_value(hkcu, r"Software\RegisteredApplications", APP_NAME)
    _delete_tree(hkcu, CAPABILITIES_KEY)
    _delete_tree(hkcu, UNINSTALL_KEY)

    progress(0.6, "Cleaning up…")
    if remove_settings:
        _delete_tree(hkcu, r"Software\Lumina")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            shutil.rmtree(Path(local) / "Lumina", ignore_errors=True)
    _notify_shell()

    progress(1.0, "Done")


def schedule_folder_removal(directory: Path) -> None:
    """Delete *directory* once this process (which may live in it) has exited.

    Call it as the very last thing, right before quitting.
    """
    if not directory.exists():
        return
    # A throw-away batch file avoids cmd's awkward quoting rules.  It waits for
    # our process to exit (the app's own DLLs are locked until then), retries,
    # and finally deletes itself.
    import tempfile

    script = Path(tempfile.gettempdir()) / "lumina-uninstall-cleanup.bat"
    script.write_text(
        "@echo off\r\n"
        "ping -n 3 127.0.0.1 >nul\r\n"
        f'rmdir /s /q "{directory}"\r\n'
        f'if exist "{directory}" ping -n 4 127.0.0.1 >nul\r\n'
        f'if exist "{directory}" rmdir /s /q "{directory}"\r\n'
        '(goto) 2>nul & del "%~f0"\r\n',
        encoding="oem",  # what cmd.exe reads batch files as
        errors="replace",
    )
    subprocess.Popen(
        ["cmd", "/c", str(script)],
        creationflags=NO_WINDOW,
        close_fds=True,
    )


def open_default_apps_settings() -> None:
    """Jump to Windows' Default apps page for Lumina (user confirms there)."""
    for uri in (
        f"ms-settings:defaultapps?registeredAppUser={APP_NAME}",
        "ms-settings:defaultapps",
    ):
        try:
            os.startfile(uri)  # noqa: S606
            return
        except OSError:
            continue
