"""Flutter + Web multi-flavor icon generator.

Requires Pillow (install with: pip install 'flutter-toolkit[icons]').
Generates launcher/adaptive/round/notification icons for all configured
flavors across iOS / Android / Web / Windows / macOS / Linux.
"""
from __future__ import annotations
import argparse
import os
from collections import Counter
from dataclasses import dataclass

from ftk.common import header, ok, warn, err, info, missing_dep, init_colours
from ftk.config import ProjectConfig, FlavorConfig


WHITE       = (255, 255, 255, 255)
TRANSPARENT = (0, 0, 0, 0)
PLATFORMS         = ("ios", "android", "web")
DESKTOP_PLATFORMS = ("windows", "macos", "linux")
ALL_PLATFORMS     = (*PLATFORMS, *DESKTOP_PLATFORMS)

LAUNCHER_LOGO_RATIO       = 0.90
ROUND_LOGO_RATIO          = 0.65
ADAPTIVE_FOREGROUND_RATIO = 0.70
MASKABLE_LOGO_RATIO       = 0.80

# Adaptive icon layers are 108dp, of which a launcher shows the middle 72dp, and only a 66dp circle
# in the middle is safe from every launcher's mask. A layer drawn at the 48dp launcher size is
# stretched 2.25x, which is why the old foregrounds looked soft.
ADAPTIVE_LAYER_DP  = 108
LAUNCHER_DP        = 48
ADAPTIVE_SAFE      = 33 / 108   # radius of the safe circle, as a share of the layer
ROUND_SAFE         = 0.46       # the legacy round icon's circle, a little inside its edge
MASKABLE_SAFE      = 0.40       # the web's maskable safe zone: a circle of 80% diameter

# A badge: a shape of one colour (a disc) on transparency, covering at least this much of its own
# bounds, with that colour making up at least this much of what is not transparent
BADGE_MIN_COVER = 0.40
BADGE_MIN_SHARE = 0.50
# How far (summed RGB difference) a pixel has to be from the background to count as the logo
GLYPH_DISTANCE  = 90


@dataclass(frozen=True)
class IosIconSpec:
    base_size: float
    scale: int
    filename: str

    @property
    def pixel_size(self) -> int:
        return int(self.base_size * self.scale)


@dataclass(frozen=True)
class AndroidDensity:
    folder: str
    px: int


IOS_ICONS: list[IosIconSpec] = [
    IosIconSpec(20,    1, "Icon-App-20x20@1x.png"),
    IosIconSpec(20,    2, "Icon-App-20x20@2x.png"),
    IosIconSpec(20,    3, "Icon-App-20x20@3x.png"),
    IosIconSpec(29,    1, "Icon-App-29x29@1x.png"),
    IosIconSpec(29,    2, "Icon-App-29x29@2x.png"),
    IosIconSpec(29,    3, "Icon-App-29x29@3x.png"),
    IosIconSpec(40,    1, "Icon-App-40x40@1x.png"),
    IosIconSpec(40,    2, "Icon-App-40x40@2x.png"),
    IosIconSpec(40,    3, "Icon-App-40x40@3x.png"),
    IosIconSpec(50,    1, "Icon-App-50x50@1x.png"),
    IosIconSpec(50,    2, "Icon-App-50x50@2x.png"),
    IosIconSpec(57,    1, "Icon-App-57x57@1x.png"),
    IosIconSpec(57,    2, "Icon-App-57x57@2x.png"),
    IosIconSpec(60,    2, "Icon-App-60x60@2x.png"),
    IosIconSpec(60,    3, "Icon-App-60x60@3x.png"),
    IosIconSpec(72,    1, "Icon-App-72x72@1x.png"),
    IosIconSpec(72,    2, "Icon-App-72x72@2x.png"),
    IosIconSpec(76,    1, "Icon-App-76x76@1x.png"),
    IosIconSpec(76,    2, "Icon-App-76x76@2x.png"),
    IosIconSpec(83.5,  2, "Icon-App-83.5x83.5@2x.png"),
    IosIconSpec(1024,  1, "Icon-App-1024x1024@1x.png"),
]
ANDROID_DENSITIES: list[AndroidDensity] = [
    AndroidDensity("mdpi",    48),
    AndroidDensity("hdpi",    72),
    AndroidDensity("xhdpi",   96),
    AndroidDensity("xxhdpi",  144),
    AndroidDensity("xxxhdpi", 192),
]
NOTIFICATION_SIZES: dict[str, int] = {
    "mdpi": 24, "hdpi": 36, "xhdpi": 48, "xxhdpi": 72, "xxxhdpi": 96,
}
WEB_STANDARD_SIZES = [
    16, 32, 48, 57, 60, 70, 72, 76, 96, 114, 120, 128,
    144, 150, 152, 167, 180, 192, 256, 310, 384, 512,
]
WEB_MASKABLE_SIZES = [192, 512]
# The sizes index.html offers as apple-touch-icon: iOS puts a transparent one on black, so these
# are opaque, on the icon's own background, like the app icon
WEB_APPLE_TOUCH_SIZES = {57, 60, 72, 76, 114, 120, 144, 152, 167, 180}
WINDOWS_ICO_SIZES = [16, 32, 48, 256]
MACOS_ICON_SIZES: list[tuple[int, int, str]] = [
    (16,   1, "app_icon_16.png"),
    (16,   2, "app_icon_16@2x.png"),
    (32,   1, "app_icon_32.png"),
    (32,   2, "app_icon_32@2x.png"),
    (128,  1, "app_icon_128.png"),
    (128,  2, "app_icon_128@2x.png"),
    (256,  1, "app_icon_256.png"),
    (256,  2, "app_icon_256@2x.png"),
    (512,  1, "app_icon_512.png"),
    (512,  2, "app_icon_512@2x.png"),
]
LINUX_ICON_SIZES = [16, 32, 48, 64, 128, 256, 512]

