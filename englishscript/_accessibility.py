"""Static accessibility checks shared by web build and lint paths.

This module deliberately accepts the page library's small data structures;
it does not depend on the compiler or page library, avoiding import cycles.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


_HEX = re.compile(r"^#([0-9a-fA-F]{3,8})$")
_STATES = ("base", "hovered", "focused", "chosen")


@dataclass(frozen=True)
class Finding:
    message: str
    subject: str = ""
    mode: str | None = None
    state: str | None = None
    ratio: float | None = None
    threshold: float | None = None
    line: int | None = None
    empirical: bool = False


def _rgba(value):
    """Return normalized RGBA for CSS hex colors, or None for dynamic values."""
    if isinstance(value, (tuple, list)) and len(value) == 4:
        try:
            return tuple(float(part) for part in value)
        except (TypeError, ValueError):
            return None
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind == "hex":
            value = value.get("value")
        elif kind == "builtin":
            value = value.get("value")
        else:
            return None
    match = _HEX.fullmatch(str(value or "").strip())
    if not match:
        return None
    raw = match.group(1)
    if len(raw) in (3, 4):
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) not in (6, 8):
        return None
    channels = [int(raw[i:i + 2], 16) / 255 for i in range(0, len(raw), 2)]
    if len(channels) == 3:
        channels.append(1.0)
    return tuple(channels)


def _over(foreground, background):
    fg, bg = _rgba(foreground), _rgba(background)
    if fg is None or bg is None:
        return None
    alpha = fg[3] + bg[3] * (1 - fg[3])
    if alpha == 0:
        return (0.0, 0.0, 0.0, 0.0)
    return tuple((fg[i] * fg[3] + bg[i] * bg[3] * (1 - fg[3])) / alpha for i in range(3)) + (alpha,)


def _luminance(color):
    channels = _rgba(color)
    if channels is None:
        return None
    rgb = channels[:3]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground, background):
    """WCAG 2.1 contrast ratio for opaque colors; alpha is composited first.

    Returns None when either color is dynamic, or when a translucent color
    has no fully opaque backdrop to composite against.
    """
    fg = _rgba(foreground)
    bg = _rgba(background)
    if fg is None or bg is None:
        return None
    if fg[3] < 1:
        fg = _over(foreground, background)
    if bg[3] < 1 or fg is None:
        return None
    def lum_rgba(channels):
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels[:3]]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    a, b = lum_rgba(fg), lum_rgba(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _color(value, tokens, surface, seen=None):
    """Resolve a static page color spec (including palette token and modifiers)."""
    seen = set() if seen is None else seen
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind == "hex":
            return value.get("value")
        if kind == "builtin":
            value = value.get("value")
        elif kind == "token":
            value = value.get("value")
        elif kind == "mod":
            base = _color(value.get("base"), tokens, surface, seen)
            rgba = _rgba(base)
            if rgba is None:
                return None
            op = value.get("op")
            pct = float(value.get("percent", 0)) / 100
            if op == "opacity":
                return tuple(rgba[:3]) + (rgba[3] * pct,)
            target = (0.0, 0.0, 0.0) if op == "darkened" else (1.0, 1.0, 1.0)
            rgb = tuple(rgba[i] * (1 - pct) + target[i] * pct for i in range(3))
            return rgb + (rgba[3],)
        else:
            return None
    low = str(value or "").strip().lower()
    if low == "white":
        return "#ffffff"
    if low == "black":
        return "#000000"
    if low == "transparent":
        return "#00000000"
    if low == "current":
        return None
    if low in tokens:
        if low in seen:
            return None
        return _color(tokens[low], tokens, surface, seen | {low})
    return value if _rgba(value) is not None else None


def _properties(rules):
    return {str(key).lower().replace("_", "-"): value for key, value in rules}


def _large_text(props):
    size = str(props.get("font-size", "")).strip().lower()
    weight = str(props.get("font-weight", "")).strip().lower()
    try:
        px = float(size.removesuffix("px"))
    except (ValueError, AttributeError):
        px = 0
    bold = weight in {"bold", "bolder", "700", "800", "900"}
    return px >= 24 or (bold and px >= 18.67)


def _color_description(spec, resolved):
    if isinstance(spec, dict) and spec.get("kind") == "token":
        name = str(spec.get("value", "color"))
    elif isinstance(spec, dict) and spec.get("kind") == "builtin":
        name = str(spec.get("value", "color"))
    else:
        name = str(spec)
    rgba = _rgba(resolved)
    if rgba is None:
        return f'"{name}"'
    hex_color = "#%02X%02X%02X" % tuple(round(channel * 255) for channel in rgba[:3])
    return f'"{name}" ({hex_color})'


def check_contrast(looks, palette, level="AA"):
    """Return contrast failures for static look declarations.

    `looks` uses the page library representation: `base`, `states`, and
    optional per-look `dark` rules. Dynamic colors are intentionally skipped.
    Palette is `{light: {token: value}, dark: {...}}`.
    """
    level = str(level).upper()
    if level not in {"AA", "AAA"}:
        raise ValueError("level must be AA or AAA")
    failures = []
    for look_name, look in (looks or {}).items():
        for mode in ("light", "dark"):
            light_tokens = {str(k).lower(): v for k, v in ((palette or {}).get("light") or {}).items()}
            dark_tokens = {str(k).lower(): v for k, v in ((palette or {}).get("dark") or {}).items()}
            tokens = light_tokens if mode == "light" else {**light_tokens, **dark_tokens}
            surface = next((v for k, v in tokens.items() if k in {"surface", "background"}), "#ffffff" if mode == "light" else "#000000")
            base = _properties(look.get("base", ()))
            dark = _properties(look.get("dark", ())) if mode == "dark" else {}
            states = look.get("states", {}) or {}
            active_states = ["base"] + [state for state in _STATES if state != "base" and states.get(state)]
            for state in active_states:
                state_rules = _properties(states.get(state, ()))
                props = {**base, **state_rules, **dark}
                fg_spec = props.get("color", props.get("text-color"))
                bg_spec = props.get("background-color", props.get("background"))
                if fg_spec is None or bg_spec is None:
                    failures.append(Finding(
                        f'Look "{look.get("name", look_name)}" ({mode} mode, {state}) inherits a text or background color that cannot be checked exactly.',
                        subject=str(look.get("name", look_name)), mode=mode, state=state, empirical=True,
                    ))
                    continue
                fg = _color(fg_spec, tokens, surface)
                bg = _color(bg_spec, tokens, surface)
                if fg is None or bg is None:
                    failures.append(Finding(
                        f'Look "{look_name}" ({mode} mode, {state}) uses a dynamic color that cannot be checked exactly.',
                        subject=str(look_name), mode=mode, state=state, empirical=True,
                    ))
                    continue
                if _rgba(bg)[3] < 1:
                    resolved_bg = _over(bg, surface)
                    if resolved_bg is None or resolved_bg[3] < 1:
                        continue
                    bg = resolved_bg
                ratio = contrast_ratio(fg, bg)
                if ratio is None:
                    continue
                large = _large_text(props)
                threshold = (4.5 if large else 7.0) if level == "AAA" else (3.0 if large else 4.5)
                if ratio + 1e-12 < threshold:
                    label = look.get("name", look_name)
                    failures.append(Finding(
                        f'In look "{label}" ({mode} mode, {state}), text color {_color_description(fg_spec, fg)} '
                        f'on background {_color_description(bg_spec, bg)} has contrast {ratio:.2f}:1, '
                        f'below WCAG {level} (needs {threshold:.1f}:1).',
                        subject=str(label), mode=mode, state=state, ratio=ratio, threshold=threshold,
                    ))
    return failures


def check_structure(elements, *, require_labels=False, require_picture_alt=False):
    """Check accessible names, image alternatives, and heading-level skips.

    Items are mappings with kind/name/label/caption/decorative/level/line.
    These checks prove presence and ordering only, not whether descriptions
    are meaningful or a full reading order is usable.
    """
    findings = []
    previous_heading = None
    for item in elements or ():
        kind = str(item.get("kind", "")).lower()
        name = str(item.get("name", kind or "element"))
        line = item.get("line")
        if require_labels and kind in {"field", "editor", "menu"} and not str(item.get("label") or "").strip():
            findings.append(Finding(f'{kind.title()} "{name}" has no label.', subject=name, line=line))
        if require_picture_alt and kind == "picture" and not item.get("decorative") and not str(item.get("caption") or "").strip():
            findings.append(Finding(f'Picture "{name}" has neither a caption nor a decorative mark.', subject=name, line=line))
        if kind == "heading" and item.get("unconditional", True):
            try:
                level = int(item.get("level", 1))
            except (TypeError, ValueError):
                level = 1
            if previous_heading is not None and level > previous_heading + 1:
                findings.append(Finding(f'Heading "{name}" skips from level {previous_heading} to level {level}.', subject=name, line=line))
            previous_heading = level
    return findings
