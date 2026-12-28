from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import hashlib
import os
from pathlib import Path
import re

from ._chapter_pin import canonical_chapter_pin
from ._dimensions import Dimensions, dimensions_for_type, has_origin
from .compiler import (
    base,
    compile_source,
    is_list,
    is_map,
    is_opt,
    is_set,
    item_type,
    map_types,
    prove_source,
    set_item_type,
)
from .lexer import EnglishError, read_source
from .runtime import BUILTIN_CURRENCIES, is_currency_type


SCALAR_TYPES = frozenset({"number", "money", "percent", "time", "text", "yes or no", "date"})

_CONNECT_RE = re.compile(r"^connect\s+(.+?)\s+to\s+(.+?)\.?$", re.I)
_SCOPED_RE = re.compile(r"^for\s+(.+?)\s+to\s+(.+?),\s*(.+)$", re.I)
_MATCH_RE = re.compile(r"^match\s+(.+?)\s+to\s+(.+?)\.?$", re.I)
_OMIT_RE = re.compile(r"^omit\s+(.+?)\.?$", re.I)
_DEFAULT_OPT_RE = re.compile(r"^when\s+(.+?)\s+is\s+nothing,\s*use\s+(.+?)\s+for\s+(.+?)\.?$", re.I)
_DEFAULT_MISSING_RE = re.compile(r"^for\s+missing\s+(.+?),\s*use\s+(.+?)\.?$", re.I)
_CONVERT_RE = re.compile(r"^convert\s+(.+?)\s+to\s+(.+?)\s+(?:by|at)\s+(.+?)\.?$", re.I)
_LOSSY_WORD_RE = re.compile(r"\b(?:round|rounded|rounding|approx|approximately|about|nearest|truncate|truncated)\b", re.I)
_FRACTION_RE = re.compile(r"^-?\d+(?:,\d{3})*(?:\.\d+)?(?:/\d+(?:,\d{3})*)?$")
_CHAPTER_WORD_RE = re.compile(r"^[A-Za-z]+(?:_[A-Za-z]+)*$")


class ConnectChoiceError(ValueError):
    """Raised when a human choice sentence is malformed or contradictory."""


@dataclass(frozen=True)
class ChoiceSet:
    connect_pairs: tuple[tuple[str, str], ...] = ()
    matches: tuple[tuple[tuple[str, str] | None, str, str], ...] = ()
    omits: tuple[tuple[tuple[str, str] | None, str], ...] = ()
    optional_defaults: tuple[tuple[tuple[str, str] | None, str, str, str], ...] = ()
    missing_defaults: tuple[tuple[tuple[str, str] | None, str, str], ...] = ()
    conversions: tuple[tuple[str, str, Fraction, str], ...] = ()


@dataclass(frozen=True)
class Slot:
    slot_id: str
    name: str
    canonical: str
    type_key: str
    param_index: int
    param_name: str
    field_name: str | None = None
    from_result: bool = False


@dataclass(frozen=True)
class Transfer:
    target_slot: Slot
    source_slot: Slot | None
    matched_by: str
    scale_factor: Fraction = Fraction(1)
    currency_rate: Fraction | None = None
    target_currency: str | None = None
    optional_default: str | None = None
    missing_default: str | None = None
    unit_note: dict | None = None


@dataclass(frozen=True)
class PairPlan:
    source: object
    target: object
    mode: str
    transfers: tuple[Transfer, ...]
    omitted_sources: tuple[Slot, ...]
    source_units_needed: tuple[str, ...]
    target_units_needed: tuple[str, ...]
    currencies_needed: tuple[str, ...]


def _norm(text: str) -> str:
    cleaned = " ".join(str(text).strip().split()).casefold()
    if cleaned.startswith("the "):
        cleaned = cleaned[4:].strip()
    return cleaned


def _norm_ref(text: str) -> str:
    cleaned = " ".join(str(text).strip().split())
    if cleaned.casefold().startswith("the "):
        cleaned = cleaned[4:].strip()
    if "'s " in cleaned:
        parts = cleaned.split("'s ", 1)
        return f"{_norm(parts[0])}'s {_norm(parts[1])}"
    return _norm(cleaned)


def _parse_rational(raw: str) -> Fraction:
    text = raw.strip()
    if _LOSSY_WORD_RE.search(text):
        raise ConnectChoiceError(f'Lossy or approximate conversion "{raw}" is refused; supply an exact factor.')
    if not _FRACTION_RE.fullmatch(text):
        raise ConnectChoiceError(f'Conversion factor "{raw}" must be an exact positive number or fraction.')
    cleaned = text.replace(",", "")
    try:
        if "/" in cleaned:
            num, den = cleaned.split("/", 1)
            value = Fraction(num) / Fraction(den)
        else:
            value = Fraction(cleaned)
    except (ValueError, ZeroDivisionError) as error:
        raise ConnectChoiceError(f'Conversion factor "{raw}" is not a valid exact number.') from error
    if value <= 0:
        raise ConnectChoiceError(f'Conversion factor "{raw}" must be greater than 0.')
    return value


def parse_choices(choice_texts=None, choices_file=None) -> ChoiceSet:
    """Parse ordinary-English choice sentences from CLI options and an optional file."""
    lines = []
    if choices_file:
        path = Path(choices_file)
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise ConnectChoiceError(f"Could not read choices file {path}: {error}") from error
        for raw_line in content.splitlines():
            stripped = raw_line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)
    for raw in choice_texts or ():
        for part in str(raw).splitlines():
            stripped = part.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)

    connect_pairs = []
    matches = []
    omits = []
    optional_defaults = []
    missing_defaults = []
    conversions = []

    for sentence in lines:
        if _LOSSY_WORD_RE.search(sentence):
            raise ConnectChoiceError(f'Refused lossy choice "{sentence}": rounding or approximate conversions are not allowed.')
        scope = None
        body = sentence.strip()
        scoped = _SCOPED_RE.fullmatch(body)
        if scoped:
            scope = (_norm(scoped.group(1)), _norm(scoped.group(2)))
            body = scoped.group(3).strip()

        m = _CONNECT_RE.fullmatch(body)
        if m and scope is None:
            pair = (_norm(m.group(1)), _norm(m.group(2)))
            if pair not in connect_pairs:
                connect_pairs.append(pair)
            continue

        m = _MATCH_RE.fullmatch(body)
        if m:
            matches.append((scope, _norm_ref(m.group(1)), _norm_ref(m.group(2))))
            continue

        m = _OMIT_RE.fullmatch(body)
        if m:
            omits.append((scope, _norm_ref(m.group(1))))
            continue

        m = _DEFAULT_OPT_RE.fullmatch(body)
        if m:
            optional_defaults.append((scope, _norm_ref(m.group(1)), m.group(2).strip(), _norm_ref(m.group(3))))
            continue

        m = _DEFAULT_MISSING_RE.fullmatch(body)
        if m:
            missing_defaults.append((scope, _norm_ref(m.group(1)), m.group(2).strip()))
            continue

        m = _CONVERT_RE.fullmatch(body)
        if m and scope is None:
            src_u = _norm(m.group(1))
            dst_u = _norm(m.group(2))
            factor = _parse_rational(m.group(3))
            conversions.append((src_u, dst_u, factor, m.group(3).strip()))
            continue

        raise ConnectChoiceError(
            f'Unrecognized choice "{sentence}". Use "Connect A to B.", "Match X to Y.", "Omit X.", '
            f'"When X is nothing, use <value> for Y.", "For missing Y, use <value>.", '
            f'or "Convert <unit> to <unit> by <factor>."'
        )

    seen_conv = {}
    for src_u, dst_u, factor, _ in conversions:
        key = (src_u, dst_u)
        if key in seen_conv and seen_conv[key] != factor:
            raise ConnectChoiceError(f'Conflicting conversions were given for "{src_u}" to "{dst_u}".')
        seen_conv[key] = factor

    return ChoiceSet(
        connect_pairs=tuple(connect_pairs),
        matches=tuple(matches),
        omits=tuple(omits),
        optional_defaults=tuple(optional_defaults),
        missing_defaults=tuple(missing_defaults),
        conversions=tuple(conversions),
    )


def _article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _currency_code(compiler, type_key: str) -> str | None:
    if type_key == "money":
        return "USD"
    currencies = getattr(compiler, "currencies", BUILTIN_CURRENCIES)
    if type_key in currencies:
        return type_key
    return None