_ASSET_XCASSETS = "Assets.xcassets"


def _require_pil():
    try:
        from PIL import Image, ImageDraw  # noqa: F401
        return Image, ImageDraw
    except ImportError:
        missing_dep("Pillow", "icons")
        return None, None


# ---------------------------------------------------------------------------
# Helpers (all take a live PIL module reference - never import at module top)
# ---------------------------------------------------------------------------

def _p(root: str, *parts: str) -> str:
    return os.path.join(root, *parts)

@dataclass(frozen=True)
class IconTarget:
    label: str
    sources: tuple[str, ...]
    android_src_set: str 
    ios_iconset: str
    web_folder: str
    notification_color: str
    adaptive_bg: str
    colors_file: str

    def with_variant(self, variant: str) -> "IconTarget":
        """The same target read from its variant images: tool/icons/ddi.png -> tool/icons/ddi_holiday.png.

        Only the variant images count, never the normal ones as a fallback: a festive set that is
        festive on some platforms and plain on others is worse than an error saying what is missing.
        """
        def suffixed(rel: str) -> str:
            stem, ext = os.path.splitext(rel)
            return f"{stem}_{variant}{ext}"
        return IconTarget(
            label=f"{self.label} ({variant})",
            sources=tuple(suffixed(s) for s in self.sources),
            android_src_set=self.android_src_set,
            ios_iconset=self.ios_iconset,
            web_folder=self.web_folder,
            notification_color=self.notification_color,
            adaptive_bg=self.adaptive_bg,
            colors_file=self.colors_file,
        )


def _target_from_flavor(f: FlavorConfig) -> IconTarget:
    return IconTarget(
        label=f.name,
        sources=(f.source_primary, f.splash_source),
        android_src_set=f.name,
        ios_iconset=f"AppIcon-{f.name}",
        web_folder=f.web_folder,
        notification_color=f.notification_color,
        adaptive_bg=f.adaptive_bg,
        colors_file="colors.xml",
    )


def _default_target() -> IconTarget:
    return IconTarget(
        label="default",
        sources=("tool/icons/icon.png", "assets/icon/icon.png", "assets/img/splash.png"),
        android_src_set="main",
        ios_iconset="AppIcon",
        web_folder="web/icons",
        notification_color="#1B5E20",
        adaptive_bg="#FFFFFF",
        colors_file="ic_launcher_colors.xml",
    )


def _load_source(root, target, pil_image):
    for i, rel in enumerate(target.sources):
        path = _p(root, rel)
        if os.path.exists(path):
            info(f"Source ({'primary' if i == 0 else 'fallback'}): {path}")
            img = pil_image.open(path).convert("RGBA")
            info(f"Size             : {img.width}x{img.height}px")
            return img
    raise FileNotFoundError("Source image not found: " + " or ".join(_p(root, s) for s in target.sources))


def _make_circle_mask(pil_image, pil_draw, size: int):
    mask = pil_image.new("L", (size, size), 0)
    pil_draw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    return mask

def _contain(pil_image, img, box: int):
    scale = min(box / img.width, box / img.height)
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    return img.resize(size, pil_image.Resampling.LANCZOS)

