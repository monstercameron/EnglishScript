from __future__ import annotations

import argparse
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
import sys

from . import compile_source
from ._migrations import Dataset, MigrationError
from .lexer import EnglishError


_REQUIRED_KEYS = frozenset({"entity", "version", "schema_pin", "records"})


def _unique_object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key "{key}".')
        result[key] = value
    return result


def _reject_nonfinite(constant):
    raise ValueError(f'Non-finite JSON number "{constant}" is not allowed.')


def _decode_value(value):
    if isinstance(value, list):
        return [_decode_value(item) for item in value]
    if isinstance(value, dict):
        if set(value) == {"numerator", "denominator"}:
            num, den = value["numerator"], value["denominator"]
            if (isinstance(num, int) and not isinstance(num, bool)
                    and isinstance(den, int) and not isinstance(den, bool) and den > 0):
                return Fraction(num, den)
        raise ValueError("Nested JSON objects are only allowed as exact rational numerator/denominator pairs.")
    return value


def _load_dataset(path: Path) -> Dataset:
    raw = path.read_text(encoding="utf-8-sig")
    data = json.loads(
        raw,
        parse_float=Decimal,
        parse_constant=_reject_nonfinite,
        object_pairs_hook=_unique_object_pairs,
    )
    if not isinstance(data, dict) or set(data) != _REQUIRED_KEYS:
        raise ValueError('Dataset JSON must be an object with exactly "entity", "version", "schema_pin", and "records".')
    entity = data["entity"]
    version = data["version"]
    schema_pin = data["schema_pin"]
    records = data["records"]
    if not isinstance(entity, str) or not entity.strip():
        raise ValueError('Dataset "entity" must be non-empty text.')
    if not isinstance(version, str) or not version.strip():
        raise ValueError('Dataset "version" must be non-empty text.')
    if not isinstance(schema_pin, str) or not schema_pin.startswith("sha256:"):
        raise ValueError('Dataset "schema_pin" must be a "sha256:..." digest.')
    if not isinstance(records, list) or any(not isinstance(rec, dict) for rec in records):
        raise ValueError('Dataset "records" must be a JSON list of record objects.')
    decoded = tuple({k: _decode_value(v) for k, v in rec.items()} for rec in records)
    return Dataset(entity, version, schema_pin, decoded)


def _terminating_decimal_text(value: Fraction) -> str | None:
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
    scale = max(twos, fives)
    scaled = value.numerator * (5 ** (scale - twos)) * (2 ** (scale - fives))
    sign = "-" if scaled < 0 else ""
    digits = str(abs(scaled)).rjust(scale + 1, "0")
    whole = digits[:-scale]
    frac = digits[-scale:].rstrip("0")
    return f"{sign}{whole}.{frac}" if frac else f"{sign}{whole}"


def _encode_json(value, indent=0) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Cannot serialize non-finite Decimal.")
        return format(value, "f")
    if isinstance(value, Fraction):
        text = _terminating_decimal_text(value)
        if text is not None:
            return text
        return _encode_json({"numerator": value.numerator, "denominator": value.denominator}, indent)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        inner = indent + 2
        pad = " " * inner
        close = " " * indent
        items = ",\n".join(f"{pad}{_encode_json(item, inner)}" for item in value)
        return f"[\n{items}\n{close}]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        inner = indent + 2
        pad = " " * inner
        close = " " * indent
        items = ",\n".join(
            f"{pad}{json.dumps(k, ensure_ascii=False)}: {_encode_json(v, inner)}"
            for k, v in value.items()
        )
        return f"{{\n{items}\n{close}}}"
    raise ValueError(f"Unsupported value type {type(value).__name__} in migrated record.")


def _serialize_dataset(dataset: Dataset) -> str:
    payload = {
        "entity": dataset.entity,
        "version": dataset.version,
        "schema_pin": dataset.schema_pin,
        "records": list(dataset.records),
    }
    return _encode_json(payload, 0) + "\n"


def main(argv=None) -> int:
    """Run verified EnglishScript schema migrations on a JSON Dataset file."""
    parser = argparse.ArgumentParser(
        prog="python -m englishscript migrate",
        description="Apply verified EnglishScript Upgrade rules to a JSON Dataset file without overwriting the input.",
    )
    parser.add_argument("upgrades", metavar="UPGRADES", help="path to the .english file holding Upgrade blocks")
    parser.add_argument("data", metavar="DATA", help="path to the input Dataset JSON file")
    parser.add_argument("--to", dest="to_version", metavar="VERSION",
                        help="target schema version (required when chaining multiple upgrades)")
    parser.add_argument("--output", "-o", required=True, metavar="OUTPUT",
                        help="new output JSON file path (refuses to overwrite existing files)")
    parser.add_argument("--json", action="store_true", help="say a refusal as data")
    args = parser.parse_args(argv)

    upgrades_path = Path(args.upgrades).resolve()
    data_path = Path(args.data).resolve()
    output_path = Path(args.output).resolve()

    if output_path == data_path or output_path == upgrades_path:
        print("Migration refused: output path must not overwrite an input file.", file=sys.stderr)
        return 1
    if output_path.exists():
        print(f"Migration refused: output file {output_path} already exists and will not be overwritten.", file=sys.stderr)
        return 1
    if not output_path.parent.exists() or not output_path.parent.is_dir():
        print(f"Migration refused: output directory {output_path.parent} does not exist.", file=sys.stderr)
        return 1

    try:
        source = upgrades_path.read_text(encoding="utf-8-sig")
        program = compile_source(source, str(upgrades_path.parent), str(upgrades_path))
        dataset = _load_dataset(data_path)
        migrated = program.migrate(dataset, to_version=args.to_version)
        rendered = _serialize_dataset(migrated)
        with output_path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
    except FileExistsError:
        print(f"Migration refused: output file {output_path} already exists and will not be overwritten.", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, ValueError, MigrationError, EnglishError) as error:
        message = error.message if isinstance(error, EnglishError) else str(error)
        print(f"Migration refused: {message}", file=sys.stderr)
        return 1

    count = len(migrated.records)
    noun = "record" if count == 1 else "records"
    print(f"Migrated {count} {migrated.entity} {noun} from version {dataset.version} to version {migrated.version} into {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
