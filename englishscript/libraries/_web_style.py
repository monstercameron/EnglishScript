from __future__ import annotations

import re
from fractions import Fraction

from .._accessibility import contrast_ratio
from ..lexer import EnglishError

SAFE_COLORS = frozenset({"white", "black", "transparent", "current"})
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
FONT_RE = re.compile(r"^[A-Za-z0-9 _-]+$")
GOOGLE_FONTS_RE = re.compile(r"^https://fonts\.googleapis\.com/css2\?[A-Za-z0-9=&:+;_%@.,-]+$")
GENERIC_FONTS = {
    "serif": "serif",
    "sans serif": "sans-serif",
    "sans-serif": "sans-serif",
    "monospace": "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
    "system": "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
}

ALLOWED_INLINE_PROPS = frozenset({
    "display", "flex-direction", "flex-wrap", "flex", "gap", "align-items", "align-self", "justify-content",
    "grid-template-columns", "grid-column", "margin", "margin-top", "margin-right", "margin-bottom",
    "margin-left", "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
    "width", "min-width", "max-width", "height", "min-height", "max-height", "overflow", "overflow-x", "overflow-y",
    "position", "top", "right", "bottom", "left", "inset", "z-index", "background", "background-color",
    "color", "border", "border-top", "border-right", "border-bottom", "border-left", "border-radius",
    "outline", "outline-offset", "box-shadow", "opacity", "font-family", "font-size", "font-weight",
    "font-style", "font-variant-caps", "font-variant-numeric", "line-height", "letter-spacing", "text-align", "text-transform",
    "text-decoration", "text-decoration-thickness", "text-underline-offset", "text-indent", "text-wrap",
    "white-space", "word-break", "text-overflow", "user-select", "cursor", "transform", "transition",
    "animation", "object-fit", "aspect-ratio", "tab-size",
})

SHADOWS = {
    "none": "none",
    "soft": "0 2px 10px color-mix(in srgb, var(--es-token-ink, #000) 10%, transparent)",
    "raised": "0 8px 24px color-mix(in srgb, var(--es-token-ink, #000) 14%, transparent)",
    "deep": "0 20px 50px color-mix(in srgb, var(--es-token-ink, #000) 28%, transparent)",
}

STATE_SELECTORS = {
    "hovered": ":hover",
    "pressed": ":active",
    "focused": ":focus-visible",
    "chosen": '[aria-pressed="true"], &[aria-current="page"]',
    "disabled": ":disabled, &[aria-disabled='true']",
    "opened": "[open]",
    "checked": '[data-checked="true"]',
    "ticked": '[data-ticked="true"]',
    "invalid": '[aria-invalid="true"]',
}

LAYOUT_PROPS = frozenset({
    "display", "flex-direction", "flex-wrap", "gap", "align-items", "justify-content",
    "grid-template-columns",
})

VELLUM_LIGHT_GRAIN = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E"
    "%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' seed='7'/%3E"
    "%3CfeColorMatrix values='0 0 0 0 0.36 0 0 0 0 0.26 0 0 0 0 0.12 0 0 0 0.085 0'/%3E%3C/filter%3E"
    "%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")"
)

VELLUM_DARK_GRAIN = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E"
    "%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' seed='7'/%3E"
    "%3CfeColorMatrix values='0 0 0 0 0.93 0 0 0 0 0.85 0 0 0 0 0.7 0 0 0 0.05 0'/%3E%3C/filter%3E"
    "%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")"
)


def slugify(name):
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-")
    return cleaned or "item"


def look_class(name):
    if not name or not str(name).strip():
        return ""
    return "look-" + slugify(name)


def container_class(name):
    return "es-container-" + slugify(name)


def container_name(name):
    return "es-self-box"


def layer_class(name):
    if not name or not str(name).strip():
        return ""
    return "layer-" + slugify(name)


def token_var(name):
    return f"--es-token-{slugify(name)}"


def font_var(name):
    return f"--es-font-{slugify(name)}"


