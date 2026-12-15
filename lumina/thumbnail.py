"""Decode an Explorer thumbnail in a short-lived process with no window."""

from __future__ import annotations

import ctypes
import os
import struct
from ctypes import wintypes
from io import BytesIO

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PyQt6.QtGui import QGuiApplication, QImage, QImageReader

from .formats import decode_pillow, decode_raw

MAX_INPUT = 128 * 1024**2
MAX_EDGE = 1024


def render_thumbnail(data: bytes, edge: int) -> QImage:
    device = QBuffer()
    device.setData(QByteArray(data))
    device.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(device)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > edge:
        size.scale(QSize(edge, edge), Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(size)
    image = reader.read()
    if image.isNull():
        image = decode_pillow(BytesIO(data), edge)
    if image.isNull():
        image = decode_raw(BytesIO(data), edge)
    if not image.isNull() and max(image.width(), image.height()) > edge:
        image = image.scaled(edge, edge, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def main(args: list[str]) -> int:
    try:
        handle, size, edge = map(int, args)
    except ValueError:
        return 1
    if not (handle > 0 and 0 < size <= MAX_INPUT and 0 < edge <= MAX_EDGE):
        return 1

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    view = kernel.MapViewOfFile
    view.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
    view.restype = ctypes.c_void_p
    unmap = kernel.UnmapViewOfFile
    unmap.argtypes = (ctypes.c_void_p,)
    unmap.restype = wintypes.BOOL
    header = struct.Struct("<II")
    address = view(handle, 0x0002, 0, 0, size + header.size + edge * edge * 4)
    if not address:
        return 1
    try:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        app = QGuiApplication(["Lumina Thumbnail"])
        QImageReader.setAllocationLimit(128)
        image = render_thumbnail(ctypes.string_at(address, size), edge)
        if image.isNull():
            return 1
        pixels = image.constBits().asstring(image.sizeInBytes())
        ctypes.memmove(address + size, header.pack(image.width(), image.height()), header.size)
        ctypes.memmove(address + size + header.size, pixels, len(pixels))
        del app
        return 0
    finally:
        unmap(address)
