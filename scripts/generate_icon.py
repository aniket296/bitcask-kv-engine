"""Programmatic multi-resolution icon generator for Bitcask KV Storage Studio.

Draws a crisp Deep Obsidian-Indigo (#0F101A) badge containing a stacked
append-log cylinder accented in Molten Copper (#E87B35) and Mint Teal (#2DD4BF)
with a hash-key overlay badge, saved as a multi-resolution Windows .ico file.
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


BG_OBSIDIAN = "#0F101A"
PANEL_INDIGO = "#181A2B"
BORDER_SLATE = "#292D47"
MOLTEN_COPPER = "#E87B35"
COPPER_LIGHT = "#F59E56"
MINT_TEAL = "#2DD4BF"
MINT_DARK = "#149E8E"
AMBER_STALE = "#FBBF24"
TEXT_WHITE = "#F8FAFC"


def _draw_icon(size: int = 256) -> Image.Image:
    """Render the Bitcask KV Studio icon at high resolution and downsample."""
    # Render at 4x supersampling for clean anti-aliased edges
    scale = 4
    dim = size * scale
    img = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(dim * 0.06)
    radius = int(dim * 0.22)

    # Rounded Obsidian-Indigo badge background with border
    draw.rounded_rectangle(
        [pad, pad, dim - pad, dim - pad],
        radius=radius,
        fill=BG_OBSIDIAN,
        outline=BORDER_SLATE,
        width=max(2, int(dim * 0.025)),
    )

    # Inner subtle panel glow
    inner_pad = int(dim * 0.11)
    draw.rounded_rectangle(
        [inner_pad, inner_pad, dim - inner_pad, dim - inner_pad],
        radius=int(radius * 0.78),
        fill=PANEL_INDIGO,
    )

    # Stacked append-log cylinder geometry (3 stacked log segments)
    cx_left = int(dim * 0.22)
    cx_right = int(dim * 0.72)
    ell_h = int(dim * 0.13)

    # Segment layers from bottom to top (bottom = immutable mint, middle = amber/copper, top = active molten copper)
    layers = [
        (int(dim * 0.64), int(dim * 0.78), MINT_DARK, MINT_TEAL),
        (int(dim * 0.45), int(dim * 0.59), "#243049", BORDER_SLATE),
        (int(dim * 0.26), int(dim * 0.40), MOLTEN_COPPER, COPPER_LIGHT),
    ]

    outline_w = max(2, int(dim * 0.014))

    for top_y, bot_y, body_color, cap_color in layers:
        # Bottom ellipse
        draw.ellipse(
            [cx_left, bot_y - ell_h // 2, cx_right, bot_y + ell_h // 2],
            fill=body_color,
            outline=BG_OBSIDIAN,
            width=outline_w,
        )
        # Cylinder body
        draw.rectangle(
            [cx_left, top_y, cx_right, bot_y],
            fill=body_color,
        )
        # Side vertical edges
        draw.line([(cx_left, top_y), (cx_left, bot_y)], fill=BG_OBSIDIAN, width=outline_w)
        draw.line([(cx_right, top_y), (cx_right, bot_y)], fill=BG_OBSIDIAN, width=outline_w)
        # Top cap ellipse
        draw.ellipse(
            [cx_left, top_y - ell_h // 2, cx_right, top_y + ell_h // 2],
            fill=cap_color,
            outline=BG_OBSIDIAN,
            width=outline_w,
        )

    # Small append-frame highlight stripe on the middle segment
    stripe_y1 = int(dim * 0.49)
    stripe_y2 = int(dim * 0.55)
    draw.rounded_rectangle(
        [int(dim * 0.28), stripe_y1, int(dim * 0.48), stripe_y2],
        radius=int(dim * 0.015),
        fill=MINT_TEAL,
    )
    draw.rounded_rectangle(
        [int(dim * 0.51), stripe_y1, int(dim * 0.65), stripe_y2],
        radius=int(dim * 0.015),
        fill=AMBER_STALE,
    )

    # Hash-key badge in lower-right corner (Mint Teal circle with "#" hash glyph)
    badge_r = int(dim * 0.19)
    bx = int(dim * 0.72)
    by = int(dim * 0.72)
    draw.ellipse(
        [bx - badge_r, by - badge_r, bx + badge_r, by + badge_r],
        fill=BG_OBSIDIAN,
        outline=MINT_TEAL,
        width=max(3, int(dim * 0.025)),
    )

    # Crisp "#" hash glyph inside the badge
    bar_w = max(2, int(dim * 0.028))
    h_span = int(badge_r * 0.56)
    v_off = int(badge_r * 0.24)
    # Two vertical bars
    draw.line([(bx - v_off, by - h_span), (bx - v_off, by + h_span)], fill=TEXT_WHITE, width=bar_w)
    draw.line([(bx + v_off, by - h_span), (bx + v_off, by + h_span)], fill=TEXT_WHITE, width=bar_w)
    # Two horizontal bars
    draw.line([(bx - h_span, by - v_off), (bx + h_span, by - v_off)], fill=MOLTEN_COPPER, width=bar_w)
    draw.line([(bx - h_span, by + v_off), (bx + h_span, by + v_off)], fill=MINT_TEAL, width=bar_w)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def generate_icon(output_path: Path | None = None) -> Path:
    """Generate multi-resolution assets/app_icon.ico and return its path."""
    project_root = Path(__file__).resolve().parent.parent
    target = output_path or (project_root / "assets" / "app_icon.ico")
    target.parent.mkdir(parents=True, exist_ok=True)

    base_img = _draw_icon(256)
    sizes = [(16, 16), (32, 32), (48, 48), (256, 256)]
    base_img.save(target, format="ICO", sizes=sizes)
    return target


if __name__ == "__main__":
    out = generate_icon()
    print(f"Generated icon: {out} ({out.stat().st_size} bytes)")
