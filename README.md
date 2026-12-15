![Lumina — Image viewer for Windows](assets/banner.png)

# Lumina

Lumina is a focused image viewer for 64-bit Windows 10 and 11. Double-click an
image or drop it into Lumina to open it full screen. The left and right buttons
stay visible as you move through images in the same folder. **Esc** and the
close button exit Lumina. While viewing an image, a 50% transparent black
backdrop lets the desktop show through around it.

[Download Lumina Setup from GitHub Releases](https://github.com/magicbf/Lumina/releases/latest)

## Keyboard and mouse

| Control | Action |
| --- | --- |
| ← / → | Previous or next image |
| Esc / Ctrl+Q | Close Lumina |
| Ctrl+O | Open another image |
| F11 | Switch between full screen and a window |
| Mouse wheel / + / − | Zoom |
| 0 / 1 | Fit to window / actual size |
| Drag on a zoomed image | Pan |

You can also open a folder from the command line to start with its first image,
or drop multiple files to view just that selection.

## Image formats and Explorer

Lumina opens PNG, JPEG, **WebP**, GIF, BMP, TIFF, SVG, ICO, AVIF, HEIC/HEIF,
JPEG XL, JPEG 2000, PSD, QOI, DDS, and many other formats. The installer includes
LibRaw for common camera RAW files such as DNG, CR2/CR3, NEF, ARW, RAF, and RW2.
Animated GIF and WebP play in the viewer. Some variants and damaged or
password-protected files depend on the underlying decoders.

Choose **Use Lumina for pictures** in Setup to register Lumina with Windows.
Pick Lumina for the extensions you want in **Settings → Apps → Default apps**.
Explorer’s Type column then shows labels such as **JPG image**, **PNG image**,
and **WEBP image**. If an extension still uses Lumina’s shared v1 association,
choose Lumina again for that extension so Windows applies the new type.

When Explorer requests a thumbnail for a Lumina-associated file, Lumina tries
the Windows thumbnail decoder first, then its bundled decoders. Explorer’s view
and thumbnail settings determine when thumbnails are shown.

## Updates

Lumina checks GitHub Releases automatically and shows **Update available** when
a newer stable version is published. Choose whether to download and install it.
Lumina verifies the installer against GitHub’s SHA-256 digest before running it.

Use **Options → Automatically check for updates** to turn background checks off.
**Options → Check for updates** works at any time.

## Run or build from source

Use 64-bit Python 3.11 or newer. Building the Windows thumbnail provider
also requires the Visual Studio C++ Build Tools or MinGW-w64.

```bat
python -m pip install -r requirements.txt
python main.py
python main.py photo.webp
```

```bat
python -m pip install -r requirements-dev.txt
build_installer.bat
```

The installer is written to `dist\Lumina-Setup.exe`. To package just the viewer,
run `build_exe.bat` and use `dist\Lumina\Lumina.exe` with its accompanying files.
The installer uses `%LOCALAPPDATA%\Programs\Lumina` by default and supports
per-user installation. Uninstall from **Settings → Apps → Installed apps**.

Lumina writes diagnostic logs to `%LOCALAPPDATA%\Lumina\logs\lumina.log`.