def fmt_num(value):
    frac = Fraction(value)
    if frac.denominator == 1:
        return str(frac.numerator)
    return f"{float(frac):.4f}".rstrip("0").rstrip(".")


def validate_hex(value):
    text = str(value).strip()
    if HEX_RE.match(text):
        return text
    return None


def validate_font_family(name):
    text = str(name).strip()
    if not text or not FONT_RE.match(text):
        return None
    return text


def validate_font_url(url):
    text = str(url).strip()
    if GOOGLE_FONTS_RE.match(text):
        return text
    return None


def resolve_color(spec, palette_tokens=None):
    if isinstance(spec, dict):
        kind = spec["kind"]
        if kind == "hex":
            return spec["value"]
        if kind == "builtin":
            return "currentColor" if spec["value"] == "current" else spec["value"]
        if kind == "token":
            return f"var({token_var(spec['value'])})"
        if kind == "mod":
            base = resolve_color(spec["base"], palette_tokens)
            pct = fmt_num(spec["percent"])
            op = spec["op"]
            if op == "darkened":
                return f"color-mix(in srgb, {base}, #000000 {pct}%)"
            if op == "lightened":
                return f"color-mix(in srgb, {base}, #ffffff {pct}%)"
            if op == "opacity":
                return f"color-mix(in srgb, {base} {pct}%, transparent)"
    return validate_dynamic_color(spec, palette_tokens)


def validate_dynamic_color(value, palette_tokens=None):
    text = str(value).strip()
    low = text.lower()
    if low in SAFE_COLORS:
        return "currentColor" if low == "current" else low
    if HEX_RE.match(text):
        return text
    if palette_tokens and low in palette_tokens:
        return f"var({token_var(low)})"
    raise EnglishError(
        f'"{text}" is not a known color or palette shade.',
        stage="run",
        recoverable=True,
        hint='Use a palette color name, "white", "black", "transparent", or a quoted hex color like "#2563eb".',
    )


def build_font_stack(families, generic=None):
    parts = []
    for fam in families:
        safe = validate_font_family(fam)
        if not safe:
            raise ValueError(f"Unsupported font family: {fam}")
        parts.append(f'"{safe}"' if " " in safe else safe)
    if generic:
        parts.append(GENERIC_FONTS[generic])
    return ", ".join(parts)


def _wrapping(rules, base):
    """A stack doesn't wrap into columns unless its look says so."""
    direction = rules.get("flex-direction")
    if direction is None or "flex-wrap" in rules or "flex-wrap" in base:
        return []
    if direction == "column":
        return [("flex-wrap", "nowrap")]
    return [("flex-wrap", "revert-layer")] if base.get("flex-direction") == "column" else []


def _split_props(props, base=()):
    outer, inner, extras = [], [], []
    for prop, val in props:
        if prop.startswith("\0"):
            extras.append((prop, val))
        elif prop in LAYOUT_PROPS:
            inner.append((prop, val))
        else:
            outer.append((prop, val))
    return outer, inner + _wrapping(dict(inner), dict(base)), extras


def _decls(props):
    return "; ".join(f"{p}: {v}" for p, v in props)


def _selectors_for_state(base_sel, state):
    if state == "disabled":
        return [f"{base_sel}:disabled", f"{base_sel}[aria-disabled='true']"]
    if state == "chosen":
        return [f'{base_sel}[aria-pressed="true"]', f'{base_sel}[aria-current="page"]']
    return [f"{base_sel}{STATE_SELECTORS[state]}"]


def _emit_extras(selector, extras, palette_tokens):
    out = []
    for prop, val in extras:
        if prop == "\0drop-cap":
            col = resolve_color(val, palette_tokens)
            out.append(
                f"{selector}::first-letter {{ float: left; font-size: 3.4em; line-height: 0.82; "
                f"padding: 0.08em 0.14em 0 0; color: {col}; }}"
            )
        elif prop == "\0vellum":
            out.append(f"{selector} {{ background-image: {VELLUM_LIGHT_GRAIN}; }}")
            out.append(f':root[data-theme="dark"] {selector} {{ background-image: {VELLUM_DARK_GRAIN}; }}')
            out.append(
                f'@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]):not([data-theme="dark"]) {selector} {{ background-image: {VELLUM_DARK_GRAIN}; }} }}'
            )
    return out


