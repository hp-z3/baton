"""Generate AgentSync app icon (1024px master + .icns) with Pillow + numpy. Run: python3 tools/make_icon.py"""
import math, os, subprocess, shutil
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "App", "Resources")
os.makedirs(OUT, exist_ok=True)

S = 4
N = 1024 * S
u = S


def diag_gradient(size, c1, c2):
    """Exact diagonal gradient, no rotation artefacts."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    t = ((x + y) / (2 * (size - 1)))[..., None]
    a = np.array(c1, np.float32); b = np.array(c2, np.float32)
    arr = a + (b - a) * t
    return Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")


def radial_glow(size, cx, cy, radius, strength):
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    dist = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / radius
    a = np.clip(1 - dist, 0, 1) ** 2 * strength
    arr = np.zeros((size, size, 4), np.uint8)
    arr[..., :3] = 255
    arr[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


art = 824 * S
off = (N - art) // 2
mask = rounded_mask(art, 185 * S)

canvas = Image.new("RGBA", (N, N), (0, 0, 0, 0))

# drop shadow
shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
shadow.paste(Image.new("RGBA", (art, art), (12, 14, 50, 110)), (off, off + 14 * S), mask)
canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(20 * S)))

# plate: indigo -> teal, soft top-left glow, all clipped by the rounded mask
plate = diag_gradient(art, (74, 58, 200), (20, 184, 200))
plate = Image.alpha_composite(plate, radial_glow(art, art * 0.28, art * 0.18, art * 0.75, 0.30))
layer = Image.new("RGBA", (N, N), (0, 0, 0, 0))
layer.paste(plate, (off, off), mask)
canvas = Image.alpha_composite(canvas, layer)


def bubble_layer(x, y, w, h, r, fill, tail_left):
    """Own layer so alpha is composited properly (ImageDraw would overwrite)."""
    lay = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    dd = ImageDraw.Draw(lay)
    dd.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=fill)
    tx = x + (r * 1.0 if tail_left else w - r * 1.0)
    sgn = 1 if tail_left else -1
    dd.polygon([(tx, y + h - r * 0.6), (tx + sgn * r * 0.95, y + h - r * 0.6), (tx, y + h + r * 0.8)], fill=fill)
    return lay


# back bubble: translucent; front bubble: solid white with soft shadow
back = bubble_layer(236 * u, 262 * u, 360 * u, 270 * u, 80 * u, (255, 255, 255, 105), True)
front = bubble_layer(412 * u, 396 * u, 376 * u, 290 * u, 84 * u, (255, 255, 255, 255), False)
front_shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
front_shadow.paste((20, 20, 80, 90), (0, 8 * u), front.split()[3])
front_shadow = front_shadow.filter(ImageFilter.GaussianBlur(14 * u))

canvas = Image.alpha_composite(canvas, back)
canvas = Image.alpha_composite(canvas, front_shadow)
canvas = Image.alpha_composite(canvas, front)

# exchange arrows: each arrow is ONE closed polygon (band along the arc + head), so there are no seams
d = ImageDraw.Draw(canvas)
cx, cy, R = 600 * u, 548 * u, 86 * u
col = (64, 72, 205, 255)
half = 15 * u          # half stroke width
head_w = 40 * u        # half width of arrow head base
head_a = 34            # head length in degrees along the arc


def arrow(a_start, a_end):
    """Clockwise arrow along the circle from a_start to a_end (degrees, screen coords)."""
    base_end = a_end - head_a
    steps = 40
    outer, inner = [], []
    for i in range(steps + 1):
        a = math.radians(a_start + (base_end - a_start) * i / steps)
        outer.append((cx + (R + half) * math.cos(a), cy + (R + half) * math.sin(a)))
        inner.append((cx + (R - half) * math.cos(a), cy + (R - half) * math.sin(a)))
    ab = math.radians(base_end)
    ah = math.radians(a_end)
    head_out = (cx + (R + head_w) * math.cos(ab), cy + (R + head_w) * math.sin(ab))
    head_in = (cx + (R - head_w) * math.cos(ab), cy + (R - head_w) * math.sin(ab))
    tip = (cx + R * math.cos(ah), cy + R * math.sin(ah))
    poly = outer + [head_out, tip, head_in] + inner[::-1]
    d.polygon(poly, fill=col)


arrow(200, 335)
arrow(20, 155)

master = canvas.resize((1024, 1024), Image.LANCZOS)
master.save(os.path.join(OUT, "icon_1024.png"))

iconset = os.path.join(OUT, "AppIcon.iconset")
shutil.rmtree(iconset, ignore_errors=True)
os.makedirs(iconset)
for base in (16, 32, 128, 256, 512):
    master.resize((base, base), Image.LANCZOS).save(os.path.join(iconset, f"icon_{base}x{base}.png"))
    master.resize((base * 2, base * 2), Image.LANCZOS).save(os.path.join(iconset, f"icon_{base}x{base}@2x.png"))
subprocess.run(["iconutil", "-c", "icns", iconset, "-o", os.path.join(OUT, "AppIcon.icns")], check=True)
shutil.rmtree(iconset)
print("icon written")