def _currency_info(compiler, code: str) -> tuple[str | None, int]:
    currencies = getattr(compiler, "currencies", BUILTIN_CURRENCIES)
    if code in currencies:
        return currencies[code]
    return BUILTIN_CURRENCIES.get(code, (None, 2))


def _currency_decimals(compiler, code: str) -> int:
    return int(_currency_info(compiler, code)[1])


def _unwrap_refinement(compiler, type_key: str):
    whole = False
    current = type_key
    seen = set()
    while current in compiler.refinements and current not in seen:
        seen.add(current)
        ref = compiler.refinements[current]
        if getattr(ref, "whole", False):
            whole = True
        current = ref.base_type
    return current, whole


def _type_supported(compiler, type_key: str, *, allow_record: bool = True) -> tuple[bool, str | None]:
    if compiler.type_contains_protected(type_key):
        return False, "Protected or private data cannot cross a connection boundary."
    plain = base(type_key)
    underlying, _ = _unwrap_refinement(compiler, plain)
    if underlying in SCALAR_TYPES or compiler.is_currency(underlying):
        return True, None
    if isinstance(underlying, str) and underlying.startswith("\0measure:"):
        dims = dimensions_for_type(underlying)
        if dims and not has_origin(dims):
            return True, None
        return False, "Affine measure types are not supported by this adapter."
    if is_list(underlying):
        return _type_supported(compiler, item_type(underlying), allow_record=False)
    if is_set(underlying):
        return _type_supported(compiler, set_item_type(underlying), allow_record=False)
    if is_map(underlying):
        kt, vt = map_types(underlying)
        ok_k, err_k = _type_supported(compiler, kt, allow_record=False)
        if not ok_k:
            return False, err_k
        return _type_supported(compiler, vt, allow_record=False)
    kind = compiler.kinds.get(underlying)
    if kind is not None:
        if not kind.is_record:
            return False, f'Mutable kind "{kind.word}" cannot be copied across a connection boundary.'
        if not allow_record:
            return False, f'Nested record "{kind.word}" is outside the supported flat record boundary.'
        if kind.private_fields:
            return False, f'Record "{kind.word}" has private fields that cannot leave its program.'
        for field_name, field_type in kind.fields.items():
            ok, err = _type_supported(compiler, field_type, allow_record=False)
            if not ok:
                return False, f'Field "{field_name}" on "{kind.word}": {err}'
        return True, None
    return False, f'Type "{compiler.type_text(type_key)}" is not supported by adapter generation.'


def _extract_slots(endpoint, *, from_result: bool = False) -> tuple[list[Slot] | None, str | None]:
    compiler = endpoint.compiler
    slots = []
    if from_result:
        if endpoint.kind != "workout":
            return None, "Only workouts provide a return value."
        ret_type = endpoint.operation.type
        ok, err = _type_supported(compiler, ret_type, allow_record=True)
        if not ok:
            return None, err
        plain = base(ret_type)
        kind = compiler.kinds.get(plain)
        if kind is not None and kind.is_record and not is_opt(ret_type):
            for fname, ftype in kind.fields.items():
                slots.append(Slot(
                    slot_id=f"result.{fname}",
                    name=fname,
                    canonical=_norm(fname),
                    type_key=ftype,
                    param_index=0,
                    param_name=endpoint.name,
                    field_name=fname,
                    from_result=True,
                ))
        else:
            slots.append(Slot(
                slot_id="result",
                name=endpoint.name,
                canonical=_norm(endpoint.name),
                type_key=ret_type,
                param_index=0,
                param_name=endpoint.name,
                field_name=None,
                from_result=True,
            ))
        return slots, None

    for idx, param in enumerate(endpoint.params):
        ok, err = _type_supported(compiler, param.type, allow_record=True)
        if not ok:
            return None, err
        plain = base(param.type)
        kind = compiler.kinds.get(plain)
        if kind is not None and kind.is_record and not is_opt(param.type):
            for fname, ftype in kind.fields.items():
                slots.append(Slot(
                    slot_id=f"{idx}.{fname}",
                    name=fname,
                    canonical=_norm(fname),
                    type_key=ftype,
                    param_index=idx,
                    param_name=param.name,
                    field_name=fname,
                    from_result=False,
                ))
        else:
            slots.append(Slot(
                slot_id=f"{idx}",
                name=param.name,
                canonical=_norm(param.name),
                type_key=param.type,
                param_index=idx,
                param_name=param.name,
                field_name=None,
                from_result=False,
            ))
    return slots, None


def _base_units_for_dim(compiler, dims):
    registry = getattr(compiler, "measure_registry", None)
    if registry is None:
        return [], {}
    units = {}
    bases = []
    for unit in registry.units.values():
        if unit.dimensions == dims and not unit.affine:
            units[unit.name] = unit
            if unit.scale == 1 and unit not in bases:
                bases.append(unit)
    bases.sort(key=lambda u: u.name)
    return bases, units


def _find_unit_in(compiler, name: str):
    registry = getattr(compiler, "measure_registry", None)
    if registry is None:
        return None
    return registry.units.get(_norm(name))


def _resolve_measure_factor(comp_a, comp_b, dims, choices: ChoiceSet):
    bases_a, units_a = _base_units_for_dim(comp_a, dims)
    bases_b, units_b = _base_units_for_dim(comp_b, dims)
    if not bases_a or not bases_b:
        return None, None, "Both programs must declare a linear unit for this measure."
    base_a, base_b = bases_a[0], bases_b[0]

    declared_factor = None
    if base_a.name == base_b.name:
        declared_factor = Fraction(1)
    else:
        ratios = set()
        if base_b.name in units_a:
            ratios.add(Fraction(1) / units_a[base_b.name].scale)
        if base_a.name in units_b:
            ratios.add(units_b[base_a.name].scale)
        if len(ratios) > 1:
            return None, None, (
                f'The two programs define contradictory ratios between "{base_a.name}" and "{base_b.name}".'
            )
        if len(ratios) == 1:
            declared_factor = next(iter(ratios))

    shared_names = sorted(set(units_a) & set(units_b))
    if declared_factor is not None:
        for uname in shared_names:
            expected_b_scale = units_a[uname].scale * declared_factor
            if expected_b_scale != units_b[uname].scale:
                return None, None, (
                    f'The two programs disagree on the scale of unit "{uname}".'
                )

    matching_choices = []
    for src_u_name, dst_u_name, factor, raw_factor in choices.conversions:
        u_a = _find_unit_in(comp_a, src_u_name)
        u_b = _find_unit_in(comp_b, dst_u_name)
        u_a_swapped = _find_unit_in(comp_a, dst_u_name)
        u_b_swapped = _find_unit_in(comp_b, src_u_name)
        if u_a is not None and u_b is not None and u_a.dimensions == dims and u_b.dimensions == dims:
            if u_a.affine or u_b.affine:
                return None, None, "Affine unit conversions are not supported."
            base_factor = factor * u_b.scale / u_a.scale
            matching_choices.append((u_a, u_b, factor, base_factor, raw_factor))
        elif (u_a_swapped is not None and u_b_swapped is not None
              and u_a_swapped.dimensions == dims and u_b_swapped.dimensions == dims):
            return None, None, (
                f'Unit conversion "{src_u_name}" to "{dst_u_name}" has swapped units: '
                f'source uses "{base_a.name}" and target uses "{base_b.name}".'
            )
        elif ((u_a is not None and u_a.dimensions == dims) or (u_b is not None and u_b.dimensions == dims)):
            if u_a is None:
                return None, None, f'Source unit "{src_u_name}" is not declared in the source program.'
            if u_b is None:
                return None, None, f'Target unit "{dst_u_name}" is not declared in the target program.'
            if u_a.dimensions != u_b.dimensions:
                return None, None, (
                    f'Cannot convert "{src_u_name}" to "{dst_u_name}": their dimensions differ.'
                )

    if len(matching_choices) > 1:
        distinct = {item[3] for item in matching_choices}
        if len(distinct) > 1:
            return None, None, "Conflicting unit conversions were supplied for the same measure."

    if matching_choices:
        u_a, u_b, factor, base_factor, _ = matching_choices[0]
        if declared_factor is not None and base_factor != declared_factor:
            return None, None, (
                f'Conversion "{u_a.name}" to "{u_b.name}" by {factor} contradicts the declared unit definitions.'
            )
        note = {
            "from_unit": u_a.name,
            "to_unit": u_b.name,
            "factor": f"{base_factor.numerator}/{base_factor.denominator}",
            "exact": True,
        }
        return base_factor, note, None

    if declared_factor is not None:
        note = None
        if declared_factor != 1:
            note = {
                "from_unit": base_a.name,
                "to_unit": base_b.name,
                "factor": f"{declared_factor.numerator}/{declared_factor.denominator}",
                "exact": True,
            }
        return declared_factor, note, None

    dim_label = dims[0][0] if len(dims) == 1 and dims[0][1] == 1 else "this measure"
    return None, None, (
        f'Source measures {dim_label} in {base_a.plural} and target measures {dim_label} in {base_b.plural}, '
        f'with no shared conversion. State the exact factor: "Convert {base_a.name} to {base_b.name} by <factor>."'
    )