def _emit_look_rules(selector, look_def, palette_tokens):
    lines = []
    base_props = [(p, _eval_rule_val(v, palette_tokens)) for p, v in look_def["base"]]
    outer_base, inner_base, extras_base = _split_props(base_props)
    if outer_base:
        lines.append(f"{selector} {{ {_decls(outer_base)}; }}")
    if inner_base:
        lines.append(f"{selector}:not(.es-panel):not(.es-expander) {{ {_decls(inner_base)}; }}")
        lines.append(f"{selector}.es-panel > .es-panel-body, {selector}.es-expander > .es-expander-body {{ {_decls(inner_base)}; }}")
    lines.extend(_emit_extras(selector, extras_base, palette_tokens))

    for state, state_rules in look_def["states"].items():
        sprops = [(p, _eval_rule_val(v, palette_tokens)) for p, v in state_rules]
        if not sprops:
            continue
        state_sels = _selectors_for_state(selector, state)
        outer_s, inner_s, _ = _split_props(sprops, base_props)
        if outer_s:
            lines.append(f"{', '.join(state_sels)} {{ {_decls(outer_s)}; }}")
        if inner_s:
            non_panel = ", ".join(f"{s}:not(.es-panel):not(.es-expander)" for s in state_sels)
            body_sel = ", ".join(f"{s}.es-panel > .es-panel-body, {s}.es-expander > .es-expander-body" for s in state_sels)
            lines.append(f"{non_panel} {{ {_decls(inner_s)}; }}")
            lines.append(f"{body_sel} {{ {_decls(inner_s)}; }}")

    if look_def["dark"]:
        dprops = [(p, _eval_rule_val(v, palette_tokens)) for p, v in look_def["dark"]]
        outer_d, inner_d, _ = _split_props(dprops, base_props)
        dark_lines = []
        if outer_d:
            dark_lines.append(f':root[data-theme="dark"] {selector} {{ {_decls(outer_d)}; }}')
        if inner_d:
            dark_lines.append(f':root[data-theme="dark"] {selector}:not(.es-panel):not(.es-expander) {{ {_decls(inner_d)}; }}')
            dark_lines.append(f':root[data-theme="dark"] {selector}.es-panel > .es-panel-body, :root[data-theme="dark"] {selector}.es-expander > .es-expander-body {{ {_decls(inner_d)}; }}')
        lines.extend(dark_lines)
        sys_lines = []
        if outer_d:
            sys_lines.append(f':root:not([data-theme="light"]):not([data-theme="dark"]) {selector} {{ {_decls(outer_d)}; }}')
        if inner_d:
            sys_lines.append(f':root:not([data-theme="light"]):not([data-theme="dark"]) {selector}:not(.es-panel):not(.es-expander) {{ {_decls(inner_d)}; }}')
            sys_lines.append(f':root:not([data-theme="light"]):not([data-theme="dark"]) {selector}.es-panel > .es-panel-body, :root:not([data-theme="light"]):not([data-theme="dark"]) {selector}.es-expander > .es-expander-body {{ {_decls(inner_d)}; }}')
        if sys_lines:
            lines.append("@media (prefers-color-scheme: dark) {\n  " + "\n  ".join(sys_lines) + "\n}")

    for media_query, mrules in look_def["media"]:
        mprops = [(p, _eval_rule_val(v, palette_tokens)) for p, v in mrules]
        outer_m, inner_m, _ = _split_props(mprops, base_props)
        inner_lines = []
        if outer_m:
            inner_lines.append(f"{selector} {{ {_decls(outer_m)}; }}")
        if inner_m:
            inner_lines.append(f"{selector}:not(.es-panel):not(.es-expander) {{ {_decls(inner_m)}; }}")
            inner_lines.append(f"{selector}.es-panel > .es-panel-body, {selector}.es-expander > .es-expander-body {{ {_decls(inner_m)}; }}")
        if inner_lines:
            lines.append(f"@media ({media_query}) {{\n  " + "\n  ".join(inner_lines) + "\n}")

    container_name = look_def.get("container_name") or container_name_for_look(look_def)
    for container_query, container_rules in look_def.get("containers", ()):
        cprops = [(p, _eval_rule_val(v, palette_tokens)) for p, v in container_rules]
        outer_c, inner_c, _ = _split_props(cprops, base_props)
        container_lines = []
        if outer_c:
            container_lines.append(f"{selector} {{ {_decls(outer_c)}; }}")
        if inner_c:
            container_lines.append(f"{selector}:not(.es-panel):not(.es-expander) {{ {_decls(inner_c)}; }}")
            container_lines.append(f"{selector}.es-panel > .es-panel-body, {selector}.es-expander > .es-expander-body {{ {_decls(inner_c)}; }}")
        if container_lines:
            rules = "\n  ".join(container_lines)
            lines.append(f"@container {container_name} ({container_query}) {{\n  " + rules + "\n}")

    return lines


