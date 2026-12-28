from __future__ import annotations

import datetime
from fractions import Fraction


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


def _quoted(text):
    from .c_program import quoted
    return quoted(text)


class Units:
    """Dates, times, measures and other currencies, in the C translation."""

    supports = frozenset()

    def _currency_slots(self):
        return self.__dict__.setdefault("_unit_currencies", {})

    def _currency_code(self, code, line=None):
        slots = self._currency_slots()
        if code not in slots:
            if len(slots) >= 128:
                _refuse("more than 128 currencies in one program", line)
            slots[code] = len(slots)
        return f"\\x{0x80 + slots[code]:02x}"

    def other_type(self, plain):
        """The letter `es_show` takes for a type the main translation doesn't know, or None."""
        if plain == "date":
            return "D"
        if plain == "time":
            return "T"
        if isinstance(plain, str) and "\0measure:" in plain:
            return self.measure_letter(plain)
        if plain in self.compiler.currencies:
            return self._currency_code(plain)
        return None

    def measure_letter(self, type_):
        """The letter `es_show` takes for a measure, or for a list, set or map of them; None for anything else."""
        def held(word, part):
            return part.startswith(word + "\0measure:")

        plain = self.compiler.runtime_type(type_).rstrip("?")
        if held("", plain):
            return "M"
        if held("list of ", plain):
            return "L"
        if held("set of ", plain):
            return "S"
        if plain.startswith("map from "):
            key, _, value = plain.removeprefix("map from ").partition("\0to\0")
            keys, values = held("", key), held("", value)
            return "B" if keys and values else "K" if keys else "V" if values else None
        return None

    def measure_fields_table(self):
        entries = [f"    {{{_quoted(owner)}, {_quoted(name)}, '{self.measure_letter(type_)}'}},"
                   for owner, fields in self.compiler.measure_fields().items()
                   for name, type_ in fields.items() if self.measure_letter(type_)]
        return ["const es_measure_field es_measure_fields[] = {", *entries, "    {0}", "};"]

    def other_constant(self, value, type_, line=None):
        if isinstance(value, datetime.date):
            return f"es_int({value.toordinal()})"
        return None

    def other_tables(self):
        slots = self._currency_slots()
        entries = []
        for code, _ in sorted(slots.items(), key=lambda pair: pair[1]):
            symbol, decimals = self.compiler.currencies[code]
            blank = symbol == ""
            c_symbol = "NULL" if not symbol else _quoted(symbol)
            entries.append(f"    {{{_quoted(code)}, {c_symbol}, {decimals}, {'true' if blank else 'false'}}},")
        entries.append("    {0}")
        return ["const es_currency es_currencies[] = {", *entries, "};", f"const int es_currency_count = {len(slots)};",
                *self.measure_fields_table()]

    def other_first_values(self):
        if not self._currency_slots():
            return []
        return ["    es_units_currencies(es_currencies, es_currency_count);"]

    def value_SConvert(self, sym, line):
        self.need_type(sym.target_type, line)
        amount = self.value(sym.amount, line)
        rate = self.value(sym.rate, line)
        return self.temporary(f"es_currency_convert({amount}, {rate})")

    def exact_date_shift(self, type_, line, date, days, sign):
        base_date = self.value(date, line)
        count = self.value(days, line)
        delta = count if sign == 1 else f"es_negative({count})"
        return self.temporary(f"es_date_add_days({base_date}, {delta})")

    def exact_date_diff(self, type_, line, start, end):
        first = self.value(start, line)
        second = self.value(end, line)
        return self.temporary(f"es_date_diff_days({first}, {second})")

    def exact_date_part(self, type_, line, date, part):
        return self.temporary(f"es_date_part({self.value(date, line)}, '{part[0]}')")

    def exact_date_from_text(self, type_, line, text):
        return self.temporary(f"es_date_parse({self.value(text, line)})")

    def exact_shown_in(self, type_, line, value, offset, scale, label):
        shown = self.value(value, line)
        off = self.constant(Fraction(offset), "number", line)
        scl = self.constant(Fraction(scale), "number", line)
        return self.temporary(f"es_shown_in({shown}, {off}, {scl}, {self.text(label)})")

    def exact_shown_per(self, type_, line, value, scale, currency, label):
        shown = self.value(value, line)
        scl = self.constant(Fraction(scale), "number", line)
        letter = self.shown_as(currency, line)
        return self.temporary(f"es_shown_per({shown}, {scl}, '{letter}', {self.text(label)})")