def _validate_literal(compiler, literal: str, type_key: str) -> tuple[str | None, str | None]:
    text = literal.strip()
    plain = base(type_key)
    underlying, is_whole = _unwrap_refinement(compiler, plain)
    if text.casefold() == "nothing":
        if is_opt(type_key):
            return "nothing", None
        return None, f'Cannot use "nothing" for required type "{compiler.type_text(type_key)}".'
    if underlying == "text":
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"' and "{" not in text and "}" not in text:
            return text, None
        return None, f'Default "{literal}" for text must be a plain quoted string without fill-ins.'
    if underlying == "yes or no":
        low = text.casefold()
        if low in ("yes", "no"):
            return low, None
        return None, f'Default "{literal}" for yes or no must be "yes" or "no".'
    if underlying == "number":
        if _FRACTION_RE.fullmatch(text):
            val = Fraction(text.replace(",", "")) if "/" not in text else (
                Fraction(text.split("/", 1)[0].replace(",", "")) / Fraction(text.split("/", 1)[1].replace(",", ""))
            )
            if is_whole and val.denominator != 1:
                return None, f'Default "{literal}" is not a whole number.'
            return text, None
        return None, f'Default "{literal}" must be an exact number.'
    if underlying == "percent":
        if text.endswith("%") and _FRACTION_RE.fullmatch(text[:-1]):
            return text, None
        return None, f'Default "{literal}" must be a percentage such as 0%.'
    code = _currency_code(compiler, underlying)
    if code is not None:
        sym = _currency_info(compiler, code)[0]
        if sym and text.startswith(sym) and _FRACTION_RE.fullmatch(text[len(sym):]):
            return text, None
        if sym and text.startswith("-" + sym) and _FRACTION_RE.fullmatch(text[len(sym) + 1:]):
            return text, None
        return None, f'Default "{literal}" must be a {code} amount such as {sym or code}0.'
    if isinstance(underlying, str) and underlying.startswith("\0measure:"):
        parts = text.split(None, 1)
        if len(parts) == 2 and _FRACTION_RE.fullmatch(parts[0]):
            unit = _find_unit_in(compiler, parts[1])
            dims = dimensions_for_type(underlying)
            if unit is not None and unit.dimensions == dims:
                return text, None
        return None, f'Default "{literal}" must be a measured value of type "{compiler.type_text(type_key)}".'
    if underlying == "time":
        parts = text.split(None, 1)
        if len(parts) == 2 and _FRACTION_RE.fullmatch(parts[0]) and _norm(parts[1]) in (
            "millisecond", "milliseconds", "second", "seconds", "minute", "minutes", "hour", "hours"
        ):
            return text, None
        return None, f'Default "{literal}" must be a time value such as 0 seconds.'
    return None, f'Literal defaults are not supported for type "{compiler.type_text(type_key)}".'


def _example_literal(compiler, type_key: str) -> str:
    if is_opt(type_key):
        return "nothing"
    plain = base(type_key)
    underlying, _ = _unwrap_refinement(compiler, plain)
    if underlying == "text":
        return '"..."'
    if underlying == "number":
        return "0"
    if underlying == "money":
        return "$0"
    if underlying == "percent":
        return "0%"
    if underlying == "yes or no":
        return "no"
    if underlying == "time":
        return "0 seconds"
    code = _currency_code(compiler, underlying)
    if code is not None:
        sym = _currency_info(compiler, code)[0]
        return f"{sym}0" if sym else f"{code} 0"
    return "<value>"


def _refinement_chain(compiler, type_key: str) -> list:
    chain = []
    current = type_key
    seen = set()
    while current in compiler.refinements and current not in seen:
        seen.add(current)
        ref = compiler.refinements[current]
        chain.append(ref)
        current = ref.base_type
    return chain


def _refinement_bound_conditions(compiler, expr: str, type_key: str) -> tuple[list[str] | None, str | None]:
    plain = base(type_key)
    chain = _refinement_chain(compiler, plain)
    if not chain:
        return [], None
    conditions = []
    for ref in chain:
        if getattr(ref, "pattern_ref", None) is not None or getattr(ref, "semantic_rules", None):
            return None, f'Target refinement "{ref.word}" uses rules outside static proof.'
        if getattr(ref, "finite_values", None) is not None or getattr(ref, "length_bounds", None) is not None or getattr(ref, "length_values", None) is not None:
            return None, f'Target refinement "{ref.word}" uses text/set constraints outside static proof.'
        bounds = getattr(ref, "bounds", None)
        if bounds is not None:
            lo, lo_inc, hi, hi_inc = bounds
            under, _ = _unwrap_refinement(compiler, plain)
            if lo is not None:
                op = "at least" if lo_inc else "more than"
                lo_lit = _format_bound_literal(compiler, lo, under)
                if lo_lit is None:
                    return None, f'Target refinement "{ref.word}" has an unsupported lower bound.'
                conditions.append(f"{expr} is {op} {lo_lit}")
            if hi is not None:
                op = "at most" if hi_inc else "less than"
                hi_lit = _format_bound_literal(compiler, hi, under)
                if hi_lit is None:
                    return None, f'Target refinement "{ref.word}" has an unsupported upper bound.'
                conditions.append(f"{expr} is {op} {hi_lit}")
    return conditions, None


def _format_bound_literal(compiler, value: Fraction, underlying: str) -> str | None:
    if underlying == "number":
        dec = _format_decimal_or_int(value)
        return dec if dec is not None else f"({value.numerator} / {value.denominator})"
    if underlying == "percent":
        scaled = value * 100
        dec = _format_decimal_or_int(scaled)
        return f"{dec}%" if dec is not None else None
    code = _currency_code(compiler, underlying)
    if code is not None:
        sym = _currency_info(compiler, code)[0]
        dec = _format_decimal_or_int(value)
        if sym and dec is not None:
            return f"-{sym}{dec[1:]}" if dec.startswith("-") else f"{sym}{dec}"
        return None
    if underlying == "time":
        dec = _format_decimal_or_int(value)
        return f"{dec} seconds" if dec is not None else None
    if isinstance(underlying, str) and underlying.startswith("\0measure:"):
        dims = dimensions_for_type(underlying)
        bases, _ = _base_units_for_dim(compiler, dims)
        if bases:
            dec = _format_decimal_or_int(value)
            if dec is not None:
                return f"{dec} {bases[0].plural}"
    return None