def container_name_for_look(look_def):
    return container_name(look_def.get("name", ""))


def can_host_container_query(kind, looks):
    if kind not in ("panel", "expander") or not looks:
        return False
    return all(
        not look.get("containers") or all(
            all(prop in LAYOUT_PROPS for prop, _ in rules)
            for _, rules in look.get("containers", ())
        )
        for look in looks
    )


def _eval_rule_val(val, palette_tokens):
    if isinstance(val, dict):
        return resolve_color(val, palette_tokens)
    if isinstance(val, tuple) and val:
        tag = val[0]
        if tag == "border":
            if len(val) == 3:
                _, width, color_spec = val
                style = "solid"
            else:
                _, width, style, color_spec = val
            return f"{fmt_num(width)}px {style} {resolve_color(color_spec, palette_tokens)}"
        if tag == "outline":
            _, width, color_spec = val
            return f"{fmt_num(width)}px solid {resolve_color(color_spec, palette_tokens)}"
        if tag == "crisp-shadow":
            if len(val) == 2:
                _, color_spec = val
                off = 4
            else:
                _, off, color_spec = val
            return f"{fmt_num(off)}px {fmt_num(off)}px 0 {resolve_color(color_spec, palette_tokens)}"
        if tag == "drop-cap":
            return val[1]
    return str(val)


