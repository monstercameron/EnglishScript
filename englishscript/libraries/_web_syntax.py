from __future__ import annotations

from fractions import Fraction

from ..lexer import EnglishError, Token
from .. import _accessibility
from .. import _form_validation
from ..prover import SConst, SMutate, SNoop, SOpaque, SSeq, SSetAdj, SVar
from . import _web_style as web_style
from . import page as page_lib

STATE_WORDS = frozenset({
    "hovered", "pressed", "focused", "chosen", "disabled",
    "opened", "checked", "ticked", "invalid",
})

ALIGN_MAP = {
    "center": "center",
    "start": "flex-start",
    "end": "flex-end",
    "stretched": "stretch",
}

JUSTIFY_MAP = {
    "apart": "space-between",
    "centered": "center",
    "start": "flex-start",
    "end": "flex-end",
}

BORDER_STYLES = frozenset({"solid", "double", "dotted", "dashed"})
GROWING_WIDTH = ("min-width", "0")


def init_compiler_state(compiler):
    compiler.web_palettes = {}
    compiler.web_fonts = {}
    compiler.web_looks = {}
    compiler.web_kind_looks = {}
    compiler.web_active_palette = None
    compiler.web_a11y_rules = {}


def accessibility_declaration_ahead(compiler, s):
    if not uses_page(compiler):
        return False
    return s.at_words("every", "look") or s.at_words("every", "field") or s.at_words("every", "picture")


def compile_accessibility_declaration(compiler, s):
    _need_page(compiler, s)
    s.expect_word("every", teach="sentence_form")
    if s.eat_word("look"):
        s.expect_word("meets", teach="sentence_form")
        s.expect_word("wcag", teach="sentence_form")
        level = s.next().low.upper()
        if level not in {"AA", "AAA"}:
            s.fail('Use "WCAG AA" or "WCAG AAA".', teach="sentence_form")
        s.expect_word("contrast", teach="sentence_form")
        key = "contrast_" + level.lower()
    elif s.eat_word("field"):
        s.expect_word("has", teach="sentence_form")
        s.expect_word("a", teach="sentence_form")
        s.expect_word("label", teach="sentence_form")
        key = "field_label"
    else:
        s.expect_word("picture", teach="sentence_form")
        s.expect_word("is", teach="sentence_form")
        s.expect_word("captioned", teach="sentence_form")
        s.expect_word("or", teach="sentence_form")
        s.expect_word("decorative", teach="sentence_form")
        key = "picture_alt"
    compiler.end(s)
    if key in compiler.web_a11y_rules:
        s.fail("This accessibility requirement is already stated.", teach="taken")
    compiler.web_a11y_rules[key] = s.line
    if key.startswith("contrast_"):
        level = key.removeprefix("contrast_").upper()
        step = lambda env, level=level: page_lib.require_contrast(env.world, level)
    else:
        step = lambda env: None
    step.sym = SNoop()
    return step


def check_accessibility_post(compiler, *, linting=False, steps=()):
    """Check requirements after page declarations and looks have been read."""
    if not compiler.web_a11y_rules and (not linting or not uses_page(compiler)):
        return
    from ..prover import SConst, SCreate, SSetAdj

    creates = []
    adj_events = []
    seen = set()

    def walk(node):
        if node is None or id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, (tuple, list)):
            for item in node:
                walk(item)
            return
        if callable(node):
            walk(getattr(node, "sym", None))
            return
        if not hasattr(node, "__dataclass_fields__"):
            return
        if isinstance(node, SCreate):
            creates.append(node)
            return
        if isinstance(node, SSetAdj):
            adj_events.append(node)
            return
        for name in node.__dataclass_fields__:
            if name not in {"line", "proc", "workout"}:
                walk(getattr(node, name, None))

    walk(steps)
    creates.sort(key=lambda item: getattr(item.line, "number", 0))
    def static_value(sym):
        return (True, sym.value) if isinstance(sym, SConst) else (False, None)

    elements = []
    lines_by_number = {}
    element_by_key = {}
    for node in creates:
        props = {entry[0]: entry[1] for entry in node.fields if len(entry) >= 2}
        label_known, label = static_value(props.get("label"))
        caption_known, caption = static_value(props.get("caption"))
        level_known, level = static_value(props.get("level"))
        line_number = getattr(node.line, "number", None)
        if line_number is not None:
            lines_by_number[line_number] = node.line
        item = {
            "kind": node.kind,
            "name": node.display or node.kind,
            "label": label if label_known else "",
            "caption": caption if caption_known else "",
            "decorative": "decorative" in node.adjs,
            "level": level if level_known else 1,
            "line": line_number,
            "unconditional": getattr(node.line, "indent", 0) == 0,
        }
        elements.append(item)
        element_by_key[node.thing_key] = item
    for event in sorted(adj_events, key=lambda item: getattr(item.line, "number", 0)):
        target = event.target.value if isinstance(event.target, SConst) else None
        item = element_by_key.get(target)
        if item is not None and event.adj == "decorative" and getattr(event.line, "indent", 0) == 0:
            item["decorative"] = bool(event.value)

    structural_rules = compiler.web_a11y_rules
    structural = _accessibility.check_structure(
        elements,
        require_labels="field_label" in structural_rules,
        require_picture_alt="picture_alt" in structural_rules,
    )
    def report(message, line):
        line = line or next(iter(compiler.web_a11y_rules.values()), None)
        if line is None:
            return
        if linting and compiler.lint is not None:
            compiler.lint.warn(
                line, 0, max(1, len(line.text.strip())), message,
                hint="Give every control a label, every non-decorative picture a caption, and keep headings in order.",
                teach="accessibility",
            )
        else:
            raise EnglishError(
                message, line, 0, max(1, len(line.text.strip())),
                hint="Give every control a label, every non-decorative picture a caption, and keep headings in order.",
                stage="compile", teach="accessibility",
            )

    for finding in structural:
        report(finding.message, lines_by_number.get(finding.line))
    active = compiler.web_active_palette
    palette = compiler.web_palettes.get(active) if active else None
    for rule, line in compiler.web_a11y_rules.items():
        if rule in {"field_label", "picture_alt"} or not rule.startswith("contrast_"):
            continue
        if palette is None:
            message = "WCAG contrast needs an active palette. Use a palette before stating this requirement."
            failures = [message]
        else:
            level = rule.removeprefix("contrast_").upper()
            findings = _accessibility.check_contrast(compiler.web_looks, palette, level)
            for finding in findings:
                if finding.empirical and not linting:
                    continue
                report(finding.message, line)
            continue
        for message in failures:
            report(message, line)


def uses_page(compiler):
    return "page" in compiler.libraries


def unnamed_markup_ahead(compiler, s):
    if not uses_page(compiler) or not compiler.inside_stack or compiler.comp_stack or not s.at_word("a", "an"):
        return False
    offset = 3 if _level_ahead(s) else 1
    match = compiler.match_noun(s, offset=offset, singular_only=True)
    kinds = ("heading",) if offset == 3 else (
        "link", "heading", "paragraph", "note", "prose", "badge", "divider", "picture", "quote", "button")
    if match is None or not any(compiler.is_subkind(match[2], kind) for kind in kinds):
        return False
    following = s.peek(offset + match[1])
    return not following.is_word("has", "is", "can", "also", "starts", "always", "never")


def _level_ahead(s, offset=1):
    return s.peek(offset).is_word("level") and s.peek(offset + 1).kind == "NUMBER"


def compile_unnamed_markup(compiler, s):
    from ..compiler import Sentence

    article = s.next()
    level = [s.next(), s.next()] if _level_ahead(s, 0) else None
    match = compiler.match_noun(s, singular_only=True)
    kind_name, count, kind_key, _ = match
    kind_tokens = [s.next() for _ in range(count)]
    values = [("level", *level)] if level else []

    def take_text(expected, property_name):
        marker = s.peek()
        s.expect_word(expected, teach="sentence_form")
        value = s.peek()
        if value.kind != "STRING":
            s.fail(f'After "{expected}" comes quoted text for the {property_name}.', value,
                   hint=f'Write {expected} "...".', teach="sentence_form")
        s.next()
        values.append((property_name, marker, value))

    if compiler.is_subkind(kind_key, "link"):
        take_text("to", "target")
        take_text("saying", "wording")
    elif compiler.is_subkind(kind_key, "picture"):
        take_text("from", "source")
        take_text("captioned", "caption")
    elif compiler.is_subkind(kind_key, "button"):
        take_text("labeled", "label")
    elif not compiler.is_subkind(kind_key, "divider"):
        take_text("saying", "wording")

    remainder = list(s.toks[s.i:])
    synthetic = lambda text, col: Token("WORD", text, col)
    tokens = [synthetic("There", article.col), synthetic("is", article.col),
              synthetic("a", article.col), synthetic("new", article.col)] + kind_tokens
    for index, (property_name, marker, value) in enumerate(values):
        if index:
            tokens.append(synthetic("and", marker.col))
        tokens.extend((synthetic("whose", marker.col), synthetic(property_name, marker.col),
                       synthetic("is", marker.col), value))
    tokens.extend(remainder)
    if not remainder:
        tokens.append(Token("END", "", len(s.line.text)))
    return compiler.create_new(Sentence(s.line, tokens))


def _need_page(compiler, s):
    if not uses_page(compiler):
        s.fail(
            'This sentence needs the page library.',
            hint='Add "Use the page library." near the top of the file.',
            teach="library",
        )


def _read_multi_word_name(s, stop_words, what):
    words = []
    start = s.peek()
    while not s.at_end() and s.peek().kind == "WORD" and s.peek().low not in stop_words:
        words.append(s.next().text)
    if not words:
        s.fail(f"Expected {what} here.", start, teach="names")
    return " ".join(words)


