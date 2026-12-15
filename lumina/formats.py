"""Image decoders. Qt handles common formats before Pillow or LibRaw is needed."""

from __future__ import annotations

from io import BytesIO

from PyQt6.QtGui import QImage

from .image_types import PILLOW_SUFFIXES, QT_SUFFIXES, RAW_SUFFIXES

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = ImageOps = None

try:
    import rawpy
except ImportError:
    rawpy = None

PILLOW_FORMATS: list[str] = []
IMAGE_SUFFIXES = set(QT_SUFFIXES)
if Image is not None:
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except ImportError:
        pass
    try:
        import pillow_jxl  # noqa: F401 - registers JPEG XL with Pillow
    except ImportError:
        pass
    registered = Image.registered_extensions()
    IMAGE_SUFFIXES.update(PILLOW_SUFFIXES.intersection(registered))
    PILLOW_FORMATS = sorted({registered[ext] for ext in IMAGE_SUFFIXES
                             if ext in registered and registered[ext] in Image.OPEN})
if rawpy is not None:
    IMAGE_SUFFIXES.update(RAW_SUFFIXES)

_PATTERNS = " ".join(f"*{ext}" for ext in sorted(IMAGE_SUFFIXES))
IMAGE_FILTER = f"Images ({_PATTERNS});;All files (*)"


def _from_pillow(image, edge: int | None = None) -> QImage:
    image = ImageOps.exif_transpose(image)
    if edge:
        image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    has_alpha = "A" in image.getbands() or "transparency" in image.info
    mode = "RGBA" if has_alpha else "RGB"
    image = image.convert(mode)
    width, height = image.size
    layout = QImage.Format.Format_RGBA8888 if has_alpha else QImage.Format.Format_RGB888
    return QImage(image.tobytes(), width, height, width * len(mode), layout).copy()


def decode_pillow(source: str | BytesIO, edge: int | None = None) -> QImage:
    if Image is not None:
        try:
            with Image.open(source, formats=PILLOW_FORMATS) as opened:
                return _from_pillow(opened, edge)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass
    return QImage()


def decode_raw(source: str | BytesIO, edge: int | None = None) -> QImage:
    if rawpy is None:
        return QImage()
    if isinstance(source, BytesIO):
        source.seek(0)
    try:
        with rawpy.imread(source) as raw:
            if edge and Image is not None:
                try:
                    thumbnail = raw.extract_thumb()
                    if thumbnail.format == rawpy.ThumbFormat.JPEG:
                        return decode_pillow(BytesIO(thumbnail.data), edge)
                    if thumbnail.format == rawpy.ThumbFormat.BITMAP:
                        return _from_pillow(Image.fromarray(thumbnail.data), edge)
                except rawpy.LibRawError:
                    pass
            rgb = raw.postprocess(use_camera_wb=True, half_size=edge is not None)
    except (rawpy.LibRawError, OSError, ValueError):
        return QImage()
    height, width, _ = rgb.shape
    return QImage(rgb.tobytes(), width, height, width * 3, QImage.Format.Format_RGB888).copy()