BASE_CSS = """
@layer es-base {
  *, *::before, *::after { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  html { scroll-behavior: smooth; scrollbar-gutter: stable; }
  body {
    background: var(--es-token-surface, #ffffff);
    color: var(--es-token-ink, #1b1917);
    font-family: var(--es-default-font, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif);
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
  }
  [hidden] { display: none !important; }
  dialog.es-dialog:not([open]) { display: none !important; }
  .es-panel { min-width: 0; }
  .es-self-container { display: block; width: 100%; min-width: 0; }
  .es-panel-title { margin: 0 0 0.5rem; font-size: 1.05rem; font-weight: 600; }
  .es-panel-body { display: flex; flex-wrap: wrap; gap: 0.6rem; align-items: center; }
  .es-header, .es-navigation, .es-sidebar, .es-article, .es-footer { display: flex; flex-direction: column; gap: 0.6rem; }
  .es-heading { margin: 0; line-height: 1.25; }
  .es-paragraph { margin: 0; }
  .es-note { margin: 0; }
  .es-quote {
    margin: 0.75rem 0; padding: 0.35rem 0 0.35rem 1.15rem;
    border-left: 3px solid var(--es-token-accent, #8f1d14);
    font-style: italic;
  }
  .es-prose { display: flex; flex-direction: column; gap: 0.85rem; }
  .es-prose h1 { font-family: var(--es-font-fell, inherit); font-size: clamp(2rem, 5vw, 3rem); font-weight: 400; margin: 1.5rem 0 0.4rem; line-height: 1.1; }
  .es-prose h2 { font-family: var(--es-font-fell, inherit); font-size: 1.85rem; font-weight: 400; margin: 2.2rem 0 0.6rem; padding-top: 0.9rem; border-top: 3px double var(--es-token-ink, #2a2118); line-height: 1.15; }
  .es-prose h3 { font-family: var(--es-font-fell, inherit); font-style: italic; font-size: 1.45rem; font-weight: 400; margin: 1.6rem 0 0.4rem; line-height: 1.25; }
  .es-prose h4 { font-family: var(--es-font-caps, inherit); font-size: 1.05rem; letter-spacing: 0.1em; text-transform: lowercase; color: var(--es-token-accent, #8f1d14); margin: 1.2rem 0 0.3rem; }
  .es-prose p { margin: 0; }
  .es-prose ul, .es-prose ol { margin: 0; padding-left: 1.4rem; display: flex; flex-direction: column; gap: 0.35rem; }
  .es-prose blockquote {
    margin: 0.25rem 0; padding: 0.6rem 1.05rem;
    border-left: 4px solid var(--es-token-accent, #8f1d14);
    background: var(--es-token-panel, #ece2c8);
    font-style: italic;
  }
  .es-prose code {
    font-family: var(--es-font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
    font-size: 0.82em; padding: 0.05em 0.3em; border-radius: 3px;
    background: var(--es-token-panel, #ece2c8); border: 1px solid var(--es-token-border, #cbbd9c);
  }
  .es-prose pre.es-code { margin: 0.4rem 0; border-radius: 0; border: 1px solid var(--es-token-ink, #2a2118); box-shadow: 4px 4px 0 var(--es-token-rule, #cbbd9c); }
  .es-prose pre.es-code code { background: transparent; border: 0; padding: 0; font-size: 0.84rem; }
  .es-prose .es-snippet { margin: 0.65rem 0 0.35rem; border: 1px solid var(--es-token-ink, #2a2118); box-shadow: 4px 4px 0 var(--es-token-rule, #cbbd9c); background: var(--es-token-surface, #f5eedc); }
  .es-prose .es-snippet pre.es-code { margin: 0; border: 0; box-shadow: none; background: var(--es-token-surface, #f5eedc); }
  .es-snippet-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 0.55rem; padding: 0.45rem 0.75rem; background: var(--es-token-panel, #ece2c8); border-top: 1px solid var(--es-token-rule, #cbbd9c); }
  .es-snippet-btn { font-family: var(--es-font-caps, inherit); font-size: 0.92rem; letter-spacing: 0.06em; text-transform: lowercase; padding: 0.28rem 0.72rem; border-radius: 2px; border: 1px solid var(--es-token-ink, #2a2118); background: transparent; color: var(--es-token-ink, #2a2118); cursor: pointer; }
  .es-snippet-btn:hover { background: var(--es-token-surface, #f5eedc); }
  .es-snippet-btn-primary { background: var(--es-token-accent, #8f1d14); border-color: var(--es-token-accent, #8f1d14); color: var(--es-token-accent-ink, #f5eedc); }
  .es-snippet-btn-primary:hover { filter: brightness(1.08); background: var(--es-token-accent, #8f1d14); }
  .es-snippet-status { margin-left: auto; font-family: var(--es-font-caps, inherit); font-size: 0.88rem; letter-spacing: 0.08em; text-transform: lowercase; color: var(--es-token-muted, #6a5b48); }
  .es-snippet-status[data-state="good"] { color: var(--es-token-good, #1f5c35); }
  .es-snippet-status[data-state="bad"] { color: var(--es-token-bad, #8f1d14); }
  .es-prose-output, .es-prose-refusal { margin: 0.25rem 0 0.75rem; padding: 0.75rem 1rem; overflow-x: auto; font-family: var(--es-font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace); font-size: 0.82rem; line-height: 1.5; white-space: pre-wrap; word-break: break-word; border: 1px solid var(--es-token-rule, #cbbd9c); background: var(--es-token-surface, #f5eedc); color: var(--es-token-ink, #2a2118); }
  .es-prose-refusal { border-left: 3px solid var(--es-token-bad, #8f1d14); background: var(--es-token-bad-bg, #f7e4df); }
  .es-snippet .es-snippet-live { margin: 0; border-left: 0; border-right: 0; border-bottom: 0; }
  .es-snippet .es-snippet-live.es-prose-refusal { border-left: 3px solid var(--es-token-bad, #8f1d14); }
  .es-prose-ledger { margin: 0.25rem 0 0.75rem; padding: 0.65rem 0.95rem; border-left: 3px solid var(--es-token-good, #1f5c35); background: var(--es-token-panel, #ece2c8); }
  .es-prose-ledger-head { margin: 0 0 0.35rem; font-family: var(--es-font-fell, inherit); font-style: italic; font-size: 0.96rem; color: var(--es-token-muted, #6a5b48); }
  .es-prose-ledger pre { margin: 0; overflow-x: auto; font-family: var(--es-font-mono, monospace); font-size: 0.82rem; line-height: 1.5; white-space: pre; }
  .es-prose-given { margin: 0.25rem 0 0.85rem; padding: 0.55rem 0.9rem; border-left: 3px solid var(--es-token-gilt, #8a6423); background: var(--es-token-panel, #ece2c8); font-family: var(--es-font-fell, inherit); font-style: italic; font-size: 0.98rem; line-height: 1.45; color: var(--es-token-muted, #6a5b48); }
  .es-prose-given p { margin: 0.15rem 0; }
  .es-table-scroll { width: 100%; overflow-x: auto; max-width: 100%; }
  .es-prose a { color: var(--es-token-accent, #8f1d14); text-underline-offset: 0.15em; }
  .es-prose table.es-table { margin: 0.6rem 0; border-top: 3px double var(--es-token-ink, #2a2118); border-bottom: 3px double var(--es-token-ink, #2a2118); }
  .es-prose table.es-table th { font-family: var(--es-font-caps, inherit); letter-spacing: 0.08em; text-transform: lowercase; color: var(--es-token-accent, #8f1d14); border-bottom: 3px double var(--es-token-ink, #2a2118); }
  .es-fleuron { text-align: center; color: var(--es-token-accent, #8f1d14); font-size: 1.9rem; line-height: 1; margin: 1.2rem 0 0.2rem; user-select: none; }
  .look-toc-sidebar .es-prose ul { list-style: none; padding-left: 0; gap: 0.3rem; }
  .look-toc-sidebar .es-prose li { font-size: 0.95rem; line-height: 1.32; }
  .look-toc-sidebar .es-prose a { color: var(--es-token-ink, #2a2118); text-decoration: none; }
  .look-toc-sidebar .es-prose a:hover { color: var(--es-token-accent, #8f1d14); text-decoration: underline; }
  .es-badge {
    display: inline-flex; align-items: center; padding: 0.15rem 0.55rem;
    border-radius: 999px; font-size: 0.82rem; font-weight: 600;
    background: var(--es-token-panel, #f3f0ea); color: var(--es-token-ink, #1b1917);
    border: 1px solid var(--es-token-border, #d6d3cd);
  }
  .es-divider { border: 0; border-top: 1px solid var(--es-token-border, #d6d3cd); margin: 0.4rem 0; width: 100%; }
  .es-button {
    font: inherit; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 0.45rem;
    padding: 0.45rem 0.9rem; border-radius: 6px;
    border: 1px solid var(--es-token-border, #c8c3ba);
    background: var(--es-token-panel, #f5f2ec); color: var(--es-token-ink, #1b1917);
  }
  .es-button:focus-visible, .es-field:focus-visible, .es-editor:focus-visible, .es-menu:focus-visible,
  .es-link:focus-visible, .es-toggle input:focus-visible, .es-checkbox input:focus-visible,
  .es-slider input:focus-visible, .es-expander > summary:focus-visible, [tabindex="0"]:focus-visible {
    outline: 2px solid var(--es-token-focus, var(--es-token-accent, #2563eb)); outline-offset: 2px;
  }
  .es-button:disabled, .es-field:disabled, .es-editor:disabled, .es-menu:disabled { opacity: 0.5; cursor: not-allowed; }
  .es-field, .es-editor, .es-menu {
    font: inherit; padding: 0.45rem 0.7rem; border-radius: 6px;
    border: 1px solid var(--es-token-border, #c8c3ba);
    background: var(--es-token-surface, #ffffff); color: var(--es-token-ink, #1b1917);
  }
  .es-editor { width: 100%; resize: vertical; }
  .es-field[aria-invalid="true"], .es-editor[aria-invalid="true"] {
    border-color: var(--es-token-bad, #b91c1c);
  }
  .es-toggle, .es-checkbox {
    display: inline-flex; align-items: center; gap: 0.5rem; cursor: pointer; user-select: none;
  }
  .es-toggle[aria-disabled="true"], .es-checkbox[aria-disabled="true"] { opacity: 0.5; cursor: not-allowed; }
  .es-slider { display: inline-flex; flex-direction: column; gap: 0.3rem; }
  .es-slider-head { display: flex; justify-content: space-between; gap: 0.75rem; font-size: 0.9rem; }
  .es-slider-input { accent-color: var(--es-token-accent, #2563eb); cursor: pointer; }
  .es-dialog {
    padding: 1.25rem; border-radius: 12px; border: 1px solid var(--es-token-border, #d6d3cd);
    background: var(--es-token-panel, #ffffff); color: var(--es-token-ink, #1b1917);
    max-width: min(92vw, 520px); width: 100%;
    box-shadow: 0 20px 50px color-mix(in srgb, #000 28%, transparent);
  }
  .es-dialog::backdrop { background: rgba(0, 0, 0, 0.48); backdrop-filter: blur(2px); }
  .es-expander {
    border: 1px solid var(--es-token-border, #d6d3cd); border-radius: 8px; padding: 0.6rem 0.85rem;
    background: var(--es-token-panel, #faf8f4); width: 100%;
  }
  .es-expander > summary { cursor: pointer; font-weight: 600; }
  .es-expander-body { margin-top: 0.65rem; display: flex; flex-direction: column; gap: 0.5rem; }
  .es-card {
    display: flex; align-items: center; gap: 0.55rem; width: 100%; padding: 0.55rem 0.75rem;
    border: 1px solid var(--es-token-border, #e2ddd5); border-radius: 8px;
    background: var(--es-token-panel, #ffffff);
  }
  .es-card-words { flex: 1 1 auto; min-width: 0; }
  .es-card[data-ticked="true"] .es-card-words { text-decoration: line-through; opacity: 0.65; }
  .es-card-star, .es-card-cross { background: none; border: 0; cursor: pointer; color: inherit; font: inherit; padding: 0.15rem 0.35rem; }
  .es-card-tag { font-size: 0.8rem; opacity: 0.75; }
  .es-gauge { width: 100%; height: 8px; border-radius: 999px; background: var(--es-token-border, #e2ddd5); overflow: hidden; }
  .es-gauge-bar { height: 100%; background: var(--es-token-accent, #2563eb); transition: width 0.2s ease; }
  .es-table { width: 100%; border-collapse: collapse; }
  .es-table-title { text-align: left; font-weight: 600; margin-bottom: 0.4rem; }
  .es-cell { padding: 0.5rem 0.65rem; border-bottom: 1px solid var(--es-token-border, #e2ddd5); text-align: left; vertical-align: top; }
  .es-row[data-leading="true"] .es-cell { font-weight: 600; border-bottom-width: 2px; }
  .es-link { color: var(--es-token-accent, #2563eb); }
  .es-picture { max-width: 100%; height: auto; display: block; }
  .es-canvas { display: block; image-rendering: pixelated; }
  .es-code {
    margin: 0; padding: 0.85rem 1rem; border-radius: 8px; overflow: auto;
    background: var(--es-token-panel, #f5f2ec); border: 1px solid var(--es-token-border, #d6d3cd);
    font-family: var(--es-font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
    font-size: 0.85rem; line-height: 1.5; tab-size: 2;
  }
  .es-code-body { display: block; min-width: max-content; white-space: pre; }
  .es-code-line { display: block; }
  .es-code-keyword { font-weight: 700; color: var(--es-token-accent, #2563eb); }
  .es-code-string { color: var(--es-token-string, var(--es-token-good, #15803d)); }
  .es-code-number { color: var(--es-token-focus, var(--es-token-bad, #b91c1c)); }
  .es-clickable { cursor: pointer; }
  @keyframes es-fade-in { from { opacity: 0; } to { opacity: 1; } }
  @keyframes es-slide-up { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
  @media (prefers-reduced-motion: reduce) {
    html { scroll-behavior: auto; }
    *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; }
  }
}
""".strip()