def _fit_square(pil_image, src, size: int):
    canvas = pil_image.new("RGBA", (size, size), TRANSPARENT)
    logo = _contain(pil_image, src, size)
    canvas.paste(logo, ((size - logo.width) // 2, (size - logo.height) // 2), logo)
    return canvas

def _paste_centered(pil_image, canvas, logo, size: int, ratio: float):
    # contained both ways: thumbnail() only ever shrank, so a 512px logo sat at half size in the
    # 1024px App Store icon
    logo = _contain(pil_image, logo, max(1, int(size * ratio)))
    offset = ((size - logo.width) // 2, (size - logo.height) // 2)
    canvas.paste(logo, offset, logo)
    return canvas


# ---------------------------------------------------------------------------
# Background and logo: what an icon stands on, edge to edge, and what is drawn on it
# ---------------------------------------------------------------------------

def _hex_rgba(value: str) -> tuple[int, int, int, int]:
    v = value.lstrip("#")
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16), 255)


def _rgba_hex(colour) -> str:
    return "#{:02X}{:02X}{:02X}".format(*colour[:3])


def _corners(img):
    w, h = img.size
    return [img.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]


def _opaque_corners(img) -> bool:
    return all(c[3] >= 250 for c in _corners(img))


def _trimmed(src):
    """The logo without the transparent margin around it."""
    box = src.getchannel("A").getbbox()
    return src.crop(box) if box else src


def _badge_colour(pil_image, src):
    """The colour of a badge-shaped logo (a coloured disc on transparency), or None."""
    small = _trimmed(src).resize((128, 128), pil_image.Resampling.NEAREST)
    pixels = list(small.getdata())
    opaque = [px[:3] for px in pixels if px[3] == 255]
    if len(opaque) < BADGE_MIN_COVER * len(pixels):
        return None
    colour, count = Counter(opaque).most_common(1)[0]
    return (*colour, 255) if count >= BADGE_MIN_SHARE * len(opaque) else None


def _is_badge(pil_image, src) -> bool:
    return not _opaque_corners(src) and _badge_colour(pil_image, src) is not None


def _background_of(pil_image, src, configured: str = "#FFFFFF"):
    """What the icon stands on, edge to edge: the logo's own background whenever it has one.

    A logo drawn on a background (opaque corners) keeps it. A badge - a coloured disc on
    transparency - gets the disc's colour, so the icon is that colour to its edges instead of a disc
    floating on another colour (on white, iOS 18+ turns the margin black in dark mode). Only a logo
    with no background of its own stands on the flavour's adaptive_bg (white by default): a pastel
    around a logo that brings its own white would show as a box.
    """
    if _opaque_corners(src):
        return (*_corners(src)[0][:3], 255)
    badge = _badge_colour(pil_image, src)
    if badge:
        return badge
    return _hex_rgba(configured) if configured else WHITE


def _is_full_bleed(src, background) -> bool:
    """A logo that is already a whole icon: opaque to the corners, on a colour of its own."""
    return _opaque_corners(src) and background[:3] != WHITE[:3]


def _glyph_mask(pil_image, src, background):
    """Where the logo is: pixels clearly unlike the background, softly edged, as an L image.

    The summed RGB difference from the background, saturating at 255 (only the first 120 matter),
    ramped from a third of GLYPH_DISTANCE up to full strength, times the pixel's own opacity."""
    from PIL import ImageChops
    rgba = src.convert("RGBA")
    diff = ImageChops.difference(rgba.convert("RGB"), pil_image.new("RGB", rgba.size, background[:3]))
    r, g, b = diff.split()
    total = ImageChops.add(ImageChops.add(r, g), b)
    low = GLYPH_DISTANCE // 3
    level = total.point(lambda d: max(0, min(255, (d - low) * 255 // GLYPH_DISTANCE)))
    return ImageChops.multiply(level, rgba.getchannel("A"))


def _logo_layer(pil_image, src, background):
    """The logo as it is drawn on its background.

    A badge loses its disc: only what differs from the disc's colour is kept, and the background
    stands in for the rest. Pasting the disc itself leaves a hairline ring where its soft rim meets
    a background of the same colour. Anything else is kept whole.
    """
    if not _is_badge(pil_image, src):
        return src
    from PIL import ImageFilter
    trimmed = _trimmed(src)
    rim = max(3, (min(trimmed.size) // 100) | 1)
    # the rim's pixels differ from the disc's colour only because they are half transparent; the
    # padding lets the erosion reach the points where the disc touches its bounds
    pad = rim
    alpha = pil_image.new("L", (trimmed.width + 2 * pad, trimmed.height + 2 * pad), 0)
    alpha.paste(trimmed.getchannel("A").point(lambda a: 255 if a == 255 else 0), (pad, pad))
    inner = alpha.filter(ImageFilter.MinFilter(rim)).crop((pad, pad, pad + trimmed.width, pad + trimmed.height))
    glyph = _glyph_mask(pil_image, trimmed, background)
    layer = trimmed.copy()
    layer.putalpha(pil_image.composite(glyph, pil_image.new("L", glyph.size, 0), inner))
    return layer


def _safe_ratio(pil_image, src, background, safe_radius: float, cap: float, fill: float = 1.0) -> float:
    """How large the logo may be drawn, as a share of the canvas, so that all of it stays inside a
    centred circle of safe_radius (a share of the canvas) - the part every mask shows. Never more
    than cap, the size it was drawn at before. A whole icon is drawn at least at fill, the share
    that covers everything the mask shows: smaller, its own edges would show inside the mask."""
    if _is_full_bleed(src, background):
        return max(cap, fill)
    mask = _glyph_mask(pil_image, src, background)
    small = mask.resize((128, max(1, round(128 * src.height / src.width))), pil_image.Resampling.BILINEAR)
    w, h = small.size
    cx, cy = (w - 1) / 2, (h - 1) / 2
    data = small.load()
    far = 0.0
    for y in range(h):
        for x in range(w):
            if data[x, y] > 64:
                far = max(far, ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5)
    return cap if far == 0 else min(cap, safe_radius * max(w, h) / far)


def _on_background(pil_image, logo, background, size: int, ratio: float):
    """The logo on its background, square and opaque. Contained, never stretched."""
    canvas = pil_image.new("RGBA", (size, size), background)
    return _paste_centered(pil_image, canvas, logo, size, ratio)


def _contained(pil_image, src, size: int):
    """The logo itself on transparency, kept in proportion: favicons and the plain web icons."""
    return _paste_centered(pil_image, pil_image.new("RGBA", (size, size), TRANSPARENT), src, size, 1.0)


def _monochrome(pil_image, logo, background, size: int, ratio: float):
    """The logo as one white shape on transparency, for Android 13+ themed icons to tint."""
    mask = _glyph_mask(pil_image, logo, background)
    layer = pil_image.new("RGBA", mask.size, WHITE)
    layer.putalpha(mask)
    return _paste_centered(pil_image, pil_image.new("RGBA", (size, size), TRANSPARENT), layer, size, ratio)


def _make_launcher(pil_image, logo, background, size: int):
    return _on_background(pil_image, logo, background, size, LAUNCHER_LOGO_RATIO)


def _make_round(pil_image, pil_draw, logo, background, size: int):
    ratio = _safe_ratio(pil_image, logo, background, ROUND_SAFE, ROUND_LOGO_RATIO)
    icon  = _on_background(pil_image, logo, background, size, ratio)
    # cut to the circle after drawing, so nothing - a whole-icon logo's corners included - spills out
    icon.putalpha(_make_circle_mask(pil_image, pil_draw, size))
    return icon


def _make_adaptive_fg(pil_image, logo, size: int, ratio: float):
    return _paste_centered(pil_image, pil_image.new("RGBA", (size, size), TRANSPARENT), logo, size, ratio)


def _dominant_color(pil_image, img) -> tuple[int, int, int, int]:
    small  = img.resize((64, 64), pil_image.Resampling.LANCZOS).convert("RGBA")
    pixels = [px for px in small.getdata() if px[3] > 128]
    if not pixels:
        return (1, 117, 194, 255)

    def bucket(v: int) -> int:
        return (v // 32) * 32

    counts = Counter((bucket(r), bucket(g), bucket(b)) for r, g, b, _ in pixels)
    r, g, b = counts.most_common(1)[0][0]
    return (r + 16, g + 16, b + 16, 255)


def _should_write(path: str, only_new: bool) -> bool:
    return not (only_new and os.path.exists(path))


def _save_png(img, path: str, only_new: bool = False) -> None:
    if not _should_write(path, only_new):
        print(f"      ~ {os.path.basename(path):<44} (skip)")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, format="PNG", optimize=True)
    kb = os.path.getsize(path) / 1024
    print(f"      + {os.path.basename(path):<44} ({kb:6.1f} KB)")


def _write_xml(path: str, content: str, only_new: bool = False) -> None:
    if not _should_write(path, only_new):
        print(f"      ~ {os.path.basename(path):<44} (skip)")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"      + {os.path.basename(path):<44} (XML)")


def _adaptive_xml(fg_ref: str, bg_ref: str, mono_ref: str | None = None) -> str:
    mono = f'    <monochrome android:drawable="{mono_ref}"/>\n' if mono_ref else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        f'    <background android:drawable="{bg_ref}"/>\n'
        f'    <foreground android:drawable="{fg_ref}"/>\n'
        f"{mono}"
        "</adaptive-icon>\n"
    )


def _colors_xml(bg_hex: str, notif_hex: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        f'    <color name="ic_launcher_background">{bg_hex}</color>\n'
        f'    <color name="notification_color">{notif_hex}</color>\n'
        "</resources>\n"
    )


# ---------------------------------------------------------------------------
# Per-platform generators
# ---------------------------------------------------------------------------

def _gen_ios(root: str, target: IconTarget, only_new: bool, pil_image, pil_draw) -> None:
    info("[iOS] Generating icons...")
    src = _load_source(root, target, pil_image)
    background = _background_of(pil_image, src, target.adaptive_bg)
    logo = _logo_layer(pil_image, src, background)
    info(f"Background       : {_rgba_hex(background)}")
    out_dir = _p(root, "ios", "Runner", _ASSET_XCASSETS, f"{target.ios_iconset}.appiconset")
    os.makedirs(out_dir, exist_ok=True)
    written = 0
    for spec in IOS_ICONS:
        px   = spec.pixel_size
        dest = os.path.join(out_dir, spec.filename)
        if not _should_write(dest, only_new):
            print(f"      ~ {spec.filename:<44} (skip)")
            continue
        # opaque to its edges: iOS takes no transparency, and a white margin goes black in dark mode
        canvas = _on_background(pil_image, logo, background, px, 1.0).convert("RGB")
        _save_png(canvas, dest)
        written += 1
    info(f"-> {written}/{len(IOS_ICONS)} iOS icons in {out_dir}")


ICON_LAUNCHER = "ic_launcher.png"
ICON_LAUNCHER_ROUND = "ic_launcher_round.png"
ICON_LAUNCHER_FOREGROUND = "ic_launcher_foreground.png"
ICON_LAUNCHER_MONOCHROME = "ic_launcher_monochrome.png"
ICON_NOTIFICATION = "ic_notification.png"
ICON_LAUNCHER_XML = "ic_launcher.xml"
ICON_LAUNCHER_ROUND_XML = "ic_launcher_round.xml"
COLORS_XML = "colors.xml"

def _gen_android(root: str, target: IconTarget, only_new: bool, pil_image, pil_draw) -> None:
    info("[Android] Generating icons...")
    src = _load_source(root, target, pil_image)
    background = _background_of(pil_image, src, target.adaptive_bg)
    logo = _logo_layer(pil_image, src, background)
    ratio = _safe_ratio(pil_image, logo, background, ADAPTIVE_SAFE, ADAPTIVE_FOREGROUND_RATIO, fill=72 / 108)
    # a whole-icon logo has no clean single-colour shape to tint; Android 16 QPR2+ themes it itself
    themed = not _is_full_bleed(src, background)
    info(f"Background       : {_rgba_hex(background)}")
    info(f"Foreground scale : {ratio:.2f} of the 108dp layer")
    base_dir = _p(root, "android", "app", "src", target.android_src_set, "res")
    for kind in ("mipmap", "drawable"):
        info(f"{kind} icons:")
        for density in ANDROID_DENSITIES:
            out = os.path.join(base_dir, f"{kind}-{density.folder}")
            layer_px = density.px * ADAPTIVE_LAYER_DP // LAUNCHER_DP
            _save_png(_make_launcher(pil_image, logo, background, density.px),        os.path.join(out, ICON_LAUNCHER),            only_new)
            _save_png(_make_round(pil_image, pil_draw, logo, background, density.px), os.path.join(out, ICON_LAUNCHER_ROUND),      only_new)
            _save_png(_make_adaptive_fg(pil_image, logo, layer_px, ratio),           os.path.join(out, ICON_LAUNCHER_FOREGROUND), only_new)
            if themed:
                _save_png(_monochrome(pil_image, logo, background, layer_px, ratio), os.path.join(out, ICON_LAUNCHER_MONOCHROME), only_new)
    info("drawable notification icons:")
    for density, px in NOTIFICATION_SIZES.items():
        out = os.path.join(base_dir, f"drawable-{density}")
        # the logo's own shape in white: the old greyscale copy of the whole picture came out as a
        # white square for every logo drawn on white, and as a white disc for a badge
        _save_png(_monochrome(pil_image, logo, background, px, 1.0), os.path.join(out, ICON_NOTIFICATION), only_new)
    info("XML files:")
    any_dir = os.path.join(base_dir, "mipmap-anydpi-v26")
    xml = _adaptive_xml(
        "@mipmap/ic_launcher_foreground",
        "@color/ic_launcher_background",
        "@mipmap/ic_launcher_monochrome" if themed else None,
    )
    _write_xml(os.path.join(any_dir, ICON_LAUNCHER_XML),       xml, only_new)
    _write_xml(os.path.join(any_dir, ICON_LAUNCHER_ROUND_XML), xml, only_new)
    _write_xml(os.path.join(base_dir, "values", target.colors_file), _colors_xml(_rgba_hex(background), target.notification_color), only_new)
    info(f"-> Android icons in {base_dir}")


def _gen_web(root: str, target: IconTarget, only_new: bool, pil_image, pil_draw) -> None:
    info("[Web] Generating icons...")
    src = _load_source(root, target, pil_image)
    background = _background_of(pil_image, src, target.adaptive_bg)
    logo = _logo_layer(pil_image, src, background)
    out_dir = _p(root, target.web_folder)
    os.makedirs(out_dir, exist_ok=True)
    theme_color = _dominant_color(pil_image, src)
    info(f"Theme color: RGB{theme_color[:3]}")
    count = 0
    for size in WEB_STANDARD_SIZES:
        name = f"Icon-{size}.png"
        dest = os.path.join(out_dir, name)
        if not _should_write(dest, only_new):
            print(f"      ~ {name:<44} (skip)")
            continue
        if size in WEB_APPLE_TOUCH_SIZES:
            icon = _on_background(pil_image, logo, background, size, 1.0)
        else:
            icon = _contained(pil_image, src, size)
        icon.save(dest, format="PNG", optimize=True)
        kb = os.path.getsize(dest) / 1024
        print(f"      + {name:<44} ({kb:.1f} KB)")
        count += 1
    for size in WEB_MASKABLE_SIZES:
        name = f"Icon-maskable-{size}.png"
        dest = os.path.join(out_dir, name)
        if not _should_write(dest, only_new):
            print(f"      ~ {name:<44} (skip)")
            continue
        # a maskable icon is cut to any shape: transparent corners would turn black or white
        ratio  = _safe_ratio(pil_image, logo, background, MASKABLE_SAFE, MASKABLE_LOGO_RATIO)
        canvas = _on_background(pil_image, logo, background, size, ratio)
        canvas.save(dest, format="PNG", optimize=True)
        kb = os.path.getsize(dest) / 1024
        print(f"      + {name:<44} ({kb:.1f} KB)")
        count += 1
    name = "Icon-310x150.png"
    dest = os.path.join(out_dir, name)
    if _should_write(dest, only_new):
        tile = pil_image.new("RGBA", (310, 150), theme_color)
        tile_logo = _contained(pil_image, src, 120)
        tile.paste(tile_logo, (95, 15), tile_logo)
        tile.save(dest, format="PNG", optimize=True)
        kb = os.path.getsize(dest) / 1024
        print(f"      + {name:<44} ({kb:.1f} KB)")
        count += 1
    else:
        print(f"      ~ {name:<44} (skip)")
    info(f"-> {count} web icons in {out_dir}")

    info("favicon:")
    favicon_dir = os.path.dirname(out_dir)
    favicon_png = os.path.join(favicon_dir, "favicon.png")
    _save_png(_contained(pil_image, src, 32), favicon_png, only_new)
    favicon_ico = os.path.join(favicon_dir, "favicon.ico")
    if _should_write(favicon_ico, only_new):
        frames = [_contained(pil_image, src, s) for s in [16, 32, 48]]
        frames[0].save(
            favicon_ico, format="ICO",
            sizes=[(s, s) for s in [16, 32, 48]],
            append_images=frames[1:],
        )
        kb = os.path.getsize(favicon_ico) / 1024
        print(f"      + {'favicon.ico':<44} ({kb:6.1f} KB)")
    else:
        print(f"      ~ {'favicon.ico':<44} (skip)")


def _gen_windows(root: str, target: IconTarget, only_new: bool, pil_image, pil_draw) -> None:
    info("[Windows] Generating .ico...")
    src = _load_source(root, target, pil_image)
    dest = _p(root, "windows", "runner", "resources", "app_icon.ico")
    if not _should_write(dest, only_new):
        print("      ~ app_icon.ico (skip)")
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    frames = [_contained(pil_image, src, s) for s in WINDOWS_ICO_SIZES]
    frames[0].save(dest, format="ICO", sizes=[(s, s) for s in WINDOWS_ICO_SIZES], append_images=frames[1:])
    kb = os.path.getsize(dest) / 1024
    print(f"      + app_icon.ico ({kb:.1f} KB)")
    info(f"-> Windows icon in {dest}")


def _gen_macos(root: str, target: IconTarget, only_new: bool, pil_image, pil_draw) -> None:
    info("[macOS] Generating icons...")
    src = _load_source(root, target, pil_image)
    out_dir = _p(root, "macos", "Runner", _ASSET_XCASSETS, "AppIcon.appiconset")
    os.makedirs(out_dir, exist_ok=True)
    written, seen = 0, set()
    for base_size, scale, fname in MACOS_ICON_SIZES:
        if fname in seen:
            continue
        seen.add(fname)
        px = base_size * scale
        dest = os.path.join(out_dir, fname)
        if not _should_write(dest, only_new):
            print(f"      ~ {fname:<44} (skip)")
            continue
        _save_png(_contained(pil_image, src, px), dest)
        written += 1
    info(f"-> {written}/{len(seen)} macOS icons in {out_dir}")


def _gen_linux(root: str, target: IconTarget, only_new: bool, pil_image, pil_draw) -> None:
    info("[Linux] Generating icons...")
    src = _load_source(root, target, pil_image)
    base_dir = _p(root, "linux", "icons")
    os.makedirs(base_dir, exist_ok=True)
    count = 0
    for size in LINUX_ICON_SIZES:
        name = f"app_icon_{size}.png"
        dest = os.path.join(base_dir, name)
        if not _should_write(dest, only_new):
            print(f"      ~ {name:<44} (skip)")
            continue
        _save_png(_contained(pil_image, src, size), dest)
        count += 1
    info(f"-> {count}/{len(LINUX_ICON_SIZES)} Linux icons in {base_dir}")


_GENERATORS = {
    "ios":     _gen_ios,
    "android": _gen_android,
    "web":     _gen_web,
    "windows": _gen_windows,
    "macos":   _gen_macos,
    "linux":   _gen_linux,
}


# ---------------------------------------------------------------------------
# Verifiers
# ---------------------------------------------------------------------------

def _check(path: str, label: str) -> bool:
    exists = os.path.exists(path)
    print(f"    [{'OK' if exists else 'FAIL'}] {label}")
    return exists


def _verify_ios(root: str, target: IconTarget) -> bool:
    d = _p(root, "ios", "Runner", _ASSET_XCASSETS, f"{target.ios_iconset}.appiconset")
    expected = {s.filename for s in IOS_ICONS}
    found = {f for f in os.listdir(d) if f.endswith(".png")} if os.path.isdir(d) else set()
    missing = expected - found
    print(f"    [{'OK' if not missing else 'FAIL'}] iOS: {len(found)}/{len(expected)} PNG files")
    for f in sorted(missing):
        print(f"         Missing: {f}")
    return not missing


def _verify_android(root: str, target: IconTarget) -> bool:
    base = _p(root, "android", "app", "src", target.android_src_set, "res")
    paths = [
        (os.path.join(base, "mipmap-xxxhdpi",    ICON_LAUNCHER),            f"mipmap-xxxhdpi/{ICON_LAUNCHER}"),
        (os.path.join(base, "mipmap-xxxhdpi",    ICON_LAUNCHER_ROUND),      f"mipmap-xxxhdpi/{ICON_LAUNCHER_ROUND}"),
        (os.path.join(base, "mipmap-xxxhdpi",    ICON_LAUNCHER_FOREGROUND), f"mipmap-xxxhdpi/{ICON_LAUNCHER_FOREGROUND}"),
        (os.path.join(base, "mipmap-anydpi-v26", ICON_LAUNCHER_XML),            f"mipmap-anydpi-v26/{ICON_LAUNCHER_XML}"),
        (os.path.join(base, "mipmap-anydpi-v26", ICON_LAUNCHER_ROUND_XML),      f"mipmap-anydpi-v26/{ICON_LAUNCHER_ROUND_XML}"),
        (os.path.join(base, "values",            COLORS_XML),                 f"values/{COLORS_XML}"),
        (os.path.join(base, "drawable-xxxhdpi",  ICON_NOTIFICATION),        f"drawable-xxxhdpi/{ICON_NOTIFICATION}"),
    ]
    return all(_check(p, l) for p, l in paths)


def _verify_web(root: str, target: IconTarget) -> bool:
    out = _p(root, target.web_folder)
    expected = (
        {f"Icon-{s}.png" for s in WEB_STANDARD_SIZES}
        | {f"Icon-maskable-{s}.png" for s in WEB_MASKABLE_SIZES}
        | {"Icon-310x150.png"}
    )
    found = {f for f in os.listdir(out) if f.endswith(".png")} if os.path.isdir(out) else set()
    missing = expected - found
    print(f"    [{'OK' if not missing else 'FAIL'}] Web: {len(found)}/{len(expected)} PNG files")
    for f in sorted(missing):
        print(f"         Missing: {f}")
    ok = not missing
    favicon_dir = os.path.dirname(out)
    for name in ("favicon.png", "favicon.ico"):
        exists = os.path.exists(os.path.join(favicon_dir, name))
        print(f"    [{'OK' if exists else 'FAIL'}] {name}")
        ok = ok and exists
    return ok


def _verify_windows(root: str, target: IconTarget) -> bool:
    return _check(_p(root, "windows", "runner", "resources", "app_icon.ico"), "Windows: app_icon.ico")


def _verify_macos(root: str, target: IconTarget) -> bool:
    out = _p(root, "macos", "Runner", _ASSET_XCASSETS, "AppIcon.appiconset")
    expected = {fn for _, _, fn in MACOS_ICON_SIZES}
    found = {f for f in os.listdir(out) if f.endswith(".png")} if os.path.isdir(out) else set()
    missing = expected - found
    print(f"    [{'OK' if not missing else 'FAIL'}] macOS: {len(found)}/{len(expected)} PNG files")
    return not missing


def _verify_linux(root: str, target: IconTarget) -> bool:
    base = _p(root, "linux", "icons")
    expected = {f"app_icon_{s}.png" for s in LINUX_ICON_SIZES}
    found = {f for f in os.listdir(base) if f.endswith(".png")} if os.path.isdir(base) else set()
    missing = expected - found
    print(f"    [{'OK' if not missing else 'FAIL'}] Linux: {len(found)}/{len(expected)} PNG files")
    return not missing


_VERIFIERS = {
    "ios": _verify_ios, "android": _verify_android, "web": _verify_web,
    "windows": _verify_windows, "macos": _verify_macos, "linux": _verify_linux,
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _generate_icons(root, targets, platforms, only_new, pil_image, pil_draw):
    for target in targets:
        header(f"FLAVOR: {target.label.upper()}")
        try:
            for plat in platforms:
                gen = _GENERATORS.get(plat)
                if gen:
                    gen(root, target, only_new, pil_image, pil_draw)
        except FileNotFoundError as exc:
            err(str(exc))


def _verify_icons(root, targets, platforms) -> bool:
    all_ok = True
    for target in targets:
        info(f"Flavor: {target.label}")
        for plat in platforms:
            verifier = _VERIFIERS.get(plat)
            if verifier and not verifier(root, target):
                all_ok = False
    return all_ok


def run(cfg: ProjectConfig, argv: list[str]) -> int:
    init_colours()
    parser = argparse.ArgumentParser(prog="ftk icons", description="Generate app icons.")
    if cfg.has_flavors:
        parser.add_argument("--flavor", "-f", nargs="+",
                            choices=[*cfg.flavor_names, "all"], metavar="FLAVOR",
                            help=f"Flavors (default: all). Choices: {', '.join(cfg.flavor_names)}, all")
    parser.add_argument("--platform", "-p", nargs="+", choices=list(ALL_PLATFORMS),
                        help=f"Platforms (default: {', '.join(PLATFORMS)})")
    parser.add_argument("--new", "-n", action="store_true", help="Skip icons that already exist.")
    parser.add_argument("--variant", "-v", metavar="NAME",
                        help="Read <source>_NAME.png instead of <source>.png, e.g. --variant holiday "
                             "reads tool/icons/<flavor>_holiday.png. Writes to the usual places: "
                             "run again without it to go back.")
    args = parser.parse_args(argv)

    pil_image, pil_draw = _require_pil()
    if pil_image is None:
        return 1

    chosen = getattr(args, "flavor", None)
    if not cfg.has_flavors:
        targets = [_default_target()]
    elif not chosen or "all" in chosen:
        targets = [_target_from_flavor(f) for f in cfg.flavors]
    else:
        targets = [_target_from_flavor(cfg.flavor(n)) for n in chosen]
    if args.variant:
        targets = [t.with_variant(args.variant) for t in targets]
    selected_platforms = args.platform or list(PLATFORMS)

    header("Flutter Icon Generator")
    info(f"Project root : {cfg.root}")
    info(f"Flavors      : {', '.join(t.label for t in targets)}")
    info(f"Platforms    : {', '.join(selected_platforms)}")
    info(f"Mode         : {'only-new (skip existing)' if args.new else 'overwrite'}")

    _generate_icons(cfg.root, targets, selected_platforms, args.new, pil_image, pil_draw)

    header("Verification")
    all_ok = _verify_icons(cfg.root, targets, selected_platforms)

    print()
    if all_ok:
        ok("All icons generated successfully.")
        return 0
    warn("Some icons are missing - see output above.")
    return 1
