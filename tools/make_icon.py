"""Build the multi-resolution Windows icon from the shared Lumina mark."""

from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def main() -> None:
    with Image.open(ASSETS / "lumina-logo.png") as image:
        image.save(ASSETS / "lumina.ico", sizes=[(size, size) for size in SIZES])


if __name__ == "__main__":
    main()
