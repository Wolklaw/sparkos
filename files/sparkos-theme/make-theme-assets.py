#!/usr/bin/python3
"""Generate SparkOS wallpaper sets, wordmark, and Plymouth throbber frames using Pillow.

Replaces the build-time ImageMagick calls in files/scripts/sparkos-theme.sh so the
SparkOS image does not need to ship ImageMagick.

Usage:
    make-theme-assets.py --bot-png PATH --bot-calm-png PATH --bot-gif PATH --font PATH \
        --wallpapers-dir DIR --plymouth-dir DIR [--wordmark-out PATH]
"""
import argparse
import os
import sys

from PIL import Image, ImageColor, ImageDraw, ImageFont


WALL_SIZE = (3840, 2160)
WALL_SIZES = ((1920, 1080), (400, 225))
BOT_ALPHA = 0.13
BOT_MARGIN_RIGHT = 144
BOT_MARGIN_BOTTOM = 96

# Scan-line rectangles (inclusive coordinates matching ImageMagick -draw 'rectangle ...')
SCAN_LINES = (
    ((0, 1469, 3839, 1471), (255, 46, 136, round(0.35 * 255))),
    ((0, 1476, 3839, 1478), (34, 216, 255, round(0.35 * 255))),
)

WALLPAPERS = (
    ("SparkOS", "#0a0919", False, True),
    ("SparkOS-Calm", "#0a0919", True, False),
    ("SparkOS-Light", "#f3f5f7", False, True),
    ("SparkOS-Light-Calm", "#f3f5f7", True, False),
)

WORDMARK_TEXT = "SPARKOS"
WORDMARK_POINTSIZE = 34
WORDMARK_KERNING = 11
WORDMARK_GAP = 26
THROBBER_BOT_SIZE = (240, 240)
# Plymouth loops all 50 frames in 2.0 s (25 fps): 21 hold frames of index 25, then 25..53.
THROBBER_HOLD_FRAME = 25
THROBBER_HOLD_COUNT = 21
THROBBER_END_FRAME = 53


def _scale_alpha(img: Image.Image, factor: float) -> Image.Image:
    rgba = img.convert("RGBA")
    r, g, b, a = rgba.split()
    a = a.point(lambda v: int(round(v * factor)))
    return Image.merge("RGBA", (r, g, b, a))


def make_wallpaper(
    bg_hex: str,
    bot_img: Image.Image,
    out_dir: str,
    alpha: float = BOT_ALPHA,
    scan_line: bool = True,
) -> None:
    imgs_dir = os.path.join(out_dir, "contents", "images")
    os.makedirs(imgs_dir, exist_ok=True)

    bg_rgb = ImageColor.getrgb(bg_hex)
    canvas = Image.new("RGBA", WALL_SIZE, (*bg_rgb, 255))

    bot = _scale_alpha(bot_img, alpha)
    x = WALL_SIZE[0] - bot.width - BOT_MARGIN_RIGHT
    y = WALL_SIZE[1] - bot.height - BOT_MARGIN_BOTTOM
    overlay = Image.new("RGBA", WALL_SIZE, (0, 0, 0, 0))
    overlay.paste(bot, (x, y))
    canvas = Image.alpha_composite(canvas, overlay)

    if scan_line:
        lines = Image.new("RGBA", WALL_SIZE, (0, 0, 0, 0))
        draw = ImageDraw.Draw(lines)
        for box, color in SCAN_LINES:
            draw.rectangle(box, fill=color)
        canvas = Image.alpha_composite(canvas, lines)

    full_path = os.path.join(imgs_dir, "3840x2160.png")
    canvas.save(full_path)

    hd = canvas.resize(WALL_SIZES[0], Image.Resampling.LANCZOS)
    hd.save(os.path.join(imgs_dir, "1920x1080.png"))

    thumb = canvas.resize(WALL_SIZES[1], Image.Resampling.LANCZOS)
    thumb.save(os.path.join(out_dir, "contents", "screenshot.png"))


def _render_word_mask(text: str, font_path: str, size: int, kerning: int) -> Image.Image:
    """Render spaced uppercase text as an L-mode alpha mask matching ImageMagick label: metrics."""
    font = ImageFont.truetype(font_path, size)
    ascent, descent = font.getmetrics()
    height = ascent + descent + 1  # match ImageMagick label: line height (46 px at 34 pt)

    # Use prefix advances so the font's own pairwise kerning is preserved alongside IM -kerning.
    total_w = int(round(font.getlength(text) + max(0, len(text) - 1) * kerning)) + 2
    mask = Image.new("L", (max(1, total_w), max(1, height)), 0)
    draw = ImageDraw.Draw(mask)
    for i, ch in enumerate(text):
        gx = font.getlength(text[:i]) + i * kerning
        draw.text((gx, 0), ch, font=font, fill=255)
    return mask


