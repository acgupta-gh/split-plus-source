"""Make Split+'s icon files from the two logo SVGs.

    python tools\\make_icon.py

Writes installer\\splitplus.ico (16-256 px; 32 px and smaller from
logo-small.svg) and splitplus\\ui\\assets\\logo-<n>.png for the window and the
left panel. Run it again after changing a logo SVG, then commit the outputs:
the build uses the files, not this script (Pillow is a dev-only tool here).
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "splitplus" / "ui" / "assets"
ICO = ROOT / "installer" / "splitplus.ico"
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
PNG_SIZES = [32, 64, 128, 256]


def render(svg: Path, size: int):
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from PIL import Image

    r = QSvgRenderer(str(svg))
    if not r.isValid():
        raise SystemExit(f"cannot read {svg}")
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p)
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


def main() -> int:
    from PySide6.QtGui import QGuiApplication
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    big, small = ASSETS / "logo.svg", ASSETS / "logo-small.svg"
    frames = [render(small if s <= 32 else big, s) for s in ICO_SIZES]
    tmp = ICO.with_suffix(".ico.tmp")
    frames[-1].save(tmp, format="ICO", sizes=[(s, s) for s in ICO_SIZES],
                    append_images=frames[:-1])
    tmp.replace(ICO)
    for s in PNG_SIZES:
        out = ASSETS / f"logo-{s}.png"
        render(small if s <= 32 else big, s).save(out)
    print(f"wrote {ICO} and {len(PNG_SIZES)} PNGs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