def _unquote(tok):
    return tok.text[1:-1].replace('""', '"')


def _read_number_literal(s, allow_negative=False, what="a number"):
    neg = False
    if s.eat_punct("-"):
        if not allow_negative:
            s.fail(f"{what.capitalize()} cannot be negative.", teach="sentence_form")
        neg = True
    tok = s.peek()
    if tok.kind != "NUMBER":
        s.fail(f"Expected {what} here.", tok, teach="sentence_form")
    s.next()
    val = Fraction(tok.text.replace(",", ""))
    return -val if neg else val


def _read_percent_literal(s, what="a percentage"):
    tok = s.peek()
    if tok.kind != "PERCENT":
        s.fail(f"Expected {what} here.", tok, teach="sentence_form")
    s.next()
    val = Fraction(tok.text[:-1].replace(",", ""))
    if val < 0 or val > 100:
        s.fail(f"{what.capitalize()} must be from 0% to 100%.", tok, teach="sentence_form")
    return val


def _eat_unit_pixels(s):
    if s.eat_word("pixels") or s.eat_word("pixel"):
        return
    s.fail('Expected "pixels" or "pixel" here.', teach="sentence_form")


def _eat_unit_seconds(s):
    if s.eat_word("seconds") or s.eat_word("second"):
        return
    s.fail('Expected "seconds" or "second" here.', teach="sentence_form")


def _all_palette_tokens(compiler):
    tokens = set()
    for pal in compiler.web_palettes.values():
        tokens.update(pal["light"].keys())
        tokens.update(pal["dark"].keys())
    return tokens


def _parse_color_spec(compiler, s, stop_words=frozenset()):
    tok = s.peek()
    if tok.kind == "STRING":
        s.next()
        raw = _unquote(tok)
        hex_val = web_style.validate_hex(raw)
        if not hex_val:
            s.fail(
                f'"{raw}" is not a valid hex color.',
                tok,
                hint='Write a hex color in quotes, such as "#2563eb" or "#fff".',
                teach="sentence_form",
            )
        base = {"kind": "hex", "value": hex_val}
    elif tok.kind == "WORD":
        words = []
        first_tok = tok
        while not s.at_end() and s.peek().kind == "WORD":
            w = s.peek().low
            if w in stop_words or w in ("darkened", "lightened", "at"):
                break
            words.append(s.next().text)
        name = " ".join(words).lower()
        if name in web_style.SAFE_COLORS:
            base = {"kind": "builtin", "value": name}
        else:
            known = _all_palette_tokens(compiler)
            if name not in known:
                hint = (
                    "Colors in your palettes: " + ", ".join(sorted(known)) + "."
                    if known
                    else 'Define a palette first with "A palette called ... has:", or write a quoted hex color like "#2563eb".'
                )
                s.fail(f'I don\'t know the color "{name}".', first_tok, hint=hint, teach="unknown")
            base = {"kind": "token", "value": name}
    else:
        s.fail(
            "Expected a color name or quoted hex color here.",
            tok,
            hint='For example: accent, white, or "#2563eb".',
            teach="sentence_form",
        )
    if s.eat_word("darkened"):
        s.expect_word("by", teach="sentence_form")
        pct = _read_percent_literal(s, "a percentage")
        return {"kind": "mod", "base": base, "op": "darkened", "percent": pct}
    if s.eat_word("lightened"):
        s.expect_word("by", teach="sentence_form")
        pct = _read_percent_literal(s, "a percentage")
        return {"kind": "mod", "base": base, "op": "lightened", "percent": pct}
    if s.eat_word("at"):
        pct = _read_percent_literal(s, "an opacity percentage")
        s.expect_word("opacity", teach="sentence_form")
        return {"kind": "mod", "base": base, "op": "opacity", "percent": pct}
    return base


def _parse_gap_clause(s):
    if s.eat_word("with"):
        s.eat_word("a")
        s.expect_word("gap", teach="sentence_form")
        s.expect_word("of", teach="sentence_form")
        gap = _read_number_literal(s, allow_negative=False, what="a gap")
        _eat_unit_pixels(s)
        return f"{web_style.fmt_num(gap)}px"
    return None


def _parse_border_value(compiler, s):
    if s.eat_word("none"):
        return "none"
    if s.peek().low in ("double", "dotted", "dashed"):
        style = s.next().low
        width = Fraction(3) if style == "double" else Fraction(1)
        s.expect_word("in", teach="sentence_form")
        col = _parse_color_spec(compiler, s)
        return ("border", width, style, col)
    w = _read_number_literal(s, allow_negative=False, what="a border width")
    _eat_unit_pixels(s)
    style = "solid"
    if s.peek().low in BORDER_STYLES:
        style = s.next().low
    s.expect_word("in", teach="sentence_form")
    col = _parse_color_spec(compiler, s)
    return ("border", w, style, col)


