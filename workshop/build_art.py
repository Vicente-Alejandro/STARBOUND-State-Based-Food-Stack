"""Reproducible Starbound-native Steam Workshop artwork generator.

Extracts Starbound's official font (`/hobo.ttf`), real inventory slot sprites,
food icons, and starfield textures directly in memory from `packed.pak` and
composites crisp, nearest-neighbor pixel-art Workshop assets:
  - `workshop/preview.png` (512x512)
  - `mod/_previewimage` (512x512 PNG, < 1 MB for Steam Workshop)
  - `workshop/showcase_comparison.png` (1280x720)
"""

from __future__ import annotations

import io
import pathlib
import struct
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKSHOP_DIR = PROJECT_ROOT / "workshop"
MOD_DIR = PROJECT_ROOT / "mod"
STARBOUND_PAK = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common\Starbound\assets\packed.pak")

# Authentic Starbound UI & freshness tooltip palette
BG_DEEP = (11, 14, 23, 255)
PANEL_FILL = (24, 28, 38, 242)
PANEL_HEADER = (34, 40, 54, 255)
PANEL_INNER = (18, 21, 29, 255)
BEVEL_OUTER = (10, 12, 17, 255)
BEVEL_LIGHT = (92, 102, 122, 255)
BEVEL_MID = (56, 63, 78, 255)
BEVEL_DARK = (32, 37, 48, 255)

COL_WHITE = (245, 247, 250, 255)
COL_MUTED = (180, 188, 204, 255)
COL_GREEN = (92, 242, 114, 255)
COL_YELLOW = (255, 226, 82, 255)
COL_ORANGE = (255, 154, 60, 255)
COL_RED = (255, 92, 92, 255)
COL_CYAN = (98, 218, 255, 255)
COL_GOLD = (255, 206, 74, 255)
COL_BLACK = (8, 10, 14, 255)


class PakReader:
    """Minimal read-only SBAsset6 `.pak` reader."""

    def __init__(self, path: pathlib.Path) -> None:
        self.path = path
        self.files: dict[str, tuple[int, int]] = {}
        with open(path, "rb") as f:
            assert f.read(8) == b"SBAsset6", f"Invalid SBAsset6 header in {path}"
            meta_offset = struct.unpack(">Q", f.read(8))[0]
            f.seek(meta_offset)
            assert f.read(5) == b"INDEX", "Invalid SBAsset6 INDEX block"
            for _ in range(self._read_varint(f)):
                self._read_str(f)
                self._read_sbon(f)
            for _ in range(self._read_varint(f)):
                name = self._read_str(f)
                offset = struct.unpack(">Q", f.read(8))[0]
                length = struct.unpack(">Q", f.read(8))[0]
                self.files[name] = (offset, length)

    @staticmethod
    def _read_varint(f: Any) -> int:
        res = 0
        while True:
            b = f.read(1)[0]
            res = (res << 7) | (b & 0x7F)
            if not (b & 0x80):
                return res

    @classmethod
    def _read_str(cls, f: Any) -> str:
        return f.read(cls._read_varint(f)).decode("utf-8", errors="replace")

    @classmethod
    def _read_sbon(cls, f: Any) -> Any:
        t = f.read(1)[0]
        if t == 1:
            return None
        if t == 2:
            return struct.unpack(">d", f.read(8))[0]
        if t == 3:
            return f.read(1)[0] != 0
        if t == 4:
            return cls._read_varint(f)
        if t == 5:
            return cls._read_str(f)
        if t == 6:
            return [cls._read_sbon(f) for _ in range(cls._read_varint(f))]
        if t == 7:
            return {cls._read_str(f): cls._read_sbon(f) for _ in range(cls._read_varint(f))}
        raise ValueError(f"Unsupported SBON type {t}")

    def read_bytes(self, asset_path: str) -> bytes:
        offset, length = self.files[asset_path]
        with open(self.path, "rb") as f:
            f.seek(offset)
            return f.read(length)

    def load_image(self, asset_path: str) -> Image.Image:
        return Image.open(io.BytesIO(self.read_bytes(asset_path))).convert("RGBA")


def scale_nearest(img: Image.Image, factor: int) -> Image.Image:
    return img.resize((img.width * factor, img.height * factor), Image.Resampling.NEAREST)


