from __future__ import annotations

from ..compiler import base, is_known_type, is_opt, unwrap_known


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


class Choices:
    """Choices with their own values, known values, map keys/values and character codes."""

    supports = frozenset()

    def is_payload_choice(self, sym):
        type_ = getattr(sym, "type_", None)
        if not type_:
            return False
        plain = base(self.compiler.runtime_type(type_))
        cset = self.compiler.choice_sets.get(plain)
        return cset is not None and bool(cset.payloads)

    def other_type(self, plain):
        cset = self.compiler.choice_sets.get(plain)
        if cset is not None and cset.payloads:
            return "C"
        if is_known_type(plain):
            inner = unwrap_known(plain)
            if inner not in ("unknown", "disputed"):
                self.need_type(inner)
            return "C"
        return super().other_type(plain)

    def value_STagged(self, sym, line):
        self.need_type(sym.choice_set, line)
        tag = self.text(sym.variant)
        if not sym.fields:
            return self.temporary(f"es_choice({tag}, NULL, NULL, 0)")
        names = [self.text(name) for name, _, _ in sym.fields]
        values = [self.value(val, line) for _, val, _ in sym.fields]
        name_arr = self.fresh("cnames")
        val_arr = self.fresh("cvals")
        self.put(f"esv {name_arr}[] = {{{', '.join(names)}}};")
        self.put(f"esv {val_arr}[] = {{{', '.join(values)}}};")
        return self.temporary(f"es_choice({tag}, {name_arr}, {val_arr}, {len(sym.fields)})")

    def choice_field(self, sym, line):
        owner = sym.target
        if is_opt(getattr(owner, "type_", "")):
            _refuse(f"the property {sym.prop}", line)
        target = self.value(owner, line)
        return self.temporary(f"es_choice_get({target}, {self.text(sym.prop)})")

    def value_SKnowledgeValue(self, sym, line):
        if sym.tag == "unknown":
            return self.temporary(f"es_choice({self.text('unknown')}, NULL, NULL, 0)")
        if sym.tag == "disputed":
            name_arr = self.fresh("cnames")
            val_arr = self.fresh("cvals")
            self.put(f"esv {name_arr}[] = {{{self.text('claims')}, {self.text('sources')}}};")
            self.put(f"esv {val_arr}[] = {{es_list(NULL, 0), es_list(NULL, 0)}};")
            return self.temporary(f"es_choice({self.text('disputed')}, {name_arr}, {val_arr}, 2)")
        _refuse("known values with a clock", line)

    def condition_SKnowledgeCheck(self, sym, line):
        value = self.temporary(self.value(sym.value, line))
        if sym.assumption:
            expected = self.value(sym.expected, line)
            result = self.test(
                f"es_choice_tag_is({value}, {self.text('unknown')}) || "
                f"(es_choice_tag_is({value}, {self.text('known')}) && "
                f"es_equal(es_choice_get({value}, {self.text('value')}), {expected}))"
            )
            return result
        if sym.wanted in ("unknown", "disputed"):
            check = f"es_choice_tag_is({value}, {self.text(sym.wanted)})"
        elif sym.wanted == "stale":
            check = "false"
        elif sym.wanted in ("known", "current"):
            if sym.expected is None:
                check = f"es_choice_tag_is({value}, {self.text('known')})"
            else:
                expected = self.value(sym.expected, line)
                check = (
                    f"es_choice_tag_is({value}, {self.text('known')}) && "
                    f"es_equal(es_choice_get({value}, {self.text('value')}), {expected})"
                )
        else:
            _refuse("this check on a known value", line)
        return self.test(f"!({check})" if sym.negated else check)

    def exact_map_keys(self, type_, line, mapping):
        return self.temporary(f"es_map_keys({self.value(mapping, line)})")

    def exact_map_values(self, type_, line, mapping):
        return self.temporary(f"es_map_values({self.value(mapping, line)})")

    def exact_character_code(self, type_, line, text):
        return self.temporary(f"es_char_code({self.value(text, line)})")