def _parse_static_style_rule(compiler, s):
    if s.at_words("color", "is"):
        s.fail(
            'Write "Text color is ..." instead of "Color is ...".',
            s.peek(),
            hint='For example: "Text color is ink." or "Background is panel."',
            teach="sentence_form",
        )

    if s.at_words("font", "size", "is"):
        s.fail(
            'Write "Text size is ..." instead of "Font size is ...".',
            s.peek(),
            hint='For example: "Text size is 18 pixels."',
            teach="sentence_form",
        )

    if s.eat_word("row"):
        props = [("display", "flex"), ("flex-direction", "row")]
        gap = _parse_gap_clause(s)
        if gap is not None:
            props.append(("gap", gap))
        compiler.end(s)
        return props

    if s.eat_word("stack"):
        props = [("display", "flex"), ("flex-direction", "column")]
        gap = _parse_gap_clause(s)
        if gap is not None:
            props.append(("gap", gap))
        compiler.end(s)
        return props

    if s.eat_word("grid"):
        s.expect_word("of", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a grid count or width")
        if s.eat_word("columns") or s.eat_word("column"):
            cols = int(num)
            if num.denominator != 1 or cols < 1:
                s.fail("A grid needs at least 1 whole column.", teach="sentence_form")
            tpl = f"repeat({cols}, minmax(0, 1fr))"
        else:
            _eat_unit_pixels(s)
            s.expect_word("and", teach="sentence_form")
            s.expect_word("the", teach="sentence_form")
            s.expect_word("rest", teach="sentence_form")
            tpl = f"{web_style.fmt_num(num)}px minmax(0, 1fr)"
        props = [("display", "grid"), ("grid-template-columns", tpl)]
        gap = _parse_gap_clause(s)
        if gap is not None:
            props.append(("gap", gap))
        compiler.end(s)
        return props

    if s.eat_word("columns"):
        s.expect_word("of", teach="sentence_form")
        tracks = []
        while True:
            if s.at_words("the", "rest"):
                s.next()
                s.next()
                tracks.append("minmax(0, 1fr)")
            else:
                num = _read_number_literal(s, allow_negative=False, what="a column width")
                _eat_unit_pixels(s)
                tracks.append(f"{web_style.fmt_num(num)}px")
            if s.eat_punct(","):
                s.eat_word("and")
                continue
            if s.eat_word("and"):
                continue
            break
        if not tracks:
            s.fail('List at least one column, such as "Columns of 240 pixels and the rest."', teach="sentence_form")
        props = [("display", "grid"), ("grid-template-columns", " ".join(tracks))]
        gap = _parse_gap_clause(s)
        if gap is not None:
            props.append(("gap", gap))
        compiler.end(s)
        return props

    if s.eat_word("auto"):
        s.expect_word("grid", teach="sentence_form")
        s.expect_word("of", teach="sentence_form")
        s.expect_word("at", teach="sentence_form")
        s.expect_word("least", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a minimum column width")
        _eat_unit_pixels(s)
        props = [("display", "grid"), ("grid-template-columns", f"repeat(auto-fit, minmax({web_style.fmt_num(num)}px, 1fr))")]
        gap = _parse_gap_clause(s)
        if gap is not None:
            props.append(("gap", gap))
        compiler.end(s)
        return props

    if s.eat_word("gap"):
        s.expect_word("is", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a gap")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("gap", f"{web_style.fmt_num(num)}px")]

    if s.eat_word("spanning"):
        if s.eat_word("all"):
            s.expect_word("columns", teach="sentence_form")
            compiler.end(s)
            return [("grid-column", "1 / -1")]
        num = _read_number_literal(s, allow_negative=False, what="a column count")
        if num.denominator != 1 or int(num) < 1:
            s.fail("Spanning needs a whole number of at least 1 column.", teach="sentence_form")
        if not (s.eat_word("columns") or s.eat_word("column")):
            s.fail('Expected "columns" or "column" here.', teach="sentence_form")
        compiler.end(s)
        return [("grid-column", f"span {int(num)}")]

    if s.eat_word("items"):
        if s.eat_word("aligned"):
            if s.eat_word("to"):
                s.eat_word("the")
                word = s.next().low
            elif s.eat_word("at"):
                s.eat_word("the")
                word = s.next().low
            else:
                word = s.next().low
            if word not in ALIGN_MAP:
                s.fail('Expected "center", "start", "end" or "stretched".', teach="sentence_form")
            compiler.end(s)
            return [("align-items", ALIGN_MAP[word])]
        if s.eat_word("spaced"):
            word = s.next().low
            if word == "at":
                s.eat_word("the")
                word = s.next().low
            if word not in JUSTIFY_MAP:
                s.fail('Expected "apart", "centered", "at the start" or "at the end".', teach="sentence_form")
            compiler.end(s)
            return [("justify-content", JUSTIFY_MAP[word])]
        s.fail('After "Items" comes "aligned" or "spaced".', teach="sentence_form")

    if s.at_words("align", "self"):
        s.next()
        s.next()
        if s.eat_word("to"):
            s.eat_word("the")
        word = s.next().low
        if word not in ALIGN_MAP:
            s.fail('Expected "start", "center", "end" or "stretched".', teach="sentence_form")
        compiler.end(s)
        return [("align-self", ALIGN_MAP[word])]

    if s.at_words("centered", "block"):
        s.next()
        s.next()
        compiler.end(s)
        return [("margin-left", "auto"), ("margin-right", "auto")]

    if s.eat_word("wrapped"):
        compiler.end(s)
        return [("flex-wrap", "wrap")]

    if s.eat_word("growing"):
        compiler.end(s)
        return [("flex", "1 1 0%"), GROWING_WIDTH]

    if s.eat_word("fixed"):
        if s.eat_word("size"):
            compiler.end(s)
            return [("flex", "0 0 auto")]
        if s.eat_word("covering"):
            s.expect_word("the", teach="sentence_form")
            s.expect_word("screen", teach="sentence_form")
            compiler.end(s)
            return [("position", "fixed"), ("inset", "0")]
        s.expect_word("at", teach="sentence_form")
        s.expect_word("the", teach="sentence_form")
        props = [("position", "fixed")]
        placed = False
        if s.eat_word("top"):
            props.append(("top", "16px"))
            placed = True
        elif s.eat_word("bottom"):
            props.append(("bottom", "16px"))
            placed = True
        if s.eat_word("left"):
            props.append(("left", "16px"))
            placed = True
        elif s.eat_word("right"):
            props.append(("right", "16px"))
            placed = True
        if not placed:
            s.fail('Expected a corner or edge, such as "top right" or "bottom right".', teach="sentence_form")
        compiler.end(s)
        return props

    if s.eat_word("pushed"):
        s.expect_word("to", teach="sentence_form")
        s.expect_word("the", teach="sentence_form")
        if s.eat_word("right"):
            compiler.end(s)
            return [("margin-left", "auto")]
        if s.eat_word("left"):
            compiler.end(s)
            return [("margin-right", "auto")]
        s.fail('Expected "right" or "left".', teach="sentence_form")

    if s.eat_word("sticky"):
        if s.peek().kind == "NUMBER":
            px = _read_number_literal(s, allow_negative=False, what="a top offset")
            _eat_unit_pixels(s)
            s.expect_word("from", teach="sentence_form")
            s.expect_word("the", teach="sentence_form")
            s.expect_word("top", teach="sentence_form")
            compiler.end(s)
            return [("position", "sticky"), ("top", f"{web_style.fmt_num(px)}px"), ("align-self", "flex-start")]
        s.expect_word("at", teach="sentence_form")
        s.expect_word("the", teach="sentence_form")
        if s.eat_word("top"):
            compiler.end(s)
            return [("position", "sticky"), ("top", "0")]
        if s.eat_word("bottom"):
            compiler.end(s)
            return [("position", "sticky"), ("bottom", "0")]
        s.fail('Expected "top", "bottom", or "<n> pixels from the top".', teach="sentence_form")

    if s.eat_word("layer"):
        s.expect_word("is", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=True, what="a layer number")
        if num.denominator != 1:
            s.fail("A layer must be a whole number.", teach="sentence_form")
        compiler.end(s)
        return [("z-index", str(int(num)))]

    if s.eat_word("hidden"):
        compiler.end(s)
        return [("display", "none")]

    if s.eat_word("shown"):
        compiler.end(s)
        return [("display", "flex")]

    if s.eat_word("full"):
        if s.eat_word("width"):
            compiler.end(s)
            return [("width", "100%")]
        if s.eat_word("height"):
            compiler.end(s)
            return [("height", "100%")]
        if s.at_words("screen", "height"):
            s.next()
            s.next()
            compiler.end(s)
            return [("min-height", "100dvh")]
        s.fail('After "Full" comes "width", "height" or "screen height".', teach="sentence_form")

    if s.eat_word("width"):
        s.expect_word("is", teach="sentence_form")
        if s.at_words("at", "most"):
            s.next()
            s.next()
            num = _read_number_literal(s, allow_negative=False, what="a width")
            _eat_unit_pixels(s)
            props = [("max-width", f"{web_style.fmt_num(num)}px"), ("width", "100%")]
            if s.eat_punct(","):
                s.expect_word("centered", teach="sentence_form")
                props.extend([("margin-left", "auto"), ("margin-right", "auto")])
            compiler.end(s)
            return props
        if s.at_words("at", "least"):
            s.next()
            s.next()
            num = _read_number_literal(s, allow_negative=False, what="a width")
            _eat_unit_pixels(s)
            compiler.end(s)
            return [("min-width", f"{web_style.fmt_num(num)}px")]
        if s.peek().kind == "PERCENT":
            pct = _read_percent_literal(s, "a width percentage")
            compiler.end(s)
            return [("width", f"{web_style.fmt_num(pct)}%")]
        num = _read_number_literal(s, allow_negative=False, what="a width")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("width", f"{web_style.fmt_num(num)}px")]

    if s.eat_word("height"):
        s.expect_word("is", teach="sentence_form")
        if s.at_words("at", "least"):
            s.next()
            s.next()
            num = _read_number_literal(s, allow_negative=False, what="a height")
            _eat_unit_pixels(s)
            compiler.end(s)
            return [("min-height", f"{web_style.fmt_num(num)}px")]
        if s.at_words("at", "most"):
            s.next()
            s.next()
            num = _read_number_literal(s, allow_negative=False, what="a height")
            _eat_unit_pixels(s)
            compiler.end(s)
            return [("max-height", f"{web_style.fmt_num(num)}px")]
        if s.peek().kind == "PERCENT":
            pct = _read_percent_literal(s, "a height percentage")
            compiler.end(s)
            return [("height", f"{web_style.fmt_num(pct)}%")]
        num = _read_number_literal(s, allow_negative=False, what="a height")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("height", f"{web_style.fmt_num(num)}px")]

    if s.eat_word("scrollable"):
        props = [("overflow-y", "auto"), ("min-height", "0")]
        if s.at_words("up", "to"):
            s.next()
            s.next()
            num = _read_number_literal(s, allow_negative=False, what="a height")
            _eat_unit_pixels(s)
            props.append(("max-height", f"{web_style.fmt_num(num)}px"))
        compiler.end(s)
        return props

    if s.at_words("scroll", "horizontally"):
        s.next()
        s.next()
        compiler.end(s)
        return [("overflow-x", "auto")]

    if s.eat_word("clipped"):
        compiler.end(s)
        return [("overflow", "hidden")]

    if s.eat_word("single"):
        s.expect_word("line", teach="sentence_form")
        compiler.end(s)
        return [("white-space", "nowrap"), ("overflow", "hidden"), ("text-overflow", "ellipsis")]

    if s.eat_word("preformatted"):
        compiler.end(s)
        return [("white-space", "pre-wrap"), ("word-break", "break-word")]

    if s.eat_word("cover"):
        compiler.end(s)
        return [("object-fit", "cover")]

    if s.eat_word("contain"):
        compiler.end(s)
        return [("object-fit", "contain")]

    if s.eat_word("square"):
        compiler.end(s)
        return [("aspect-ratio", "1 / 1")]

    if s.at_words("aspect", "ratio"):
        s.next()
        s.next()
        s.expect_word("is", teach="sentence_form")
        w = _read_number_literal(s, allow_negative=False, what="a width ratio")
        s.expect_word("by", teach="sentence_form")
        h = _read_number_literal(s, allow_negative=False, what="a height ratio")
        compiler.end(s)
        return [("aspect-ratio", f"{web_style.fmt_num(w)} / {web_style.fmt_num(h)}")]

    if s.eat_word("padding"):
        s.expect_word("is", teach="sentence_form")
        first = _read_number_literal(s, allow_negative=False, what="a padding")
        _eat_unit_pixels(s)
        if s.eat_word("vertically"):
            if s.eat_word("and"):
                second = _read_number_literal(s, allow_negative=False, what="a horizontal padding")
                _eat_unit_pixels(s)
                s.expect_word("horizontally", teach="sentence_form")
                compiler.end(s)
                return [("padding", f"{web_style.fmt_num(first)}px {web_style.fmt_num(second)}px")]
            compiler.end(s)
            return [("padding-top", f"{web_style.fmt_num(first)}px"), ("padding-bottom", f"{web_style.fmt_num(first)}px")]
        if s.eat_word("horizontally"):
            compiler.end(s)
            return [("padding-left", f"{web_style.fmt_num(first)}px"), ("padding-right", f"{web_style.fmt_num(first)}px")]
        compiler.end(s)
        return [("padding", f"{web_style.fmt_num(first)}px")]

    if s.eat_word("margin"):
        s.expect_word("is", teach="sentence_form")
        first = _read_number_literal(s, allow_negative=True, what="a margin")
        _eat_unit_pixels(s)
        if s.eat_word("vertically"):
            if s.eat_word("and"):
                second = _read_number_literal(s, allow_negative=True, what="a horizontal margin")
                _eat_unit_pixels(s)
                s.expect_word("horizontally", teach="sentence_form")
                compiler.end(s)
                return [("margin", f"{web_style.fmt_num(first)}px {web_style.fmt_num(second)}px")]
            compiler.end(s)
            return [("margin-top", f"{web_style.fmt_num(first)}px"), ("margin-bottom", f"{web_style.fmt_num(first)}px")]
        if s.eat_word("horizontally"):
            compiler.end(s)
            return [("margin-left", f"{web_style.fmt_num(first)}px"), ("margin-right", f"{web_style.fmt_num(first)}px")]
        compiler.end(s)
        return [("margin", f"{web_style.fmt_num(first)}px")]

    if s.peek().low in ("top", "bottom", "left", "right") and s.peek(1).low in ("padding", "margin", "border"):
        side = s.next().low
        what = s.next().low
        s.expect_word("is", teach="sentence_form")
        if what == "border":
            bval = _parse_border_value(compiler, s)
            compiler.end(s)
            return [(f"border-{side}", bval)]
        num = _read_number_literal(s, allow_negative=(what == "margin"), what=f"a {side} {what}")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [(f"{what}-{side}", f"{web_style.fmt_num(num)}px")]

    if s.eat_word("background"):
        s.expect_word("is", teach="sentence_form")
        col = _parse_color_spec(compiler, s)
        compiler.end(s)
        return [("background-color", col)]

    if s.eat_word("border"):
        s.expect_word("is", teach="sentence_form")
        bval = _parse_border_value(compiler, s)
        compiler.end(s)
        return [("border", bval)]

    if s.eat_word("outline"):
        s.expect_word("is", teach="sentence_form")
        if s.eat_word("none"):
            compiler.end(s)
            return [("outline", "none")]
        w = _read_number_literal(s, allow_negative=False, what="an outline width")
        _eat_unit_pixels(s)
        s.expect_word("in", teach="sentence_form")
        col = _parse_color_spec(compiler, s)
        props = [("outline", ("outline", w, col))]
        if s.eat_punct(","):
            s.expect_word("offset", teach="sentence_form")
            s.expect_word("by", teach="sentence_form")
            off = _read_number_literal(s, allow_negative=True, what="an outline offset")
            _eat_unit_pixels(s)
            props.append(("outline-offset", f"{web_style.fmt_num(off)}px"))
        compiler.end(s)
        return props

    if s.at_words("rounded", "corners"):
        s.next()
        s.next()
        if not (s.eat_word("are") or s.eat_word("is")):
            s.fail('Expected "are" here, as in "Rounded corners are 8 pixels."', teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a corner radius")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("border-radius", f"{web_style.fmt_num(num)}px")]

    if s.at_words("pill", "shaped"):
        s.next()
        s.next()
        compiler.end(s)
        return [("border-radius", "999px")]

    if s.eat_word("shadow"):
        s.expect_word("is", teach="sentence_form")
        if s.eat_word("crisp"):
            off = Fraction(4)
            if s.eat_word("of"):
                off = _read_number_literal(s, allow_negative=False, what="a shadow offset")
                _eat_unit_pixels(s)
            s.expect_word("in", teach="sentence_form")
            col = _parse_color_spec(compiler, s)
            compiler.end(s)
            return [("box-shadow", ("crisp-shadow", off, col))]
        word = s.next().low
        if word not in web_style.SHADOWS:
            s.fail('Shadow can be "none", "soft", "raised", "deep" or "crisp in <color>".', teach="sentence_form")
        compiler.end(s)
        return [("box-shadow", web_style.SHADOWS[word])]

    if s.eat_word("opacity"):
        s.expect_word("is", teach="sentence_form")
        pct = _read_percent_literal(s, "an opacity percentage")
        compiler.end(s)
        return [("opacity", web_style.fmt_num(pct / 100))]

    if s.eat_word("font"):
        s.expect_word("is", teach="sentence_form")
        fname = _read_multi_word_name(s, frozenset(), "a font name")
        key = fname.lower()
        if key not in compiler.web_fonts:
            known = ", ".join(compiler.web_fonts.keys()) or "none yet"
            s.fail(f'I don\'t know the font "{fname}".', hint=f"Fonts defined so far: {known}.", teach="unknown")
        compiler.end(s)
        return [("font-family", f"var({web_style.font_var(key)})")]

    if s.at_words("fluid", "text", "size"):
        s.next()
        s.next()
        s.next()
        s.expect_word("from", teach="sentence_form")
        lo = _read_number_literal(s, allow_negative=False, what="a minimum text size")
        s.expect_word("to", teach="sentence_form")
        hi = _read_number_literal(s, allow_negative=False, what="a maximum text size")
        _eat_unit_pixels(s)
        if lo > hi:
            s.fail("The minimum text size must be at most the maximum text size.", teach="sentence_form")
        compiler.end(s)
        slope = (hi - lo) * Fraction(100, 840)
        intercept = lo - slope * Fraction(360, 100)
        if intercept >= 0:
            pref = f"{web_style.fmt_num(intercept)}px + {web_style.fmt_num(slope)}vw"
        else:
            pref = f"{web_style.fmt_num(slope)}vw - {web_style.fmt_num(-intercept)}px"
        return [("font-size", f"clamp({web_style.fmt_num(lo)}px, {pref}, {web_style.fmt_num(hi)}px)")]

    if s.at_words("drop", "cap"):
        s.next()
        s.next()
        s.expect_word("in", teach="sentence_form")
        col = _parse_color_spec(compiler, s)
        compiler.end(s)
        return [("\0drop-cap", ("drop-cap", col))]

    if s.at_words("vellum", "grain"):
        s.next()
        s.next()
        compiler.end(s)
        return [("\0vellum", "on")]

    if s.eat_word("text"):
        if s.eat_word("color"):
            s.expect_word("is", teach="sentence_form")
            col = _parse_color_spec(compiler, s)
            compiler.end(s)
            return [("color", col)]
        if s.eat_word("size"):
            s.expect_word("is", teach="sentence_form")
            num = _read_number_literal(s, allow_negative=False, what="a text size")
            _eat_unit_pixels(s)
            compiler.end(s)
            return [("font-size", f"{web_style.fmt_num(num)}px")]
        if s.eat_word("aligned"):
            s.expect_word("to", teach="sentence_form")
            s.eat_word("the")
            word = s.next().low
            if word not in ("left", "center", "right"):
                s.fail('Expected "left", "center" or "right".', teach="sentence_form")
            compiler.end(s)
            return [("text-align", word)]
        s.fail('After "Text" comes "color", "size" or "aligned".', teach="sentence_form")

    if s.at_words("line", "height"):
        s.next()
        s.next()
        s.expect_word("is", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a line height")
        compiler.end(s)
        return [("line-height", web_style.fmt_num(num))]

    if s.at_words("letter", "spacing"):
        s.next()
        s.next()
        s.expect_word("is", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=True, what="a letter spacing")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("letter-spacing", f"{web_style.fmt_num(num)}px")]

    if s.at_words("indent", "is"):
        s.next()
        s.next()
        num = _read_number_literal(s, allow_negative=False, what="an indent")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("text-indent", f"{web_style.fmt_num(num)}px")]

    if s.at_words("underline", "offset", "is"):
        s.next()
        s.next()
        s.next()
        num = _read_number_literal(s, allow_negative=False, what="an underline offset")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("text-underline-offset", f"{web_style.fmt_num(num)}px")]

    if s.at_words("bold", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-weight", "700")]

    if s.at_words("medium", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-weight", "500")]

    if s.at_words("normal", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-weight", "400"), ("font-style", "normal")]

    if s.at_words("italic", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-style", "italic")]

    if s.at_words("uppercase", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("text-transform", "uppercase")]

    if s.at_words("lowercase", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("text-transform", "lowercase")]

    if s.at_words("small", "caps"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-variant-caps", "small-caps")]

    if s.at_words("underlined", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("text-decoration", "underline")]

    if s.at_words("no", "underline"):
        s.next()
        s.next()
        compiler.end(s)
        return [("text-decoration", "none")]

    if s.at_words("struck", "through"):
        s.next()
        s.next()
        compiler.end(s)
        return [("text-decoration", "line-through")]

    if s.at_words("oldstyle", "numbers"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-variant-numeric", "oldstyle-nums")]

    if s.at_words("tabular", "numbers"):
        s.next()
        s.next()
        compiler.end(s)
        return [("font-variant-numeric", "tabular-nums")]

    if s.at_words("balanced", "text"):
        s.next()
        s.next()
        compiler.end(s)
        return [("text-wrap", "balance")]

    if s.at_words("not", "selectable"):
        s.next()
        s.next()
        compiler.end(s)
        return [("user-select", "none")]

    if s.at_words("pointer", "cursor"):
        s.next()
        s.next()
        compiler.end(s)
        return [("cursor", "pointer")]

    if s.at_words("default", "cursor"):
        s.next()
        s.next()
        compiler.end(s)
        return [("cursor", "default")]

    if s.eat_word("lifted"):
        s.expect_word("by", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=True, what="a lift distance")
        _eat_unit_pixels(s)
        compiler.end(s)
        return [("transform", f"translateY({web_style.fmt_num(-num)}px)")]

    if s.eat_word("scaled"):
        s.expect_word("to", teach="sentence_form")
        pct = _read_percent_literal(s, "a scale percentage")
        compiler.end(s)
        return [("transform", f"scale({web_style.fmt_num(pct / 100)})")]

    if s.at_words("smooth", "transition"):
        s.next()
        s.next()
        s.expect_word("over", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a duration")
        _eat_unit_seconds(s)
        compiler.end(s)
        return [("transition", f"all {web_style.fmt_num(num)}s ease")]

    if s.at_words("fade", "in"):
        s.next()
        s.next()
        s.expect_word("over", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a duration")
        _eat_unit_seconds(s)
        compiler.end(s)
        return [("animation", f"es-fade-in {web_style.fmt_num(num)}s ease both")]

    if s.at_words("slide", "up"):
        s.next()
        s.next()
        s.expect_word("over", teach="sentence_form")
        num = _read_number_literal(s, allow_negative=False, what="a duration")
        _eat_unit_seconds(s)
        compiler.end(s)
        return [("animation", f"es-slide-up {web_style.fmt_num(num)}s ease both")]

    s.fail(
        f'I don\'t recognize the style rule "{s.line.text.strip()}".',
        s.peek(),
        hint='Try rules such as "Background is panel.", "Padding is 16 pixels.", "Row with a gap of 12 pixels." or "Rounded corners are 8 pixels."',
        teach="sentence_form",
    )


def _merge_unique_props(target, additions, line):
    widths = [pair for pair in [*target, *additions] if pair[0] == "min-width"]
    if len(widths) > 1:
        target[:] = [pair for pair in target if pair != GROWING_WIDTH]
        additions = [pair for pair in additions if pair != GROWING_WIDTH]
    seen = {p for p, _ in target}
    for prop, val in additions:
        if prop in seen:
            raise EnglishError(
                f'This look sets "{prop}" more than once in the same block.',
                line,
                0,
                len(line.text.strip()),
                hint="Keep one sentence per style property in a block.",
                teach="sentence_form",
            )
        seen.add(prop)
        target.append((prop, val))


def _substream(s, line):
    return type(s)(line)


def _parse_palette_entries(compiler, s, lines, target):
    for child in lines:
        if child.terminator != ".":
            raise EnglishError(
                'Each color line inside a palette ends with a period, such as "Surface is "#ffffff".".',
                child, 0, len(child.text.strip()), teach="period",
            )
        cs = _substream(s, child)
        tok_name = _read_multi_word_name(cs, frozenset({"is"}), "a palette color name").lower()
        cs.expect_word("is", teach="sentence_form")
        val_tok = cs.peek()
        if val_tok.kind != "STRING":
            cs.fail('Write the hex color in double quotes, such as "#2563eb".', val_tok, teach="sentence_form")
        cs.next()
        raw = _unquote(val_tok)
        hex_val = web_style.validate_hex(raw)
        if not hex_val:
            cs.fail(f'"{raw}" is not a valid hex color.', val_tok, hint='For example: "#f5eedc" or "#111".', teach="sentence_form")
        compiler.end(cs)
        if tok_name in target:
            raise EnglishError(f'The color "{tok_name}" is already defined in this block.', child, 0, len(child.text.strip()), teach="taken")
        target[tok_name] = hex_val


def define_palette(compiler, s):
    _need_page(compiler, s)
    s.next()
    s.expect_word("palette", teach="sentence_form")
    s.expect_word("called", teach="sentence_form")
    name = _read_multi_word_name(s, frozenset({"has"}), "a palette name")
    s.expect_word("has", teach="sentence_form")
    compiler.end(s)
    key = name.lower()
    if key in compiler.web_palettes:
        s.fail(f'A palette called "{name}" is already defined.', teach="taken")
    light_tokens = {}
    dark_tokens = {}
    for child in s.line.children:
        cs = _substream(s, child)
        if cs.at_words("in", "dark", "mode"):
            if child.terminator != ":":
                raise EnglishError('"In dark mode:" opens a block and ends with a colon.', child, 0, len(child.text.strip()), teach="colon")
            _parse_palette_entries(compiler, s, child.children, dark_tokens)
        else:
            _parse_palette_entries(compiler, s, [child], light_tokens)
    if not light_tokens:
        s.fail(f'The palette "{name}" needs at least one color.', teach="empty_block")
    compiler.web_palettes[key] = {"name": name, "light": light_tokens, "dark": dark_tokens}

    def step(env):
        page_lib.register_palette(env.world, key, light_tokens, dark_tokens)
    step.sym = SNoop()
    return step


def define_font(compiler, s):
    _need_page(compiler, s)
    s.next()
    s.expect_word("font", teach="sentence_form")
    s.expect_word("called", teach="sentence_form")
    name = _read_multi_word_name(s, frozenset({"uses"}), "a font name")
    s.expect_word("uses", teach="sentence_form")
    key = name.lower()
    if key in compiler.web_fonts:
        s.fail(f'A font called "{name}" is already defined.', teach="taken")
    families = []
    generic = None
    while not s.at_end():
        tok = s.peek()
        if tok.kind == "STRING":
            s.next()
            raw = _unquote(tok)
            safe = web_style.validate_font_family(raw)
            if not safe:
                s.fail(f'"{raw}" is not a valid font family name.', tok, hint="Use letters, digits, spaces, hyphens or underscores.", teach="sentence_form")
            families.append(safe)
        elif tok.kind == "WORD":
            if s.at_words("sans", "serif"):
                s.next()
                s.next()
                generic = "sans serif"
            elif tok.low in web_style.GENERIC_FONTS:
                generic = s.next().low
            else:
                s.fail(f'Unknown fallback font "{tok.text}".', tok, hint='Use a quoted font name or one of: serif, sans serif, monospace, system.', teach="sentence_form")
        else:
            s.fail("Expected a font name here.", tok, teach="sentence_form")
        if s.eat_punct(","):
            s.eat_word("or")
            continue
        if s.eat_word("or"):
            continue
        break
    compiler.end(s)
    if not families and not generic:
        s.fail(f'The font "{name}" needs at least one font family.', teach="sentence_form")
    stack = web_style.build_font_stack(families, generic)
    compiler.web_fonts[key] = stack

    def step(env):
        page_lib.register_font(env.world, key, stack)
    step.sym = SNoop()
    return step


def define_look(compiler, s):
    _need_page(compiler, s)
    s.next()
    s.expect_word("look", teach="sentence_form")
    s.expect_word("called", teach="sentence_form")
    name = _read_multi_word_name(s, frozenset({"has"}), "a look name")
    s.expect_word("has", teach="sentence_form")
    compiler.end(s)
    key = name.lower()
    if key in compiler.web_looks:
        s.fail(f'A look called "{name}" is already defined.', teach="taken")
    look_def = {"name": name, "container_name": web_style.container_name(name),
                "base": [], "states": {}, "dark": [], "media": [], "containers": []}
    for child in s.line.children:
        cs = _substream(s, child)
        if child.terminator == ":":
            if cs.at_word("when") and not cs.at_words("when", "its", "box") and not cs.at_words(
                "when", "reduced", "motion"
            ):
                cs.next()
                st = cs.next().low
                if st not in STATE_WORDS:
                    cs.fail(
                        f'Unknown state "{st}".',
                        hint="States are: " + ", ".join(sorted(STATE_WORDS)) + ".",
                        teach="sentence_form",
                    )
                compiler.end(cs)
                bucket = look_def["states"].setdefault(st, [])
                for sub in child.children:
                    if sub.terminator != ".":
                        raise EnglishError("Style rules inside a state block end with a period.", sub, 0, len(sub.text.strip()), teach="period")
                    _merge_unique_props(bucket, _parse_static_style_rule(compiler, _substream(s, sub)), sub)
            elif cs.at_words("in", "dark", "mode"):
                cs.next()
                cs.next()
                cs.next()
                compiler.end(cs)
                for sub in child.children:
                    if sub.terminator != ".":
                        raise EnglishError("Style rules inside In dark mode end with a period.", sub, 0, len(sub.text.strip()), teach="period")
                    _merge_unique_props(look_def["dark"], _parse_static_style_rule(compiler, _substream(s, sub)), sub)
            elif cs.at_words("when", "its", "box"):
                cs.next()
                cs.next()
                cs.next()
                cs.expect_word("is", teach="sentence_form")
                cs.expect_word("under", teach="sentence_form")
                px = _read_number_literal(cs, allow_negative=False, what="a container width")
                _eat_unit_pixels(cs)
                compiler.end(cs)
                bucket = []
                for sub in child.children:
                    if sub.terminator != ".":
                        raise EnglishError("Style rules inside a container query end with a period.", sub, 0,
                                           len(sub.text.strip()), teach="period")
                    _merge_unique_props(bucket, _parse_static_style_rule(compiler, _substream(s, sub)), sub)
                look_def["containers"].append((f"max-width: {web_style.fmt_num(px)}px", bucket))
            elif cs.at_words("when", "reduced", "motion", "is", "preferred"):
                for _ in range(5):
                    cs.next()
                compiler.end(cs)
                bucket = []
                for sub in child.children:
                    if sub.terminator != ".":
                        raise EnglishError("Style rules inside a reduced-motion query end with a period.", sub, 0,
                                           len(sub.text.strip()), teach="period")
                    _merge_unique_props(bucket, _parse_static_style_rule(compiler, _substream(s, sub)), sub)
                look_def["media"].append(("prefers-reduced-motion: reduce", bucket))
            elif cs.eat_word("on"):
                cs.expect_word("a", teach="sentence_form")
                if cs.at_words("narrow", "screen"):
                    cs.next()
                    cs.next()
                    mq = "max-width: 760px"
                elif cs.at_words("wide", "screen"):
                    cs.next()
                    cs.next()
                    mq = "min-width: 1024px"
                elif cs.eat_word("screen"):
                    if cs.eat_word("under"):
                        px = _read_number_literal(cs, allow_negative=False, what="a screen width")
                        _eat_unit_pixels(cs)
                        mq = f"max-width: {web_style.fmt_num(px)}px"
                    elif cs.at_words("at", "least"):
                        cs.next()
                        cs.next()
                        px = _read_number_literal(cs, allow_negative=False, what="a screen width")
                        _eat_unit_pixels(cs)
                        mq = f"min-width: {web_style.fmt_num(px)}px"
                    else:
                        cs.fail('Expected "under <n> pixels" or "at least <n> pixels".', teach="sentence_form")
                else:
                    cs.fail('Expected "narrow screen", "wide screen", or "screen under/at least <n> pixels".', teach="sentence_form")
                compiler.end(cs)
                mbucket = []
                for sub in child.children:
                    if sub.terminator != ".":
                        raise EnglishError("Style rules inside a screen block end with a period.", sub, 0, len(sub.text.strip()), teach="period")
                    _merge_unique_props(mbucket, _parse_static_style_rule(compiler, _substream(s, sub)), sub)
                look_def["media"].append((mq, mbucket))
            else:
                raise EnglishError(
                    f'I don\'t recognise the block "{child.text.strip()}" inside a look.',
                    child, 0, len(child.text.strip()),
                    hint='Use "When hovered:", "In dark mode:", "When its box is under 400 pixels:", '
                         '"When reduced motion is preferred:" or "On a narrow screen:".',
                    teach="sentence_form",
                )
        else:
            _merge_unique_props(look_def["base"], _parse_static_style_rule(compiler, cs), child)
    compiler.web_looks[key] = look_def

    def step(env):
        page_lib.register_look(env.world, key, look_def)
    step.sym = SNoop()
    return step


def _require_look(compiler, s, name):
    key = name.lower()
    if key not in compiler.web_looks:
        known = ", ".join(v["name"] for v in compiler.web_looks.values()) or "none yet"
        s.fail(f'I don\'t know the look "{name}".', hint=f"Looks defined so far: {known}.", teach="unknown")
    return key


def parse_inline_dressed_as(compiler, s, K, values, syms):
    if not uses_page(compiler):
        return False
    if compiler.is_subkind(K.name, "dialog") and s.at_words("opened", "from"):
        s.next()
        s.next()
        if "opener" not in K.fields:
            s.fail("This dialog has no opener field.", teach="props_of")
        value = compiler.whole_value(s, K.fields["opener"])
        compiler.need(s, value)
        if not compiler.fits(value.type, K.fields["opener"]):
            s.fail_span(
                f'A dialog opener must be a button, not {compiler.describe(value.type)}.',
                value.span, teach="fit",
            )
        values["opener"] = value.fn
        syms["opener"] = value.sym
        return True
    if not s.at_words("dressed", "as"):
        return False
    if "look" not in K.fields:
        s.fail(f"{K.word.capitalize()} has no look, so it can't be dressed.", s.peek(), teach="props_of")
    if "look" in values:
        s.fail('"look" is already given earlier in this sentence.', s.peek(), teach="thing_form")
    s.next()
    s.next()
    look_name = _read_multi_word_name(s, frozenset({"and", "whose"}), "a look name")
    look_key = _require_look(compiler, s, look_name)
    values["look"] = lambda env, lk=look_key: lk
    syms["look"] = SConst(look_key, "text")
    return True


def component_slots_ahead(compiler, s):
    return uses_page(compiler) and s.at_words("has", "slots")


def define_component_slots(compiler, s, kind):
    s.expect_word("has")
    s.expect_word("slots")
    if "panel" not in compiler.kinds or not compiler.is_subkind(kind.name, "panel"):
        s.fail("Named slots can only be declared on a kind of panel.", teach="sentence_form")
    direct = tuple(getattr(kind, "component_slots_declared", ()))
    if direct:
        s.fail(f"The {kind.word} already declares named slots.", teach="taken")
    slots = list(getattr(kind, "component_slots", ()))
    inherited_count = len(slots)
    while not s.at_end():
        if not s.eat_punct(","):
            s.eat_word("and")
        token = s.peek()
        if token.kind != "WORD" or token.low in {"and", "here", "has", "slots"}:
            s.fail("Name each slot with one word, separated by commas or 'and'.", token,
                   teach="sentence_form")
        name = s.next().low
        if name in slots:
            s.fail(f'The slot "{name}" is listed more than once.', token, teach="taken")
        slots.append(name)
        if not s.at_end() and not s.peek().is_word("and") and s.peek().text != ",":
            s.fail("Separate named slots with commas or 'and'.", s.peek(), teach="sentence_form")
    if len(slots) == inherited_count:
        s.fail("Declare at least one named slot.", teach="sentence_form")
    compiler.end(s)
    kind.component_slots = tuple(slots)
    kind.component_slots_declared = tuple(slots[inherited_count:])
    return lambda env: None


def component_slot_placement_ahead(compiler, s):
    if not compiler.comp_stack or not s.at_word("place") or s.line.terminator != ".":
        return False
    kind = compiler.comp_stack[-1][0]
    slots = tuple(getattr(kind, "component_slots_declared", getattr(kind, "component_slots", ())))
    if not (s.peek(1).kind == "WORD" and s.peek(1).low in slots and s.peek(2).is_word("here")):
        return False
    tail = 3
    if s.peek(tail).is_punct(","):
        if not s.peek(tail + 1).is_word("dressed") or not s.peek(tail + 2).is_word("as"):
            return False
        tail += 3
        while s.peek(tail).kind == "WORD":
            tail += 1
    return s.peek(tail).kind == "END"


def compile_component_slot_placement(compiler, s):
    start = s.next()
    token = s.next()
    name = token.low
    if id(s.line) not in compiler.component_slot_direct_lines:
        s.fail("Place every slot directly inside its component definition.", start, teach="sentence_form")
    if compiler.component_slot_placements is None:
        s.fail("A slot can only be placed inside its component definition.", start, teach="sentence_form")
    if name in compiler.component_slot_placements:
        s.fail(f'The slot "{name}" is placed more than once.', token, teach="taken")
    s.expect_word("here", teach="sentence_form")
    s.eat_punct(",")
    panel = compiler.kinds["panel"]
    values = _form_validation.FormFields()
    syms = {}
    holder_fn, _holder_kind, _holder_text, _holder_line, holder_sym = compiler.inside_stack[-1]
    values["panel"] = holder_fn
    if holder_sym is not None:
        syms["panel"] = holder_sym
    parse_inline_dressed_as(compiler, s, panel, values, syms)
    compiler.end(s)
    part_slot = f"\0slot:{compiler.uid()}"
    kind_name = compiler.comp_stack[-1][0].name
    make = compiler.maker(panel, set(), values,
                          lambda env, count, owner=kind_name, slot=name: f"{env.get(owner).name}'s {slot}")
    compiler.register_page_creation(s, panel, part_slot, syms, values)
    compiler.component_slot_placements[name] = s.line
    def step(env):
        host = make(env)
        env.vars[part_slot] = host
        owner = env.get(kind_name)
        env.world.component_slots.setdefault(id(owner), {})[name] = host
    step.sym = SOpaque("creating a named component slot container", s.line)
    return compiler.changing(step)


def component_slot_fill_ahead(compiler, s):
    if not compiler.component_slot_fills or not compiler.inside_stack or not s.at_word("inside"):
        return False
    kind_name = compiler.inside_stack[-1][1]
    slots = getattr(compiler.kinds.get(kind_name), "component_slots", ())
    return s.peek(1).kind == "WORD" and s.peek(1).low in slots


def compile_component_slot_fill(compiler, s):
    required, filled, direct_lines = compiler.component_slot_fills[-1]
    start = s.next()
    token = s.next()
    name = token.low
    if id(s.line) not in direct_lines:
        s.fail("Fill each slot directly inside its named component.", start, teach="sentence_form")
    if name in filled:
        s.fail(f'The component slot "{name}" is filled more than once.', token, teach="taken")
    filled.add(name)
    compiler.end(s)
    parent_fn, _parent_kind, parent_text, _parent_line, _parent_sym = compiler.inside_stack[-1]
    temp = f"\0slot-fill:{compiler.uid()}"
    compiler.inside_stack.append((lambda env, key=temp: env.get(key), "panel", f"the {name} slot", s.line,
                                  SVar(temp, f"the {name} slot", "panel")))
    try:
        body_scope = compiler.globals if compiler.inside_top else None
        body = compiler.block(s.line.children, body_scope)
    finally:
        compiler.inside_stack.pop()
    from ..compiler import may_wait
    if may_wait(body):
        s.fail("Slot fillings cannot wait for an outside event.", start, teach="sentence_form")
    def step(env):
        parent = parent_fn(env)
        host = env.world.component_slots.get(id(parent), {}).get(name)
        if host is None:
            raise EnglishError(f'{parent_text} has no placed "{name}" slot.', stage="run", recoverable=True,
                               teach="sentence_form")
        old_present, old = temp in env.vars, env.vars.get(temp)
        env.vars[temp] = host
        env.world._building_component.append(parent)
        try:
            for sub in body:
                sub(env)
        finally:
            env.world._building_component.pop()
            if old_present:
                env.vars[temp] = old
            else:
                env.vars.pop(temp, None)
    step.sym = SSeq((SOpaque("filling a named component slot", s.line),) +
                    tuple(getattr(st, "sym", None) for st in body))
    return compiler.changing(step)


def check_component_slots(compiler):
    for kind in compiler.kinds.values():
        slots = tuple(getattr(kind, "component_slots", ()))
        if not slots:
            continue
        placed = set()
        for ancestor in compiler.ancestors(kind.name):
            parent = compiler.kinds.get(ancestor)
            if parent is not None:
                placed.update(getattr(parent, "component_placed_slots", ()))
        missing = [slot for slot in slots if slot not in placed]
        if missing:
            raise EnglishError(f'The {kind.word} declares a "{missing[0]}" slot, but no component layout places it.',
                               kind.line, teach="sentence_form")
    for instance_slot, (slots, line) in compiler.component_slot_instances.items():
        if instance_slot not in compiler.component_slot_completed:
            raise EnglishError('A component instance needs an "Inside" block that fills its declared slots.', line,
                               teach="sentence_form")


def dialog_opener_ahead(compiler, K, s):
    return uses_page(compiler) and compiler.is_subkind(K.name, "dialog") and s.at_words("opened", "from")


def _require_visual_thing(compiler, s, expr):
    compiler.need(s, expr)
    if expr.type not in compiler.kinds:
        s.fail_span(f"Expected a page element here, not {compiler.describe(expr.type)}.", expr.span, teach="props_of")
    for vk in page_lib.VISUAL_KINDS:
        if compiler.is_subkind(expr.type, vk):
            return
    s.fail_span(f"{expr.text} is not a visual element of the page.", expr.span, teach="props_of")


def _forbid_kept_look(compiler, s, target):
    K = compiler.kinds[target.type]
    kept = K.kept.get("look")
    if kept is None and target.key is not None and target.key[0] == "thing":
        kept = compiler.kept_things.get((target.key[1], "look"))
    if kept is not None:
        s.fail_span(
            f"{target.text}'s look is kept in step by its own sentence (line {kept.number}: "
            f'"{kept.text.strip()}"), so it can\'t be changed any other way.',
            target.span,
            hint="Change what it is kept as instead.",
            teach="kept",
        )


def _record_element_style_effect(compiler, target_type, line):
    if compiler.effects is not None:
        compiler.effects.record_change(("field", target_type, "look", None), "set", line)


def _record_page_effect(compiler, line):
    if compiler.effects is not None:
        compiler.effects.record_change(("library", "page", None, None), "set", line)


def use_web_setting_ahead(compiler, s):
    if not uses_page(compiler):
        return False
    if s.at_words("use", "dark", "mode") or s.at_words("use", "light", "mode") or s.at_words("use", "system", "mode"):
        return True
    if s.at_words("use", "the", "palette") and not s.peek(3).is_word("chapter", "library"):
        return True
    if s.at_words("use", "the", "font") and not s.peek(3).is_word("chapter", "library"):
        return True
    return False


def compile_use_web_setting(compiler, s):
    compiler.no_change_here(s, "change the page theme or styling")
    s.next()
    if s.eat_word("dark"):
        s.expect_word("mode", teach="sentence_form")
        compiler.end(s)
        _record_page_effect(compiler, s.line)
        step = lambda env: page_lib.use_theme(env.world, "dark")
        step.sym = SNoop()
        return compiler.changing(step)
    if s.eat_word("light"):
        s.expect_word("mode", teach="sentence_form")
        compiler.end(s)
        _record_page_effect(compiler, s.line)
        step = lambda env: page_lib.use_theme(env.world, "light")
        step.sym = SNoop()
        return compiler.changing(step)
    if s.eat_word("system"):
        s.expect_word("mode", teach="sentence_form")
        compiler.end(s)
        _record_page_effect(compiler, s.line)
        step = lambda env: page_lib.use_theme(env.world, "system")
        step.sym = SNoop()
        return compiler.changing(step)
    s.expect_word("the", teach="sentence_form")
    if s.eat_word("palette"):
        name = _read_multi_word_name(s, frozenset(), "a palette name")
        key = name.lower()
        if key not in compiler.web_palettes:
            known = ", ".join(v["name"] for v in compiler.web_palettes.values()) or "none yet"
            s.fail(f'I don\'t know the palette "{name}".', hint=f"Palettes defined so far: {known}.", teach="unknown")
        compiler.end(s)
        compiler.web_active_palette = key
        _record_page_effect(compiler, s.line)
        step = lambda env, key=key: page_lib.use_palette(env.world, key)
        step.sym = SNoop()
        return compiler.changing(step)
    s.expect_word("font", teach="sentence_form")
    name = _read_multi_word_name(s, frozenset(), "a font name")
    key = name.lower()
    if key not in compiler.web_fonts:
        known = ", ".join(compiler.web_fonts.keys()) or "none yet"
        s.fail(f'I don\'t know the font "{name}".', hint=f"Fonts defined so far: {known}.", teach="unknown")
    compiler.end(s)
    _record_page_effect(compiler, s.line)
    step = lambda env, key=key: page_lib.use_font(env.world, key)
    step.sym = SNoop()
    return compiler.changing(step)


def compile_dress(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "change a look")
    s.next()
    if s.eat_word("each") or s.eat_word("every"):
        K = compiler.need_kind(s, s.next())
        s.expect_word("as", teach="sentence_form")
        look_name = _read_multi_word_name(s, frozenset(), "a look name")
        look_key = _require_look(compiler, s, look_name)
        compiler.end(s)
        compiler.web_kind_looks[K.name] = look_key
        _record_page_effect(compiler, s.line)
        step = lambda env, kn=K.name, lk=look_key: page_lib.dress_kind(env.world, kn, lk)
        step.sym = SNoop()
        return compiler.changing(step)
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    _forbid_kept_look(compiler, s, target)
    s.expect_word("as", teach="sentence_form")
    look_name = _read_multi_word_name(s, frozenset(), "a look name")
    look_key = _require_look(compiler, s, look_name)
    compiler.end(s)
    _record_element_style_effect(compiler, target.type, s.line)
    tf = target.fn
    step = lambda env, tf=tf, lk=look_key: page_lib.dress_thing(env.world, tf(env), lk)
    step.sym = SMutate("field", prop="look", thing_kind=target.type, line=s.line)
    return compiler.changing(step)


def compile_layer(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "layer a look")
    s.next()
    look_name = _read_multi_word_name(s, frozenset({"onto"}), "a look name")
    look_key = _require_look(compiler, s, look_name)
    s.expect_word("onto", teach="sentence_form")
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    compiler.end(s)
    _record_element_style_effect(compiler, target.type, s.line)
    tf = target.fn
    step = lambda env, tf=tf, lk=look_key: page_lib.layer_thing(env.world, tf(env), lk)
    step.sym = SNoop()
    return compiler.changing(step)


def compile_strip(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "strip a look")
    s.next()
    look_name = _read_multi_word_name(s, frozenset({"from"}), "a look name")
    look_key = _require_look(compiler, s, look_name)
    s.expect_word("from", teach="sentence_form")
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    compiler.end(s)
    _record_element_style_effect(compiler, target.type, s.line)
    tf = target.fn
    step = lambda env, tf=tf, lk=look_key: page_lib.strip_thing(env.world, tf(env), lk)
    step.sym = SNoop()
    return compiler.changing(step)


def compile_clear_look(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "clear a look")
    s.next()
    s.expect_word("the", teach="sentence_form")
    s.expect_word("look", teach="sentence_form")
    s.expect_word("of", teach="sentence_form")
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    _forbid_kept_look(compiler, s, target)
    compiler.end(s)
    _record_element_style_effect(compiler, target.type, s.line)
    tf = target.fn
    step = lambda env, tf=tf: page_lib.clear_look(env.world, tf(env))
    step.sym = SMutate("field", prop="look", thing_kind=target.type, line=s.line)
    return compiler.changing(step)


def _eval_dynamic_color_expr(compiler, s):
    tok = s.peek()
    if tok.kind == "STRING" and s.peek(1).is_word("darkened", "lightened", "at"):
        spec = _parse_color_spec(compiler, s)
        compiler.end(s)
        return lambda env, spec=spec: web_style.resolve_color(spec, page_lib.active_palette_tokens(env.world))
    if tok.kind == "WORD":
        saved = s.i
        words = []
        while not s.at_end() and s.peek().kind == "WORD" and s.peek().low not in ("darkened", "lightened", "at"):
            words.append(s.next().text)
        name = " ".join(words).lower()
        if name in web_style.SAFE_COLORS or name in _all_palette_tokens(compiler):
            s.i = saved
            spec = _parse_color_spec(compiler, s)
            compiler.end(s)
            return lambda env, spec=spec: web_style.resolve_color(spec, page_lib.active_palette_tokens(env.world))
        s.i = saved
    expr = compiler.expr(s)
    compiler.need(s, expr)
    if expr.type != "text":
        s.fail_span(f"A dynamic color must be text, not {compiler.describe(expr.type)}.", expr.span, teach="types")
    compiler.end(s)
    ef = expr.fn
    return lambda env, ef=ef: web_style.validate_dynamic_color(ef(env), page_lib.active_palette_tokens(env.world))


def _compile_dynamic_style_line(compiler, parent_stream, line):
    if line.terminator != ".":
        raise EnglishError("Each rule inside a Style block ends with a period.", line, 0, len(line.text.strip()), teach="period")
    cs = _substream(parent_stream, line)
    if cs.at_words("background", "is"):
        cs.next()
        cs.next()
        cfn = _eval_dynamic_color_expr(compiler, cs)
        return lambda env, cfn=cfn: [("background-color", cfn(env))]
    if cs.at_words("text", "color", "is"):
        cs.next()
        cs.next()
        cs.next()
        cfn = _eval_dynamic_color_expr(compiler, cs)
        return lambda env, cfn=cfn: [("color", cfn(env))]
    if cs.at_words("opacity", "is"):
        cs.next()
        cs.next()
        expr = compiler.expr(cs)
        compiler.need(cs, expr)
        if expr.type != "percent":
            cs.fail_span(f"Opacity must be a percentage, not {compiler.describe(expr.type)}.", expr.span, teach="types")
        compiler.end(cs)
        ef = expr.fn
        return lambda env, ef=ef: [("opacity", web_style.fmt_num(max(Fraction(0), min(Fraction(1), Fraction(ef(env))))))]
    if cs.at_words("width", "is"):
        saved = cs.i
        cs.next()
        cs.next()
        if not cs.at_words("at", "most") and not cs.at_words("at", "least"):
            expr = compiler.expr(cs)
            compiler.need(cs, expr)
            if expr.type == "percent":
                compiler.end(cs)
                ef = expr.fn
                return lambda env, ef=ef: [("width", f"{web_style.fmt_num(max(Fraction(0), Fraction(ef(env)) * 100))}%")]
            if expr.type == "number" and (cs.eat_word("pixels") or cs.eat_word("pixel")):
                compiler.end(cs)
                ef = expr.fn
                return lambda env, ef=ef: [("width", f"{web_style.fmt_num(max(Fraction(0), Fraction(ef(env))))}px")]
        cs.i = saved
    if cs.at_words("height", "is"):
        saved = cs.i
        cs.next()
        cs.next()
        if not cs.at_words("at", "most") and not cs.at_words("at", "least"):
            expr = compiler.expr(cs)
            compiler.need(cs, expr)
            if expr.type == "percent":
                compiler.end(cs)
                ef = expr.fn
                return lambda env, ef=ef: [("height", f"{web_style.fmt_num(max(Fraction(0), Fraction(ef(env)) * 100))}%")]
            if expr.type == "number" and (cs.eat_word("pixels") or cs.eat_word("pixel")):
                compiler.end(cs)
                ef = expr.fn
                return lambda env, ef=ef: [("height", f"{web_style.fmt_num(max(Fraction(0), Fraction(ef(env))))}px")]
        cs.i = saved
    if cs.at_words("gap", "is"):
        cs.next()
        cs.next()
        expr = compiler.expr(cs)
        compiler.need(cs, expr)
        if expr.type != "number":
            cs.fail_span(f"Gap must be a number of pixels, not {compiler.describe(expr.type)}.", expr.span, teach="types")
        _eat_unit_pixels(cs)
        compiler.end(cs)
        ef = expr.fn
        return lambda env, ef=ef: [("gap", f"{web_style.fmt_num(max(Fraction(0), Fraction(ef(env))))}px")]
    static_props = _parse_static_style_rule(compiler, cs)
    return lambda env, sp=static_props: [
        (p, web_style._eval_rule_val(v, page_lib.active_palette_tokens(env.world))) for p, v in sp
    ]


def compile_style_block(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "style an element")
    s.next()
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    compiler.end(s)
    evaluators = [_compile_dynamic_style_line(compiler, s, child) for child in s.line.children]
    _record_element_style_effect(compiler, target.type, s.line)
    tf = target.fn

    def step(env):
        thing = tf(env)
        pairs = []
        for ev in evaluators:
            pairs.extend(ev(env))
        page_lib.apply_style(env.world, thing, pairs)
    step.sym = SNoop()
    return compiler.changing(step)


def _parse_dynamic_gap(compiler, s):
    if s.eat_word("with"):
        s.eat_word("a")
        s.expect_word("gap", teach="sentence_form")
        s.expect_word("of", teach="sentence_form")
        expr = compiler.expr(s)
        compiler.need(s, expr)
        if expr.type != "number":
            s.fail_span(f"A gap must be a number of pixels, not {compiler.describe(expr.type)}.", expr.span, teach="types")
        _eat_unit_pixels(s)
        return expr.fn
    return None


def compile_arrange(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "arrange a panel")
    s.next()
    target = compiler.expr(s)
    compiler.need(s, target)
    if target.type not in compiler.kinds or not compiler.is_subkind(target.type, "panel"):
        s.fail_span(f'"Arrange" needs a panel or landmark, and {target.text} is {compiler.describe(target.type)}.', target.span, teach="props_of")
    s.expect_word("as", teach="sentence_form")
    s.eat_word("a")
    if s.eat_word("row"):
        gap_fn = _parse_dynamic_gap(compiler, s)
        compiler.end(s)
        tf = target.fn

        def step(env):
            pairs = [("display", "flex"), ("flex-direction", "row")]
            if gap_fn is not None:
                pairs.append(("gap", f"{web_style.fmt_num(max(Fraction(0), Fraction(gap_fn(env))))}px"))
            page_lib.apply_arrange(env.world, tf(env), pairs)
    elif s.eat_word("stack"):
        gap_fn = _parse_dynamic_gap(compiler, s)
        compiler.end(s)
        tf = target.fn

        def step(env):
            pairs = [("display", "flex"), ("flex-direction", "column"), ("flex-wrap", "nowrap")]
            if gap_fn is not None:
                pairs.append(("gap", f"{web_style.fmt_num(max(Fraction(0), Fraction(gap_fn(env))))}px"))
            page_lib.apply_arrange(env.world, tf(env), pairs)
    elif s.eat_word("grid"):
        s.expect_word("of", teach="sentence_form")
        num_expr = compiler.expr(s)
        compiler.need(s, num_expr)
        if num_expr.type != "number":
            s.fail_span(f"Expected a number here, not {compiler.describe(num_expr.type)}.", num_expr.span, teach="types")
        if s.eat_word("columns") or s.eat_word("column"):
            gap_fn = _parse_dynamic_gap(compiler, s)
            compiler.end(s)
            tf, nf = target.fn, num_expr.fn

            def step(env):
                cols = max(1, int(Fraction(nf(env))))
                pairs = [("display", "grid"), ("grid-template-columns", f"repeat({cols}, minmax(0, 1fr))")]
                if gap_fn is not None:
                    pairs.append(("gap", f"{web_style.fmt_num(max(Fraction(0), Fraction(gap_fn(env))))}px"))
                page_lib.apply_arrange(env.world, tf(env), pairs)
        else:
            _eat_unit_pixels(s)
            s.expect_word("and", teach="sentence_form")
            s.expect_word("the", teach="sentence_form")
            s.expect_word("rest", teach="sentence_form")
            gap_fn = _parse_dynamic_gap(compiler, s)
            compiler.end(s)
            tf, nf = target.fn, num_expr.fn

            def step(env):
                px = max(Fraction(0), Fraction(nf(env)))
                pairs = [("display", "grid"), ("grid-template-columns", f"{web_style.fmt_num(px)}px minmax(0, 1fr)")]
                if gap_fn is not None:
                    pairs.append(("gap", f"{web_style.fmt_num(max(Fraction(0), Fraction(gap_fn(env))))}px"))
                page_lib.apply_arrange(env.world, tf(env), pairs)
    else:
        s.fail('After "Arrange ... as" comes "a row", "a stack" or "a grid of ...".', teach="sentence_form")
    _record_element_style_effect(compiler, target.type, s.line)
    step.sym = SNoop()
    return compiler.changing(step)


def compile_focus(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "focus an element")
    s.next()
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    compiler.end(s)
    _record_page_effect(compiler, s.line)
    tf = target.fn
    step = lambda env, tf=tf: page_lib.queue_focus(env.world, tf(env))
    step.sym = SNoop()
    return compiler.changing(step)


def compile_scroll_to(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "scroll the page")
    s.next()
    s.expect_word("to", teach="sentence_form")
    if s.at_words("the", "top"):
        s.next()
        s.next()
        compiler.end(s)
        _record_page_effect(compiler, s.line)
        step = lambda env: page_lib.queue_scroll_top(env.world)
        step.sym = SNoop()
        return compiler.changing(step)
    if s.eat_word("anchor"):
        anchor_expr = compiler.expr(s)
        compiler.need(s, anchor_expr)
        if anchor_expr.type != "text":
            s.fail_span(f"An anchor name must be text, not {compiler.describe(anchor_expr.type)}.", anchor_expr.span, teach="types")
        compiler.end(s)
        _record_page_effect(compiler, s.line)
        af = anchor_expr.fn
        step = lambda env, af=af: page_lib.queue_scroll_anchor(env.world, af(env))
        step.sym = SNoop()
        return compiler.changing(step)
    target = compiler.expr(s)
    _require_visual_thing(compiler, s, target)
    compiler.end(s)
    _record_page_effect(compiler, s.line)
    tf = target.fn
    step = lambda env, tf=tf: page_lib.queue_scroll(env.world, tf(env))
    step.sym = SNoop()
    return compiler.changing(step)


def compile_copy_clipboard(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "copy to the clipboard")
    s.next()
    expr = compiler.expr(s)
    compiler.need(s, expr)
    if expr.type != "text":
        s.fail_span(f'"Copy ... to the clipboard" needs text, not {compiler.describe(expr.type)}.', expr.span, teach="types")
    s.expect_word("to", teach="sentence_form")
    s.expect_word("the", teach="sentence_form")
    s.expect_word("clipboard", teach="sentence_form")
    compiler.end(s)
    _record_page_effect(compiler, s.line)
    ef = expr.fn
    step = lambda env, ef=ef: page_lib.queue_copy(env.world, ef(env))
    step.sym = SNoop()
    return compiler.changing(step)


def _opening(target, opened, line):
    if target.sym is None:
        return SOpaque("opening or closing a dialog", line)
    return SSetAdj(target.sym, "opened", opened, line)


def compile_open_dialog(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "open a dialog")
    s.next()
    target = compiler.expr(s)
    compiler.need(s, target)
    if target.type not in compiler.kinds or not compiler.is_subkind(target.type, "dialog"):
        s.fail_span(f'"Open" needs a dialog, and {target.text} is {compiler.describe(target.type)}.', target.span, teach="props_of")
    compiler.end(s)
    _record_page_effect(compiler, s.line)
    tf = target.fn
    step = lambda env, tf=tf: page_lib.verb_open(env.world, tf(env))
    step.sym = _opening(target, True, s.line)
    return compiler.changing(step)


def compile_close_dialog(compiler, s):
    _need_page(compiler, s)
    compiler.no_change_here(s, "close a dialog")
    s.next()
    target = compiler.expr(s)
    compiler.need(s, target)
    if target.type not in compiler.kinds or not compiler.is_subkind(target.type, "dialog"):
        s.fail_span(f'"Close" needs a dialog, and {target.text} is {compiler.describe(target.type)}.', target.span, teach="props_of")
    compiler.end(s)
    _record_page_effect(compiler, s.line)
    tf = target.fn
    step = lambda env, tf=tf: page_lib.verb_close(env.world, tf(env))
    step.sym = _opening(target, False, s.line)
    return compiler.changing(step)