def load_hobo_font(font_bytes: bytes, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(io.BytesIO(font_bytes), size=size)


def draw_crisp_text(
    canvas: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    outline: tuple[int, int, int, int] = COL_BLACK,
    outline_px: int = 2,
    shadow_offset: tuple[int, int] = (2, 2),
    anchor: str = "la",
) -> None:
    """Renders Starbound's `hobo.ttf` with crisp hard pixel edges and drop shadow."""
    # Render onto a scratch alpha mask and threshold to keep authentic pixel-sharp glyph edges
    draw = ImageDraw.Draw(canvas)
    x, y = pos
    bbox = draw.textbbox((0, 0), text, font=font, anchor=anchor)
    pad = outline_px + max(abs(shadow_offset[0]), abs(shadow_offset[1])) + 4
    w = (bbox[2] - bbox[0]) + pad * 2
    h = (bbox[3] - bbox[1]) + pad * 2
    origin_x = pad - bbox[0]
    origin_y = pad - bbox[1]

    glyph_mask = Image.new("L", (w, h), 0)
    mask_draw = ImageDraw.Draw(glyph_mask)
    mask_draw.text((origin_x, origin_y), text, font=font, fill=255, anchor=anchor)
    # Threshold anti-aliasing so hobo.ttf renders razor-sharp like in-game Starbound
    crisp_mask = glyph_mask.point(lambda p: 255 if p >= 115 else 0)

    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Drop shadow
    if shadow_offset != (0, 0):
        sx, sy = shadow_offset
        shadow_layer = Image.new("RGBA", (w, h), outline)
        layer.paste(shadow_layer, (sx, sy), crisp_mask)

    # Pixel outline
    if outline_px > 0:
        outline_solid = Image.new("RGBA", (w, h), outline)
        for dx in range(-outline_px, outline_px + 1):
            for dy in range(-outline_px, outline_px + 1):
                if dx == 0 and dy == 0:
                    continue
                if abs(dx) + abs(dy) <= outline_px + 1:
                    layer.paste(outline_solid, (dx, dy), crisp_mask)

    # Main fill
    fill_solid = Image.new("RGBA", (w, h), fill)
    layer.paste(fill_solid, (0, 0), crisp_mask)

    canvas.alpha_composite(layer, (x - origin_x, y - origin_y))


def draw_starbound_panel(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    fill: tuple[int, int, int, int] = PANEL_FILL,
    accent: tuple[int, int, int, int] | None = None,
    border_px: int = 2,
) -> None:
    """Draws a crisp pixel-beveled sci-fi window panel matching Starbound's UI chrome."""
    x0, y0, x1, y1 = box
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    p = border_px

    # Outer black outline
    d.rectangle((x0, y0, x1, y1), fill=BEVEL_OUTER)
    # Metallic frame
    d.rectangle((x0 + p, y0 + p, x1 - p, y1 - p), fill=BEVEL_MID)
    # Top/left bevel highlight
    light = accent if accent else BEVEL_LIGHT
    d.rectangle((x0 + p, y0 + p, x1 - p, y0 + 2 * p - 1), fill=light)
    d.rectangle((x0 + p, y0 + p, x0 + 2 * p - 1, y1 - p), fill=light)
    # Bottom/right bevel shadow
    d.rectangle((x0 + p, y1 - 2 * p + 1, x1 - p, y1 - p), fill=BEVEL_DARK)
    d.rectangle((x1 - 2 * p + 1, y0 + p, x1 - p, y1 - p), fill=BEVEL_DARK)
    # Inner dark outline + fill
    d.rectangle((x0 + 2 * p, y0 + 2 * p, x1 - 2 * p, y1 - 2 * p), fill=BEVEL_OUTER)
    d.rectangle((x0 + 3 * p, y0 + 3 * p, x1 - 3 * p, y1 - 3 * p), fill=fill)

    # Corner pixel rivets (classic Starbound metal frame detail)
    rivet = BEVEL_LIGHT if not accent else accent
    for rx, ry in [
        (x0 + 2 * p, y0 + 2 * p),
        (x1 - 3 * p + 1, y0 + 2 * p),
        (x0 + 2 * p, y1 - 3 * p + 1),
        (x1 - 3 * p + 1, y1 - 3 * p + 1),
    ]:
        d.rectangle((rx, ry, rx + p - 1, ry + p - 1), fill=rivet)

    canvas.alpha_composite(overlay)


def make_space_backdrop(pak: PakReader, width: int, height: int) -> Image.Image:
    """Composites an authentic Starbound deep-space starfield from cockpit & sector assets."""
    stars = pak.load_image("/interface/cockpit/bgstars.png")
    sector = pak.load_image("/celestial/sector/bg.png")

    # Crop subtle nebula region from sector/bg.png and dim it for high UI contrast
    neb = sector.crop((240, 260, 240 + width, 260 + height))
    neb = ImageEnhance.Brightness(neb).enhance(0.45)

    # Tile bgstars.png cleanly at 1x native pixels
    bg = Image.new("RGBA", (width, height), BG_DEEP)
    bg.alpha_composite(neb, (0, 0))
    for tx in range(0, width, stars.width):
        for ty in range(0, height, stars.height):
            bg.alpha_composite(stars, (tx, ty))

    # Subtle vertical darkening toward edges so foreground Starbound UI pops cleanly
    vignette = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vignette)
    for y in range(height):
        dist = abs((y / max(1, height - 1)) - 0.5) * 2.0
        alpha = int(42 + 65 * (dist**1.6))
        vd.line([(0, y), (width, y)], fill=(8, 11, 19, alpha))
    bg.alpha_composite(vignette)
    return bg


