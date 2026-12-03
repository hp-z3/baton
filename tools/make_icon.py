"""Generate the Agent Sync app icon ("relay cards": an ink plate, one session card handed over another,
coral relay arrow) from SVG, rendered by system Chrome through Playwright.

    python3 tools/make_icon.py        # needs Google Chrome + `pip install playwright` (no browser download)

Writes:
  app/Resources/icon_1024.png   1024px master (full detail)
  app/Resources/AppIcon.icns    full detail for >=64px, a simplified drawing for 16/32px
  app/Web/img/app.png           64px simplified drawing (title bar, favicon)
"""
import math, os, pathlib, shutil, subprocess, tempfile
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES = ROOT / "app" / "Resources"
WEB_IMG = ROOT / "app" / "Web" / "img"

DEFS = """<defs>
  <filter id="plateShadow" x="-20%" y="-20%" width="140%" height="140%">
    <feDropShadow dx="0" dy="12" stdDeviation="14" flood-color="#3C301E" flood-opacity=".30"/></filter>
  <filter id="cardShadow" x="-30%" y="-30%" width="160%" height="160%">
    <feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000" flood-opacity=".35"/></filter>
  <linearGradient id="ink" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2E2B27"/><stop offset="1" stop-color="#161513"/></linearGradient>
  <linearGradient id="coral" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#EE6A40"/><stop offset="1" stop-color="#D9481F"/></linearGradient>
  <radialGradient id="glow" cx=".3" cy=".15" r=".8"><stop offset="0" stop-color="#fff" stop-opacity=".10"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
</defs>"""

# macOS icon grid: 824px plate centred on the 1024 canvas, corner radius ~185.
PLATE = """<rect x="100" y="100" width="824" height="824" rx="185" fill="url(#ink)" filter="url(#plateShadow)"/>
<rect x="100" y="100" width="824" height="824" rx="185" fill="url(#glow)"/>
<rect x="101.5" y="101.5" width="821" height="821" rx="183.5" fill="none" stroke="#fff" stroke-opacity=".07" stroke-width="3"/>"""


def head(x, y, ang_deg, size, color="#DD4E24"):
    """Filled arrow head with its tip at (x, y), pointing along ang_deg (screen coordinates)."""
    a = math.radians(ang_deg)
    bx, by = x - size * math.cos(a), y - size * math.sin(a)
    px, py = -math.sin(a) * size * .62, math.cos(a) * size * .62
    return (f'<path d="M{x:.1f} {y:.1f} L{bx + px:.1f} {by + py:.1f} L{bx - px:.1f} {by - py:.1f} Z" '
            f'fill="{color}" stroke="{color}" stroke-width="10" stroke-linejoin="round"/>')


FULL = PLATE + """
<g transform="rotate(-10 400 430)">
  <rect x="236" y="300" width="368" height="262" rx="46" fill="#DCD6C9"/>
  <rect x="280" y="352" width="196" height="24" rx="12" fill="#B9B2A4"/>
  <rect x="280" y="398" width="262" height="18" rx="9" fill="#C8C1B3"/>
  <rect x="280" y="434" width="214" height="18" rx="9" fill="#C8C1B3"/>
</g>
<g transform="rotate(6 600 610)" filter="url(#cardShadow)">
  <rect x="396" y="470" width="408" height="292" rx="50" fill="#FFFDF8"/>
  <rect x="440" y="522" width="16" height="96" rx="8" fill="url(#coral)"/>
  <rect x="482" y="522" width="236" height="28" rx="14" fill="#1C1B19"/>
  <rect x="482" y="574" width="270" height="18" rx="9" fill="#CFC9BC"/>
  <rect x="482" y="608" width="206" height="18" rx="9" fill="#CFC9BC"/>
  <rect x="616" y="690" width="140" height="34" rx="17" fill="#FCEDE7"/>
</g>
<path d="M598 262 C 712 214, 812 284, 812 398" fill="none" stroke="url(#coral)" stroke-width="40" stroke-linecap="round"/>
""" + head(818, 470, 88, 66)

# 16/32px: same composition, bigger shapes, no text lines, thicker arrow, so it stays legible.
SMALL = PLATE.replace('filter="url(#plateShadow)"', '') + """
<g transform="rotate(-10 380 420)">
  <rect x="196" y="268" width="400" height="290" rx="58" fill="#CFC8BA"/>
</g>
<g transform="rotate(6 600 620)">
  <rect x="374" y="446" width="456" height="330" rx="64" fill="#FFFDF8"/>
  <rect x="430" y="510" width="34" height="140" rx="17" fill="#E4572E"/>
  <rect x="500" y="510" width="250" height="52" rx="26" fill="#1C1B19"/>
</g>
<path d="M580 236 C 716 176, 838 262, 836 392" fill="none" stroke="#E4572E" stroke-width="76" stroke-linecap="round"/>
""" + head(842, 494, 89, 104, "#E4572E")

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:transparent}svg{display:block}</style></head>
<body><svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 1024 1024">%s%s</svg></body></html>"""


def render(pg, body, px, path, tmp):
    f = pathlib.Path(tmp).resolve() / f"_{px}_{abs(hash(body)) % 10**8}.html"
    f.write_text(PAGE % (px, px, DEFS, body), encoding="utf8")
    pg.set_viewport_size({"width": px, "height": px})
    pg.goto(f.as_uri())
    pg.screenshot(path=str(path), omit_background=True)


def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="agentsync-icon-"))
    iconset = tmp / "AppIcon.iconset"
    iconset.mkdir()
    # (file name, pixel size); pixel sizes <= 32 use the simplified drawing.
    entries = [(f"icon_{s}x{s}.png", s) for s in (16, 32, 128, 256, 512)] + \
              [(f"icon_{s}x{s}@2x.png", s * 2) for s in (16, 32, 128, 256, 512)]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(device_scale_factor=1)
        for name, px in entries:
            render(pg, SMALL if px <= 32 else FULL, px, iconset / name, tmp)
        render(pg, FULL, 1024, RES / "icon_1024.png", tmp)
        render(pg, SMALL, 64, WEB_IMG / "app.png", tmp)
        b.close()
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(RES / "AppIcon.icns")], check=True)
    shutil.rmtree(tmp)
    for f in (RES / "icon_1024.png", RES / "AppIcon.icns", WEB_IMG / "app.png"):
        print(f"wrote {f.relative_to(ROOT)} ({f.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