def _check_type_transfer(comp_a, comp_b, src_slot: Slot, dst_slot: Slot, choices: ChoiceSet,
                         opt_default_raw: str | None = None):
    src_type, dst_type = src_slot.type_key, dst_slot.type_key
    src_opt, dst_opt = is_opt(src_type), is_opt(dst_type)
    src_plain, dst_plain = base(src_type), base(dst_type)
    src_under, src_whole = _unwrap_refinement(comp_a, src_plain)
    dst_under, dst_whole = _unwrap_refinement(comp_b, dst_plain)

    if comp_a.type_contains_protected(src_type) or comp_b.type_contains_protected(dst_type):
        return None, "Protected or private data cannot cross a connection boundary.", "incompatible"

    scale = Fraction(1)
    currency_rate = None
    target_currency = None
    unit_note = None

    src_cur = _currency_code(comp_a, src_under)
    dst_cur = _currency_code(comp_b, dst_under)
    if src_cur is not None or dst_cur is not None:
        if src_cur is None or dst_cur is None:
            return None, (
                f'Cannot convert "{src_slot.name}" ({comp_a.type_text(src_type)}) '
                f'to "{dst_slot.name}" ({comp_b.type_text(dst_type)}).'
            ), "incompatible"
        if src_cur != dst_cur:
            found = [
                item for item in choices.conversions
                if item[0] == src_cur.casefold() and item[1] == dst_cur.casefold()
            ]
            swapped = [
                item for item in choices.conversions
                if item[0] == dst_cur.casefold() and item[1] == src_cur.casefold()
            ]
            if swapped and not found:
                return None, (
                    f'Currency conversion "{dst_cur}" to "{src_cur}" is in the wrong direction '
                    f'(source is {src_cur}, target is {dst_cur}).'
                ), "choice_error"
            if not found:
                return None, (
                    f'Source currency {src_cur} and target currency {dst_cur} differ. '
                    f'State an exact lossless rate: "Convert {src_cur} to {dst_cur} at <rate>."'
                ), "needs_choice"
            rate = found[0][2]
            src_dec = _currency_decimals(comp_a, src_cur)
            dst_dec = _currency_decimals(comp_b, dst_cur)
            shift = Fraction(10) ** (dst_dec - src_dec)
            if (rate * shift).denominator != 1:
                return None, (
                    f'Converting {src_cur} to {dst_cur} at {rate} is lossy and would require rounding minor units.'
                ), "lossy"
            currency_rate = rate
            target_currency = dst_cur
            unit_note = {
                "from_unit": src_cur,
                "to_unit": dst_cur,
                "factor": f"{rate.numerator}/{rate.denominator}",
                "exact": True,
            }
    elif (isinstance(src_under, str) and src_under.startswith("\0measure:")) or (
        isinstance(dst_under, str) and dst_under.startswith("\0measure:")
    ):
        src_dims = dimensions_for_type(src_under)
        dst_dims = dimensions_for_type(dst_under)
        if not src_dims or not dst_dims or src_dims != dst_dims:
            return None, (
                f'Measure dimensions differ between "{src_slot.name}" ({comp_a.type_text(src_type)}) '
                f'and "{dst_slot.name}" ({comp_b.type_text(dst_type)}).'
            ), "incompatible"
        if has_origin(src_dims) or has_origin(dst_dims):
            return None, "Affine measure conversions are not supported.", "incompatible"
        factor, note, err = _resolve_measure_factor(comp_a, comp_b, src_dims, choices)
        if err is not None:
            status = "needs_choice" if "State the exact factor" in err else "choice_error"
            return None, err, status
        scale = factor
        unit_note = note
    elif src_under != dst_under:
        return None, (
            f'Types differ between "{src_slot.name}" ({comp_a.type_text(src_type)}) '
            f'and "{dst_slot.name}" ({comp_b.type_text(dst_type)}).'
        ), "incompatible"

    if dst_whole and not src_whole:
        return None, (
            f'Converting "{src_slot.name}" ({comp_a.type_text(src_type)}) to whole-number '
            f'"{dst_slot.name}" ({comp_b.type_text(dst_type)}) is lossy and would require rounding.'
        ), "lossy"
    if dst_whole and scale.denominator != 1:
        return None, (
            f'Scaling whole-number "{src_slot.name}" by {scale} is lossy and would require rounding.'
        ), "lossy"

    if dst_plain in comp_b.refinements:
        conds, ref_err = _refinement_bound_conditions(comp_b, "x", dst_type)
        if ref_err is not None:
            same_rule = (
                src_plain in comp_a.refinements
                and comp_a.refinements[src_plain].rule_text == comp_b.refinements[dst_plain].rule_text
                and comp_a.refinements[src_plain].base_type == comp_b.refinements[dst_plain].base_type
                and scale == 1
                and currency_rate is None
            )
            if not same_rule:
                return None, ref_err, "incompatible"

    validated_opt_default = None
    if src_opt and not dst_opt:
        if opt_default_raw is None:
            ex = _example_literal(comp_b, dst_type)
            return None, (
                f'Source "{src_slot.name}" may be nothing, but target "{dst_slot.name}" is required. '
                f'State a default: "When {src_slot.name} is nothing, use {ex} for {dst_slot.name}."'
            ), "needs_choice"
        validated, err = _validate_literal(comp_b, opt_default_raw, dst_type)
        if err is not None:
            return None, err, "choice_error"
        validated_opt_default = validated

    return Transfer(
        target_slot=dst_slot,
        source_slot=src_slot,
        matched_by="pending",
        scale_factor=scale,
        currency_rate=currency_rate,
        target_currency=target_currency,
        optional_default=validated_opt_default,
        unit_note=unit_note,
    ), None, "ok"


def _ref_matches_slot(ref: str, slot: Slot) -> bool:
    if ref == slot.canonical:
        return True
    if slot.field_name is not None:
        qualified = f"{_norm(slot.param_name)}'s {slot.canonical}"
        if ref == qualified:
            return True
    return False


def _find_slot_by_ref(ref: str, slots: list[Slot]) -> tuple[Slot | None, str | None]:
    hits = [s for s in slots if _ref_matches_slot(ref, s)]
    if not hits:
        return None, f'No field or parameter named "{ref}" exists.'
    if len(hits) > 1:
        return None, f'Reference "{ref}" is ambiguous; qualify it as "<parameter>\'s <field>".'
    return hits[0], None


def _choices_for_pair(choices: ChoiceSet, left_name: str, right_name: str):
    pair = (_norm(left_name), _norm(right_name))
    matches = [(s, d) for sc, s, d in choices.matches if sc is None or sc == pair]
    omits = [s for sc, s in choices.omits if sc is None or sc == pair]
    opt_defs = [(s, lit, d) for sc, s, lit, d in choices.optional_defaults if sc is None or sc == pair]
    miss_defs = [(d, lit) for sc, d, lit in choices.missing_defaults if sc is None or sc == pair]
    return matches, omits, opt_defs, miss_defs


def _unit_declarations_for(compiler, needed_dims) -> tuple[str, ...]:
    from .compiler import pluralize
    registry = getattr(compiler, "measure_registry", None)
    if registry is None or not needed_dims:
        return ()
    seen_units = []
    for unit in registry.units.values():
        if unit.dimensions in needed_dims and not unit.affine and unit not in seen_units:
            seen_units.append(unit)
    bases = sorted((u for u in seen_units if u.scale == 1), key=lambda u: (u.dimensions, u.name))
    derived = sorted((u for u in seen_units if u.scale != 1), key=lambda u: (u.dimensions, u.name))
    base_by_dim = {u.dimensions: u for u in bases}
    lines = []
    for u in bases:
        dim_name = u.dimensions[0][0]
        plural_part = f" (plural {u.plural})" if u.plural != pluralize(u.name) else ""
        lines.append(f"{_article(u.name).capitalize()} {u.name}{plural_part} is a unit of {dim_name}.")
    for u in derived:
        base_u = base_by_dim.get(u.dimensions)
        if base_u is None:
            continue
        plural_part = f" (plural {u.plural})" if u.plural != pluralize(u.name) else ""
        scale_text = _format_decimal_or_int(u.scale)
        if scale_text is None:
            continue
        lines.append(f"{_article(u.name).capitalize()} {u.name}{plural_part} is {scale_text} {base_u.plural}.")
    return tuple(lines)


def _format_decimal_or_int(value: Fraction) -> str | None:
    if value.denominator == 1:
        return str(value.numerator)
    den = value.denominator
    twos = 0
    while den % 2 == 0:
        den //= 2
        twos += 1
    fives = 0
    while den % 5 == 0:
        den //= 5
        fives += 1
    if den != 1:
        return None
    places = max(twos, fives)
    scaled = value.numerator * (2 ** (places - twos)) * (5 ** (places - fives))
    sign = "-" if scaled < 0 else ""
    digits = str(abs(scaled)).rjust(places + 1, "0")
    return f"{sign}{digits[:-places]}.{digits[-places:]}"


def _custom_currency_declarations(compiler, needed_codes) -> tuple[str, ...]:
    currencies = getattr(compiler, "currencies", {}) or {}
    lines = []
    for code in sorted(needed_codes):
        if code in currencies and code not in BUILTIN_CURRENCIES:
            sym, dec = currencies[code]
            parts = [code]
            if sym:
                parts.append(f'(written "{sym}")')
            if dec != 2:
                parts.append(f"with {dec} decimal places")
            lines.append(" ".join(parts) + " is a currency.")
    return tuple(lines)


