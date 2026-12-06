"""Icons for the desktop shortcuts: the UI's favicon (scissors on a pink rounded square) and a grey "stop" one.
python make_icon.py <folder>  →  clipforge.ico, clipforge-stop.ico"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = 256
FONTS = ("/mnt/c/Windows/Fonts/seguisym.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def tile(colour: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, SIZE - 8, SIZE - 8), radius=56, fill=colour)
    return image, draw


def scissors() -> Image.Image:
    image, draw = tile("#ff4d6d")
    for path in FONTS:
        try:
            font = ImageFont.truetype(path, 160)
        except OSError:
            continue
        if font.getmask("\u2702").getbbox():  # the font really has the glyph
            draw.text((SIZE / 2, SIZE / 2), "\u2702", font=font, fill="white", anchor="mm")
            return image
    font = ImageFont.load_default(110)
    draw.text((SIZE / 2, SIZE / 2), "CF", font=font, fill="white", anchor="mm")
    return image


def stop() -> Image.Image:
    image, draw = tile("#4a4f5a")
    draw.rounded_rectangle((84, 84, SIZE - 84, SIZE - 84), radius=14, fill="white")
    return image


if __name__ == "__main__":
    out = Path(sys.argv[1])
    scissors().save(out / "clipforge.ico", sizes=SIZES)
    stop().save(out / "clipforge-stop.ico", sizes=SIZES)
