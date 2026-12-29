"""Static accessibility checks shared by web build and lint paths.

This module deliberately accepts the page library's small data structures;
it does not depend on the compiler or page library, avoiding import cycles.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache


_HEX = re.compile(r"^#([0-9a-fA-F]{3,8})$")
_RGB_FUNC = re.compile(r"^rgba?\(\s*([^)]+)\s*\)$", re.I)
_VAR_FUNC = re.compile(r"^var\(\s*--es-token-([a-z0-9-]+)(?:\s*,\s*(.+))?\s*\)$", re.I)
_COLOR_MIX = re.compile(r"^color-mix\(\s*in\s+srgb\s*,\s*(.+)\s*\)$", re.I)
_CLAMP_LOW = re.compile(r"^clamp\(\s*([^,]+),", re.I)
_STATES = ("base", "hovered", "focused", "chosen")
_NON_TEXT_KINDS = frozenset({"divider", "picture", "canvas", "gauge"})
_BASE_ELEMENT_DEFAULTS = {
    "button": (("panel", "#f5f2ec"), ("ink", "#1b1917")),
    "badge": (("panel", "#f3f0ea"), ("ink", "#1b1917")),
    "field": (("surface", "#ffffff"), ("ink", "#1b1917")),
    "editor": (("surface", "#ffffff"), ("ink", "#1b1917")),
    "menu": (("surface", "#ffffff"), ("ink", "#1b1917")),
    "dialog": (("panel", "#ffffff"), ("ink", "#1b1917")),
    "expander": (("panel", "#faf8f4"), None),
    "card": (("panel", "#ffffff"), None),
    "code": (("panel", "#f5f2ec"), None),
    "link": (None, ("accent", "#2563eb")),
}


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


def _slugify(name):
    return _slug(str(name))


@lru_cache(maxsize=4096)
def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def _clamp01(value):
    return max(0.0, min(1.0, value))


def _parse_rgb_channel(part):
    text = part.strip()
    if text.endswith("%"):
        return _clamp01(float(text[:-1]) / 100.0)
    return _clamp01(float(text) / 255.0)


def _parse_alpha(part):
    text = part.strip()
    if text.endswith("%"):
        return _clamp01(float(text[:-1]) / 100.0)
    return _clamp01(float(text))


def _rgba(value):
    """Return normalized RGBA for CSS hex or rgb/rgba colors, or None for dynamic values."""
    if isinstance(value, (tuple, list)) and len(value) == 4:
        try:
            return tuple(_clamp01(float(part)) for part in value)
        except (TypeError, ValueError):
            return None
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind in {"hex", "builtin"}:
            value = value.get("value")
        else:
            return None
    text = str(value or "").strip()
    match = _HEX.fullmatch(text)
    if match:
        raw = match.group(1)
        if len(raw) in (3, 4):
            raw = "".join(ch * 2 for ch in raw)
        if len(raw) not in (6, 8):
            return None
        channels = [int(raw[i:i + 2], 16) / 255 for i in range(0, len(raw), 2)]
        if len(channels) == 3:
            channels.append(1.0)
        return tuple(channels)
    rgb_match = _RGB_FUNC.fullmatch(text)
    if rgb_match:
        body = rgb_match.group(1).strip()
        try:
            if "/" in body:
                color_part, alpha_part = body.split("/", 1)
                parts = [p for p in re.split(r"[\s,]+", color_part.strip()) if p]
                if len(parts) != 3:
                    return None
                return tuple(_parse_rgb_channel(p) for p in parts) + (_parse_alpha(alpha_part),)
            parts = [p for p in re.split(r"\s*,\s*|\s+", body) if p]
            if len(parts) not in (3, 4):
                return None
            rgb = tuple(_parse_rgb_channel(p) for p in parts[:3])
            alpha = _parse_alpha(parts[3]) if len(parts) == 4 else 1.0
            return rgb + (alpha,)
        except ValueError:
            return None
    return None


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
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels[:3]]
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
        fg = _over(fg, bg)
    if bg[3] < 1 or fg is None:
        return None
    a, b = _luminance(fg), _luminance(bg)
    if a is None or b is None:
        return None
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _split_top_level(text, delimiter=","):
    parts = []
    depth = 0
    start = 0
    for index, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == delimiter and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    parts.append(text[start:].strip())
    return parts


def _parse_mix_part(part):
    tokens = []
    depth = 0
    start = 0
    for index, ch in enumerate(part):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch.isspace() and depth == 0:
            if start < index:
                tokens.append(part[start:index])
            start = index + 1
    if start < len(part):
        tokens.append(part[start:])
    if len(tokens) == 1:
        return tokens[0], None
    if len(tokens) == 2:
        if tokens[1].endswith("%"):
            return tokens[0], float(tokens[1][:-1])
        if tokens[0].endswith("%"):
            return tokens[1], float(tokens[0][:-1])
    return None, None


def _resolve_color_mix(body, tokens, surface, seen):
    parts = _split_top_level(body, ",")
    if len(parts) != 2:
        return None
    try:
        c1_raw, p1 = _parse_mix_part(parts[0])
        c2_raw, p2 = _parse_mix_part(parts[1])
    except ValueError:
        return None
    if c1_raw is None or c2_raw is None:
        return None
    if p1 is None and p2 is None:
        p1, p2 = 50.0, 50.0
    elif p1 is None:
        p1 = 100.0 - p2
    elif p2 is None:
        p2 = 100.0 - p1
    if p1 < 0 or p2 < 0 or (p1 == 0 and p2 == 0):
        return None
    c1 = _rgba(_color(c1_raw, tokens, surface, seen))
    c2 = _rgba(_color(c2_raw, tokens, surface, seen))
    if c1 is None or c2 is None:
        return None
    total = p1 + p2
    alpha_mult = total / 100.0 if total < 100.0 else 1.0
    w1, w2 = p1 / total, p2 / total
    alpha = c1[3] * w1 + c2[3] * w2
    if alpha == 0:
        return (0.0, 0.0, 0.0, 0.0)
    rgb = tuple((c1[i] * c1[3] * w1 + c2[i] * c2[3] * w2) / alpha for i in range(3))
    return rgb + (_clamp01(alpha * alpha_mult),)


def _lookup_token(name, tokens):
    low = str(name or "").strip().lower()
    if low in tokens:
        return low, tokens[low]
    slug = _slugify(low)
    for key, val in tokens.items():
        if _slugify(key) == slug:
            return key, val
    return None, None


def _color(value, tokens, surface, seen=None):
    """Resolve a static page color spec (including palette tokens, CSS vars, and modifiers)."""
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
    text = str(value or "").strip()
    low = text.lower()
    if low == "white":
        return "#ffffff"
    if low == "black":
        return "#000000"
    if low == "transparent":
        return "#00000000"
    if low in {"current", "currentcolor", "inherit"}:
        return None
    var_match = _VAR_FUNC.fullmatch(text)
    if var_match:
        token_slug, fallback = var_match.group(1), var_match.group(2)
        key, found = _lookup_token(token_slug, tokens)
        if key is not None:
            if key in seen:
                return None
            return _color(found, tokens, surface, seen | {key})
        if fallback is not None:
            return _color(fallback, tokens, surface, seen)
        return None
    mix_match = _COLOR_MIX.fullmatch(text)
    if mix_match:
        return _resolve_color_mix(mix_match.group(1), tokens, surface, seen)
    key, found = _lookup_token(low, tokens)
    if key is not None:
        if key in seen:
            return None
        return _color(found, tokens, surface, seen | {key})
    return text if _rgba(text) is not None else None


def _is_inherit(spec):
    if isinstance(spec, str):
        return spec.strip().lower() == "inherit"
    return False


def _is_current_color(spec):
    if isinstance(spec, dict) and spec.get("kind") == "builtin":
        return str(spec.get("value", "")).strip().lower() in {"current", "currentcolor"}
    if isinstance(spec, str):
        return spec.strip().lower() in {"current", "currentcolor"}
    return False


def _properties(rules):
    return {str(key).lower().replace("_", "-"): value for key, value in (rules or ())}


def _font_size_px(value, parent_px=16.0):
    text = str(value or "").strip().lower()
    if not text or text == "inherit":
        return parent_px
    clamp_match = _CLAMP_LOW.match(text)
    if clamp_match:
        text = clamp_match.group(1).strip()
    try:
        if text.endswith("px"):
            return float(text[:-2])
        if text.endswith("pt"):
            return float(text[:-2]) * 96.0 / 72.0
        if text.endswith("rem"):
            return float(text[:-3]) * 16.0
        if text.endswith("em"):
            return float(text[:-2]) * parent_px
        return float(text)
    except ValueError:
        return parent_px


def _is_bold(weight):
    text = str(weight or "").strip().lower()
    if text in {"bold", "bolder"}:
        return True
    try:
        return float(text) >= 700
    except ValueError:
        return False


def _large_text(props, parent_px=16.0, parent_weight="400"):
    size = props.get("font-size")
    weight = props.get("font-weight")
    px = _font_size_px(size, parent_px) if size is not None else parent_px
    eff_weight = parent_weight if weight is None or str(weight).strip().lower() == "inherit" else weight
    return px >= 24 or (_is_bold(eff_weight) and px >= 18.67)


def _mode_tokens(palette, mode):
    light_tokens = {str(k).lower(): v for k, v in ((palette or {}).get("light") or {}).items()}
    dark_tokens = {str(k).lower(): v for k, v in ((palette or {}).get("dark") or {}).items()}
    return light_tokens if mode == "light" else {**light_tokens, **dark_tokens}


def _page_defaults(tokens):
    surface_name = next((k for k in ("surface", "background") if k in tokens), None)
    surface_raw = tokens[surface_name] if surface_name is not None else "#ffffff"
    surface = _color(surface_raw, tokens, "#ffffff") or "#ffffff"
    ink_name = next((k for k in ("ink", "text", "foreground") if k in tokens), None)
    ink_raw = tokens[ink_name] if ink_name is not None else "#1b1917"
    ink = _color(ink_raw, tokens, surface) or "#1b1917"
    return (surface_name, surface), (ink_name, ink)


def _color_description(spec, resolved):
    if isinstance(spec, dict) and spec.get("kind") in {"token", "builtin"}:
        name = str(spec.get("value", "color"))
    else:
        name = str(spec)
    rgba = _rgba(resolved)
    if rgba is None:
        return f'"{name}"'
    hex_color = "#%02X%02X%02X" % tuple(round(channel * 255) for channel in rgba[:3])
    return f'"{name}" ({hex_color})'


def _threshold(level, large):
    return (4.5 if large else 7.0) if level == "AAA" else (3.0 if large else 4.5)


def check_contrast(looks, palette, level="AA"):
    """Return contrast failures for static look declarations, including inherited colors.

    `looks` uses the page library representation: `base`, `states`, and
    optional per-look `dark` rules. When a look omits a text or background
    color, it is compared with the page's own ink or surface. That result and
    dynamic colors (`current`) are empirical, since they depend on where the
    look is used.
    """
    level = str(level).upper()
    if level not in {"AA", "AAA"}:
        raise ValueError("level must be AA or AAA")
    failures = []
    for look_name, look in (looks or {}).items():
        for mode in ("light", "dark"):
            tokens = _mode_tokens(palette, mode)
            (surface_name, default_surface), (ink_name, default_ink) = _page_defaults(tokens)
            base = _properties(look.get("base", ()))
            dark = _properties(look.get("dark", ())) if mode == "dark" else {}
            states = look.get("states", {}) or {}
            active_states = ["base"] + [state for state in _STATES if state != "base" and states.get(state)]
            for state in active_states:
                state_rules = _properties(states.get(state, ()))
                props = {**base, **state_rules, **dark}
                fg_spec = props.get("color", props.get("text-color"))
                bg_spec = props.get("background-color", props.get("background"))
                fg_inherited = fg_spec is None or _is_inherit(fg_spec)
                bg_inherited = bg_spec is None or _is_inherit(bg_spec)
                if fg_inherited:
                    fg_spec = {"kind": "token", "value": ink_name} if ink_name else "default ink"
                    fg = default_ink
                else:
                    fg = _color(fg_spec, tokens, default_surface)
                if bg_inherited:
                    bg_spec = {"kind": "token", "value": surface_name} if surface_name else "default surface"
                    bg = default_surface
                else:
                    bg = _color(bg_spec, tokens, default_surface)
                if fg is None or bg is None:
                    label = look.get("name", look_name)
                    failures.append(Finding(
                        f'Look "{label}" ({mode} mode, {state}) uses a dynamic color that cannot be checked exactly.',
                        subject=str(label), mode=mode, state=state, empirical=True,
                    ))
                    continue
                bg_rgba = _rgba(bg)
                if bg_rgba is not None and bg_rgba[3] < 1:
                    if bg_rgba[3] == 0:
                        bg_inherited = True
                        bg_spec = {"kind": "token", "value": surface_name} if surface_name else "default surface"
                    resolved_bg = _over(bg_rgba, default_surface)
                    if resolved_bg is None or resolved_bg[3] < 1:
                        continue
                    bg = resolved_bg
                ratio = contrast_ratio(fg, bg)
                if ratio is None:
                    continue
                large = _large_text(props)
                threshold = _threshold(level, large)
                if ratio + 1e-12 < threshold:
                    label = look.get("name", look_name)
                    fg_label = ("inherited text color " if fg_inherited else "text color ") + _color_description(fg_spec, fg)
                    bg_label = ("inherited background " if bg_inherited else "background ") + _color_description(bg_spec, bg)
                    failures.append(Finding(
                        f'In look "{label}" ({mode} mode, {state}), {fg_label} '
                        f'on {bg_label} has contrast {ratio:.2f}:1, '
                        f'below WCAG {level} (needs {threshold:.1f}:1).',
                        subject=str(label), mode=mode, state=state, ratio=ratio, threshold=threshold,
                        empirical=fg_inherited or bg_inherited,
                    ))
    return failures


def _normalize_looks(looks):
    normalized = {}
    for key, look in (looks or {}).items():
        if isinstance(look, dict):
            normalized[str(key).lower()] = look
            if look.get("name"):
                normalized[str(look["name"]).lower()] = look
    return normalized


def _element_props(item, looks_map, kind_looks_map, mode, state="base"):
    props = {}
    ancestors = item.get("ancestors") or (item.get("kind"),)
    for ancestor in reversed(tuple(ancestors)):
        look_name = kind_looks_map.get(str(ancestor).lower())
        definition = looks_map.get(str(look_name).lower()) if look_name else None
        if definition:
            props.update(_properties(definition.get("base", ())))
            if state != "base":
                props.update(_properties((definition.get("states") or {}).get(state, ())))
            if mode == "dark":
                props.update(_properties(definition.get("dark", ())))
    look_names = ([item.get("look")] if item.get("look") else []) + list(item.get("layers") or ())
    for name in look_names:
        definition = looks_map.get(str(name).lower()) if name else None
        if definition:
            props.update(_properties(definition.get("base", ())))
            if state != "base":
                props.update(_properties((definition.get("states") or {}).get(state, ())))
            if mode == "dark":
                props.update(_properties(definition.get("dark", ())))
    props.update(_properties(item.get("style", ())))
    return props


def _element_states(item, looks_map, kind_looks_map):
    active = ["base"]
    names = []
    for ancestor in reversed(tuple(item.get("ancestors") or (item.get("kind"),))):
        look_name = kind_looks_map.get(str(ancestor).lower())
        if look_name:
            names.append(look_name)
    if item.get("look"):
        names.append(item["look"])
    names.extend(item.get("layers") or ())
    for state in _STATES:
        if state == "base":
            continue
        for name in names:
            definition = looks_map.get(str(name).lower()) if name else None
            if definition and (definition.get("states") or {}).get(state):
                active.append(state)
                break
    return active


def _resolve_default_pair(pair, tokens, fallback_surface):
    if pair is None:
        return None, None
    token_name, fallback = pair
    if token_name in tokens:
        resolved = _color(tokens[token_name], tokens, fallback_surface)
        if resolved is not None:
            return {"kind": "token", "value": token_name}, resolved
    return fallback, fallback


def _build_tree_resolver(elements, looks_map, kind_looks_map, palette, mode):
    tokens = _mode_tokens(palette, mode)
    (surface_name, default_surface), (ink_name, default_ink) = _page_defaults(tokens)
    root_ctx = {
        "fg": _rgba(default_ink),
        "bg": _rgba(default_surface),
        "fg_spec": {"kind": "token", "value": ink_name} if ink_name else "default ink",
        "bg_spec": {"kind": "token", "value": surface_name} if surface_name else "default surface",
        "font_size": 16.0,
        "font_weight": "400",
    }
    by_id = {}
    ordered = []
    for idx, item in enumerate(elements or ()):
        elem_id = item.get("id", idx)
        by_id[elem_id] = item
        ordered.append((elem_id, item))
    base_cache, alike = {}, {}

    def resolve_one(elem_id, state="base", visiting=None):
        if state == "base" and elem_id in base_cache:
            return base_cache[elem_id]
        visiting = set() if visiting is None else visiting
        if elem_id in visiting or elem_id not in by_id:
            return root_ctx
        item = by_id[elem_id]
        parent_id = item.get("parent")
        parent_ctx = resolve_one(parent_id, "base", visiting | {elem_id}) if parent_id in by_id else root_ctx
        kind = str(item.get("kind", "")).lower()
        dressed_alike = None
        if not item.get("style"):
            dressed_alike = (id(parent_ctx), kind, tuple(item.get("ancestors") or (item.get("kind"),)),
                             item.get("look"), tuple(item.get("layers") or ()), state)
            if dressed_alike in alike:
                ctx = alike[dressed_alike][1]
                if state == "base":
                    base_cache[elem_id] = ctx
                return ctx
        props = _element_props(item, looks_map, kind_looks_map, mode, state)
        base_bg_pair, base_fg_pair = _BASE_ELEMENT_DEFAULTS.get(kind, (None, None))

        fg_spec = props.get("color", props.get("text-color"))
        fg_inherited = False
        if fg_spec is None or _is_inherit(fg_spec) or _is_current_color(fg_spec):
            if fg_spec is None and base_fg_pair is not None:
                fg_spec, fg_val = _resolve_default_pair(base_fg_pair, tokens, parent_ctx["bg"])
                fg = _rgba(fg_val)
            else:
                fg_inherited = True
                fg_spec = parent_ctx["fg_spec"]
                fg = parent_ctx["fg"]
        else:
            fg = _rgba(_color(fg_spec, tokens, parent_ctx["bg"]))

        bg_spec = props.get("background-color", props.get("background"))
        bg_inherited = False
        if bg_spec is None or _is_inherit(bg_spec):
            if bg_spec is None and base_bg_pair is not None:
                bg_spec, bg_val = _resolve_default_pair(base_bg_pair, tokens, parent_ctx["bg"])
                bg = _rgba(bg_val)
            else:
                bg_inherited = True
                bg_spec = parent_ctx["bg_spec"]
                bg = parent_ctx["bg"]
        else:
            bg = _rgba(_color(bg_spec, tokens, parent_ctx["bg"]))

        if bg is not None and bg[3] < 1:
            if bg[3] == 0:
                bg_inherited = True
                bg_spec = parent_ctx["bg_spec"]
            bg = _over(bg, parent_ctx["bg"])

        font_size = _font_size_px(props.get("font-size"), parent_ctx["font_size"]) if "font-size" in props else parent_ctx["font_size"]
        weight_raw = props.get("font-weight")
        font_weight = parent_ctx["font_weight"] if weight_raw is None or str(weight_raw).strip().lower() == "inherit" else str(weight_raw)
        ratio = contrast_ratio(fg, bg) if fg is not None and bg is not None else None
        ctx = {
            "fg": fg,
            "bg": bg,
            "fg_spec": fg_spec,
            "bg_spec": bg_spec,
            "fg_inherited": fg_inherited,
            "bg_inherited": bg_inherited,
            "font_size": font_size,
            "font_weight": font_weight,
            "large": font_size >= 24 or (_is_bold(font_weight) and font_size >= 18.67),
            "ratio": ratio,
        }
        if dressed_alike is not None:
            alike[dressed_alike] = (parent_ctx, ctx)
        if state == "base":
            base_cache[elem_id] = ctx
        return ctx

    return ordered, resolve_one


def resolve_element_colors(elements, looks, palette, *, kind_looks=None, mode="light"):
    """Resolve inherited foreground, backdrop, font size, weight, and WCAG 2.1 ratio per element."""
    looks_map = _normalize_looks(looks)
    kind_looks_map = {str(k).lower(): v for k, v in (kind_looks or {}).items()}
    ordered, resolve_one = _build_tree_resolver(elements, looks_map, kind_looks_map, palette, mode)
    return {elem_id: resolve_one(elem_id, "base") for elem_id, _ in ordered}


def check_inherited_contrast(elements, looks, palette, level="AA", *, kind_looks=None, modes=("light", "dark")):
    """Check WCAG 2.1 contrast across an element tree, propagating inherited colors and typography."""
    level = str(level).upper()
    if level not in {"AA", "AAA"}:
        raise ValueError("level must be AA or AAA")
    looks_map = _normalize_looks(looks)
    kind_looks_map = {str(k).lower(): v for k, v in (kind_looks or {}).items()}
    findings = []
    for mode in modes:
        ordered, resolve_one = _build_tree_resolver(elements, looks_map, kind_looks_map, palette, mode)
        for elem_id, item in ordered:
            if item.get("hidden") or item.get("omitted"):
                continue
            kind = str(item.get("kind", "")).lower()
            if kind in _NON_TEXT_KINDS:
                resolve_one(elem_id, "base")
                continue
            name = str(item.get("name", kind or "element"))
            line = item.get("line")
            for state in _element_states(item, looks_map, kind_looks_map):
                ctx = resolve_one(elem_id, state)
                ratio = ctx["ratio"]
                if ratio is None:
                    continue
                threshold = _threshold(level, ctx["large"])
                if ratio + 1e-12 < threshold:
                    fg_label = ("inherited text color " if ctx["fg_inherited"] else "text color ") + _color_description(ctx["fg_spec"], ctx["fg"])
                    bg_label = ("inherited background " if ctx["bg_inherited"] else "background ") + _color_description(ctx["bg_spec"], ctx["bg"])
                    findings.append(Finding(
                        f'In {kind} "{name}" ({mode} mode, {state}), {"inline " if item.get("inline") else ""}{fg_label} '
                        f'on {bg_label} has contrast {ratio:.2f}:1, '
                        f'below WCAG {level} (needs {threshold:.1f}:1).',
                        subject=name, mode=mode, state=state, ratio=ratio, threshold=threshold, line=line,
                    ))
    return findings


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