def plan_pair(left, right, choices: ChoiceSet, *, strict_adapter: bool = False):
    """Build an unambiguous, lossless transfer plan between two endpoints or refuse."""
    comp_a, comp_b = left.compiler, right.compiler
    if left.kind == "verb" and right.kind == "verb":
        mode = "verb_to_verb"
        src_slots, err = _extract_slots(left, from_result=False)
    elif left.kind == "workout" and right.kind == "verb":
        mode = "workout_to_verb"
        src_slots, err = _extract_slots(left, from_result=True)
    elif left.kind == "workout" and right.kind == "workout":
        mode = "workout_to_workout"
        src_slots, err = _extract_slots(left, from_result=False)
    else:
        return None, "Operation kinds cannot be connected in this direction.", []
    if err is not None:
        return None, err, []

    dst_slots, err = _extract_slots(right, from_result=False)
    if err is not None:
        return None, err, []

    if mode == "workout_to_workout":
        ok_ret, err_ret = _type_supported(comp_a, left.operation.type, allow_record=True)
        if not ok_ret:
            return None, err_ret, []
        ok_ret_b, err_ret_b = _type_supported(comp_b, right.operation.type, allow_record=True)
        if not ok_ret_b:
            return None, err_ret_b, []

    pair_matches, pair_omits, pair_opt_defs, pair_miss_defs = _choices_for_pair(choices, left.name, right.name)

    opt_default_map = {}
    for s_ref, lit, d_ref in pair_opt_defs:
        s_slot, s_err = _find_slot_by_ref(s_ref, src_slots)
        if s_err is not None:
            return None, f'Choice for "{s_ref}" does not match a source field: {s_err}', []
        d_slot, d_err = _find_slot_by_ref(d_ref, dst_slots)
        if d_err is not None:
            return None, f'Choice for "{d_ref}" does not match a target field: {d_err}', []
        opt_default_map[(s_slot.slot_id, d_slot.slot_id)] = lit

    transfers_by_dst: dict[str, Transfer] = {}
    used_src_ids: set[str] = set()
    refusals: list[str] = []
    suggested_choices: list[str] = []

    for d_ref, lit in pair_miss_defs:
        d_slot, d_err = _find_slot_by_ref(d_ref, dst_slots)
        if d_err is not None:
            return None, f'Choice for missing "{d_ref}" failed: {d_err}', []
        if d_slot.slot_id in transfers_by_dst:
            return None, f'Target "{d_slot.name}" has more than one choice assigned.', []
        validated, lit_err = _validate_literal(comp_b, lit, d_slot.type_key)
        if lit_err is not None:
            return None, lit_err, []
        transfers_by_dst[d_slot.slot_id] = Transfer(
            target_slot=d_slot,
            source_slot=None,
            matched_by="explicit_default",
            missing_default=validated,
        )

    for s_ref, d_ref in pair_matches:
        s_slot, s_err = _find_slot_by_ref(s_ref, src_slots)
        if s_err is not None:
            return None, f'Match choice "{s_ref}" to "{d_ref}" failed: {s_err}', []
        d_slot, d_err = _find_slot_by_ref(d_ref, dst_slots)
        if d_err is not None:
            return None, f'Match choice "{s_ref}" to "{d_ref}" failed: {d_err}', []
        if d_slot.slot_id in transfers_by_dst:
            return None, f'Target "{d_slot.name}" was matched more than once.', []
        lit = opt_default_map.get((s_slot.slot_id, d_slot.slot_id))
        transfer, err, _ = _check_type_transfer(comp_a, comp_b, s_slot, d_slot, choices, lit)
        if err is not None:
            return None, err, []
        transfers_by_dst[d_slot.slot_id] = Transfer(
            target_slot=transfer.target_slot,
            source_slot=transfer.source_slot,
            matched_by="explicit_choice",
            scale_factor=transfer.scale_factor,
            currency_rate=transfer.currency_rate,
            target_currency=transfer.target_currency,
            optional_default=transfer.optional_default,
            unit_note=transfer.unit_note,
        )
        used_src_ids.add(s_slot.slot_id)

    is_flat_multi_param = (
        strict_adapter
        and mode in ("verb_to_verb", "workout_to_workout")
        and len(src_slots) > 1
        and len(dst_slots) == len(src_slots)
        and all(s.field_name is None for s in src_slots)
        and all(d.field_name is None for d in dst_slots)
        and not pair_matches
    )
    if is_flat_multi_param:
        src_names = [s.canonical for s in src_slots]
        dst_names = [d.canonical for d in dst_slots]
        if src_names != dst_names and set(src_names) == set(dst_names):
            choices_hint = " and ".join(f'"Match {s.name} to {s.name}."' for s in src_slots)
            return None, (
                f'Parameter positions and parameter names disagree ({", ".join(s.name for s in src_slots)} '
                f'vs {", ".join(d.name for d in dst_slots)}). State your choice: {choices_hint}.'
            ), [f"Match {s.name} to {s.name}." for s in src_slots]

    for d_slot in dst_slots:
        if d_slot.slot_id in transfers_by_dst:
            continue
        exact_hits = [s for s in src_slots if s.slot_id not in used_src_ids and s.canonical == d_slot.canonical]
        if len(exact_hits) == 1:
            s_slot = exact_hits[0]
            lit = opt_default_map.get((s_slot.slot_id, d_slot.slot_id))
            transfer, err, status = _check_type_transfer(comp_a, comp_b, s_slot, d_slot, choices, lit)
            if err is not None:
                if status == "incompatible":
                    refusals.append(
                        f'Source "{s_slot.name}" ({comp_a.type_text(s_slot.type_key)}) and '
                        f'target "{d_slot.name}" ({comp_b.type_text(d_slot.type_key)}) share a name '
                        f'with incompatible types or units.'
                    )
                else:
                    refusals.append(err)
                continue
            transfers_by_dst[d_slot.slot_id] = Transfer(
                target_slot=transfer.target_slot,
                source_slot=transfer.source_slot,
                matched_by="exact_name",
                scale_factor=transfer.scale_factor,
                currency_rate=transfer.currency_rate,
                target_currency=transfer.target_currency,
                optional_default=transfer.optional_default,
                unit_note=transfer.unit_note,
            )
            used_src_ids.add(s_slot.slot_id)
        elif len(exact_hits) > 1:
            opts = [f"Match {s.param_name}'s {s.name} to {d_slot.name}." for s in exact_hits]
            suggested_choices.extend(opts)
            refusals.append(
                f'Target "{d_slot.name}" matches more than one source property with the same name. '
                f'State your choice: {" or ".join(repr(o) for o in opts)}'
            )

    if refusals:
        return None, " ".join(refusals), suggested_choices

    remaining_dst = [d for d in dst_slots if d.slot_id not in transfers_by_dst]
    remaining_src = [s for s in src_slots if s.slot_id not in used_src_ids]

    candidates_per_dst: dict[str, list[tuple[Slot, Transfer | None, str | None, str]]] = {}
    for d_slot in remaining_dst:
        fits = []
        for s_slot in remaining_src:
            lit = opt_default_map.get((s_slot.slot_id, d_slot.slot_id))
            transfer, err, status = _check_type_transfer(comp_a, comp_b, s_slot, d_slot, choices, lit)
            if status in ("ok", "needs_choice", "lossy", "choice_error"):
                fits.append((s_slot, transfer, err, status))
        candidates_per_dst[d_slot.slot_id] = fits

    src_claim_counts: dict[str, int] = {}
    for fits in candidates_per_dst.values():
        for s_slot, _, _, _ in fits:
            src_claim_counts[s_slot.slot_id] = src_claim_counts.get(s_slot.slot_id, 0) + 1

    for d_slot in remaining_dst:
        fits = candidates_per_dst[d_slot.slot_id]
        if not fits:
            ex = _example_literal(comp_b, d_slot.type_key)
            choice_text = f"For missing {d_slot.name}, use {ex}."
            suggested_choices.append(choice_text)
            refusals.append(
                f'Target "{d_slot.name}" ({comp_b.type_text(d_slot.type_key)}) has no matching source property. '
                f'State a choice: "{choice_text}"'
            )
            continue
        if len(fits) > 1:
            names = ", ".join(s.name for s, _, _, _ in fits)
            opts = [f"Match {s.name} to {d_slot.name}." for s, _, _, _ in fits]
            suggested_choices.extend(opts)
            refusals.append(
                f'Target "{d_slot.name}" ({comp_b.type_text(d_slot.type_key)}) matches more than one '
                f'source property: {names}. State your choice: '
                + " or ".join(f'"{o}"' for o in opts)
            )
            continue
        s_slot, transfer, err, status = fits[0]
        if src_claim_counts.get(s_slot.slot_id, 0) > 1:
            choice_text = f"Match {s_slot.name} to {d_slot.name}."
            suggested_choices.append(choice_text)
            refusals.append(
                f'Source "{s_slot.name}" fits more than one target property. '
                f'State your choice: "{choice_text}"'
            )
            continue
        if err is not None:
            refusals.append(err)
            continue
        transfers_by_dst[d_slot.slot_id] = Transfer(
            target_slot=transfer.target_slot,
            source_slot=transfer.source_slot,
            matched_by="unique_type",
            scale_factor=transfer.scale_factor,
            currency_rate=transfer.currency_rate,
            target_currency=transfer.target_currency,
            optional_default=transfer.optional_default,
            unit_note=transfer.unit_note,
        )
        used_src_ids.add(s_slot.slot_id)

    if refusals:
        return None, " ".join(refusals), suggested_choices

    omit_ids: set[str] = set()
    for o_ref in pair_omits:
        s_slot, s_err = _find_slot_by_ref(o_ref, src_slots)
        if s_err is not None:
            return None, f'Omit choice "{o_ref}" failed: {s_err}', []
        if s_slot.slot_id in used_src_ids:
            return None, f'Source "{s_slot.name}" is both matched and omitted.', []
        omit_ids.add(s_slot.slot_id)

    unmatched_sources = [s for s in src_slots if s.slot_id not in used_src_ids and s.slot_id not in omit_ids]
    if unmatched_sources:
        for s_slot in unmatched_sources:
            choice_text = f"Omit {s_slot.name}."
            suggested_choices.append(choice_text)
            refusals.append(
                f'Source "{s_slot.name}" ({comp_a.type_text(s_slot.type_key)}) is not used by the target '
                f'and would be dropped. State your choice: "{choice_text}"'
            )
        return None, " ".join(refusals), suggested_choices

    ordered_transfers = tuple(transfers_by_dst[d.slot_id] for d in dst_slots)
    omitted_slots = tuple(s for s in src_slots if s.slot_id in omit_ids)

    src_dims = set()
    for p in left.params:
        plain = base(p.type)
        kind = comp_a.kinds.get(plain)
        if kind is not None and kind.is_record:
            for ftype in kind.fields.values():
                under, _ = _unwrap_refinement(comp_a, base(ftype))
                dims = dimensions_for_type(under)
                if dims and dims != (("time", 1),):
                    src_dims.add(dims)
        else:
            under, _ = _unwrap_refinement(comp_a, plain)
            dims = dimensions_for_type(under)
            if dims and dims != (("time", 1),):
                src_dims.add(dims)
    for t in ordered_transfers:
        if t.source_slot is not None:
            under, _ = _unwrap_refinement(comp_a, base(t.source_slot.type_key))
            dims = dimensions_for_type(under)
            if dims and dims != (("time", 1),):
                src_dims.add(dims)

    currencies = set()
    for s in src_slots:
        code = _currency_code(comp_a, _unwrap_refinement(comp_a, base(s.type_key))[0])
        if code and code != "USD":
            currencies.add(code)
    for d in dst_slots:
        code = _currency_code(comp_b, _unwrap_refinement(comp_b, base(d.type_key))[0])
        if code and code != "USD":
            currencies.add(code)

    src_unit_lines = _unit_declarations_for(comp_a, src_dims)
    cur_lines = _custom_currency_declarations(comp_a, currencies) + _custom_currency_declarations(comp_b, currencies)
    cur_lines = tuple(dict.fromkeys(cur_lines))

    return PairPlan(
        source=left,
        target=right,
        mode=mode,
        transfers=ordered_transfers,
        omitted_sources=omitted_slots,
        source_units_needed=src_unit_lines,
        target_units_needed=(),
        currencies_needed=cur_lines,
    ), None, []