def draw_inventory_slot(
    canvas: Image.Image,
    pos: tuple[int, int],
    slot_sprite: Image.Image,
    slot_scale: int,
    item_sprite: Image.Image | None,
    item_scale: int,
    count: int | None,
    count_font: ImageFont.FreeTypeFont,
    state_color: tuple[int, int, int, int] | None = None,
    bar_sprite: Image.Image | None = None,
) -> None:
    """Draws an authentic Starbound inventory slot with optional freshness border, food icon, bar, and count."""
    x, y = pos
    slot_scaled = scale_nearest(slot_sprite, slot_scale)
    sw, sh = slot_scaled.size

    if state_color is not None:
        # Clean 2px outer state highlight around the real Starbound slot
        pad = 3
        border_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(border_layer)
        bd.rectangle((x - pad, y - pad, x + sw + pad - 1, y + sh + pad - 1), outline=state_color, width=3)
        canvas.alpha_composite(border_layer)

    canvas.alpha_composite(slot_scaled, (x, y))

    if item_sprite is not None:
        icon_scaled = scale_nearest(item_sprite, item_scale)
        ix = x + (sw - icon_scaled.width) // 2
        iy = y + (sh - icon_scaled.height) // 2
        canvas.alpha_composite(icon_scaled, (ix, iy))

    if bar_sprite is not None:
        bar_scaled = scale_nearest(bar_sprite, slot_scale)
        bx = x + (sw - bar_scaled.width) // 2
        by = y + slot_scale  # 1 native pixel below the slot top border, matching barOffset [0, 6]
        canvas.alpha_composite(bar_scaled, (bx, by))

    if count is not None:
        draw_crisp_text(
            canvas,
            (x + sw - 7, y + sh - 5),
            str(count),
            count_font,
            fill=COL_WHITE,
            outline=COL_BLACK,
            outline_px=2,
            shadow_offset=(1, 1),
            anchor="rb",
        )


def crop_bar(bar_sheet: Image.Image, row: int, step: int) -> Image.Image:
    return bar_sheet.crop(((step - 1) * 14, row * 4, step * 14, (row + 1) * 4))


