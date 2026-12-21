#!/usr/bin/env python3
"""
Build, validate, and install the Firefly Night + Clear Stream dual-theme Antigravity plugin.

Themes bundled:
1. firefly-night (Dark):
   - Home: ~3x brighter moonlit summer forest & lake WebP + 30 layered SVG/CSS fireflies.
   - Chat: Original ultra-dark v1 ink-teal forest WebP + composer-hugging glow & 14 rising fireflies.
2. clear-stream (Light, Makoto Shinkai Summer Scenic):
   - Home: Vibrant cobalt sky, cumulus clouds, emerald hills & clear stream WebP
           + 5 wind ribbons + 10 summer leaves + 10 dandelion seeds + 10 creek water glints.
   - Chat: Dedicated natively high-key crisp pastel Shinkai Chat illustration WebP (zero blur/fog)
           + 3 wind ribbons + 6 summer leaves + 6 dandelion seeds.

All SVGs use pure <radialGradient> (zero <feGaussianBlur>), zero DTD, <= 512 KiB,
and all themes pass automated WCAG AA contrast verification.
"""

from __future__ import annotations

import base64
import io
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageStat

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "source"
ASSETS_DIR = ROOT / "assets"
THEMES_DIR = ROOT / "themes"
PLUGIN_JSON = ROOT / "plugin.json"
INSTALL_DIR = Path.home() / ".gemini" / "config" / "plugins" / "firefly-night"

SVG_HARD_LIMIT = 512 * 1024  # 512 KiB
SVG_TARGET_LIMIT = 430 * 1024  # Safe headroom below 512 KiB
JSON_HARD_LIMIT = 64 * 1024  # 64 KiB

# v1 dark raw image baseline luma
V1_BASELINE_LUMA = 23.3

# Tunable exposure controls
HOME_DARK_BRIGHTNESS_GAIN = 0.88  # Calibrates 3.42x raw -> exact ~3.0x vs v1
HOME_DARK_CONTRAST_GAIN = 1.04
HOME_DARK_SHARPNESS_GAIN = 1.08

HOME_LIGHT_BRIGHTNESS_GAIN = 1.02
HOME_LIGHT_CONTRAST_GAIN = 1.03
HOME_LIGHT_SHARPNESS_GAIN = 1.06


def resolve_first_existing(names: tuple[str, ...]) -> Path:
    for name in names:
        candidate = SOURCE_DIR / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"None of {names} found in {SOURCE_DIR}")


def measure_luma(im: Image.Image) -> tuple[float, list[float]]:
    st = ImageStat.Stat(im.convert("RGB"))
    r, g, b = st.mean
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luma, [round(r, 1), round(g, 1), round(b, 1)]


def tune_image(im: Image.Image, brightness: float, contrast: float, sharpness: float) -> Image.Image:
    out = im.convert("RGB")
    if abs(brightness - 1.0) > 1e-3:
        out = ImageEnhance.Brightness(out).enhance(brightness)
    if abs(contrast - 1.0) > 1e-3:
        out = ImageEnhance.Contrast(out).enhance(contrast)
    if abs(sharpness - 1.0) > 1e-3:
        out = ImageEnhance.Sharpness(out).enhance(sharpness)
    return out


def audit_light_chat_readability(im: Image.Image, fg_hex: str = "#132630") -> tuple[float, float, float]:
    """
    Audit the central reading zone (x: 20%-80%, y: 8%-72%) of the crisp Light Chat illustration.
    Returns (mean_luma, p5_luma, p5_contrast_ratio_vs_fg).
    """
    rgb = im.convert("RGB")
    w, h = rgb.size
    crop = rgb.crop((int(w * 0.20), int(h * 0.08), int(w * 0.80), int(h * 0.72)))
    mean_luma, mean_rgb = measure_luma(crop)

    # Sample pixels on a downsampled grid for fast P5 darkest-pixel audit
    small = crop.resize((160, 90), Image.Resampling.BILINEAR)
    pixels = list(small.getdata())
    lumas_with_rgb = sorted((0.2126 * r + 0.7152 * g + 0.0722 * b, (r, g, b)) for (r, g, b) in pixels)
    p5_idx = max(0, int(len(lumas_with_rgb) * 0.05))
    p5_luma, p5_rgb = lumas_with_rgb[p5_idx]
    p5_hex = f"#{p5_rgb[0]:02X}{p5_rgb[1]:02X}{p5_rgb[2]:02X}"
    p5_ratio = contrast_ratio(fg_hex, p5_hex)
    print(
        f"  [AUDIT] Light Chat center reading zone: mean RGB={mean_rgb}, mean luma={mean_luma:.1f}, "
        f"P5 darkest RGB={list(p5_rgb)} (luma={p5_luma:.1f}) -> {fg_hex} contrast={p5_ratio:.2f}:1"
    )
    return mean_luma, p5_luma, p5_ratio


