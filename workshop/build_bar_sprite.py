"""Generates the native 1:1 pixel-art freshness bar spritesheet and Starbound `.frames` file.

Produces:
  - `mod/interface/sbfs/freshness_bar.png` (168x24: 12 fill widths x 6 color tiers, each 14x4)
  - `mod/interface/sbfs/freshness_bar.frames`
  - `dist/bar_preview_inspect.png` (local-only visual inspection sheet, ignored by Git)
"""

from __future__ import annotations

import io
import json
import pathlib
import struct
from typing import Any

from PIL import Image, ImageDraw

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "mod" / "interface" / "sbfs"
DIST_DIR = PROJECT_ROOT / "dist"
STARBOUND_PAK = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common\Starbound\assets\packed.pak")

FRAME_W = 14
FRAME_H = 4
STEPS = 12

BORDER = (14, 18, 26, 240)
TRACK_TOP = (36, 42, 56, 232)
TRACK_BOT = (22, 26, 36, 238)

# 6-stop freshness gradient: vivid emerald (100%) -> green -> lime -> yellow -> orange -> red (critical)
COLOR_TIERS: list[tuple[str, tuple[int, int, int, int], tuple[int, int, int, int]]] = [
    ("emerald", (142, 255, 168, 255), (30, 214, 84, 255)),
    ("green", (176, 245, 122, 255), (86, 198, 34, 255)),
    ("lime", (232, 248, 120, 255), (168, 204, 24, 255)),
    ("yellow", (255, 242, 130, 255), (240, 184, 24, 255)),
    ("orange", (255, 194, 108, 255), (235, 107, 20, 255)),
    ("red", (255, 132, 132, 255), (220, 36, 36, 255)),
]


def draw_bar_frame(
    px: Any,
    ox: int,
    oy: int,
    fill_width: int,
    hi: tuple[int, int, int, int],
    main: tuple[int, int, int, int],
) -> None:
    """Draws a single 14x4 rounded metallic capsule with 2px shaded fill."""
    # Row 0 & Row 3: top/bottom dark borders with transparent rounded corners
    for x in range(1, FRAME_W - 1):
        px[ox + x, oy + 0] = BORDER
        px[ox + x, oy + 3] = BORDER

    # Left & right vertical dark borders on rows 1..2
    px[ox + 0, oy + 1] = BORDER
    px[ox + 0, oy + 2] = BORDER
    px[ox + FRAME_W - 1, oy + 1] = BORDER
    px[ox + FRAME_W - 1, oy + 2] = BORDER

    # Interior 12x2 fill & recessed track
    for i in range(STEPS):
        x = ox + 1 + i
        if i < fill_width:
            px[x, oy + 1] = hi
            px[x, oy + 2] = main
        else:
            px[x, oy + 1] = TRACK_TOP
            px[x, oy + 2] = TRACK_BOT


def build_spritesheet() -> tuple[Image.Image, dict[str, Any]]:
    sheet = Image.new("RGBA", (FRAME_W * STEPS, FRAME_H * len(COLOR_TIERS)), (0, 0, 0, 0))
    px = sheet.load()

    names: list[list[str]] = []
    for row_idx, (tier_name, hi, main) in enumerate(COLOR_TIERS):
        row_names: list[str] = []
        for step in range(1, STEPS + 1):
            draw_bar_frame(px, (step - 1) * FRAME_W, row_idx * FRAME_H, step, hi, main)
            row_names.append(f"{tier_name}.{step}")
        names.append(row_names)

    frames_json = {
        "frameGrid": {
            "size": [FRAME_W, FRAME_H],
            "dimensions": [STEPS, len(COLOR_TIERS)],
            "names": names,
        }
    }
    return sheet, frames_json


def build_inspection_preview(sheet: Image.Image) -> None:
    """Renders a 6x zoomed mock inventory strip on real Starbound slots for visual review."""
    if not STARBOUND_PAK.exists():
        return

    def read_varint(f: Any) -> int:
        res = 0
        while True:
            b = f.read(1)[0]
            res = (res << 7) | (b & 0x7F)
            if not (b & 0x80):
                return res

    def read_str(f: Any) -> str:
        return f.read(read_varint(f)).decode("utf-8", errors="replace")

    def read_sbon(f: Any) -> Any:
        t = f.read(1)[0]
        if t == 1:
            return None
        if t == 2:
            return struct.unpack(">d", f.read(8))[0]
        if t == 3:
            return f.read(1)[0] != 0
        if t == 4:
            return read_varint(f)
        if t == 5:
            return read_str(f)
        if t == 6:
            return [read_sbon(f) for _ in range(read_varint(f))]
        if t == 7:
            return {read_str(f): read_sbon(f) for _ in range(read_varint(f))}
        raise ValueError(t)

    with open(STARBOUND_PAK, "rb") as f:
        assert f.read(8) == b"SBAsset6"
        f.seek(struct.unpack(">Q", f.read(8))[0])
        assert f.read(5) == b"INDEX"
        for _ in range(read_varint(f)):
            read_str(f)
            read_sbon(f)
        index = {read_str(f): (struct.unpack(">Q", f.read(8))[0], struct.unpack(">Q", f.read(8))[0]) for _ in range(read_varint(f))}

        def load_img(p: str) -> Image.Image:
            off, ln = index[p]
            f.seek(off)
            return Image.open(io.BytesIO(f.read(ln))).convert("RGBA")

        slot = load_img("/interface/inventory/empty.png")
        tomato = load_img("/items/generic/produce/tomatoicon.png")
        potato = load_img("/items/generic/food/tier1/bakedpotato.png")
        meat = load_img("/items/generic/meat/cookedalienmeat.png")
        bread = load_img("/items/generic/food/tier1/bread.png")

    samples = [
        (tomato, 0, 12),  # emerald 100%
        (tomato, 1, 10),  # green ~83%
        (potato, 2, 8),   # lime ~67%
        (bread, 3, 6),    # yellow ~50%
        (meat, 4, 4),     # orange ~33%
        (meat, 5, 2),     # red ~17%
    ]

    scale = 6
    w = len(samples) * 20 + 8
    h = 28
    small = Image.new("RGBA", (w, h), (24, 28, 38, 255))
    for i, (food, row, step) in enumerate(samples):
        x0 = 4 + i * 20
        y0 = 5
        small.alpha_composite(slot, (x0, y0))
        small.alpha_composite(food, (x0 + 1, y0 + 1))
        bar = sheet.crop(((step - 1) * FRAME_W, row * FRAME_H, step * FRAME_W, (row + 1) * FRAME_H))
        # Position [0, 7] in Starbound (top edge of the 16x16 icon area inside the 18x18 slot)
        small.alpha_composite(bar, (x0 + 2, y0 + 1))

    big = small.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    big.save(DIST_DIR / "bar_preview_inspect.png")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sheet, frames = build_spritesheet()
    png_path = OUT_DIR / "freshness_bar.png"
    frames_path = OUT_DIR / "freshness_bar.frames"

    sheet.save(png_path, format="PNG", optimize=True)
    frames_path.write_text(json.dumps(frames, indent=2) + "\n", encoding="utf-8")
    build_inspection_preview(sheet)

    print(f"Wrote {png_path} ({png_path.stat().st_size} bytes)")
    print(f"Wrote {frames_path} ({frames_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