def _chapter_import_spec(chapter_path: Path, adapter_folder: Path) -> tuple[str | None, str | None]:
    resolved_chapter = chapter_path.resolve()
    resolved_folder = adapter_folder.resolve()
    if resolved_chapter.suffix != ".english":
        return None, f'Chapter "{chapter_path.name}" must end with ".english".'
    stem = resolved_chapter.stem
    if not _CHAPTER_WORD_RE.fullmatch(stem):
        return None, (
            f'Chapter filename "{chapter_path.name}" must use letters and underscores only '
            f'so the adapter can import it.'
        )
    chapter_words = stem.replace("_", " ")
    if resolved_chapter.parent == resolved_folder:
        return f"the {chapter_words} chapter", None
    if resolved_chapter.parent.parent == resolved_folder:
        book_stem = resolved_chapter.parent.name
        if not _CHAPTER_WORD_RE.fullmatch(book_stem):
            return None, f'Book folder "{book_stem}" must use letters and underscores only.'
        book_words = book_stem.replace("_", " ")
        return f"the {chapter_words} chapter of the {book_words} book", None
    return None, (
        f'Place the adapter file in the same folder as "{chapter_path.name}" '
        f'(or one folder above it) so the adapter chapter can import it.'
    )


def _qualify_type_text(compiler, type_key: str, alias: str) -> str:
    opt_suffix = ", if any" if is_opt(type_key) else ""
    plain = base(type_key)
    if plain in compiler.kinds or plain in compiler.refinements:
        text = compiler.type_text(plain)
        return f"{alias}'s {text}{opt_suffix}"
    return compiler.type_text(type_key)


def _format_scale_expr(base_expr: str, factor: Fraction) -> str:
    if factor == 1:
        return base_expr
    if factor.denominator == 1:
        return f"{base_expr} * {factor.numerator}"
    if factor.numerator == 1:
        return f"{base_expr} / {factor.denominator}"
    return f"({base_expr} * {factor.numerator}) / {factor.denominator}"


def _format_rate_text(rate: Fraction) -> str:
    if rate.denominator == 1:
        return str(rate.numerator)
    dec = _format_decimal_or_int(rate)
    if dec is not None:
        return dec
    return f"({rate.numerator} / {rate.denominator})"


def _fresh_local(base_name: str, used: set[str]) -> str:
    candidate = base_name
    if candidate.casefold() not in used:
        used.add(candidate.casefold())
        return candidate
    for prefix in ("adapted ", "bridged ", "target ", "mapped "):
        candidate = prefix + base_name
        if candidate.casefold() not in used:
            used.add(candidate.casefold())
            return candidate
    words = ("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta")
    for w in words:
        candidate = f"adapted {base_name} {w}"
        if candidate.casefold() not in used:
            used.add(candidate.casefold())
            return candidate
    return f"adapted {base_name} extra"


def _clause_lines(operation, which: str) -> list[str]:
    clauses = tuple(getattr(operation, f"{which}_clauses", ()) or ())
    if not clauses:
        sym = getattr(operation, f"{which}_sym", None)
        line = getattr(operation, f"{which}_line", None)
        if sym is not None and line is not None:
            clauses = ((sym, line),)
    out = []
    for _, line in clauses:
        if line is not None:
            text = line.text.strip()
            if text and text not in out:
                out.append(text)
    return out


def _bridge_verb_name(left_name: str, right_name: str, used_names: set[str]) -> str:
    base_name = f"bridge {left_name}" if _norm(left_name) == _norm(right_name) else f"bridge {left_name} {right_name}"
    if base_name.casefold() not in used_names:
        used_names.add(base_name.casefold())
        return base_name
    for suffix in ("one", "two", "three", "four", "five", "six"):
        cand = f"{base_name} {suffix}"
        if cand.casefold() not in used_names:
            used_names.add(cand.casefold())
            return cand
    return base_name


def _param_signature_parts(endpoint, alias: str) -> str:
    compiler = endpoint.compiler
    parts = []
    for idx, param in enumerate(endpoint.params):
        t_text = _qualify_type_text(compiler, param.type, alias)
        piece = f"{_article(param.name)} {param.name} ({t_text})"
        if idx == 0 and not param.prep:
            parts.append(piece)
        else:
            parts.append(f"{param.prep} {piece}" if param.prep else piece)
    return " ".join(parts)


def _call_args_parts(endpoint, arg_exprs: list[str]) -> str:
    parts = []
    for idx, (param, expr) in enumerate(zip(endpoint.params, arg_exprs)):
        if idx == 0 and not param.prep:
            parts.append(expr)
        else:
            parts.append(f"{param.prep} {expr}" if param.prep else expr)
    return " ".join(parts)


def _source_slot_expr(slot: Slot, result_var: str | None) -> str:
    if slot.from_result:
        if slot.field_name is None:
            return f"the {result_var}"
        return f"the {result_var}'s {slot.field_name}"
    if slot.field_name is None:
        return f"the {slot.param_name}"
    return f"the {slot.param_name}'s {slot.field_name}"


