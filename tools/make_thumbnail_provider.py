"""Build the native Explorer thumbnail provider with MSVC or MinGW-w64."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "shell" / "thumbnail_provider.cpp"


def main() -> int:
    destination = Path(sys.argv[1]).resolve() / "LuminaThumbnail.dll"
    destination.parent.mkdir(parents=True, exist_ok=True)
    obj = ROOT / "build" / "thumbnail_provider.obj"
    msvc = [
        "cl", "/nologo", "/std:c++17", "/O2", "/EHsc", "/MT", "/LD", str(SOURCE),
        f"/Fo{obj}", "/link", f"/OUT:{destination}", "ole32.lib", "uuid.lib", "gdi32.lib",
    ]
    if shutil.which("cl"):
        return subprocess.call(msvc)
    gxx = shutil.which("g++")
    if gxx:
        return subprocess.call([
            gxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-shared", "-static",
            "-o", str(destination), str(SOURCE), "-lole32", "-luuid", "-lgdi32",
        ])
    finder = (Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
              / "Microsoft Visual Studio" / "Installer" / "vswhere.exe")
    if finder.is_file():
        result = subprocess.run([
            str(finder), "-latest", "-products", "*", "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath",
        ], capture_output=True, text=True, check=True)
        if result.stdout.strip():
            setup = Path(result.stdout.strip()) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
            command = f'call "{setup}" && {subprocess.list2cmdline(msvc)}'
            return subprocess.call(["cmd.exe", "/d", "/c", command])
    print("Install Visual Studio C++ Build Tools or MinGW-w64 to build Explorer thumbnails.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