def encode_webp_for_surface(
    im: Image.Image,
    max_svg_overhead: int = 28 * 1024,
    target_limit: int = SVG_TARGET_LIMIT,
) -> tuple[str, int, tuple[int, int], int]:
    """Resize/compress PIL image to WebP Base64 fitting safely inside SVG size cap."""
    candidates = [
        ((1920, 1080), 90),
        ((1920, 1080), 84),
        ((1600, 900), 86),
        ((1600, 900), 80),
        ((1600, 900), 74),
        ((1440, 810), 78),
        ((1440, 810), 72),
        ((1280, 720), 74),
        ((1280, 720), 66),
    ]
    last_result: tuple[str, int, tuple[int, int], int] | None = None
    for (w, h), quality in candidates:
        resized = im.resize((w, h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="WEBP", quality=quality, method=6)
        raw = buf.getvalue()
        b64 = base64.b64encode(raw).decode("ascii")
        last_result = (b64, len(raw), (w, h), quality)
        if len(b64) + max_svg_overhead <= target_limit:
            return last_result

    assert last_result is not None
    return last_result


# ==============================================================================
# DARK THEME: FIREFLY NIGHT (夏夜微光)
# ==============================================================================

def build_home_svg(webp_b64: str) -> str:
    """Home hybrid SVG wallpaper for Firefly Night."""
    fireflies = [
        # Large foreground bokeh (6)
        (240, 290, "lg", "amber", 1, 18.4, -3.2, "soft", 7.8, -1.4),
        (590, 470, "lg", "cyan",  2, 20.6, -11.5, "soft", 8.6, -4.9),
        (980, 230, "lg", "amber", 3, 19.2, -6.8, "soft", 7.2, -2.7),
        (1340, 420, "lg", "amber", 4, 21.4, -14.1, "soft", 9.1, -6.3),
        (1650, 270, "lg", "cyan",  5, 17.8, -8.9, "soft", 8.2, -0.8),
        (430, 610, "lg", "amber", 6, 21.8, -16.4, "soft", 8.9, -5.2),
        # Medium midground (12)
        (150, 440, "md", "amber", 2, 14.6, -2.1, "mid", 6.1, -0.7),
        (340, 175, "md", "cyan",  5, 16.2, -9.4, "mid", 6.8, -3.5),
        (490, 340, "md", "amber", 1, 13.4, -5.7, "mid", 5.6, -2.2),
        (710, 215, "md", "amber", 4, 15.8, -11.2, "mid", 6.4, -4.8),
        (830, 515, "md", "cyan",  6, 17.1, -3.8, "mid", 7.1, -1.9),
        (1060, 390, "md", "amber", 3, 14.2, -7.6, "mid", 5.9, -4.1),
        (1195, 185, "md", "amber", 2, 16.7, -13.0, "mid", 6.6, -0.5),
        (1420, 250, "md", "cyan",  5, 15.1, -4.4, "mid", 6.2, -3.1),
        (1540, 520, "md", "amber", 1, 17.6, -10.3, "mid", 7.3, -5.6),
        (1770, 385, "md", "amber", 4, 14.9, -6.2, "mid", 5.8, -2.6),
        (680, 650, "md", "amber", 3, 18.8, -12.7, "mid", 6.9, -4.3),
        (1240, 610, "md", "cyan",  6, 16.4, -1.5, "mid", 6.5, -1.1),
        # Small distant sparks (12)
        (110, 230, "sm", "cyan",  3, 11.4, -4.5, "crisp", 4.9, -1.6),
        (285, 535, "sm", "amber", 6, 12.8, -8.2, "crisp", 5.4, -3.8),
        (415, 250, "sm", "amber", 2, 10.8, -1.9, "crisp", 4.8, -0.4),
        (560, 140, "sm", "amber", 4, 13.6, -6.7, "crisp", 5.7, -2.9),
        (765, 360, "sm", "cyan",  1, 11.9, -9.8, "crisp", 5.1, -4.2),
        (915, 125, "sm", "amber", 5, 13.2, -3.3, "crisp", 5.5, -1.2),
        (1020, 560, "sm", "amber", 2, 12.4, -10.6, "crisp", 5.2, -3.4),
        (1145, 305, "sm", "cyan",  4, 11.1, -5.1, "crisp", 4.9, -2.1),
        (1310, 145, "sm", "amber", 6, 13.9, -7.9, "crisp", 5.8, -4.6),
        (1485, 350, "sm", "amber", 3, 12.1, -2.6, "crisp", 5.0, -0.9),
        (1690, 165, "sm", "amber", 1, 14.3, -11.4, "crisp", 5.6, -3.7),
        (1815, 530, "sm", "cyan",  5, 12.6, -6.0, "crisp", 5.3, -2.4),
    ]

    tier_geom = {"lg": (18.5, 3.1), "md": (12.0, 2.2), "sm": (6.8, 1.3)}
    nodes: list[str] = []
    for x, y, tier, color, d_idx, d_dur, d_del, p_cls, p_dur, p_del in fireflies:
        halo_r, core_r = tier_geom[tier]
        grad_id = f"glow-{color}-{tier}"
        core_fill = "#FFF9DB" if color == "amber" else "#EEFFF6"
        core_op = "0.84" if tier == "lg" else "0.98"
        nodes.append(
            f'    <g transform="translate({x} {y})">\n'
            f'      <g class="drift-{d_idx}" style="animation-duration:{d_dur}s;animation-delay:{d_del}s">\n'
            f'        <g class="pulse-{p_cls}" style="animation-duration:{p_dur}s;animation-delay:{p_del}s">\n'
            f'          <circle r="{halo_r}" fill="url(#{grad_id})"/>\n'
            f'          <circle r="{core_r}" fill="{core_fill}" fill-opacity="{core_op}"/>\n'
            f'        </g>\n'
            f'      </g>\n'
            f'    </g>'
        )

    firefly_markup = "\n".join(nodes)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="bg-bottom-blend" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B1215" stop-opacity="0.0"/>
      <stop offset="80%" stop-color="#0B1215" stop-opacity="0.0"/>
      <stop offset="100%" stop-color="#0B1215" stop-opacity="0.88"/>
    </linearGradient>

    <radialGradient id="glow-amber-lg" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFF7CE" stop-opacity="0.82"/>
      <stop offset="30%" stop-color="#F6D365" stop-opacity="0.48"/>
      <stop offset="65%" stop-color="#F6D365" stop-opacity="0.15"/>
      <stop offset="100%" stop-color="#F6D365" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="glow-amber-md" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFF8D6" stop-opacity="0.96"/>
      <stop offset="32%" stop-color="#F6D365" stop-opacity="0.58"/>
      <stop offset="68%" stop-color="#F6D365" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#F6D365" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="glow-amber-sm" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFF9DF" stop-opacity="0.98"/>
      <stop offset="38%" stop-color="#F6D365" stop-opacity="0.54"/>
      <stop offset="100%" stop-color="#F6D365" stop-opacity="0.0"/>
    </radialGradient>

    <radialGradient id="glow-cyan-lg" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#ECFFF5" stop-opacity="0.78"/>
      <stop offset="30%" stop-color="#9EF0B8" stop-opacity="0.44"/>
      <stop offset="65%" stop-color="#9EF0B8" stop-opacity="0.13"/>
      <stop offset="100%" stop-color="#9EF0B8" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="glow-cyan-md" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#F0FFF7" stop-opacity="0.94"/>
      <stop offset="34%" stop-color="#9EF0B8" stop-opacity="0.54"/>
      <stop offset="68%" stop-color="#9EF0B8" stop-opacity="0.15"/>
      <stop offset="100%" stop-color="#9EF0B8" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="glow-cyan-sm" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#F4FFF9" stop-opacity="0.96"/>
      <stop offset="40%" stop-color="#9EF0B8" stop-opacity="0.50"/>
      <stop offset="100%" stop-color="#9EF0B8" stop-opacity="0.0"/>
    </radialGradient>
  </defs>

  <style>
    .drift-1 {{ animation: ff-drift-1 16s ease-in-out infinite; }}
    .drift-2 {{ animation: ff-drift-2 18s ease-in-out infinite; }}
    .drift-3 {{ animation: ff-drift-3 14s ease-in-out infinite; }}
    .drift-4 {{ animation: ff-drift-4 20s ease-in-out infinite; }}
    .drift-5 {{ animation: ff-drift-5 15s ease-in-out infinite; }}
    .drift-6 {{ animation: ff-drift-6 21s ease-in-out infinite; }}

    .pulse-soft  {{ animation: ff-pulse-soft 8s ease-in-out infinite; }}
    .pulse-mid   {{ animation: ff-pulse-mid 6s ease-in-out infinite; }}
    .pulse-crisp {{ animation: ff-pulse-crisp 5s ease-in-out infinite; }}

    @keyframes ff-drift-1 {{
      0%   {{ transform: translate(0px, 0px); }}
      25%  {{ transform: translate(22px, -18px); }}
      50%  {{ transform: translate(40px, -6px); }}
      75%  {{ transform: translate(16px, 14px); }}
      100% {{ transform: translate(0px, 0px); }}
    }}
    @keyframes ff-drift-2 {{
      0%   {{ transform: translate(0px, 0px); }}
      25%  {{ transform: translate(-24px, -14px); }}
      50%  {{ transform: translate(-12px, -34px); }}
      75%  {{ transform: translate(18px, -16px); }}
      100% {{ transform: translate(0px, 0px); }}
    }}
    @keyframes ff-drift-3 {{
      0%   {{ transform: translate(0px, 0px); }}
      30%  {{ transform: translate(18px, 16px); }}
      60%  {{ transform: translate(-16px, 24px); }}
      85%  {{ transform: translate(-22px, 4px); }}
      100% {{ transform: translate(0px, 0px); }}
    }}
    @keyframes ff-drift-4 {{
      0%   {{ transform: translate(0px, 0px); }}
      25%  {{ transform: translate(-18px, -24px); }}
      55%  {{ transform: translate(14px, -30px); }}
      80%  {{ transform: translate(26px, -8px); }}
      100% {{ transform: translate(0px, 0px); }}
    }}
    @keyframes ff-drift-5 {{
      0%   {{ transform: translate(0px, 0px); }}
      33%  {{ transform: translate(26px, -12px); }}
      66%  {{ transform: translate(10px, 20px); }}
      100% {{ transform: translate(0px, 0px); }}
    }}
    @keyframes ff-drift-6 {{
      0%   {{ transform: translate(0px, 0px); }}
      25%  {{ transform: translate(-28px, 10px); }}
      50%  {{ transform: translate(-16px, -20px); }}
      75%  {{ transform: translate(14px, -10px); }}
      100% {{ transform: translate(0px, 0px); }}
    }}

    @keyframes ff-pulse-soft {{
      0%, 100% {{ opacity: 0.16; }}
      45%      {{ opacity: 0.66; }}
      72%      {{ opacity: 0.34; }}
    }}
    @keyframes ff-pulse-mid {{
      0%, 100% {{ opacity: 0.16; }}
      42%      {{ opacity: 0.92; }}
      68%      {{ opacity: 0.42; }}
    }}
    @keyframes ff-pulse-crisp {{
      0%, 100% {{ opacity: 0.12; }}
      38%      {{ opacity: 0.86; }}
      64%      {{ opacity: 0.30; }}
    }}

    @media (prefers-reduced-motion: reduce) {{
      .drift-1, .drift-2, .drift-3, .drift-4, .drift-5, .drift-6,
      .pulse-soft, .pulse-mid, .pulse-crisp {{
        animation: none !important;
      }}
      .pulse-soft  {{ opacity: 0.46; }}
      .pulse-mid   {{ opacity: 0.68; }}
      .pulse-crisp {{ opacity: 0.56; }}
    }}
  </style>

  <rect width="1920" height="1080" fill="#0B1215"/>
  <image href="data:image/webp;base64,{webp_b64}" x="0" y="0" width="1920" height="1080" preserveAspectRatio="xMidYMid slice"/>
  <rect width="1920" height="1080" fill="url(#bg-bottom-blend)"/>

  <g id="fireflies">
{firefly_markup}
  </g>
</svg>
'''


def build_chat_bg_svg(chat_webp_b64: str) -> str:
    """Firefly Night Chat backdrop using the original ultra-dark v1 forest & lake painting."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">
  <rect width="1920" height="1080" fill="#0B1215"/>
  <image href="data:image/webp;base64,{chat_webp_b64}" x="0" y="0" width="1920" height="1080" preserveAspectRatio="xMidYMid slice"/>
</svg>
'''


def build_chat_column_svg() -> str:
    """Firefly Night Chat column: composer bottom aura + 14 rising fireflies + 4 upper edges."""
    composer_fireflies = [
        (85,  228, "md", "amber", 1, 13.8, -2.1, "cp-bright", 5.8, -1.1),
        (195, 196, "sm", "cyan",  2, 11.6, -6.4, "cp-bright", 5.2, -3.2),
        (315, 218, "lg", "amber", 3, 17.4, -9.2, "cp-soft",   7.4, -4.6),
        (455, 188, "sm", "amber", 4, 12.4, -3.8, "cp-bright", 5.5, -0.7),
        (585, 210, "md", "cyan",  1, 14.9, -11.3, "cp-bright", 6.2, -2.9),
        (710, 194, "md", "amber", 2, 13.2, -5.1, "cp-bright", 5.9, -4.1),
        (825, 224, "lg", "cyan",  3, 18.6, -14.0, "cp-soft",   7.8, -1.8),
        (920, 206, "md", "amber", 4, 14.1, -7.7, "cp-bright", 6.0, -3.5),
        (150, 118, "sm", "amber", 4, 15.6, -4.5, "cp-mid", 6.4, -2.2),
        (395, 102, "md", "cyan",  1, 16.8, -10.4, "cp-mid", 6.8, -5.0),
        (645, 112, "sm", "amber", 2, 14.4, -1.9, "cp-mid", 6.1, -0.5),
        (865, 124, "sm", "amber", 3, 16.2, -8.6, "cp-mid", 6.6, -3.8),
        (36,  298, "md", "cyan",  2, 15.2, -6.0, "cp-bright", 6.3, -1.5),
        (964, 292, "md", "amber", 1, 16.0, -12.2, "cp-bright", 6.5, -4.3),
    ]
    upper_left = [
        (32, 175, "sm", "amber", 1, 18.4, -3.6, "cp-subtle", 7.6, -2.0),
        (46, 435, "md", "cyan",  2, 20.8, -11.2, "cp-subtle", 8.4, -5.1),
    ]
    upper_right = [
        (68, 215, "md", "amber", 2, 19.6, -7.4, "cp-subtle", 8.0, -3.4),
        (54, 470, "sm", "cyan",  1, 17.8, -14.1, "cp-subtle", 7.2, -1.1),
    ]
    tier_geom = {"lg": (15.5, 2.6), "md": (10.8, 2.0), "sm": (6.8, 1.3)}

    def render_nodes(items: list[tuple[Any, ...]], indent: str) -> str:
        out: list[str] = []
        for x, y, tier, color, d_idx, d_dur, d_del, p_cls, p_dur, p_del in items:
            halo_r, core_r = tier_geom[tier]
            grad = f"cc-glow-{color}"
            core_fill = "#FFF8D6" if color == "amber" else "#EEFFF6"
            core_op = "0.84" if tier == "lg" else "0.96"
            out.append(
                f'{indent}<g transform="translate({x} {y})">\n'
                f'{indent}  <g class="cdrift-{d_idx}" style="animation-duration:{d_dur}s;animation-delay:{d_del}s">\n'
                f'{indent}    <g class="{p_cls}" style="animation-duration:{p_dur}s;animation-delay:{p_del}s">\n'
                f'{indent}      <circle r="{halo_r}" fill="url(#{grad})"/>\n'
                f'{indent}      <circle r="{core_r}" fill="{core_fill}" fill-opacity="{core_op}"/>\n'
                f'{indent}    </g>\n'
                f'{indent}  </g>\n'
                f'{indent}</g>'
            )
        return "\n".join(out)

    composer_markup = render_nodes(composer_fireflies, "      ")
    left_markup = render_nodes(upper_left, "      ")
    right_markup = render_nodes(upper_right, "      ")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" preserveAspectRatio="none">
  <defs>
    <radialGradient id="composer-aura-amber" cx="50%" cy="95%" r="52%">
      <stop offset="0%" stop-color="#F6D365" stop-opacity="0.13"/>
      <stop offset="38%" stop-color="#F6D365" stop-opacity="0.05"/>
      <stop offset="75%" stop-color="#9EF0B8" stop-opacity="0.015"/>
      <stop offset="100%" stop-color="#0B1215" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="composer-aura-cyan" cx="50%" cy="98%" r="44%">
      <stop offset="0%" stop-color="#9EF0B8" stop-opacity="0.09"/>
      <stop offset="48%" stop-color="#9EF0B8" stop-opacity="0.025"/>
      <stop offset="100%" stop-color="#0B1215" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="cc-glow-amber" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFF7CE" stop-opacity="0.98"/>
      <stop offset="30%" stop-color="#F6D365" stop-opacity="0.62"/>
      <stop offset="66%" stop-color="#F6D365" stop-opacity="0.18"/>
      <stop offset="100%" stop-color="#F6D365" stop-opacity="0.0"/>
    </radialGradient>
    <radialGradient id="cc-glow-cyan" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#EEFFF6" stop-opacity="0.95"/>
      <stop offset="32%" stop-color="#9EF0B8" stop-opacity="0.56"/>
      <stop offset="66%" stop-color="#9EF0B8" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#9EF0B8" stop-opacity="0.0"/>
    </radialGradient>
  </defs>

  <style>
    .aura-breathe {{ animation: cc-aura 11s ease-in-out infinite; }}
    .cdrift-1 {{ animation: cc-rise-1 15s ease-in-out infinite; }}
    .cdrift-2 {{ animation: cc-rise-2 17s ease-in-out infinite; }}
    .cdrift-3 {{ animation: cc-rise-3 19s ease-in-out infinite; }}
    .cdrift-4 {{ animation: cc-rise-4 14s ease-in-out infinite; }}
    .cp-bright {{ animation: cc-pulse-bright 6s ease-in-out infinite; }}
    .cp-mid    {{ animation: cc-pulse-mid 6.8s ease-in-out infinite; }}
    .cp-soft   {{ animation: cc-pulse-soft 7.6s ease-in-out infinite; }}
    .cp-subtle {{ animation: cc-pulse-subtle 8s ease-in-out infinite; }}

    @keyframes cc-aura {{
      0%, 100% {{ opacity: 0.72; }}
      50%      {{ opacity: 1.0; }}
    }}
    @keyframes cc-rise-1 {{
      0%   {{ transform: translate(0px, 14px); }}
      30%  {{ transform: translate(16px, -10px); }}
      65%  {{ transform: translate(-8px, -32px); }}
      100% {{ transform: translate(0px, 14px); }}
    }}
    @keyframes cc-rise-2 {{
      0%   {{ transform: translate(0px, 10px); }}
      28%  {{ transform: translate(-18px, -12px); }}
      62%  {{ transform: translate(10px, -28px); }}
      100% {{ transform: translate(0px, 10px); }}
    }}
    @keyframes cc-rise-3 {{
      0%   {{ transform: translate(0px, 8px); }}
      35%  {{ transform: translate(20px, -16px); }}
      70%  {{ transform: translate(6px, -36px); }}
      100% {{ transform: translate(0px, 8px); }}
    }}
    @keyframes cc-rise-4 {{
      0%   {{ transform: translate(0px, 12px); }}
      32%  {{ transform: translate(-14px, -18px); }}
      68%  {{ transform: translate(-24px, -6px); }}
      100% {{ transform: translate(0px, 12px); }}
    }}
    @keyframes cc-pulse-bright {{
      0%, 100% {{ opacity: 0.16; }}
      42%      {{ opacity: 0.90; }}
      70%      {{ opacity: 0.42; }}
    }}
    @keyframes cc-pulse-mid {{
      0%, 100% {{ opacity: 0.12; }}
      45%      {{ opacity: 0.72; }}
      74%      {{ opacity: 0.30; }}
    }}
    @keyframes cc-pulse-soft {{
      0%, 100% {{ opacity: 0.14; }}
      46%      {{ opacity: 0.66; }}
      74%      {{ opacity: 0.32; }}
    }}
    @keyframes cc-pulse-subtle {{
      0%, 100% {{ opacity: 0.10; }}
      48%      {{ opacity: 0.54; }}
      76%      {{ opacity: 0.22; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .aura-breathe, .cdrift-1, .cdrift-2, .cdrift-3, .cdrift-4,
      .cp-bright, .cp-mid, .cp-soft, .cp-subtle {{
        animation: none !important;
      }}
      .aura-breathe {{ opacity: 0.85; }}
      .cp-bright    {{ opacity: 0.66; }}
      .cp-mid       {{ opacity: 0.50; }}
      .cp-soft      {{ opacity: 0.46; }}
      .cp-subtle    {{ opacity: 0.34; }}
    }}
  </style>

  <g class="aura-breathe">
    <rect x="0" y="680" width="1000" height="320" fill="url(#composer-aura-amber)"/>
    <rect x="0" y="760" width="1000" height="240" fill="url(#composer-aura-cyan)"/>
  </g>
  <svg x="0" y="620" width="1000" height="380" viewBox="0 0 1000 380" preserveAspectRatio="xMidYMax meet">
    <g id="composer-fireflies">
{composer_markup}
    </g>
  </svg>
  <svg x="0" y="0" width="100" height="640" viewBox="0 0 100 640" preserveAspectRatio="xMinYMid meet">
    <g id="upper-left-fireflies">
{left_markup}
    </g>
  </svg>
  <svg x="900" y="0" width="100" height="640" viewBox="0 0 100 640" preserveAspectRatio="xMaxYMid meet">
    <g id="upper-right-fireflies">
{right_markup}
    </g>
  </svg>
</svg>
'''


# ==============================================================================
# LIGHT THEME: CLEAR STREAM (晴空溪畔 - Makoto Shinkai Summer Scenic)
# ==============================================================================

def build_clear_stream_home_svg(webp_b64: str) -> str:
    """
    Home hybrid SVG wallpaper for Clear Stream (晴空溪畔):
    - Crisp Makoto Shinkai cobalt sky, cumulus clouds, emerald hills, crystal stream WebP
    - Soft bottom feather (80%-100% into #F3F8FB)
    - ZERO glowing circular firefly dots!
    - 5 gossamer summer wind ribbons sweeping across sky & mountain valley
    - 10 fluttering emerald/mint/cedar summer leaves with fine central veins
    - 10 botanical dandelion seed parachutes swaying diagonally on the breeze
    - 10 crisp 4-point diamond water glints aligned along the turquoise stream
    """
    # 10 Creek Water Glints aligned precisely along the winding turquoise stream
    water_glints = [
        (985, 628, 0.85, 4.1, -0.6),
        (815, 668, 1.00, 4.9, -2.3),
        (715, 702, 0.95, 3.8, -1.4),
        (930, 732, 1.15, 5.4, -3.7),
        (1110, 772, 1.25, 4.6, -0.9),
        (1275, 812, 1.20, 5.1, -2.8),
        (1405, 845, 1.05, 4.3, -1.9),
        (1045, 835, 1.30, 5.6, -4.1),
        (885, 885, 1.10, 4.5, -3.1),
        (1185, 872, 1.00, 4.8, -1.2),
    ]

    # 10 Drifting Emerald/Mint/Cedar Leaves + 10 Botanical Dandelion Seeds (upper-mid band y=100..610)
    # (x, y, kind, variant, scale, glide_idx, dur, delay)
    breeze_items = [
        # Fresh summer leaves (10)
        (180,  295, "leaf", "emerald", 1.15, 1, 17.4, -2.2),
        (430,  195, "leaf", "mint",    0.92, 2, 19.6, -8.5),
        (670,  365, "leaf", "cedar",   1.05, 3, 18.2, -5.1),
        (895,  225, "leaf", "emerald", 0.88, 1, 20.8, -13.4),
        (1140, 310, "leaf", "mint",    1.10, 2, 16.8, -3.9),
        (1380, 185, "leaf", "emerald", 0.95, 3, 21.2, -11.0),
        (1635, 340, "leaf", "cedar",   1.02, 1, 18.9, -6.7),
        (310,  495, "leaf", "mint",    1.08, 3, 17.1, -14.2),
        (1025, 475, "leaf", "emerald", 0.96, 2, 19.4, -9.3),
        (1520, 520, "leaf", "mint",    0.90, 1, 20.1, -1.6),

        # Botanical dandelion seed parachutes (10)
        (135,  165, "seed", "white",   1.10, 2, 19.2, -4.6),
        (355,  330, "seed", "sky",     0.96, 3, 21.4, -12.1),
        (560,  145, "seed", "white",   1.05, 1, 18.0, -7.4),
        (785,  285, "seed", "white",   1.18, 2, 20.2, -2.8),
        (975,  135, "seed", "sky",     0.92, 3, 17.6, -10.5),
        (1235, 240, "seed", "white",   1.12, 1, 19.8, -5.9),
        (1475, 395, "seed", "white",   1.00, 2, 21.6, -15.3),
        (1755, 215, "seed", "sky",     0.95, 3, 18.4, -3.3),
        (510,  545, "seed", "white",   1.04, 1, 20.6, -11.8),
        (1290, 530, "seed", "white",   0.98, 3, 17.9, -8.0),
    ]

    leaf_colors = {
        "emerald": ("#2B9B6B", "#B9F6CA"),
        "mint":    ("#4BB889", "#D1FAE5"),
        "cedar":   ("#1E7F5B", "#86EFAC"),
    }

    glint_nodes: list[str] = []
    for x, y, scale, dur, delay in water_glints:
        glint_nodes.append(
            f'    <g transform="translate({x} {y}) scale({scale})">\n'
            f'      <g class="cs-glint" style="animation-duration:{dur}s;animation-delay:{delay}s">\n'
            f'        <path d="M0 -8.5 L1.3 -1.3 L8.5 0 L1.3 1.3 L0 8.5 L-1.3 1.3 L-8.5 0 L-1.3 -1.3 Z" fill="#FFFFFF" fill-opacity="0.94"/>\n'
            f'      </g>\n'
            f'    </g>'
        )

    breeze_nodes: list[str] = []
    for x, y, kind, variant, scale, g_idx, dur, delay in breeze_items:
        if kind == "leaf":
            fill, vein = leaf_colors[variant]
            shape = (
                f'          <path d="M-10 1.6 C-5.5 -5, 3.5 -5.5, 11 -1.1 C5.5 5, -3.5 5.5, -10 1.6 Z" fill="{fill}" fill-opacity="0.72"/>\n'
                f'          <path d="M-8.8 1.3 Q1.2 -0.6 9.8 -1" stroke="{vein}" stroke-width="0.85" fill="none" stroke-opacity="0.85" stroke-linecap="round"/>\n'
                f'          <path d="M-10 1.6 L-12.8 2.9" stroke="{fill}" stroke-width="0.9" stroke-opacity="0.68" stroke-linecap="round"/>'
            )
        else:
            tuft = "#FFFFFF" if variant == "white" else "#E0F2FE"
            stem = "#E2F4EE" if variant == "white" else "#BAE6FD"
            seed = "#5F8374"
            shape = (
                f'          <path d="M0 8 L0 -2.2" stroke="{stem}" stroke-width="0.75" stroke-opacity="0.75" stroke-linecap="round"/>\n'
                f'          <ellipse cx="0" cy="9.2" rx="1.15" ry="2.2" fill="{seed}" fill-opacity="0.72"/>\n'
                f'          <path d="M0 -2.2 L-6.8 -7.2 M0 -2.2 L-4.2 -9.2 M0 -2.2 L-1.4 -10.2 M0 -2.2 L1.6 -10.2 M0 -2.2 L4.4 -9.2 M0 -2.2 L7 -7.2" '
                f'stroke="{tuft}" stroke-width="0.72" stroke-opacity="0.82" stroke-linecap="round"/>\n'
                f'          <path d="M-6.2 -7 Q0 -11 6.2 -7" stroke="#FFFFFF" stroke-width="1.0" fill="none" stroke-opacity="0.86" stroke-linecap="round"/>'
            )
        breeze_nodes.append(
            f'    <g transform="translate({x} {y}) scale({scale})">\n'
            f'      <g class="glide-{g_idx}" style="animation-duration:{dur}s;animation-delay:{delay}s">\n'
            f'{shape}\n'
            f'      </g>\n'
            f'    </g>'
        )

    glints_markup = "\n".join(glint_nodes)
    breeze_markup = "\n".join(breeze_nodes)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="cs-bottom-blend" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#F3F8FB" stop-opacity="0.0"/>
      <stop offset="80%" stop-color="#F3F8FB" stop-opacity="0.0"/>
      <stop offset="100%" stop-color="#F3F8FB" stop-opacity="0.92"/>
    </linearGradient>

    <linearGradient id="home-wind-white" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.0"/>
      <stop offset="30%" stop-color="#FFFFFF" stop-opacity="0.48"/>
      <stop offset="68%" stop-color="#E0F2FE" stop-opacity="0.58"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="home-wind-mint" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.0"/>
      <stop offset="35%" stop-color="#D1FAE5" stop-opacity="0.42"/>
      <stop offset="72%" stop-color="#FFFFFF" stop-opacity="0.52"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.0"/>
    </linearGradient>
  </defs>

  <style>
    .hwind-1 {{ stroke-dasharray: 320 1680; animation: cs-hwind 13.5s ease-in-out infinite; }}
    .hwind-2 {{ stroke-dasharray: 260 1740; animation: cs-hwind 16.2s ease-in-out -4.8s infinite; }}
    .hwind-3 {{ stroke-dasharray: 290 1710; animation: cs-hwind 15.0s ease-in-out -9.2s infinite; }}
    .hwind-4 {{ stroke-dasharray: 220 1780; animation: cs-hwind 18.4s ease-in-out -2.6s infinite; }}
    .hwind-5 {{ stroke-dasharray: 240 1760; animation: cs-hwind 17.1s ease-in-out -12.4s infinite; }}

    .glide-1 {{ animation: cs-glide-1 18s ease-in-out infinite; }}
    .glide-2 {{ animation: cs-glide-2 20s ease-in-out infinite; }}
    .glide-3 {{ animation: cs-glide-3 19s ease-in-out infinite; }}
    .cs-glint {{ animation: cs-twinkle 4.5s ease-in-out infinite; }}

    @keyframes cs-hwind {{
      0%   {{ stroke-dashoffset: 620; opacity: 0.0; }}
      18%  {{ opacity: 0.72; }}
      74%  {{ opacity: 0.56; }}
      100% {{ stroke-dashoffset: -1580; opacity: 0.0; }}
    }}

    @keyframes cs-glide-1 {{
      0%   {{ transform: translate(-52px, 24px) rotate(-18deg); opacity: 0.0; }}
      15%  {{ opacity: 0.86; }}
      52%  {{ transform: translate(26px, -16px) rotate(14deg); opacity: 0.92; }}
      85%  {{ opacity: 0.62; }}
      100% {{ transform: translate(104px, -44px) rotate(-12deg); opacity: 0.0; }}
    }}
    @keyframes cs-glide-2 {{
      0%   {{ transform: translate(-46px, 10px) rotate(16deg); opacity: 0.0; }}
      18%  {{ opacity: 0.82; }}
      54%  {{ transform: translate(34px, -12px) rotate(-20deg); opacity: 0.88; }}
      86%  {{ opacity: 0.56; }}
      100% {{ transform: translate(96px, -32px) rotate(12deg); opacity: 0.0; }}
    }}
    @keyframes cs-glide-3 {{
      0%   {{ transform: translate(-40px, 28px) rotate(-12deg); opacity: 0.0; }}
      18%  {{ opacity: 0.84; }}
      56%  {{ transform: translate(30px, -22px) rotate(20deg); opacity: 0.90; }}
      86%  {{ opacity: 0.54; }}
      100% {{ transform: translate(88px, -50px) rotate(-14deg); opacity: 0.0; }}
    }}
    @keyframes cs-twinkle {{
      0%, 100% {{ opacity: 0.06; transform: scale(0.55); }}
      45%      {{ opacity: 0.92; transform: scale(1.12); }}
      65%      {{ opacity: 0.22; transform: scale(0.75); }}
    }}

    @media (prefers-reduced-motion: reduce) {{
      .hwind-1, .hwind-2, .hwind-3, .hwind-4, .hwind-5,
      .glide-1, .glide-2, .glide-3, .cs-glint {{
        animation: none !important;
      }}
      .hwind-1, .hwind-2, .hwind-3, .hwind-4, .hwind-5 {{ opacity: 0.28; stroke-dashoffset: 0; }}
      .glide-1, .glide-2, .glide-3 {{ opacity: 0.68; }}
      .cs-glint {{ opacity: 0.52; }}
    }}
  </style>

  <rect width="1920" height="1080" fill="#F3F8FB"/>
  <image href="data:image/webp;base64,{webp_b64}" x="0" y="0" width="1920" height="1080" preserveAspectRatio="xMidYMid slice"/>
  <rect width="1920" height="1080" fill="url(#cs-bottom-blend)"/>

  <!-- 5 Gossamer Summer Wind Ribbons -->
  <g id="home-wind-ribbons" fill="none" stroke-linecap="round">
    <path class="hwind-1" d="M 60 270 Q 480 180, 960 225 T 1860 135" stroke="url(#home-wind-white)" stroke-width="2.1"/>
    <path class="hwind-2" d="M 140 420 Q 620 340, 1100 385 T 1840 275" stroke="url(#home-wind-mint)" stroke-width="1.8"/>
    <path class="hwind-3" d="M 40 560 Q 520 485, 1020 515 T 1880 410" stroke="url(#home-wind-white)" stroke-width="1.6"/>
    <path class="hwind-4" d="M 220 175 Q 720 115, 1220 150 T 1820 80" stroke="url(#home-wind-white)" stroke-width="1.5"/>
    <path class="hwind-5" d="M 100 660 Q 580 600, 1080 620 T 1860 535" stroke="url(#home-wind-mint)" stroke-width="1.4"/>
  </g>

  <!-- 10 Crisp Stream Water Glints -->
  <g id="water-glints">
{glints_markup}
  </g>

  <!-- 10 Fluttering Summer Leaves + 10 Botanical Dandelion Seeds -->
  <g id="breeze-leaves-and-seeds">
{breeze_markup}
  </g>
</svg>
'''


def build_clear_stream_chat_bg_svg(chat_webp_b64: str) -> str:
    """Clear Stream Chat backdrop: natively high-key crisp pastel Shinkai illustration (zero blur/fog)."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">
  <rect width="1920" height="1080" fill="#F3F8FB"/>
  <image href="data:image/webp;base64,{chat_webp_b64}" x="0" y="0" width="1920" height="1080" preserveAspectRatio="xMidYMid slice"/>
</svg>
'''


def build_clear_stream_chat_column_svg() -> str:
    """
    Clear Stream Chat column (pure Makoto Shinkai daytime summer breeze — ZERO glowing firefly dots):
    - Whisper-soft sky-breeze bottom tint (no yellow/green orbs)
    - 3 gossamer curved summer wind ribbons sweeping gently above the composer (stroke-dashoffset)
    - 6 fluttering fresh emerald summer leaves with fine central veins gliding on diagonal arcs
    - 6 botanical dandelion seed parachutes (slender stem + feathery tuft, no glowing halo circles)
    """
    # Bottom composer breeze band: viewBox="0 0 1000 380"
    # (x, y, kind, variant, scale, glide_idx, dur, delay)
    composer_elements = [
        # Fresh emerald summer leaves gliding and gently tumbling above/around composer (5)
        (145, 225, "leaf",  "emerald", 1.05, 1, 16.5, -2.4),
        (370, 175, "leaf",  "mint",    0.88, 2, 19.2, -9.1),
        (615, 210, "leaf",  "cedar",   0.96, 3, 17.8, -5.6),
        (825, 168, "leaf",  "emerald", 0.82, 1, 20.4, -13.2),
        (925, 275, "leaf",  "mint",    0.92, 2, 15.8, -4.0),

        # Botanical dandelion fluff parachutes swaying gently on the breeze (4)
        (85,  172, "seed",  "sky",     1.00, 2, 18.6, -6.8),
        (275, 128, "seed",  "white",   0.90, 3, 21.0, -12.5),
        (510, 150, "seed",  "sky",     1.08, 1, 17.2, -3.1),
        (745, 232, "seed",  "white",   0.94, 3, 19.8, -10.4),
    ]

    # Subtle upper outer margins: 1 leaf + 2 dandelion seeds (never entering center text/code)
    upper_left = [
        (42, 235, "seed", "sky",     0.85, 2, 20.5, -4.8),
    ]
    upper_right = [
        (58, 190, "leaf", "mint",    0.78, 1, 19.4, -8.3),
        (48, 460, "seed", "white",   0.82, 3, 21.6, -14.2),
    ]

    leaf_colors = {
        "emerald": ("#2D9D6E", "#A7F3D0"),
        "mint":    ("#4BB587", "#D1FAE5"),
        "cedar":   ("#1E825E", "#86EFAC"),
    }

    def render_breeze_items(items: list[tuple[Any, ...]], indent: str) -> str:
        out: list[str] = []
        for x, y, kind, variant, scale, g_idx, dur, delay in items:
            if kind == "leaf":
                fill, vein = leaf_colors[variant]
                shape = (
                    f'{indent}      <path d="M-9 1.5 C-5 -4.5, 3 -5, 10 -1 C5 4.5, -3 5, -9 1.5 Z" fill="{fill}" fill-opacity="0.62"/>\n'
                    f'{indent}      <path d="M-8 1.2 Q1 -0.6 9 -0.9" stroke="{vein}" stroke-width="0.75" fill="none" stroke-opacity="0.80" stroke-linecap="round"/>\n'
                    f'{indent}      <path d="M-9 1.5 L-11.5 2.6" stroke="{fill}" stroke-width="0.8" stroke-opacity="0.58" stroke-linecap="round"/>'
                )
            else:
                # Delicate botanical dandelion seed parachute (tiny seed + stem + feathery pappus crown)
                tuft = "#3898C8" if variant == "sky" else "#5E8EA6"
                seed = "#6B8B7B"
                shape = (
                    f'{indent}      <path d="M0 7 L0 -2" stroke="{tuft}" stroke-width="0.65" stroke-opacity="0.55" stroke-linecap="round"/>\n'
                    f'{indent}      <ellipse cx="0" cy="8.2" rx="1.05" ry="2.0" fill="{seed}" fill-opacity="0.62"/>\n'
                    f'{indent}      <path d="M0 -2 L-6 -6.5 M0 -2 L-3.8 -8.2 M0 -2 L-1.2 -9 M0 -2 L1.4 -9 M0 -2 L4 -8.2 M0 -2 L6.2 -6.5" '
                    f'stroke="{tuft}" stroke-width="0.62" stroke-opacity="0.62" stroke-linecap="round"/>\n'
                    f'{indent}      <path d="M-5.5 -6.2 Q0 -9.8 5.5 -6.2" stroke="#FFFFFF" stroke-width="0.9" fill="none" stroke-opacity="0.78" stroke-linecap="round"/>'
                )
            out.append(
                f'{indent}<g transform="translate({x} {y}) scale({scale})">\n'
                f'{indent}  <g class="cglide-{g_idx}" style="animation-duration:{dur}s;animation-delay:{delay}s">\n'
                f'{shape}\n'
                f'{indent}  </g>\n'
                f'{indent}</g>'
            )
        return "\n".join(out)

    composer_markup = render_breeze_items(composer_elements, "      ")
    left_markup = render_breeze_items(upper_left, "      ")
    right_markup = render_breeze_items(upper_right, "      ")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" preserveAspectRatio="none">
  <defs>
    <!-- Whisper-soft airy sky-breeze gradient along the bottom (zero circular glow dots) -->
    <linearGradient id="cs-breeze-tint" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.0"/>
      <stop offset="55%" stop-color="#38BDF8" stop-opacity="0.03"/>
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0.08"/>
    </linearGradient>

    <!-- Translucent Makoto Shinkai wind-ribbon stroke gradients -->
    <linearGradient id="wind-ribbon-sky" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.0"/>
      <stop offset="30%" stop-color="#38BDF8" stop-opacity="0.28"/>
      <stop offset="65%" stop-color="#FFFFFF" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="wind-ribbon-mint" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#34D399" stop-opacity="0.0"/>
      <stop offset="35%" stop-color="#34D399" stop-opacity="0.24"/>
      <stop offset="70%" stop-color="#BAE6FD" stop-opacity="0.36"/>
      <stop offset="100%" stop-color="#34D399" stop-opacity="0.0"/>
    </linearGradient>
  </defs>

  <style>
    .wind-line-1 {{
      stroke-dasharray: 220 980;
      animation: cs-wind-sweep 13s ease-in-out infinite;
    }}
    .wind-line-2 {{
      stroke-dasharray: 180 1020;
      animation: cs-wind-sweep 16.5s ease-in-out -5.8s infinite;
    }}
    .wind-line-3 {{
      stroke-dasharray: 150 1050;
      animation: cs-wind-sweep 19s ease-in-out -11.4s infinite;
    }}

    .cglide-1 {{ animation: cs-leaf-1 17s ease-in-out infinite; }}
    .cglide-2 {{ animation: cs-leaf-2 19s ease-in-out infinite; }}
    .cglide-3 {{ animation: cs-leaf-3 18s ease-in-out infinite; }}

    @keyframes cs-wind-sweep {{
      0%   {{ stroke-dashoffset: 420; opacity: 0.0; }}
      18%  {{ opacity: 0.72; }}
      72%  {{ opacity: 0.55; }}
      100% {{ stroke-dashoffset: -920; opacity: 0.0; }}
    }}

    @keyframes cs-leaf-1 {{
      0%   {{ transform: translate(-34px, 16px) rotate(-18deg); opacity: 0.0; }}
      16%  {{ opacity: 0.82; }}
      52%  {{ transform: translate(18px, -14px) rotate(16deg); opacity: 0.88; }}
      84%  {{ opacity: 0.58; }}
      100% {{ transform: translate(68px, -34px) rotate(-12deg); opacity: 0.0; }}
    }}
    @keyframes cs-leaf-2 {{
      0%   {{ transform: translate(-28px, 6px) rotate(14deg); opacity: 0.0; }}
      18%  {{ opacity: 0.78; }}
      55%  {{ transform: translate(24px, -10px) rotate(-20deg); opacity: 0.85; }}
      86%  {{ opacity: 0.50; }}
      100% {{ transform: translate(62px, -24px) rotate(10deg); opacity: 0.0; }}
    }}
    @keyframes cs-leaf-3 {{
      0%   {{ transform: translate(-24px, 20px) rotate(-10deg); opacity: 0.0; }}
      20%  {{ opacity: 0.80; }}
      58%  {{ transform: translate(20px, -18px) rotate(22deg); opacity: 0.86; }}
      88%  {{ opacity: 0.48; }}
      100% {{ transform: translate(56px, -40px) rotate(-14deg); opacity: 0.0; }}
    }}

    @media (prefers-reduced-motion: reduce) {{
      .wind-line-1, .wind-line-2, .wind-line-3,
      .cglide-1, .cglide-2, .cglide-3 {{
        animation: none !important;
      }}
      .wind-line-1, .wind-line-2, .wind-line-3 {{ opacity: 0.25; stroke-dashoffset: 0; }}
      .cglide-1, .cglide-2, .cglide-3 {{ opacity: 0.65; }}
    }}
  </style>

  <!-- Subtle bottom airy breeze tint -->
  <rect x="0" y="760" width="1000" height="240" fill="url(#cs-breeze-tint)"/>

  <!-- Stretch-Safe Bottom Composer Summer Breeze Band: Wind Ribbons + Leaves + Dandelion Seeds -->
  <svg x="0" y="620" width="1000" height="380" viewBox="0 0 1000 380" preserveAspectRatio="xMidYMax meet">
    <g id="cs-wind-ribbons" fill="none" stroke-linecap="round">
      <path class="wind-line-1" d="M 30 238 Q 260 192, 510 212 T 965 152" stroke="url(#wind-ribbon-sky)" stroke-width="1.6"/>
      <path class="wind-line-2" d="M 75 182 Q 340 144, 600 168 T 940 108" stroke="url(#wind-ribbon-mint)" stroke-width="1.3"/>
      <path class="wind-line-3" d="M 20 278 Q 290 245, 560 256 T 985 204" stroke="url(#wind-ribbon-sky)" stroke-width="1.15"/>
    </g>
    <g id="cs-composer-leaves-and-seeds">
{composer_markup}
    </g>
  </svg>

  <!-- Stretch-Safe Upper Margins (1 leaf + 2 dandelion seeds, never entering center code area) -->
  <svg x="0" y="0" width="100" height="640" viewBox="0 0 100 640" preserveAspectRatio="xMinYMid meet">
    <g id="cs-upper-left">
{left_markup}
    </g>
  </svg>
  <svg x="900" y="0" width="100" height="640" viewBox="0 0 100 640" preserveAspectRatio="xMaxYMid meet">
    <g id="cs-upper-right">
{right_markup}
    </g>
  </svg>
</svg>
'''


def build_logo_svg() -> str:
    """Dual-mood plugin icon (Firefly Night + Clear Stream)."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="logo-bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0B1215"/>
      <stop offset="100%" stop-color="#172A33"/>
    </linearGradient>
    <radialGradient id="logo-amber" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFF7D6" stop-opacity="1"/>
      <stop offset="30%" stop-color="#F6D365" stop-opacity="0.78"/>
      <stop offset="68%" stop-color="#F6D365" stop-opacity="0.20"/>
      <stop offset="100%" stop-color="#F6D365" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="logo-cyan" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#EBFFF5" stop-opacity="0.96"/>
      <stop offset="35%" stop-color="#9EF0B8" stop-opacity="0.62"/>
      <stop offset="100%" stop-color="#9EF0B8" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="url(#logo-bg)"/>
  <path d="M0 94 Q32 76 64 88 T128 84 L128 128 L0 128 Z" fill="#080E11"/>
  <path d="M0 104 Q44 92 84 102 T128 96 L128 128 L0 128 Z" fill="#0B1215" opacity="0.85"/>
  <circle cx="52" cy="52" r="24" fill="url(#logo-amber)"/>
  <circle cx="52" cy="52" r="4.2" fill="#FFF8DC"/>
  <circle cx="84" cy="40" r="14" fill="url(#logo-cyan)"/>
  <circle cx="84" cy="40" r="2.5" fill="#EEFFF6"/>
  <circle cx="76" cy="70" r="11" fill="url(#logo-amber)"/>
  <circle cx="76" cy="70" r="2.0" fill="#FFF7D6"/>
</svg>
'''


# --- WCAG Contrast Helpers ---
def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    if len(h) == 8:
        h = h[:6]
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def rel_luminance(rgb: tuple[float, float, float]) -> float:
    def chan(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = rel_luminance(hex_to_rgb(fg_hex))
    l2 = rel_luminance(hex_to_rgb(bg_hex))
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def validate_svg(path: Path) -> None:
    raw = path.read_bytes()
    size = len(raw)
    if size > SVG_HARD_LIMIT:
        raise ValueError(f"{path.name} exceeds 512 KiB limit: {size} bytes")
    text = raw.decode("utf-8")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError(f"{path.name} contains disallowed DTD subset")
    root = ET.fromstring(text)
    if not root.tag.endswith("svg"):
        raise ValueError(f"{path.name} root tag is not <svg>: {root.tag}")
    for elem in root.iter():
        if elem.tag.endswith("feGaussianBlur"):
            raise ValueError(f"{path.name} contains disallowed <feGaussianBlur> element")
    print(f"  [OK] {path.name}: {size / 1024:.1f} KiB (XML valid, no DTD, no feGaussianBlur)")


def validate_theme_and_contrast(theme_path: Path) -> None:
    raw = theme_path.read_bytes()
    if len(raw) > JSON_HARD_LIMIT:
        raise ValueError(f"{theme_path.name} exceeds 64 KiB: {len(raw)} bytes")
    data = json.loads(raw.decode("utf-8"))
    seeds = data["seeds"]
    syntax = data["syntax"]
    bg = seeds["background"]
    card = seeds["card"][:7]
    print(f"  -- Theme: {data['label']} ({data['mode']}) --")

    checks = [
        ("foreground vs background", seeds["foreground"], bg, 4.5),
        ("foreground vs card", seeds["foreground"], card, 4.5),
        ("primaryForeground vs primary", seeds["primaryForeground"], seeds["primary"], 4.5),
        ("codeForeground vs background", seeds["codeForeground"], bg, 3.0),
        ("codeForeground vs card", seeds["codeForeground"], card, 3.0),
        ("link vs background", seeds["link"], bg, 3.0),
        ("success vs card", seeds["success"], card, 3.0),
        ("warning vs card", seeds["warning"], card, 3.0),
        ("error vs card", seeds["error"], card, 3.0),
        ("syntax.comment vs background", syntax["comment"], bg, 3.0),
        ("syntax.comment vs card", syntax["comment"], card, 3.0),
        ("syntax.keyword vs card", syntax["keyword"], card, 4.5),
        ("syntax.function vs card", syntax["function"], card, 4.5),
        ("syntax.string vs card", syntax["string"], card, 4.5),
    ]
    for label, fg, b, min_ratio in checks:
        ratio = contrast_ratio(fg, b)
        if ratio < min_ratio:
            raise ValueError(f"WCAG FAIL [{theme_path.name}]: {label} ({fg} on {b}) = {ratio:.2f}:1 < {min_ratio}:1")
        print(f"    [OK] {label}: {ratio:.2f}:1 (>= {min_ratio}:1)")


def sync_to_global_plugins() -> None:
    if INSTALL_DIR.exists():
        shutil.rmtree(INSTALL_DIR)
    (INSTALL_DIR / "themes").mkdir(parents=True, exist_ok=True)
    (INSTALL_DIR / "assets").mkdir(parents=True, exist_ok=True)

    shutil.copy2(PLUGIN_JSON, INSTALL_DIR / "plugin.json")
    for theme_file in sorted(THEMES_DIR.glob("*.json")):
        shutil.copy2(theme_file, INSTALL_DIR / "themes" / theme_file.name)
    for svg in sorted(ASSETS_DIR.glob("*.svg")):
        shutil.copy2(svg, INSTALL_DIR / "assets" / svg.name)
    print(f"  [OK] Synced clean dual-theme plugin bundle -> {INSTALL_DIR}")


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Dark Theme: Firefly Night
    print("1. Encoding Firefly Night (Dark) backdrops...")
    dark_home_src = resolve_first_existing(("home-bg-raw.jpg", "home-bg-raw.png", "home-bg-raw.webp"))
    dark_chat_src = resolve_first_existing(("home-bg-raw-v1-dark.jpg",))
    with Image.open(dark_home_src) as raw_im:
        home_im = tune_image(raw_im, HOME_DARK_BRIGHTNESS_GAIN, HOME_DARK_CONTRAST_GAIN, HOME_DARK_SHARPNESS_GAIN)
        home_luma, home_rgb = measure_luma(home_im)
        print(f"  [OK] Dark Home RGB={home_rgb}, luma={home_luma:.1f} ({home_luma / V1_BASELINE_LUMA:.2f}x vs v1)")
        dark_home_b64, h_raw, h_dims, h_q = encode_webp_for_surface(home_im, max_svg_overhead=24 * 1024)
        print(f"  [OK] Dark Home WebP {h_dims[0]}x{h_dims[1]} q={h_q}: {h_raw / 1024:.1f} KiB -> {len(dark_home_b64) / 1024:.1f} KiB b64")

    with Image.open(dark_chat_src) as chat_raw_im:
        dark_chat_b64, c_raw, c_dims, c_q = encode_webp_for_surface(chat_raw_im.convert("RGB"), max_svg_overhead=4 * 1024)
        print(f"  [OK] Dark Chat WebP {c_dims[0]}x{c_dims[1]} q={c_q}: {c_raw / 1024:.1f} KiB -> {len(dark_chat_b64) / 1024:.1f} KiB b64")

    # 2. Light Theme: Clear Stream
    print("2. Encoding Clear Stream (Light, Shinkai) backdrops...")
    light_home_src = resolve_first_existing(("clear-stream-raw.jpg", "clear-stream-raw.png", "clear-stream-raw.webp"))
    light_chat_src = resolve_first_existing(("clear-stream-chat-raw.jpg", "clear-stream-chat-raw.png", "clear-stream-chat-raw.webp"))
    with Image.open(light_home_src) as lraw_im:
        lhome_im = tune_image(lraw_im, HOME_LIGHT_BRIGHTNESS_GAIN, HOME_LIGHT_CONTRAST_GAIN, HOME_LIGHT_SHARPNESS_GAIN)
        lh_luma, lh_rgb = measure_luma(lhome_im)
        print(f"  [OK] Light Home RGB={lh_rgb}, luma={lh_luma:.1f}")
        light_home_b64, lh_raw, lh_dims, lh_q = encode_webp_for_surface(lhome_im, max_svg_overhead=28 * 1024)
        print(f"  [OK] Light Home WebP {lh_dims[0]}x{lh_dims[1]} q={lh_q}: {lh_raw / 1024:.1f} KiB -> {len(light_home_b64) / 1024:.1f} KiB b64")

    with Image.open(light_chat_src) as lchat_raw_im:
        lchat_rgb_im = lchat_raw_im.convert("RGB")
        lc_luma, lc_rgb = measure_luma(lchat_rgb_im)
        print(f"  [OK] Light Chat Crisp Pastel RGB={lc_rgb}, luma={lc_luma:.1f} (zero blur/fog)")
        audit_light_chat_readability(lchat_rgb_im)
        light_chat_b64, lc_raw, lc_dims, lc_q = encode_webp_for_surface(lchat_rgb_im, max_svg_overhead=4 * 1024)
        print(f"  [OK] Light Chat WebP {lc_dims[0]}x{lc_dims[1]} q={lc_q}: {lc_raw / 1024:.1f} KiB -> {len(light_chat_b64) / 1024:.1f} KiB b64")

    # 3. Generate all SVG assets
    print("3. Generating SVG wallpapers and logo...")
    (ASSETS_DIR / "home-firefly-night.svg").write_text(build_home_svg(dark_home_b64), encoding="utf-8")
    (ASSETS_DIR / "chat-bg.svg").write_text(build_chat_bg_svg(dark_chat_b64), encoding="utf-8")
    (ASSETS_DIR / "chat-column-fireflies.svg").write_text(build_chat_column_svg(), encoding="utf-8")

    (ASSETS_DIR / "home-clear-stream.svg").write_text(build_clear_stream_home_svg(light_home_b64), encoding="utf-8")
    (ASSETS_DIR / "chat-clear-stream-bg.svg").write_text(build_clear_stream_chat_bg_svg(light_chat_b64), encoding="utf-8")
    (ASSETS_DIR / "chat-clear-stream-column.svg").write_text(build_clear_stream_chat_column_svg(), encoding="utf-8")

    (ASSETS_DIR / "logo.svg").write_text(build_logo_svg(), encoding="utf-8")

    # 4. Validate all SVGs
    print("4. Validating SVGs...")
    for svg_path in sorted(ASSETS_DIR.glob("*.svg")):
        validate_svg(svg_path)

    # 5. Validate all Theme JSONs & WCAG AA contrast
    print("5. Validating Theme JSONs & WCAG AA contrast...")
    for theme_path in sorted(THEMES_DIR.glob("*.json")):
        validate_theme_and_contrast(theme_path)

    # 6. Install to global plugins directory
    print("6. Installing to global plugins directory...")
    sync_to_global_plugins()

    print("\nDual-theme build, validation, and installation completed successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