def _render_record_ctor(alias: str, record_word: str, field_pairs: list[tuple[str, str]]) -> str:
    if len(field_pairs) == 1:
        f, expr = field_pairs[0]
        return f"a {alias}'s {record_word} whose {f} is {expr}"
    if len(field_pairs) == 2:
        (f1, e1), (f2, e2) = field_pairs
        return f"a {alias}'s {record_word} whose {f1} is {e1} and whose {f2} is {e2}"
    head = f"a {alias}'s {record_word} whose {field_pairs[0][0]} is {field_pairs[0][1]}"
    middle = [f", {f} is {e}" for f, e in field_pairs[1:-1]]
    last = f", and {field_pairs[-1][0]} is {field_pairs[-1][1]}"
    return head + "".join(middle) + last


def render_adapter_chapter(
    plans: list[PairPlan],
    source_a: str,
    source_b: str,
    import_a: str,
    import_b: str,
    *,
    same_chapter: bool = False,
) -> str:
    """Emit a deterministic, ordinary-English adapter chapter pinning both contracts."""
    pin_a = canonical_chapter_pin(source_a)
    pin_b = canonical_chapter_pin(source_b)
    target_alias = "Source" if same_chapter else "Target"

    header = []
    seen_header = set()
    for plan in plans:
        for line in (*plan.source_units_needed, *plan.currencies_needed):
            if line not in seen_header:
                seen_header.add(line)
                header.append(line)

    lines = list(header)
    lines.append(f'Use {import_a} as Source (pinned "{pin_a}").')
    if not same_chapter:
        lines.append(f'Use {import_b} as Target (pinned "{pin_b}").')

    ordered_plans = sorted(plans, key=lambda p: (_norm(p.source.name), _norm(p.target.name)))
    used_verb_names: set[str] = set()

    for plan in ordered_plans:
        lines.append("")
        left, right = plan.source, plan.target
        comp_a, comp_b = left.compiler, right.compiler
        used_locals = {p.name.casefold() for p in left.params}
        if plan.mode == "workout_to_workout":
            ret_text = _qualify_type_text(comp_b, right.operation.type, target_alias)
            sig = _param_signature_parts(left, "Source")
            wname = _bridge_verb_name(left.name, right.name, used_verb_names)
            sig_part = f" {sig}" if sig else ""
            lines.append(f"To work out the {wname} ({ret_text}){sig_part}:")
            for clause in _clause_lines(left.operation, "pre"):
                lines.append(f"  {clause}")
            src_args = _call_args_parts(left, [f"the {p.name}" for p in left.params])
            src_call = f"Source's {left.name}" + (f" {src_args}" if src_args else "")
            src_res_var = _fresh_local("source result", used_locals)
            src_res_type = _qualify_type_text(comp_a, left.operation.type, "Source")
            lines.append(f"  Let the {src_res_var} ({src_res_type}) be {src_call}.")
            target_arg_exprs, prep_lines = _render_target_args(plan, comp_b, target_alias, None, used_locals)
            lines.extend(prep_lines)
            tgt_args = _call_args_parts(right, target_arg_exprs)
            tgt_call = f"{target_alias}'s {right.name}" + (f" {tgt_args}" if tgt_args else "")
            lines.append(f"  The answer is {tgt_call}.")
            continue

        vname = _bridge_verb_name(left.name, right.name, used_verb_names)
        sig = _param_signature_parts(left, "Source")
        sig_part = f" {sig}" if sig else ""
        lines.append(f"To {vname}{sig_part}:")
        lines.append("  This verb changes nothing.")
        for clause in _clause_lines(left.operation, "pre"):
            fixed = clause.replace("This value works only when", "This verb works only when", 1)
            lines.append(f"  {fixed}")
        if plan.mode == "verb_to_verb":
            for clause in _clause_lines(left.operation, "post"):
                lines.append(f"  {clause}")
            src_args = _call_args_parts(left, [f"the {p.name}" for p in left.params])
            src_call = f"In Source, {left.name}" + (f" {src_args}" if src_args else "") + "."
            lines.append(f"  {src_call}")
            result_var = None
        else:
            src_args = _call_args_parts(left, [f"the {p.name}" for p in left.params])
            src_call = f"Source's {left.name}" + (f" {src_args}" if src_args else "")
            result_var = _fresh_local("source result", used_locals)
            src_res_type = _qualify_type_text(comp_a, left.operation.type, "Source")
            lines.append(f"  Let the {result_var} ({src_res_type}) be {src_call}.")

        target_arg_exprs, prep_lines = _render_target_args(plan, comp_b, target_alias, result_var, used_locals)
        lines.extend(prep_lines)
        tgt_args = _call_args_parts(right, target_arg_exprs)
        tgt_call = f"In {target_alias}, {right.name}" + (f" {tgt_args}" if tgt_args else "") + "."
        lines.append(f"  {tgt_call}")

    return "\n".join(lines) + "\n"


def _render_target_args(plan: PairPlan, comp_b, target_alias: str, result_var: str | None,
                        used_locals: set[str]) -> tuple[list[str], list[str]]:
    transfers_by_param: dict[int, list[Transfer]] = {}
    for transfer in plan.transfers:
        transfers_by_param.setdefault(transfer.target_slot.param_index, []).append(transfer)

    prep_lines = []
    arg_exprs = []
    for idx, param in enumerate(plan.target.params):
        plain = base(param.type)
        kind = comp_b.kinds.get(plain)
        param_transfers = transfers_by_param.get(idx, [])
        if kind is not None and kind.is_record and not is_opt(param.type):
            field_pairs = []
            for transfer in param_transfers:
                expr, t_lines = _render_transfer_expr(transfer, comp_b, target_alias, result_var, used_locals)
                prep_lines.extend(t_lines)
                field_pairs.append((transfer.target_slot.field_name, expr))
            rec_var = _fresh_local(f"adapted {param.name}", used_locals)
            rec_type = _qualify_type_text(comp_b, param.type, target_alias)
            ctor = _render_record_ctor(target_alias, kind.word, field_pairs)
            prep_lines.append(f"  Let the {rec_var} ({rec_type}) be {ctor}.")
            arg_exprs.append(f"the {rec_var}")
        else:
            transfer = param_transfers[0]
            expr, t_lines = _render_transfer_expr(transfer, comp_b, target_alias, result_var, used_locals)
            prep_lines.extend(t_lines)
            arg_exprs.append(expr)
    return arg_exprs, prep_lines


def _render_transfer_expr(transfer: Transfer, comp_b, target_alias: str, result_var: str | None,
                          used_locals: set[str]) -> tuple[str, list[str]]:
    dst = transfer.target_slot
    dst_type_text = _qualify_type_text(comp_b, dst.type_key, target_alias)
    if transfer.missing_default is not None:
        local_name = _fresh_local(f"adapted {dst.name}", used_locals)
        return f"the {local_name}", [f"  Let the {local_name} ({dst_type_text}) be {transfer.missing_default}."]

    expr = _source_slot_expr(transfer.source_slot, result_var)
    needs_binding = False
    if transfer.optional_default is not None:
        expr = f"{expr} or else {transfer.optional_default}"
        needs_binding = True
    if transfer.scale_factor != 1:
        if transfer.optional_default is not None:
            inner_var = _fresh_local(f"present {dst.name}", used_locals)
            inner_type = _qualify_type_text(comp_b, dst.type_key, target_alias)
            scaled = _format_scale_expr(f"the {inner_var}", transfer.scale_factor)
            local_name = _fresh_local(f"adapted {dst.name}", used_locals)
            return f"the {local_name}", [
                f"  Let the {inner_var} ({inner_type}) be {expr}.",
                f"  Let the {local_name} ({dst_type_text}) be {scaled}.",
            ]
        expr = _format_scale_expr(expr, transfer.scale_factor)
        needs_binding = True
    if transfer.currency_rate is not None and transfer.target_currency is not None:
        rate_text = _format_rate_text(transfer.currency_rate)
        expr = f"{expr} converted to {transfer.target_currency} at {rate_text}"
        needs_binding = True
    if base(dst.type_key) in comp_b.refinements:
        ref_lines = []
        raw_expr = expr
        if needs_binding:
            raw_var = _fresh_local(f"checked {dst.name}", used_locals)
            raw_under, _ = _unwrap_refinement(comp_b, base(dst.type_key))
            raw_type_text = comp_b.type_text(raw_under) + (", if any" if is_opt(dst.type_key) else "")
            ref_lines.append(f"  Let the {raw_var} ({raw_type_text}) be {raw_expr}.")
            raw_expr = f"the {raw_var}"
        conds, _ = _refinement_bound_conditions(comp_b, raw_expr, dst.type_key)
        for cond in conds or ():
            if is_opt(dst.type_key):
                ref_lines.append(f"  In every case, {raw_expr} is nothing or {cond}.")
            else:
                ref_lines.append(f"  In every case, {cond}.")
        local_name = _fresh_local(f"adapted {dst.name}", used_locals)
        ref_lines.append(f"  Let the {local_name} ({dst_type_text}) be {raw_expr}.")
        return f"the {local_name}", ref_lines

    if needs_binding:
        local_name = _fresh_local(f"adapted {dst.name}", used_locals)
        return f"the {local_name}", [f"  Let the {local_name} ({dst_type_text}) be {expr}."]
    return expr, []


