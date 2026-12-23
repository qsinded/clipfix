"""Draws icon.ico.   uv run --with pillow python win/icon.py"""
import os
from PIL import Image, ImageDraw
im = Image.new("RGBA", (1024, 1024)); d = ImageDraw.Draw(im); k = 32
box = lambda *b: [x * k for x in b]
d.rounded_rectangle(box(0, 0, 32, 32), 7 * k, "#15171b"); d.rounded_rectangle(box(7, 4, 25, 28), 3 * k, "#ffd23f")
d.rounded_rectangle(box(7, 4, 25, 10), 3 * k, "#ffffff"); d.rectangle(box(7, 8, 25, 10), "#ffffff"); d.polygon(box(13, 13, 13, 23, 21, 18), "#15171b")
im.resize((256, 256), Image.LANCZOS).save(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico"), sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