def draw_state_pill(
    canvas: Image.Image,
    center_x: int,
    top_y: int,
    text: str,
    color: tuple[int, int, int, int],
    font: ImageFont.FreeTypeFont,
    width: int,
    height: int = 24,
) -> None:
    x0 = center_x - width // 2
    y0 = top_y
    x1 = x0 + width
    y1 = y0 + height
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rectangle((x0, y0, x1, y1), fill=(15, 18, 25, 240), outline=color, width=2)
    canvas.alpha_composite(overlay)
    draw_crisp_text(
        canvas,
        (center_x, y0 + height // 2 + 1),
        text,
        font,
        fill=color,
        outline=COL_BLACK,
        outline_px=1,
        shadow_offset=(1, 1),
        anchor="mm",
    )


def build_preview(pak: PakReader, font_bytes: bytes) -> Image.Image:
    """Builds the 512x512 Steam Workshop cover (`preview.png` & `_previewimage`)."""
    W, H = 512, 512
    canvas = make_space_backdrop(pak, W, H)

    # Outer Starbound window chrome border
    d = ImageDraw.Draw(canvas)
    d.rectangle((0, 0, W - 1, H - 1), outline=BEVEL_OUTER, width=4)
    d.rectangle((4, 4, W - 5, H - 5), outline=BEVEL_MID, width=3)
    d.rectangle((7, 7, W - 8, H - 8), outline=BEVEL_DARK, width=2)

    # Load real Starbound sprites + our native v1.1.0 freshness bar spritesheet
    empty_slot = pak.load_image("/interface/inventory/empty.png")
    bigfood_sheet = pak.load_image("/interface/inventory/bigfood.png")
    bigfood_icon = bigfood_sheet.crop((56, 0, 84, 16))  # frame 2: baseChecked
    tomato = pak.load_image("/items/generic/produce/tomatoicon.png")
    baked_potato = pak.load_image("/items/generic/food/tier1/bakedpotato.png")
    cooked_meat = pak.load_image("/items/generic/meat/cookedalienmeat.png")
    bar_sheet = Image.open(MOD_DIR / "interface/sbfs/freshness_bar.png").convert("RGBA")

    # Starbound's hobo.ttf is authored on an 8px bitmap grid; multiples of 8px render razor-sharp
    font_title_top = load_hobo_font(font_bytes, 40)
    font_title_main = load_hobo_font(font_bytes, 56)
    font_count = load_hobo_font(font_bytes, 24)
    font_pill = load_hobo_font(font_bytes, 16)
    font_sub = load_hobo_font(font_bytes, 16)
    font_footer = load_hobo_font(font_bytes, 16)

    # Top food bag badge
    bag_scaled = scale_nearest(bigfood_icon, 2)
    canvas.alpha_composite(bag_scaled, ((W - bag_scaled.width) // 2, 22))

    # Title block using authentic hobo.ttf
    draw_crisp_text(
        canvas,
        (W // 2, 84),
        "STATE-BASED",
        font_title_top,
        fill=COL_WHITE,
        outline=COL_BLACK,
        outline_px=3,
        shadow_offset=(3, 3),
        anchor="mm",
    )
    draw_crisp_text(
        canvas,
        (W // 2, 138),
        "FOOD STACK",
        font_title_main,
        fill=COL_GREEN,
        outline=COL_BLACK,
        outline_px=3,
        shadow_offset=(3, 4),
        anchor="mm",
    )

    # Centerpiece Starbound inventory panel
    panel_box = (30, 184, W - 31, 412)
    draw_starbound_panel(canvas, panel_box, fill=PANEL_FILL, border_px=3)

    # 3 real 18x18 Starbound slots scaled 6x -> 108x108 each
    slot_scale = 6
    slot_size = 18 * slot_scale  # 108
    gap = 26
    total_w = slot_size * 3 + gap * 2  # 376
    start_x = (W - total_w) // 2
    slot_y = 212

    slots = [
        (tomato, 64, "FRESH", COL_GREEN, crop_bar(bar_sheet, 0, 12)),
        (baked_potato, 20, "AGING", COL_YELLOW, crop_bar(bar_sheet, 3, 7)),
        (cooked_meat, 12, "STALE", COL_ORANGE, crop_bar(bar_sheet, 4, 4)),
    ]

    for idx, (sprite, count, label, color, bar_img) in enumerate(slots):
        sx = start_x + idx * (slot_size + gap)
        draw_inventory_slot(
            canvas,
            (sx, slot_y),
            empty_slot,
            slot_scale=slot_scale,
            item_sprite=sprite,
            item_scale=5,
            count=count,
            count_font=font_count,
            state_color=color,
            bar_sprite=bar_img,
        )
        draw_state_pill(
            canvas,
            center_x=sx + slot_size // 2,
            top_y=slot_y + slot_size + 12,
            text=label,
            color=color,
            font=font_pill,
            width=slot_size,
            height=26,
        )

    draw_crisp_text(
        canvas,
        (W // 2, 386),
        "Freshness Bars  |  Spoilage Kept",
        font_sub,
        fill=COL_MUTED,
        outline=COL_BLACK,
        outline_px=1,
        shadow_offset=(1, 1),
        anchor="mm",
    )

    # Bottom compatibility strip
    footer_box = (44, 434, W - 45, 482)
    draw_starbound_panel(canvas, footer_box, fill=PANEL_INNER, accent=COL_CYAN, border_px=2)
    draw_crisp_text(
        canvas,
        (W // 2, 458),
        "VANILLA + FRACKIN' UNIVERSE",
        font_footer,
        fill=COL_CYAN,
        outline=COL_BLACK,
        outline_px=2,
        shadow_offset=(1, 1),
        anchor="mm",
    )

    return canvas


def draw_pixel_arrow(canvas: Image.Image, cx: int, cy: int) -> None:
    """Draws a crisp pixel-stepped Starbound-style right arrow."""
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Outline then bright cyan fill on a clean 4px pixel grid
    pts = [
        (cx - 44, cy - 14),
        (cx + 4, cy - 14),
        (cx + 4, cy - 30),
        (cx + 44, cy),
        (cx + 4, cy + 30),
        (cx + 4, cy + 14),
        (cx - 44, cy + 14),
    ]
    # Dark outer border via offset stamps
    for dx, dy in [(-3, 0), (3, 0), (0, -3), (0, 3), (-2, -2), (2, 2), (-2, 2), (2, -2)]:
        d.polygon([(px + dx, py + dy) for px, py in pts], fill=COL_BLACK)
    d.polygon(pts, fill=COL_CYAN)
    # Top inner highlight band
    d.rectangle((cx - 40, cy - 10, cx + 6, cy - 6), fill=(180, 245, 255, 255))
    canvas.alpha_composite(overlay)


def build_showcase(pak: PakReader, font_bytes: bytes) -> Image.Image:
    """Builds the 1280x720 Before vs After Steam Workshop gallery comparison."""
    W, H = 1280, 720
    canvas = make_space_backdrop(pak, W, H)

    # Outer Starbound window chrome
    d = ImageDraw.Draw(canvas)
    d.rectangle((0, 0, W - 1, H - 1), outline=BEVEL_OUTER, width=4)
    d.rectangle((4, 4, W - 5, H - 5), outline=BEVEL_MID, width=3)

    # Real Starbound sprites
    empty_slot = pak.load_image("/interface/inventory/empty.png")
    bigfood_sheet = pak.load_image("/interface/inventory/bigfood.png")
    bigfood_icon = bigfood_sheet.crop((56, 0, 84, 16))
    sort_icon = pak.load_image("/interface/inventory/sort.png")

    tomato = pak.load_image("/items/generic/produce/tomatoicon.png")
    baked_potato = pak.load_image("/items/generic/food/tier1/bakedpotato.png")
    cooked_meat = pak.load_image("/items/generic/meat/cookedalienmeat.png")
    bread = pak.load_image("/items/generic/food/tier1/bread.png")
    bar_sheet = Image.open(MOD_DIR / "interface/sbfs/freshness_bar.png").convert("RGBA")

    # All sizes are exact multiples of 8px to match hobo.ttf's native pixel grid
    font_h1 = load_hobo_font(font_bytes, 48)
    font_sub = load_hobo_font(font_bytes, 16)
    font_panel_hdr = load_hobo_font(font_bytes, 32)
    font_panel_sub = load_hobo_font(font_bytes, 16)
    font_count = load_hobo_font(font_bytes, 24)
    font_tag = load_hobo_font(font_bytes, 16)
    font_note = load_hobo_font(font_bytes, 16)
    font_card_title = load_hobo_font(font_bytes, 24)
    font_card_desc = load_hobo_font(font_bytes, 16)

    # Top title banner panel
    draw_starbound_panel(canvas, (36, 22, W - 37, 114), fill=PANEL_HEADER, border_px=3)
    bag_scaled = scale_nearest(bigfood_icon, 3)  # 84x48
    canvas.alpha_composite(bag_scaled, (64, 44))
    draw_crisp_text(
        canvas,
        (W // 2, 54),
        "STATE-BASED FOOD STACK",
        font_h1,
        fill=COL_GREEN,
        outline=COL_BLACK,
        outline_px=3,
        shadow_offset=(3, 3),
        anchor="mm",
    )
    draw_crisp_text(
        canvas,
        (W // 2, 92),
        "Native Perishable Food Stacking by Freshness State  |  Vanilla & Frackin' Universe",
        font_sub,
        fill=COL_MUTED,
        outline=COL_BLACK,
        outline_px=1,
        shadow_offset=(1, 1),
        anchor="mm",
    )

    # Left (BEFORE) & Right (AFTER) inventory panels
    panel_top = 140
    panel_bot = 556
    left_box = (36, panel_top, 574, panel_bot)
    right_box = (706, panel_top, W - 37, panel_bot)

    draw_starbound_panel(canvas, left_box, fill=PANEL_FILL, accent=COL_RED, border_px=3)
    draw_starbound_panel(canvas, right_box, fill=PANEL_FILL, accent=COL_GREEN, border_px=3)

    # Panel headers
    left_cx = (left_box[0] + left_box[2]) // 2
    right_cx = (right_box[0] + right_box[2]) // 2

    draw_crisp_text(
        canvas, (left_cx, panel_top + 32), "BEFORE", font_panel_hdr, fill=COL_RED, outline_px=2, anchor="mm"
    )
    draw_crisp_text(
        canvas,
        (left_cx, panel_top + 62),
        "Continuous per-second timers break stacking",
        font_panel_sub,
        fill=COL_MUTED,
        outline_px=1,
        anchor="mm",
    )

    draw_crisp_text(
        canvas, (right_cx, panel_top + 32), "AFTER", font_panel_hdr, fill=COL_GREEN, outline_px=2, anchor="mm"
    )
    draw_crisp_text(
        canvas,
        (right_cx, panel_top + 62),
        "Same freshness state stacks cleanly - still spoils",
        font_panel_sub,
        fill=COL_MUTED,
        outline_px=1,
        anchor="mm",
    )

    # Grid geometry: 4 cols x 2 rows of real 18x18 slots scaled 5x -> 90x90
    slot_scale = 5
    slot_sz = 18 * slot_scale  # 90
    col_gap = 18
    row_gap = 40
    grid_w = 4 * slot_sz + 3 * col_gap  # 414

    def draw_grid(
        cx: int,
        top_y: int,
        entries: list[tuple[Image.Image | None, int | None, str | None, tuple[int, int, int, int] | None, Image.Image | None]],
    ) -> None:
        gx0 = cx - grid_w // 2
        for idx in range(8):
            row, col = divmod(idx, 4)
            sx = gx0 + col * (slot_sz + col_gap)
            sy = top_y + row * (slot_sz + row_gap)
            sprite, count, tag, color, bar_img = entries[idx]
            draw_inventory_slot(
                canvas,
                (sx, sy),
                empty_slot,
                slot_scale=slot_scale,
                item_sprite=sprite,
                item_scale=4,
                count=count,
                count_font=font_count,
                state_color=color,
                bar_sprite=bar_img,
            )
            if tag and color:
                draw_state_pill(
                    canvas,
                    center_x=sx + slot_sz // 2,
                    top_y=sy + slot_sz + 7,
                    text=tag,
                    color=color,
                    font=font_tag,
                    width=slot_sz,
                    height=22,
                )

    grid_y = panel_top + 92

    before_entries = [
        (tomato, 3, "11990s", COL_GREEN, None),
        (baked_potato, 1, "max: 1", COL_RED, None),
        (tomato, 2, "11974s", COL_GREEN, None),
        (cooked_meat, 2, "11960s", COL_GREEN, None),
        (baked_potato, 1, "max: 1", COL_RED, None),
        (tomato, 1, "3140s", COL_YELLOW, None),
        (baked_potato, 1, "max: 1", COL_RED, None),
        (tomato, 1, "11942s", COL_GREEN, None),
    ]

    after_entries = [
        (tomato, 6, "FRESH", COL_GREEN, crop_bar(bar_sheet, 0, 12)),
        (tomato, 1, "AGING", COL_YELLOW, crop_bar(bar_sheet, 3, 7)),
        (baked_potato, 3, "FRESH", COL_GREEN, crop_bar(bar_sheet, 0, 12)),
        (cooked_meat, 2, "FRESH", COL_GREEN, crop_bar(bar_sheet, 1, 10)),
        (None, None, None, None, None),
        (None, None, None, None, None),
        (None, None, None, None, None),
        (None, None, None, None, None),
    ]

    draw_grid(left_cx, grid_y, before_entries)
    draw_grid(right_cx, grid_y, after_entries)

    # Bottom status bars inside each panel
    draw_starbound_panel(canvas, (left_box[0] + 24, panel_bot - 66, left_box[2] - 24, panel_bot - 18), fill=PANEL_INNER, border_px=2)
    draw_crisp_text(
        canvas,
        (left_cx, panel_bot - 42),
        "8 / 8 slots full  |  Timers block stacking",
        font_note,
        fill=COL_RED,
        outline_px=1,
        anchor="mm",
    )

    draw_starbound_panel(canvas, (right_box[0] + 24, panel_bot - 66, right_box[2] - 24, panel_bot - 18), fill=PANEL_INNER, border_px=2)
    draw_crisp_text(
        canvas,
        (right_cx, panel_bot - 42),
        "4 / 8 slots used  |  4 slots freed",
        font_note,
        fill=COL_GREEN,
        outline_px=1,
        anchor="mm",
    )

    # Center arrow + real Starbound sort icon
    mid_x = W // 2
    mid_y = (panel_top + panel_bot) // 2
    sort_scaled = scale_nearest(sort_icon, 4)  # 44x44
    canvas.alpha_composite(sort_scaled, (mid_x - sort_scaled.width // 2, mid_y - 84))
    draw_pixel_arrow(canvas, mid_x, mid_y + 4)

    # Bottom 3 feature callout boxes
    card_y0, card_y1 = 580, 688
    card_gap = 22
    card_w = (W - 72 - 2 * card_gap) // 3
    cards = [
        ("SMART STACK LIMITS", "maxStack 1 -> 64 | Keeps FU 20/99/1000", COL_GOLD),
        ("COLOR FRESHNESS BARS", "6-color 12-step bars | Edible at a glance", COL_GREEN),
        ("100% NATIVE & SAFE", "True spoilage kept | Mid-save safe", COL_CYAN),
    ]
    for i, (title, desc, color) in enumerate(cards):
        cx0 = 36 + i * (card_w + card_gap)
        cx1 = cx0 + card_w
        ccx = (cx0 + cx1) // 2
        draw_starbound_panel(canvas, (cx0, card_y0, cx1, card_y1), fill=PANEL_FILL, accent=color, border_px=2)
        draw_crisp_text(canvas, (ccx, card_y0 + 36), title, font_card_title, fill=color, outline_px=2, anchor="mm")
        draw_crisp_text(canvas, (ccx, card_y0 + 74), desc, font_card_desc, fill=COL_WHITE, outline_px=1, anchor="mm")

    return canvas


def main() -> None:
    pak = PakReader(STARBOUND_PAK)
    font_bytes = pak.read_bytes("/hobo.ttf")

    preview_img = build_preview(pak, font_bytes)
    preview_path = WORKSHOP_DIR / "preview.png"
    mod_preview_path = MOD_DIR / "_previewimage"
    preview_img.save(preview_path, format="PNG", optimize=True)
    preview_img.save(mod_preview_path, format="PNG", optimize=True)

    showcase_img = build_showcase(pak, font_bytes)
    showcase_path = WORKSHOP_DIR / "showcase_comparison.png"
    showcase_img.save(showcase_path, format="PNG", optimize=True)

    print(f"Wrote {preview_path} ({preview_path.stat().st_size:,} bytes)")
    print(f"Wrote {mod_preview_path} ({mod_preview_path.stat().st_size:,} bytes)")
    print(f"Wrote {showcase_path} ({showcase_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
