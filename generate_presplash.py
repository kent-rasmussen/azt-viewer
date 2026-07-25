"""
Generate the suite-spec multi-density presplash set.

Writes one PNG per Android density bucket under
``presplash_variants/drawable-<bucket>/presplash.png``, plus the mdpi
variant copied to ``presplash.png`` as the rare-fallback Android picks
when no qualifier matches.

Sizes follow ``azt_collab_client/CLIENT_INTEGRATION.md`` § 18:
suite-wide baseline mdpi 320×533 (1.0×), scaled by the standard
Android factors (ldpi 0.75×, hdpi 1.5×, xhdpi 2×, xxhdpi 3×,
xxxhdpi 4×). Build-time rendering is the contract — devices must NOT
PIL-rescale at boot.

Usage: python generate_presplash.py
"""

import os
import re
from PIL import Image, ImageDraw, ImageFont

from appinfo import APP_NAME, APP_TAGLINE, APP_ICON, FILE_W_VERSION
from azt_collab_client.ui.theme import BG_RGB, GREEN_RGB, TEXT_RGB

# Suite-wide baseline at mdpi 1.0×. All other density buckets are
# computed by multiplying these (and every other layout dimension
# below) by the bucket's scale factor.
BASE_W, BASE_H = 320, 533

BUCKETS = (
    ('ldpi',    0.75),
    ('mdpi',    1.0),
    ('hdpi',    1.5),
    ('xhdpi',   2.0),
    ('xxhdpi',  3.0),
    ('xxxhdpi', 4.0),
)


def read_version():
    """Read __version__ from main.py."""
    try:
        with open(FILE_W_VERSION) as f:
            for line in f:
                m = re.match(r"^__version__\s*=\s*['\"](.+?)['\"]", line)
                if m:
                    return m.group(1)
    except Exception:
        pass
    return '?'


def load_font(size, bold=False):
    names = [
        'fonts/CharisSIL-Bold.ttf' if bold else 'fonts/CharisSIL-Regular.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold
        else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def render(scale, version):
    """Render one density variant; returns the PIL Image."""
    def s(n):
        return round(n * scale)

    width, height = s(BASE_W), s(BASE_H)
    img = Image.new('RGBA', (width, height), BG_RGB)
    draw = ImageDraw.Draw(img)

    # Layout constants are mdpi logical pixels; scale them once.
    icon_size = s(341)          # intentional slight bleed past canvas
    icon_baseline = s(120)
    icon_center_y = s(133)
    name_top_gap = s(20)
    tagline_top_gap = s(37)
    version_bottom_margin = s(40)

    try:
        icon = Image.open(APP_ICON).convert('RGBA')
        icon = icon.resize((icon_size, icon_size), Image.LANCZOS)
        icon_x = (width - icon_size) // 2
        icon_y = icon_center_y - (icon_size - icon_baseline) // 2
        img.paste(icon, (icon_x, icon_y), icon)
    except Exception as e:
        print(f'Warning: could not load icon: {e}')
        icon_y = icon_center_y
        icon_size = icon_baseline

    name_font = load_font(s(24), bold=True)
    tagline_font = load_font(s(15))
    version_font = load_font(s(9))

    name_y = icon_y + icon_size + name_top_gap
    bbox = draw.textbbox((0, 0), APP_NAME, font=name_font)
    tw = bbox[2] - bbox[0]
    draw.text(((width - tw) // 2, name_y), APP_NAME,
              fill=GREEN_RGB, font=name_font)

    tag_y = name_y + tagline_top_gap
    bbox = draw.textbbox((0, 0), APP_TAGLINE, font=tagline_font)
    tw = bbox[2] - bbox[0]
    draw.text(((width - tw) // 2, tag_y), APP_TAGLINE,
              fill=TEXT_RGB, font=tagline_font)

    ver_display = 'v' + version
    version_y = height - version_bottom_margin
    bbox = draw.textbbox((0, 0), ver_display, font=version_font)
    vw = bbox[2] - bbox[0]
    draw.text(((width - vw) // 2, version_y), ver_display,
              fill=TEXT_RGB[:3] + (102,),  # off-white at ~40 % alpha
              font=version_font)
    return img


def generate():
    """Render every density variant; return the version string."""
    version = read_version()
    for bucket, scale in BUCKETS:
        out_dir = os.path.join('presplash_variants', f'drawable-{bucket}')
        os.makedirs(out_dir, exist_ok=True)
        img = render(scale, version)
        img.save(os.path.join(out_dir, 'presplash.png'))
        if bucket == 'mdpi':
            # Rare-fallback Android uses when no qualifier matches.
            img.save('presplash.png')
    print(f'Generated {len(BUCKETS)} variants + mdpi fallback for v{version}')
    return version


if __name__ == '__main__':
    generate()
