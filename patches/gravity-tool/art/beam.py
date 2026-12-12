"""Generate the energy profile for the game's Hologram material."""
from math import exp
from pathlib import Path
from PIL import Image

image = Image.new("RGBA", (128, 16))
for x in range(image.width):
    u = 2 * (x + 0.5) / image.width - 1
    glow = min(1, 0.75 * exp(-55 * u*u) + 0.29 * exp(-4 * u*u))
    for y in range(image.height):
        image.putpixel((x, y), (0, 0, round(255 * glow**(1/2.2)), 0))
image.save(Path(__file__).resolve().parents[1] / "game-mod/Effects/Beam.tga", compression="tga_rle")
