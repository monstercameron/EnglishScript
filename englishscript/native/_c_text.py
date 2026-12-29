from __future__ import annotations

from ..compiler import base, item_type
from .ir import UnsupportedSemanticsError

ORDERABLE = ("number", "money", "percent", "time", "text")


def _refuse(what, line=None):
    where = f" on line {line.number}" if getattr(line, "number", None) else ""
    error = UnsupportedSemanticsError(f"The native build doesn't support {what}{where} yet.")
    error.line = line
    raise error


class Text:
    """Letters, words, order and names, in the C translation."""

    supports = frozenset()

    def exact_text_words(self, type_, line, text):
        return self.temporary(f"es_text_words({self.value(text, line)})")

    def exact_text_letters(self, type_, line, text):
        return self.temporary(f"es_text_letters({self.value(text, line)})")

    def exact_text_lines(self, type_, line, text):
        return self.temporary(f"es_text_lines({self.value(text, line)})")

    def exact_item_of(self, type_, line, items, place):
        self.need_type(type_, line)
        target = self.value(items, line)
        index = self.value(place, line)
        return self.temporary(f"es_item_at_opt({target}, {index})")

    def exact_letter_of(self, type_, line, text, place):
        target = self.value(text, line)
        index = self.value(place, line)
        return self.temporary(f"es_letter_at({target}, {index})")

    def exact_text_as_number(self, type_, line, text):
        return self.temporary(f"es_text_as_number({self.value(text, line)})")

    def exact_find_by_name(self, type_, line, kind, name):
        if kind not in self.kind_ids:
            _refuse("looking up this kind by name", line)
        wanted = self.value(name, line)
        one = self.text(f'More than one {self.compiler.kinds[kind].word} is called "')
        return self.temporary(
            f"es_find_by_name({self.kind_ids[kind]}, {wanted}, {one}, {self.text(self.compiler.TWO_OF_A_NAME)})")

    def exact_text_case(self, type_, line, text, upper):
        fn = "es_text_upper" if upper else "es_text_lower"
        return self.temporary(f"{fn}({self.value(text, line)})")

    def exact_text_order(self, type_, line, left, right, phrase):
        first = self.value(left, line)
        second = self.value(right, line)
        op = "<" if phrase == "comes before" else ">"
        return f"es_bool(es_casefold_compare({first}, {second}) {op} 0)"

    def exact_median(self, type_, line, source):
        if base(type_) not in ("number", "money", "percent"):
            _refuse("this calculation", line)
        return self.temporary(f"es_median({self.value(source, line)})")

    def exact_power(self, type_, line, left, right):
        base_val = self.value(left, line)
        exp_val = self.value(right, line)
        return self.temporary(f"es_power({base_val}, {exp_val})")

    def exact_square_root(self, type_, line, value):
        return self.temporary(f"es_square_root({self.value(value, line)})")

    def value_SOrdered(self, sym, line):
        item = item_type(sym.type_)
        if not sym.keys:
            _refuse("putting this list in order", line)
        if sym.keys[0][0] is None:
            plain = base(self.compiler.runtime_type(item))
            if plain not in ORDERABLE and not self.compiler.is_measure_type(plain):
                _refuse("putting this list in order", line)
            source = self.value(sym.source, line)
            is_text = "true" if plain == "text" else "false"
            desc = "true" if sym.keys[0][1] else "false"
            return self.temporary(f"es_sort_values({source}, {is_text}, {desc})")
        kind = self.compiler.kinds.get(item)
        if kind is None:
            _refuse("putting this list in order", line)
        specs = []
        for fname, descending, _ in sym.keys:
            if fname in kind.fields:
                ftype = kind.fields[fname]
                how = ("record" if kind.is_record else "field", fname)
            elif fname in kind.props:
                prop = kind.props[fname]
                if prop.sym is None:
                    _refuse(f"ordering by the property {fname}, which is worked out,", line)
                ftype = prop.type
                how = ("prop", prop)
            elif fname == "name" and not kind.is_record:
                ftype = "text"
                how = ("name", fname)
            else:
                _refuse(f"ordering by the property {fname}", line)
            plain = base(self.compiler.runtime_type(ftype))
            if plain not in ORDERABLE and not self.compiler.is_measure_type(plain):
                _refuse(f"ordering by the property {fname}", line)
            specs.append((how, plain == "text", bool(descending)))
        source = self.temporary(self.value(sym.source, line))
        num_keys = len(specs)
        keys_buf = self.temporary(f"es_list_room(es_size({source}) * {num_keys})")
        at = self.fresh("at")
        with self.indented(f"for (size_t {at} = 0; {at} < es_size({source}); {at}++) {{"):
            thing = self.temporary(f"es_item({source}, {at})")
            for (tag, ref), _, _ in specs:
                if tag == "record":
                    val = self.temporary(f"es_record_field({thing}, {list(kind.fields).index(ref)})")
                elif tag == "field":
                    val = self.temporary(f"*es_field({thing}, {self.fields[ref]})")
                elif tag == "prop":
                    fn = self.about_one_thing("prop", ref, kind, ref.sym, False)
                    owner = thing if kind.is_record else f"es_alive({thing})"
                    val = self.temporary(f"{fn}({owner})")
                else:
                    val = self.temporary(f"es_thing_of(es_alive({thing}))->name")
                self.put(f"es_list_push({keys_buf}, {val});")
        text_arr = self.fresh("text_flags")
        desc_arr = self.fresh("desc_flags")
        self.put(f"bool {text_arr}[] = {{{', '.join('true' if t else 'false' for _, t, _ in specs)}}};")
        self.put(f"bool {desc_arr}[] = {{{', '.join('true' if d else 'false' for _, _, d in specs)}}};")
        made_order = "true" if num_keys > 1 and not kind.is_record else "false"
        return self.temporary(
            f"es_sort_by_keys({source}, ((es_items *){keys_buf}.u.object)->items, {num_keys}, {text_arr}, {desc_arr}, {made_order})"
        )