def generate_css(palettes, active_palette, fonts, active_font, looks, kind_looks):
    parts = ["@layer es-base, es-kind, es-look, es-layer;", BASE_CSS]

    if any(look.get("containers") for look in looks.values()):
        parts.append(
            "@layer es-base {\n"
            "  .es-panel, .es-header, .es-navigation, .es-sidebar, .es-article, .es-footer, .es-dialog, .es-expander { "
            "container-type: inline-size; }\n"
            "}"
        )
        for name, look in looks.items():
            if look.get("containers"):
                parts.append(
                    f"@layer es-base {{ .{container_class(name)} {{ container-type: inline-size; "
                    f"container-name: {container_name(name)}; }} }}"
                )

    token_lines = []
    dark_token_lines = []
    palette_tokens = set()
    if active_palette and active_palette in palettes:
        pal = palettes[active_palette]
        palette_tokens = set(pal["light"].keys()) | set(pal["dark"].keys())
        for tok, val in pal["light"].items():
            token_lines.append(f"  {token_var(tok)}: {val};")
        for tok, val in pal["dark"].items():
            dark_token_lines.append(f"  {token_var(tok)}: {val};")

    for fname, stack in fonts.items():
        token_lines.append(f"  {font_var(fname)}: {stack};")
    if active_font and active_font in fonts:
        token_lines.append(f"  --es-default-font: var({font_var(active_font)});")

    if token_lines:
        parts.append(":root {\n" + "\n".join(token_lines) + "\n}")
    if dark_token_lines:
        block = "\n".join(dark_token_lines)
        parts.append(f':root[data-theme="dark"] {{\n{block}\n}}')
        parts.append(
            f'@media (prefers-color-scheme: dark) {{\n  :root:not([data-theme="light"]):not([data-theme="dark"]) {{\n{block}\n  }}\n}}'
        )

    kind_css = []
    for kind_name, look_name in kind_looks.items():
        if look_name in looks:
            sel = f'[data-kind-chain~="{slugify(kind_name)}"]'
            kind_css.extend(_emit_look_rules(sel, looks[look_name], palette_tokens))
    if kind_css:
        parts.append("@layer es-kind {\n  " + "\n  ".join(kind_css) + "\n}")

    look_css = []
    layer_css = []
    for lname, ldef in looks.items():
        look_css.extend(_emit_look_rules("." + look_class(lname), ldef, palette_tokens))
        layer_css.extend(_emit_look_rules("." + layer_class(lname), ldef, palette_tokens))
    if look_css:
        parts.append("@layer es-look {\n  " + "\n  ".join(look_css) + "\n}")
    if layer_css:
        parts.append("@layer es-layer {\n  " + "\n  ".join(layer_css) + "\n}")

    text = "\n\n".join(parts)
    if "</" in text:
        text = text.replace("</", "<\\/")
    return text