def _extract_private_literals(source: str, compiler) -> set[str]:
    private_names = set()
    for kind in compiler.kinds.values():
        for fname in getattr(kind, "private_fields", ()):
            private_names.add(fname.casefold())
    if not private_names:
        return set()
    literals = set()
    for line in source.splitlines():
        low = line.casefold()
        if any(re.search(rf"\b{re.escape(name)}\b", low) for name in private_names):
            for match in re.finditer(r'"([^"\\]*(?:\\.[^"\\]*)*)"', line):
                val = match.group(1)
                if len(val) >= 3:
                    literals.add(val)
    return literals


def _scrub_private_text(text: str | None, secrets: set[str], has_private: bool) -> str | None:
    if text is None:
        return None
    if has_private:
        for secret in secrets:
            if secret and secret in text:
                return "Refused because private data cannot leave its program or appear in diagnostics."
    return text


def verify_and_write_adapter(
    plans: list[PairPlan],
    source_a: str,
    source_b: str,
    *,
    path_a: str,
    path_b: str,
    adapter_path: str | None = None,
    private_literals: set[str] | None = None,
    has_private: bool = False,
) -> dict:
    """Render, compile, prove, and optionally write an adapter chapter."""
    secrets = private_literals or set()
    pa = Path(path_a)
    pb = Path(path_b)
    same_chapter = os.path.normcase(os.path.abspath(pa)) == os.path.normcase(os.path.abspath(pb))

    if adapter_path is not None:
        out_path = Path(adapter_path).resolve()
        if out_path.exists():
            return {
                "status": "refused",
                "reason": f'Refused to overwrite existing file "{out_path}". Choose a new path.',
                "proofs": [],
                "source": None,
                "written_path": None,
                "sha256": None,
            }
        import_a, err_a = _chapter_import_spec(pa, out_path.parent)
        if err_a is not None:
            return {
                "status": "refused",
                "reason": err_a,
                "proofs": [],
                "source": None,
                "written_path": None,
                "sha256": None,
            }
        import_b, err_b = (import_a, None) if same_chapter else _chapter_import_spec(pb, out_path.parent)
        if err_b is not None:
            return {
                "status": "refused",
                "reason": err_b,
                "proofs": [],
                "source": None,
                "written_path": None,
                "sha256": None,
            }
        adapter_folder = out_path.parent
        adapter_name = str(out_path)
        reader = None
    else:
        adapter_folder = pa.resolve().parent
        import_a, err_a = _chapter_import_spec(pa, adapter_folder)
        import_b, err_b = (import_a, None) if same_chapter else _chapter_import_spec(pb, adapter_folder)
        if err_a is None and err_b is None:
            resolved_a = os.path.normcase(os.path.abspath(pa))
            resolved_b = os.path.normcase(os.path.abspath(pb))
            adapter_name = str(adapter_folder / "adapter.english")

            def reader(target_path):
                key = os.path.normcase(os.path.abspath(target_path))
                if key == resolved_a:
                    return source_a
                if key == resolved_b:
                    return source_b
                return Path(target_path).read_text(encoding="utf-8")
        else:
            import_a = "the source side chapter"
            import_b = "the source side chapter" if same_chapter else "the target side chapter"
            adapter_name = str(adapter_folder / "adapter.english")
            key_a = os.path.normcase(os.path.abspath(adapter_folder / "source_side.english"))
            key_b = os.path.normcase(os.path.abspath(adapter_folder / "target_side.english"))

            def reader(target_path):
                key = os.path.normcase(os.path.abspath(target_path))
                if key == key_a:
                    return source_a
                if key == key_b:
                    return source_b
                return Path(target_path).read_text(encoding="utf-8")

    adapter_source = render_adapter_chapter(
        plans, source_a, source_b, import_a, import_b, same_chapter=same_chapter
    )
    for secret in secrets:
        if secret and secret in adapter_source:
            return {
                "status": "refused",
                "reason": "Refused because private data would appear in the generated adapter.",
                "proofs": [],
                "source": None,
                "written_path": None,
                "sha256": None,
            }

    try:
        results, _, _ = prove_source(
            adapter_source, folder=adapter_folder, name=adapter_name, read=reader
        )
    except EnglishError as error:
        msg = _scrub_private_text(getattr(error, "message", str(error)), secrets, has_private)
        return {
            "status": "refused",
            "reason": f"The generated adapter failed to compile: {msg}",
            "proofs": [],
            "source": None,
            "written_path": None,
            "sha256": None,
        }

    proof_records = []
    failures = []
    for item in results:
        line_no = item.line.number if item.line is not None else None
        sentence = item.line.text.strip() if item.line is not None else None
        message = _scrub_private_text(item.message, secrets, has_private)
        sentence = _scrub_private_text(sentence, secrets, has_private)
        entry = {
            "status": item.status,
            "line": line_no,
            "sentence": sentence,
            "message": message,
        }
        proof_records.append(entry)
        if item.status != "holds":
            failures.append(entry)

    if failures:
        first = failures[0]
        where_part = f'line {first["line"]} ({first["sentence"]})' if first["line"] and first["sentence"] else "adapter"
        reason = f'Adapter proof failed at {where_part}: {first["message"]}'
        return {
            "status": "refused",
            "reason": reason,
            "proofs": proof_records,
            "source": None,
            "written_path": None,
            "sha256": None,
        }

    digest = hashlib.sha256(adapter_source.encode("utf-8")).hexdigest()
    written_path = None
    if adapter_path is not None:
        out_path = Path(adapter_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(out_path, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(adapter_source)
        except FileExistsError:
            return {
                "status": "refused",
                "reason": f'Refused to overwrite existing file "{out_path}". Choose a new path.',
                "proofs": proof_records,
                "source": None,
                "written_path": None,
                "sha256": None,
            }
        written_path = str(out_path)

    return {
        "status": "proved",
        "reason": f"Adapter compiled and passed all {len(proof_records)} proof obligation(s).",
        "proofs": proof_records,
        "source": adapter_source,
        "written_path": written_path,
        "sha256": digest,
    }


def format_connect_report(report: dict) -> str:
    """Render a connection report as plain human-readable text."""
    lines = []
    lines.append("Connection report" if report.get("code_generated") else "Read-only connection report")
    lines.append(f"Status: {report['status']}")
    for side, source_info in zip(("Source", "Target"), report["sources"]):
        lines.append(f"{side}: {source_info['path']} (SHA-256 {source_info['sha256']})")
    for candidate in report["candidates"]:
        lines.append("")
        lines.append(f"{candidate['from']} -> {candidate['to']}: {candidate['status']}")
        if candidate.get("reason"):
            lines.append(f"  {candidate['reason']}")
        if candidate.get("counterexample"):
            lines.append(f"  Counterexample: {candidate['counterexample']}")
        for mapping in (candidate.get("adapter") or {}).get("mappings") or ():
            if mapping.get("source") and mapping["source"] != mapping["target"]:
                guessed = mapping["matched_by"] == "unique_type"
                note = " (matched only because the types agree; check that they mean the same)" if guessed else ""
                lines.append(f"  {mapping['source']} becomes {mapping['target']}{note}.")
        for choice in candidate.get("choices_needed") or ():
            lines.append(f"  Choice: {choice}")
    if report.get("choices_needed"):
        lines.append("")
        lines.append("Choices required:")
        for choice in report["choices_needed"]:
            lines.append(f"  - {choice}")
    if report.get("reason"):
        lines.append(report["reason"])
    if report.get("code_generated") and report.get("adapter_written"):
        lines.append(
            f"Proved adapter chapter written to {report['adapter_written']} "
            f"(SHA-256 {report['adapter_sha256']})."
        )
    else:
        lines.append("No authority is transferred. No code was generated or run.")
    return "\n".join(lines)
