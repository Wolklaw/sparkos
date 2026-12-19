"""Shared SparkOS colour palettes: Dark, Light, and high-contrast variants of both.

Pure Python with no GUI imports so every surface (GTK 4 via a11y.py, Tk via shared_widgets.py,
the compositor via gen_palette.py, and the GTK/Qt theme builder) reads from one source.
"""

KEYS = (
    'BG', 'PANEL', 'PANEL2', 'HOVER', 'LINE', 'LINE2',
    'TEXT', 'MUTED', 'DIM',
    'ACCENT', 'ACCENT_HOV', 'ON_ACCENT',
    'PINK', 'GOLD', 'SKY', 'LILAC',
    'CH_A', 'CH_B', 'OUT_BG', 'TILE',
)

# Dark (BotWatch teal) and Light (paper/ink): every TEXT_ON_SURFACE pair reaches 4.5:1,
# ON_ACCENT on ACCENT/ACCENT_HOV reaches 4.5:1, and LINE2 reaches 3:1 on all four surfaces.
# High-contrast variants reach 7:1 for text and have transparent channel-slip colours.
DARK = dict(
    BG='#04090b', PANEL='#0a1517', PANEL2='#0e1f22', HOVER='#12292c',
    LINE='#143a3d', LINE2='#2a8a84',
    TEXT='#d4f1ec', MUTED='#86b6af', DIM='#659790',
    ACCENT='#3de8c8', ACCENT_HOV='#8cf5e2', ON_ACCENT='#02130f',
    PINK='#ff4d8d', GOLD='#f4c95d', SKY='#8ec9ff', LILAC='#b9a6ff',
    CH_A='#ff2e88', CH_B='#22d8ff', OUT_BG='#020807', TILE='#0b1a1c',
)

LIGHT = dict(
    BG='#f3f5f7', PANEL='#ffffff', PANEL2='#eceff3', HOVER='#e1e6ec',
    LINE='#d6dbe3', LINE2='#6e7a8a',
    TEXT='#1b1f27', MUTED='#4f5966', DIM='#59626f',
    ACCENT='#08705f', ACCENT_HOV='#0a826d', ON_ACCENT='#ffffff',
    PINK='#c2185b', GOLD='#7a5300', SKY='#1466c0', LILAC='#6b4fbb',
    CH_A='#ff2e88', CH_B='#22d8ff', OUT_BG='#ffffff', TILE='#eef1f4',
)

DARK_HC = dict(
    BG='#000000', PANEL='#000000', PANEL2='#000000', HOVER='#1f1f1f',
    LINE='#ffffff', LINE2='#ffffff',
    TEXT='#ffffff', MUTED='#e6e6e6', DIM='#d0d0d0',
    ACCENT='#7ff7e3', ACCENT_HOV='#ffffff', ON_ACCENT='#000000',
    PINK='#ff9cc2', GOLD='#ffe28a', SKY='#a8d8ff', LILAC='#d0c4ff',
    CH_A='transparent', CH_B='transparent', OUT_BG='#000000', TILE='#000000',
)

LIGHT_HC = dict(
    BG='#ffffff', PANEL='#ffffff', PANEL2='#ffffff', HOVER='#e6e6e6',
    LINE='#000000', LINE2='#000000',
    TEXT='#000000', MUTED='#1a1a1a', DIM='#2e2e2e',
    ACCENT='#004d42', ACCENT_HOV='#000000', ON_ACCENT='#ffffff',
    PINK='#85103f', GOLD='#5c3d00', SKY='#08428a', LILAC='#4a2f99',
    CH_A='transparent', CH_B='transparent', OUT_BG='#ffffff', TILE='#ffffff',
)

SURFACES = ('BG', 'PANEL', 'PANEL2', 'HOVER')
# Text on a surface: every entry must pass 4.5:1 (7:1 in high contrast) on all four surfaces.
TEXT_ON_SURFACE = ('TEXT', 'MUTED', 'DIM', 'ACCENT', 'PINK', 'GOLD', 'SKY', 'LILAC')
# Control borders (WCAG 1.4.11, 3:1). LINE is only the panel edge and separators: decoration.
BORDERS = ('LINE2',)
# Fixed pairs: (foreground, background)
FIXED_PAIRS = (('ON_ACCENT', 'ACCENT'), ('ON_ACCENT', 'ACCENT_HOV'))


def pick(theme: str, high_contrast: bool, glitch: bool) -> dict:
    """Return a copy of the palette for (theme, high_contrast, glitch).

    Unknown theme names fall back to 'dark'. Channel-slip colours become 'transparent'
    when glitch is off or high contrast is on.
    """
    is_light = theme == 'light'
    if high_contrast:
        base = LIGHT_HC if is_light else DARK_HC
    else:
        base = LIGHT if is_light else DARK
    out = dict(base)
    if high_contrast or not glitch:
        out['CH_A'] = 'transparent'
        out['CH_B'] = 'transparent'
    return out