def _colorize_mask(mask: Image.Image, hex_color: str, alpha_scale: float = 1.0) -> Image.Image:
    rgb = ImageColor.getrgb(hex_color)
    a = mask if alpha_scale == 1.0 else mask.point(lambda v: int(round(v * alpha_scale)))
    rgba = Image.new("RGBA", mask.size, (*rgb, 0))
    rgba.putalpha(a)
    return rgba


def make_wordmark(font_path: str) -> Image.Image:
    mask = _render_word_mask(WORDMARK_TEXT, font_path, WORDMARK_POINTSIZE, WORDMARK_KERNING)
    w, h = mask.size
    canvas = Image.new("RGBA", (w + 6, h), (0, 0, 0, 0))

    cyan = _colorize_mask(mask, "#22d8ff", 0.9)
    magenta = _colorize_mask(mask, "#ff2e88", 0.9)
    white = _colorize_mask(mask, "#f1efff", 1.0)

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(cyan, (0, 0))
    canvas = Image.alpha_composite(canvas, layer)

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(magenta, (6, 0))
    canvas = Image.alpha_composite(canvas, layer)

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(white, (3, 0))
    canvas = Image.alpha_composite(canvas, layer)

    return canvas


def _extract_gif_frames(gif_path: str, max_index: int) -> dict[int, Image.Image]:
    """Coalesce frames 0..max_index from gif_path and resize each needed frame."""
    frames: dict[int, Image.Image] = {}
    with Image.open(gif_path) as im:
        if im.n_frames <= max_index:
            sys.exit(f"{gif_path} is shorter than the boot splash loop needs ({im.n_frames} frames)")
        # Walk sequentially so Pillow applies frame disposal methods accurately.
        for idx in range(max_index + 1):
            im.seek(idx)
            rgba = im.convert("RGBA")
            if idx >= THROBBER_HOLD_FRAME:
                frames[idx] = rgba.resize(THROBBER_BOT_SIZE, Image.Resampling.LANCZOS)
    return frames


def make_throbber_frames(gif_path: str, wordmark: Image.Image, ply_dir: str) -> int:
    os.makedirs(ply_dir, exist_ok=True)
    frames = _extract_gif_frames(gif_path, THROBBER_END_FRAME)

    width = max(THROBBER_BOT_SIZE[0], wordmark.width)
    height = THROBBER_BOT_SIZE[1] + WORDMARK_GAP + wordmark.height
    bot_x = (width - THROBBER_BOT_SIZE[0]) // 2
    wm_x = (width - wordmark.width) // 2
    wm_y = THROBBER_BOT_SIZE[1] + WORDMARK_GAP

    sequence = [THROBBER_HOLD_FRAME] * THROBBER_HOLD_COUNT + list(
        range(THROBBER_HOLD_FRAME, THROBBER_END_FRAME + 1)
    )
    for n, idx in enumerate(sequence, start=1):
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        canvas.alpha_composite(frames[idx], (bot_x, 0))
        canvas.alpha_composite(wordmark, (wm_x, wm_y))
        canvas.save(os.path.join(ply_dir, f"throbber-{n:04d}.png"))

    return len(sequence)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bot-png", required=True, help="Rendered sparkos-bot.svg (1488x1488 PNG)")
    parser.add_argument("--bot-calm-png", required=True, help="Rendered sparkos-bot-calm.svg (1488x1488 PNG)")
    parser.add_argument("--bot-gif", required=True, help="Path to bot.gif")
    parser.add_argument("--font", required=True, help="Path to ChakraPetch-Bold.ttf")
    parser.add_argument("--wallpapers-dir", required=True, help="Output base directory for wallpapers")
    parser.add_argument("--plymouth-dir", required=True, help="Output directory for Plymouth throbber PNGs")
    parser.add_argument("--wordmark-out", help="Optional path to also save wordmark.png")
    args = parser.parse_args()

    with Image.open(args.bot_png) as bot_img, Image.open(args.bot_calm_png) as bot_calm_img:
        bot_img.load()
        bot_calm_img.load()
        for name, bg_hex, is_calm, scan_line in WALLPAPERS:
            src_img = bot_calm_img if is_calm else bot_img
            make_wallpaper(bg_hex, src_img, os.path.join(args.wallpapers_dir, name), BOT_ALPHA, scan_line)

    wordmark = make_wordmark(args.font)
    if args.wordmark_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.wordmark_out)), exist_ok=True)
        wordmark.save(args.wordmark_out)

    count = make_throbber_frames(args.bot_gif, wordmark, args.plymouth_dir)
    if count != 50:
        sys.exit(f"expected 50 throbber frames, got {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
