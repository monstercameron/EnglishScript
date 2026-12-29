from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .. import _shown
from .._positions import SItemAt, SPositions
from ..compiler import (CALL_LIMIT, LOOP_LIMIT, PROBLEM, PROBLEM_ERROR, SOutput, base, is_list, is_map, is_opt, is_set,
                        item_type, map_types, set_item_type)
from ..lexer import PROBLEM_KINDS, PROBLEM_NAMES, RULES, EnglishError
from ..prover import (SAbs, SAdj, SAssign, SBetween, SBin, SBool, SCall, SCmp, SCollFirst, SCollLen, SCollUpdate, SCond,
                      SConst, SCreate, SEachValue, SFail, SField, SFilter, SIf, SIn, SInColl, SIsKind, SIsNone, SIsWhole,
                      SListLit, SLoop, SLoopCtrl, SMapGet, SMapLit, SMinMax, SMustSucceed, SNeg, SNoop, SNot, SOpaque, SOrElse,
                      SPromise, SQuant, SRecord, SRecordCopy, SRemove, SReturn, SRound, SSeq, SSetAdj, SSetLit, SStrConcat,
                      SStrFirstLast, SStrLen, SStrSlice, SStrTrim, STextTest, SThingGroup, STry, SVar, SWhether,
                      SWordCount, SWorkout, detail_of)
from ..runtime import ESMap, ESSet
from ._c_asking import Asking
from ._c_choices import Choices
from ._c_libraries import Libraries
from ._c_reactions import Reactions
from ._c_runtime import PROGRAM_PARTS, PROGRAM_RUNTIME, build_source
from ._c_text import Text
from ._c_time import Time
from ._c_undoing import Undoing
from ._c_units import Units
from ._parallel_loops import parallel_loop
from .ir import UnsupportedSemanticsError

TEACHINGS = ("rule_broken", "zero", "count", "missing_item", "removed", "depth", "loop_limit", "answer_paths", "fail",
             "rounding", "example", "keep_rounds", "time", "timeout", "interruption", "stuck", "strands")
SHOWN_AS = {"number": "n", "money": "m", "percent": "p", "truth": "b", "yes or no": "b", "text": "t"}
CONDITIONS = (SCmp, SBetween, SBool, SNot, SIn, SInColl, SIsNone, SIsKind, SIsWhole, SAdj, SQuant, STextTest, SPositions)
TEXT_TESTS = {"contains": "c", "starts with": "s", "ends with": "e"}
MARK_LIMIT = 64
SIZE_LIMIT = 200_000


@dataclass(frozen=True)
class CProgramBuild:
    output: Path
    source: str
    command: tuple


def refuse(what, line=None):
    where = f" on line {line.number}" if getattr(line, "number", None) else ""
    error = UnsupportedSemanticsError(f"The native build doesn't support {what}{where} yet.")
    error.line = line
    raise error


def quoted(text):
    out = []
    for byte in str(text).encode("utf-8"):
        out.append(chr(byte) if 32 <= byte < 127 and chr(byte) not in '"\\?' else f"\\{byte:03o}")
    return '"' + "".join(out) + '"'


def byte_string(letters):
    return '"' + "".join(f"\\{ord(letter):03o}" for letter in letters) + '"'


def identifier(text):
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_") or "x"


def flat(steps, line=None):
    for step in steps:
        if step is None:
            refuse("a sentence that the compiler can't describe exactly", line)
        if type(step) is SSeq:
            yield from flat(step.steps, line)
        else:
            yield step


def nodes(value):
    if isinstance(value, (tuple, list)):
        for part in value:
            yield from nodes(part)
    elif type(value).__name__.startswith("S") and hasattr(value, "__dataclass_fields__"):
        yield value
        for name in value.__dataclass_fields__:
            if name not in ("line", "proc", "workout"):
                yield from nodes(getattr(value, name))


def line_heads(line, source_name):
    if getattr(getattr(line, "source_map", None), "language", None) == "es":
        refuse("programs written in Spanish")

    def rendered(traced):
        error = EnglishError("\2", line, stage="run")
        if traced:
            error.trace.append(line)
        return error.render(source_name)

    note = re.search(r"\(while doing (.*)\)$", rendered(True).split("\2", 1)[1], re.M | re.S)
    place, _, after = note[1].partition(")\n  ")
    after = "".join(f"  {part}\n" for part in f"{after})".split("\n  ") if after and not part.startswith("The rule:"))
    return rendered(False).split("\n\n  \2")[0], place, after


def teaching(key):
    text = EnglishError("\2", stage="run", teach=key).render()
    return PROBLEM_KINDS.get(key, "failure"), text.split("\2", 1)[1].lstrip("\n")


class Function:
    def __init__(self, names, answers=False):
        self.names = dict(names)
        self.locals = 0
        self.answers = answers
        self.leaving = []
        self.trying = 0
        self.lines = []
        self.depth = 1
        self.line = None
        self.temporaries = 0

    def local(self):
        self.locals += 1
        return f"v[{self.locals - 1}]"


class CProgram(Asking, Choices, Libraries, Text, Time, Undoing, Units, Reactions):
    def __init__(self, program, source_name):
        self.program = program
        self.compiler = program.compiler
        self.source_name = source_name
        self.count = 0
        self.line_numbers = {}
        self.texts = {}
        self.numbers = {}
        self.globals = {}
        self.fields = {}
        self.marks = {}
        self.rules = []
        self.problems = {}
        self.done = {}
        self.functions = []
        self.written = []
        self.declarations = []
        self.now = None

    def fresh(self, text="t"):
        self.count += 1
        return f"{identifier(text)}_{self.count}"

    def put(self, text):
        self.now.lines.append("    " * self.now.depth + text)
        if self.count > SIZE_LIMIT:
            refuse("a program this large")

    @contextmanager
    def indented(self, opening, closing="}"):
        self.put(opening)
        self.now.depth += 1
        yield
        self.now.depth -= 1
        self.put(closing)

    def temporary(self, value, type_="esv"):
        name = self.fresh()
        self.put(f"{type_} {name} = {value};")
        return name

    @contextmanager
    def captured(self):
        lines, self.now.lines = self.now.lines, []
        found = []
        try:
            yield found
        finally:
            found.extend(self.now.lines)
            self.now.lines = lines

    def generate(self):
        self.survey()
        self.check_held_reactions()
        self.now = self.main = main = Function({})
        for step in self.program.steps:
            self.top_statement(getattr(step, "sym", None), getattr(step, "line", None))
        body = self.function_text("static void program(void)", main, -1, False, "es_leave(&f);")
        if self.has_time():
            entry = ["static void program_timed(void) { es_time_run(program); }", "",
                     "int main(int argc, char **argv) {", "    es_libraries_args(argc, argv);",
                     *self.keep_private(), *self.first_values(), "    return es_start(program_timed);", "}", ""]
        else:
            entry = ["int main(int argc, char **argv) {", "    es_libraries_args(argc, argv);",
                     *self.keep_private(), *self.first_values(), "    return es_start(program);", "}", ""]
        return "\n".join([*self.tables(), *self.declarations, "", *self.functions, *body, "", *entry])

    def keep_private(self):
        if not _shown.holds_private(self.compiler):
            return []
        sentences, names = _shown.program_words(self.compiler)
        listed = "\n".join(["", *sorted(sentences), ""])
        said = {}
        for number, open_to_all in self.compiler.said_sites:
            said[number] = said.get(number, True) and open_to_all()
        lines = "".join(f" {number} " for number, every in sorted(said.items()) if every)
        return [f"    es_keep_private({quoted(listed)}, {quoted(names)});", f"    es_said_lines({quoted(lines)});"]

    def survey(self):
        compiler = self.compiler
        self.survey_libraries()
        for name, what in (("reaction_effects", "reactions"), ("settled_effects", "reactions"),
                           ("settled_sym", "reactions"), ("keeper_effects", "values that are kept in step"),
                           ("keepers_sym", "values that are kept in step"), ("links", "linked values"),
                           ("unique_rules", "rules that a value is unique"), ("kept_things", "values that are kept in step"),
                           ("asks", "questions"), ("assumptions", "assumptions"),
                           ("formal_assumptions", "assumptions"), ("libraries", "libraries"),
                           ("has_revisions", "live revisions"), ("providers", "providers"),
                           ("authority_rules", "authorizations"), ("lifecycles", "lifecycles"),
                           ("kind_lifecycles", "lifecycles"), ("lifetimes", "values that expire"),
                           ("allowances", "allowances")):
            if getattr(compiler, name, None) and not any(name in part.supports for part in CProgram.__bases__):
                refuse(what)
        for question in getattr(getattr(compiler, "undecided", None), "questions", ()):
            if not question.decided:
                refuse("undecided questions", question.line)
        if getattr(compiler, "timed", False) and not any("timed" in part.supports for part in CProgram.__bases__) and not getattr(compiler, "parallel_safety_checks", ()):
            refuse("time")
        for name in ("amounts", "forgettable_fields", "expiring_fields"):
            if getattr(compiler.structured, name, None):
                refuse("units, forgetting or expiry in structured English")
        self.kinds = [kind for kind in compiler.kinds.values() if not kind.name.startswith("\0")]
        self.kind_ids = {kind.name: at for at, kind in enumerate(self.kinds)}
        keeps_ok = any("keeper_effects" in part.supports for part in CProgram.__bases__)
        for kind in self.kinds:
            if kind.history_rules or (kind.kept and not keeps_ok) or kind.components:
                refuse(f"what {kind.word} says about its history, kept values or parts", kind.line)
            for prop, type_ in kind.fields.items():
                self.fields.setdefault(prop, len(self.fields))
                self.need_type(type_, kind.line)
            for adjective in kind.adjectives.values():
                if adjective.stored:
                    self.marks.setdefault(adjective.mark, len(self.marks))
        for _, effects in compiler.reaction_effects:
            if effects.only_first:
                self.marks.setdefault(("first", id(effects.line)), len(self.marks))
        if len(self.marks) > MARK_LIMIT:
            refuse(f'more than {MARK_LIMIT} stored adjectives and reactions with "only the first time"')
        if max((len(kind.fields) for kind in self.kinds), default=0) > 120:
            refuse("a kind with more than 120 properties")
        self.ruled_fields = set()
        for step in self.program.steps:
            for node in nodes(getattr(step, "sym", None)):
                if type(node) is SNoop and detail_of(node).get("sentence") == "rule":
                    rule = detail_of(node)["rule"]
                    sym = rule.sym if rule.sym is not None else getattr(rule, "unless_nothing", None)
                    self.ruled_fields.add((rule.owner_kind, rule.prop))
                    for inner in nodes(sym):
                        if type(inner) is SField:
                            self.ruled_fields.add((rule.owner_kind, inner.prop))

    def is_thing(self, type_):
        kind = self.compiler.kinds.get(base(type_))
        return kind is not None and not kind.is_record

    def need_type(self, type_, line=None):
        plain = base(self.compiler.runtime_type(type_))
        if plain in SHOWN_AS or plain in self.kind_ids or plain == "nothing":
            return plain
        if plain in self.compiler.choice_sets and not self.compiler.choice_sets[plain].payloads:
            return plain
        if is_list(plain):
            return self.need_type(item_type(plain), line) and plain
        if is_set(plain):
            return self.need_type(set_item_type(plain), line) and plain
        if is_map(plain):
            return all(self.need_type(part, line) for part in map_types(plain)) and plain
        if self.other_type(plain):
            return plain
        refuse(f"values of the type {plain.lstrip(chr(0))}", line)

    def shown_as(self, type_, line=None):
        plain = self.need_type(type_, line)
        record = plain in self.kind_ids and not self.is_thing(plain)
        shape = self.shape(plain)
        if not shape:
            what = f"a {self.compiler.kinds[plain].word}" if record else self.compiler.describe(plain)
            refuse(f"showing {what}", line)
        if record:
            return "u"
        if len(shape) == 1:
            return shape if shape.isascii() else f"\\{ord(shape):03o}"
        shapes = self.composite_shapes()
        if shape not in shapes and len(shapes) == 31:
            refuse("showing more than 31 sorts of list, set and map", line)
        return f"\\{shapes.setdefault(shape, len(shapes) + 1):03o}"

    def composite_shapes(self):
        return self.__dict__.setdefault("_composite_shapes", {})

    def shape(self, type_, inside=()):
        """How a value of this type is shown: a letter for what it is, after a letter for each list, set or map
        it is held in. None where the built program can't show it."""
        plain = self.compiler.runtime_type(type_).rstrip("?")
        if plain in SHOWN_AS:
            return SHOWN_AS[plain]
        if is_list(plain) or is_set(plain):
            item = self.shape(item_type(plain) if is_list(plain) else set_item_type(plain), inside)
            return item and ("L" if is_list(plain) else "S") + item
        if is_map(plain):
            parts = [self.shape(part, inside) for part in map_types(plain)]
            return "P" + "".join(parts) if all(parts) else None
        if plain == "nothing" or self.is_thing(plain):
            return "t"
        if plain in self.compiler.choice_sets or plain in self.kind_ids:
            number = plain in self.compiler.choice_sets and self.set_number(plain)
            code = "C" + chr(number) if number else "t"
            if plain in inside:
                return code
            fields = [held for _, owner, _, held in self.held() if owner == plain]
            return code if all(self.shape(held, (*inside, plain)) for held in fields) else None
        letter = self.other_type(plain)
        return chr(0x80 + self._currency_slots()[plain]) if letter and plain in self.compiler.currencies else letter

    def held(self):
        """Each field of a record or choice: the word such a value begins with, its type, the field, what it holds."""
        for kind in self.compiler.kinds.values():
            if kind.is_record:
                for field, type_ in kind.fields.items():
                    yield kind.name, kind.name, field, self.compiler.runtime_type(type_)
        for name, choices in self.compiler.choice_sets.items():
            for tag, fields in choices.payloads.items():
                word = (choices.displays or choices.choices)[choices.choices.index(tag)]
                for field, type_ in fields.items():
                    yield word, name, field, self.compiler.runtime_type(type_)

    def shared_fields(self):
        """The fields that values beginning with one word hold as different types."""
        types = {}
        for word, _, field, type_ in self.held():
            types.setdefault((word, field), set()).add(type_)
        return {place for place, held in types.items() if len(held) > 1}

    def set_number(self, name):
        """The number a choice set goes by where its tags alone don't say how to show it, and otherwise 0."""
        shared = self.shared_fields()
        if not any(owner == name and (word, field) in shared for word, owner, field, _ in self.held()):
            return 0
        number = list(self.compiler.choice_sets).index(name) + 1
        return number if number < 255 else refuse(f"showing {self.compiler.describe(name)}")

    def held_tables(self):
        shared, entries = self.shared_fields(), {}
        for word, owner, field, type_ in self.held():
            shape = self.shape(type_)
            if not shape or shape in ("t", "n", "b"):
                continue
            number = 0
            if (word, field) in shared:
                number = self.set_number(owner) if owner in self.compiler.choice_sets else 255
            entries[f"    {{{quoted(word)}, {quoted(field)}, {number}, {byte_string(shape)}}},"] = None
        shapes = [f"    {byte_string(shape)}," for shape in self.composite_shapes()]
        return ["const es_held_field es_held_fields[] = {", *entries, "    {0}", "};",
                "const char *const es_shapes[] = {", *shapes, "    0", "};"]

    def line_id(self, line):
        if line is None:
            line = self.now.line
        if line is None:
            refuse("a sentence without a line")
        if id(line) not in self.line_numbers:
            self.line_numbers[id(line)] = (len(self.line_numbers), line)
        return self.line_numbers[id(line)][0]

    def text(self, value):
        value = str(value)
        if value not in self.texts:
            self.texts[value] = f"k[{len(self.texts)}]"
        return self.texts[value]

    def world_slot(self, key):
        if key not in self.globals:
            self.globals[key] = f"g[{len(self.globals)}]"
        return self.globals[key]

    def place(self, slot, line=None):
        if slot in self.now.names:
            return self.now.names[slot]
        if slot in self.compiler.globals.names:
            return self.world_slot(slot)
        refuse(f"the name {str(slot).lstrip(chr(0))} here", line)

    def make_local(self, slot):
        if slot not in self.now.names:
            self.now.names[slot] = self.now.local()
        return self.now.names[slot]

    def is_global(self, slot):
        return slot not in self.now.names and slot in self.compiler.globals.names

    def store(self, slot, value, line, new=False):
        if self.is_global(slot):
            self.put(f"es_write(&{self.place(slot, line)}, {value});")
            return
        place = self.make_local(slot) if new else self.place(slot, line)
        for written in self.written:
            written.add(slot)
        self.put(f"es_{'write_local' if self.now.trying else 'set'}(&{place}, {value});")

    def constant(self, value, type_, line=None):
        if value is None:
            if is_opt(type_) or type_ == "nothing" or not type_:
                return "es_nothing()"
            if is_list(type_):
                return "es_list(NULL, 0)"
            if is_set(type_):
                return "es_set_of(NULL, 0)"
            if is_map(type_):
                return "es_map()"
            return "es_nothing()"
        if self.is_thing(type_) and isinstance(value, str):
            return self.world_slot(("thing", value))
        if isinstance(value, bool):
            return f"es_bool({'true' if value else 'false'})"
        if isinstance(value, (int, Fraction)):
            value = Fraction(value)
            if abs(value.numerator) >= 2 ** 63 or value.denominator >= 2 ** 32:
                return self.large(value)
            return f"es_ratio(INT64_C({value.numerator}), {value.denominator}u)"
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, tuple):
            return self.collected("es_list", [self.constant(item, item_type(type_), line) for item in value])
        if isinstance(value, ESSet):
            return self.collected("es_set_of", [self.constant(item, set_item_type(type_), line) for item in value])
        if isinstance(value, ESMap) and not len(value):
            return "es_map()"
        other = self.other_constant(value, type_, line)
        if other is not None:
            return other
        refuse("this written value", line)

    def large(self, value):
        """A number too long for a C constant, made from its digits when the program starts."""
        key = (value.numerator, value.denominator)
        if key not in self.numbers:
            self.numbers[key] = f"big[{len(self.numbers)}]"
        return self.numbers[key]

    def collected(self, maker, items):
        if not items:
            return self.temporary(f"{maker}(NULL, 0)")
        array = self.fresh("items")
        self.put(f"esv {array}[] = {{{', '.join(items)}}};")
        return self.temporary(f"{maker}({array}, {len(items)})")

    def value(self, sym, line=None):
        handler = getattr(self, "value_" + type(sym).__name__, None)
        if handler is not None:
            return handler(sym, line)
        if isinstance(sym, CONDITIONS):
            return f"es_bool({self.condition(sym, line)})"
        refuse("this calculation", line)

    def value_SUnknown(self, sym, line):
        form, parts = detail_of(sym).get("exact") or refuse("this calculation", line)
        handler = getattr(self, "exact_" + form.replace(" ", "_"), None) or refuse("this calculation", line)
        return handler(sym.type_, line, *parts)

    def things(self, source, line):
        return self.group(source, line) if isinstance(source, dict) else self.value(source, line)

    def exact_condition(self, type_, line, test):
        return f"es_bool({self.condition(test, line)})"

    def exact_the_problem(self, type_, line):
        return self.place(PROBLEM, line)

    def exact_problem_kind(self, type_, line, name):
        if PROBLEM_ERROR not in self.now.names:
            refuse("asking what the problem is here", line)
        return f"es_bool({self.caught((name,), self.now.names[PROBLEM_ERROR][2])})"

    def exact_count(self, type_, line, source):
        return self.temporary(f"es_int((int64_t)es_size({self.things(source, line)}))")

    def exact_total_property(self, type_, line, source, slot, field):
        items, out = self.things(source, line), self.temporary("es_int(0)")
        with self.each(items, slot):
            value = self.value(field, line)
            self.put(f"if ({value}.tag != ES_NOTHING) {out} = es_add({out}, {value});")
        return out

    def exact_total(self, type_, line, source):
        return self.sum_of(self.value(source, line))

    def sum_of(self, items):
        out, at = self.temporary("es_int(0)"), self.fresh("at")
        self.put(f"for (size_t {at} = 0; {at} < es_size({items}); {at}++) {out} = es_add({out}, es_item({items}, {at}));")
        return out

    def exact_average(self, type_, line, source):
        items = self.temporary(self.value(source, line))
        total = self.sum_of(items)
        return self.temporary(f"es_size({items}) ? es_divide({total}, es_int((int64_t)es_size({items})), NULL) : es_nothing()")

    def exact_smallest(self, type_, line, source, sign="<"):
        if base(type_) not in ("number", "money", "percent") and not self.other_type(base(type_)):
            refuse("this calculation", line)
        items = self.value(source, line)
        out, at = self.temporary(f"es_size({items}) ? es_item({items}, 0) : es_nothing()"), self.fresh("at")
        with self.indented(f"for (size_t {at} = 1; {at} < es_size({items}); {at}++) {{"):
            self.put(f"if (es_compare(es_item({items}, {at}), {out}) {sign} 0) {out} = es_item({items}, {at});")
        return out

    def exact_largest(self, type_, line, source):
        return self.exact_smallest(type_, line, source, ">")

    def exact_last(self, type_, line, source):
        items = self.value(source, line)
        return self.temporary(f"es_size({items}) ? es_item({items}, es_size({items}) - 1) : es_nothing()")

    def exact_divisible(self, type_, line, left, right, hint):
        divisor = self.value(right, line)
        with self.indented(f"if (es_equal({divisor}, es_int(0))) {{"):
            self.put(f"es_fail({self.text('Nothing is divisible by zero.')}, {self.text(hint)}, ES_T_ZERO, true);")
        return self.temporary(f"es_bool(es_is_whole(es_divide({self.value(left, line)}, {divisor}, NULL)))")

    def exact_remainder(self, type_, line, left, right):
        value, divisor = self.value(left, line), self.value(right, line)
        return self.temporary(f"es_remainder({value}, {divisor})")

    def exact_rounded(self, type_, line, value, step, how):
        value, step = self.value(value, line), self.value(step, line)
        return self.temporary(f"es_rounded({value}, {step}, '{how[0]}')")

    def exact_joined(self, type_, line, source, between, item):
        shown = self.shown_as(item, line)
        between, items = self.value(between, line), self.value(source, line)
        return self.temporary(f"es_joined({items}, {between}, '{shown}')")

    def value_SConst(self, sym, line):
        return self.constant(sym.value, sym.type_, line)

    def value_SVar(self, sym, line):
        return self.place(sym.slot, line)

    def value_SField(self, sym, line):
        owner = sym.target
        type_ = getattr(owner, "type_", None)
        if type_ and self.is_payload_choice(owner):
            return self.choice_field(sym, line)
        kind = self.compiler.kinds.get(base(type_)) if type_ else None
        if kind is None or is_opt(type_):
            refuse(f"the property {sym.prop}", line)
        thing = self.value(owner, line)
        if kind.is_record and sym.prop in kind.fields:
            return self.temporary(f"es_record_field({thing}, {list(kind.fields).index(sym.prop)})")
        if sym.prop in kind.fields:
            return self.temporary(f"*es_field({thing}, {self.fields[sym.prop]})")
        if sym.prop in kind.props:
            prop = kind.props[sym.prop]
            if prop.sym is None:
                refuse(f"the property {sym.prop}, which is worked out,", line)
            name = self.about_one_thing("prop", prop, kind, prop.sym, False)
            return self.temporary(f"{name}({thing if kind.is_record else f'es_alive({thing})'})")
        if sym.prop == "name" and not kind.is_record:
            return self.temporary(f"es_thing_of(es_alive({thing}))->name")
        refuse(f"the property {sym.prop}", line)

    def about_one_thing(self, label, owner, kind, sym, truth):
        if id(owner) in self.done:
            return self.done[id(owner)]
        name = self.done[id(owner)] = self.fresh(f"{label}_{owner.name}")
        outer, self.now = self.now, Function({kind.name: "self", (getattr(owner, "owner_kind", None) or kind.name): "self"})
        self.now.line = getattr(owner, "line", None) or outer.line
        try:
            answer = self.condition(sym) if truth else self.value(sym)
            head = f"static {'bool' if truth else 'esv'} {name}(esv self)"
            self.put(f"{'bool' if truth else 'esv'} answer = {answer};")
            ending = "es_leave(&f);\n    return answer;" if truth else "return es_leave_with(&f, answer);"
            self.functions += self.function_text(head, self.now, -1, False, ending) + [""]
            self.declarations.append(head + ";")
        finally:
            self.now = outer
        return name

    def value_SNeg(self, sym, line):
        return self.temporary(f"es_negative({self.value(sym.inner, line)})")

    def value_SAbs(self, sym, line):
        return self.temporary(f"es_absolute({self.value(sym.inner, line)})")

    def value_SMinMax(self, sym, line):
        if "clamped" in detail_of(sym):
            value, low, high = (self.value(part, line) for part in detail_of(sym)["clamped"])
            return self.temporary(f"es_clamped({value}, {low}, {high}, '{self.shown_as(sym.type_, line)}')")
        left, right = self.value(sym.left, line), self.value(sym.right, line)
        if sym.op not in ("min", "max"):
            refuse("this calculation", line)
        return self.temporary(f"es_compare({right}, {left}) {'<' if sym.op == 'min' else '>'} 0 ? {right} : {left}")

    def value_SBin(self, sym, line):
        self.need_type(sym.type_, line)
        if sym.op == "/":
            right = self.value(sym.right, line)
            hint = detail_of(sym).get("hint")
            with self.indented(f"if (es_equal({right}, es_int(0))) {{"):
                said = self.text("I can't divide by zero.")
                self.put(f"es_fail({said}, {self.text(hint) if hint else 'es_nothing()'}, ES_T_ZERO, true);")
            left = self.value(sym.left, line)
            return self.temporary(f"es_divide({left}, {right}, {quoted(hint) if hint else 'NULL'})")
        operation = {"+": "es_add", "-": "es_subtract", "*": "es_multiply", "%": "es_remainder"}.get(sym.op)
        if operation is None:
            refuse("this calculation", line)
        left, right = self.value(sym.left, line), self.value(sym.right, line)
        return self.temporary(f"{operation}({left}, {right})")

    def value_SRound(self, sym, line):
        how = {"nearest": "n", "up": "u", "down": "d"}.get(sym.how) or refuse("this rounding", line)
        return self.temporary(f"es_rounded({self.value(sym.inner, line)}, es_int(1), '{how}')")

    def value_SWhether(self, sym, line):
        return f"es_bool({self.condition(sym.cond, line)})"

    def value_SCond(self, sym, line):
        test = self.condition(sym.cond, line)
        out = self.temporary("es_nothing()")
        with self.indented(f"if ({test}) {{", "} else {"):
            self.put(f"{out} = {self.value(sym.then_expr, line)};")
        self.now.lines.pop()
        with self.indented("} else {"):
            self.put(f"{out} = {self.value(sym.else_expr, line)};")
        return out

    def value_SOrElse(self, sym, line):
        out = self.temporary(self.value(sym.left, line))
        with self.indented(f"if ({out}.tag == ES_NOTHING) {{"):
            self.put(f"{out} = {self.value(sym.right, line)};")
        return out

    def value_SMustSucceed(self, sym, line):
        out = self.temporary(self.value(sym.inner, line))
        with self.indented(f"if ({out}.tag == ES_NOTHING) {{"):
            self.raise_named(detail_of(sym), line)
        return out

    def value_SStrConcat(self, sym, line):
        parts = [self.shown(part, type_, line) for part, type_ in sym.parts]
        if not parts:
            return self.text("")
        return self.collected("es_join", parts)

    def shown(self, sym, type_, line):
        how = self.shown_as(type_, line)
        return self.temporary(f"es_show({self.value(sym, line)}, '{how}')")

    def value_SStrLen(self, sym, line):
        return self.temporary(f"es_text_length({self.value(sym.expr, line)})")

    def value_SWordCount(self, sym, line):
        return self.temporary(f"es_word_count({self.value(sym.expr, line)})")

    def value_SStrTrim(self, sym, line):
        return self.temporary(f"es_text_trim({self.value(sym.expr, line)})")

    def value_SStrSlice(self, sym, line):
        low, high, text = (self.value(part, line) for part in (sym.start, sym.end, sym.expr))
        return self.temporary(f"es_text_slice({text}, {low}, {high})")

    def value_SStrFirstLast(self, sym, line):
        shown = detail_of(sym).get("shown") or refuse("this part of a text", line)
        count, text = self.value(sym.count, line), self.value(sym.expr, line)
        return self.temporary(f"es_text_end({text}, {count}, {'true' if sym.which == 'first' else 'false'}, {quoted(shown)})")

    def value_SListLit(self, sym, line):
        self.need_type(sym.type_, line)
        return self.collected("es_list", [self.value(item, line) for item in sym.items])

    def value_SSetLit(self, sym, line):
        self.need_type(sym.type_, line)
        return self.collected("es_set_of", [self.value(item, line) for item in sym.items])

    def value_SMapLit(self, sym, line):
        self.need_type(sym.type_, line)
        return self.temporary("es_map()")

    def value_SCollLen(self, sym, line):
        return self.temporary(f"es_int((int64_t)es_size({self.value(sym.target, line)}))")

    def value_SCollFirst(self, sym, line):
        items = self.value(sym.target, line)
        return self.temporary(f"es_size({items}) ? es_item({items}, 0) : es_nothing()")

    def value_SItemAt(self, sym, line):
        items, place = self.value(sym.target, line), self.value(sym.index, line)
        return self.temporary(f"es_item_at({items}, {place})")

    def value_SMapGet(self, sym, line):
        mapping, key = self.value(sym.mapping, line), self.value(sym.key, line)
        return self.temporary(f"es_map_get({mapping}, {key})")

    def value_SCollUpdate(self, sym, line):
        target = self.value(sym.target, line)
        shown = detail_of(sym).get("shown")
        simple = {"list_add": "es_list_add", "list_remove_val": "es_list_without", "set_add": "es_set_add",
                  "set_remove": "es_set_without", "map_remove": "es_map_without"}.get(sym.op)
        if simple:
            return self.temporary(f"{simple}({target}, {self.value(sym.arg1, line)})")
        if sym.op == "map_set":
            key, value = self.value(sym.arg1, line), self.value(sym.arg2, line)
            return self.temporary(f"es_map_set({target}, {key}, {value})")
        if not shown:
            refuse("this change to a list", line)
        if sym.op == "list_set_at":
            place = self.value(sym.arg1, line)
            self.put(f"es_list_set({target}, {place}, es_nothing(), {quoted(shown)});")
            return self.temporary(f"es_list_set({target}, {place}, {self.value(sym.arg2, line)}, {quoted(shown)})")
        if sym.op == "list_remove_at":
            return self.temporary(f"es_list_without_place({target}, {self.value(sym.arg1, line)}, {quoted(shown)})")
        if sym.op == "list_remove_end":
            last = "true" if sym.arg1.value == "last" else "false"
            return self.temporary(f"es_list_without_end({target}, {last}, {quoted(shown)})")
        refuse("this change to a list", line)

    def value_SFilter(self, sym, line):
        items = self.value(sym.source, line)
        chosen = self.temporary(f"es_list_room(es_size({items}))")
        with self.each(items, sym.var_slot) as item:
            with self.indented(f"if ({self.condition(sym.cond, line)}) {{"):
                self.put(f"es_list_push({chosen}, {item});")
        return self.temporary(f"es_as_set({chosen})") if is_set(sym.type_) else chosen

    def value_SEachValue(self, sym, line):
        items = self.value(sym.source, line)
        if sym.form in ("set", "list"):
            self.need_type(sym.type_, line)
            out = self.temporary(f"es_list_room(es_size({items}))")
        elif sym.form in ("sum", "total", "product"):
            out = self.temporary(f"es_int({int(sym.form == 'product')})")
        else:
            refuse("this way of working out a value for each item", line)
        with self.each(items, sym.var_slot):
            if sym.cond is not None:
                self.put(f"if (!({self.condition(sym.cond, line)})) continue;")
            value = self.value(sym.body, line)
            if sym.form in ("set", "list"):
                self.put(f"es_list_push({out}, {value});")
            else:
                self.put(f"{out} = {'es_multiply' if sym.form == 'product' else 'es_add'}({out}, {value});")
        return self.temporary(f"es_as_set({out})") if sym.form == "set" else out

    @contextmanager
    def each(self, items, slot):
        at = self.fresh("at")
        with self.indented(f"for (size_t {at} = 0; {at} < es_size({items}); {at}++) {{"):
            place = self.make_local(slot)
            self.put(f"es_set(&{place}, es_item({items}, {at}));")
            yield place

    def value_SThingGroup(self, sym, line):
        kind = item_type(sym.type_)
        if kind not in self.kind_ids:
            refuse("this group", line)
        if detail_of(sym).get("chosen"):
            refuse('"for each" over only some of a kind, inside a value', line)
        return self.temporary(f"es_group_list({self.kind_ids[kind]})")

    def value_SRecord(self, sym, line):
        if detail_of(sym).get("missing", True):
            refuse("this record", line)
        self.need_type(sym.kind, line)
        array = self.fresh("fields")
        values = [self.value(value, line) for _, value, _ in sym.fields]
        self.put(f"esv {array}[] = {{{', '.join(values) or 'es_nothing()'}}};")
        return self.temporary(f"es_record({self.kind_ids[sym.kind]}, {array}, {len(values)})")

    def value_SRecordCopy(self, sym, line):
        self.need_type(sym.kind, line)
        names = list(self.compiler.kinds[sym.kind].fields)
        source = self.value(sym.source, line)
        values = [self.value(value, line) for _, value, _ in sym.updates]
        places, array = self.fresh("places"), self.fresh("fields")
        self.put(f"int {places}[] = {{{', '.join(str(names.index(name)) for name, _, _ in sym.updates)}}};")
        self.put(f"esv {array}[] = {{{', '.join(values)}}};")
        return self.temporary(f"es_record_copy({source}, {places}, {array}, {len(values)})")

    def value_SWorkout(self, sym, line):
        workout = sym.workout
        name = self.callable(workout, line)
        args = [self.value(arg, line) for arg in sym.args]
        said = quoted(f'"The {workout.name}" keeps using itself; I stopped after {CALL_LIMIT} levels.')
        hint = quoted("Look for the case where it can give its answer without using itself.")
        self.put(f"es_deeper({CALL_LIMIT}, {said}, {hint});")
        return self.temporary(f"{name}({', '.join([*args, '-1'])})")

    def condition(self, sym, line=None):
        handler = getattr(self, "condition_" + type(sym).__name__, None)
        if handler is not None:
            return handler(sym, line)
        if sym is None:
            refuse("this condition", line)
        return f"es_true({self.value(sym, line)})"

    def test(self, value):
        return self.temporary(value, "bool")

    def condition_SCmp(self, sym, line):
        left, right = self.value(sym.left, line), self.value(sym.right, line)
        if sym.op in ("==", "!="):
            cmp_fn = "es_choice_tag_is" if (self.is_payload_choice(sym.left) or self.is_payload_choice(sym.right)) else "es_equal"
            return self.test(f"{'!' if sym.op == '!=' else ''}{cmp_fn}({left}, {right})")
        for side in (sym.left, sym.right):
            side_type = base(getattr(side, "type_", None) or "number")
            if side_type not in ("number", "money", "percent") and self.other_type(side_type) in (None, "C"):
                refuse("this comparison", line)
        if sym.op not in ("<", "<=", ">", ">="):
            refuse("this comparison", line)
        return self.test(f"es_compare({left}, {right}) {sym.op} 0")

    def condition_SBetween(self, sym, line):
        value, low = self.value(sym.val, line), self.value(sym.lo, line)
        out = self.test(f"es_compare({value}, {low}) >= 0")
        with self.indented(f"if ({out}) {{"):
            self.put(f"{out} = es_compare({value}, {self.value(sym.hi, line)}) <= 0;")
        return out

    def condition_SNot(self, sym, line):
        return f"!({self.condition(sym.inner, line)})"

    def condition_SBool(self, sym, line):
        if sym.op not in ("and", "or"):
            refuse("this condition", line)
        out = self.test(self.condition(sym.parts[0], line))
        going = out if sym.op == "and" else f"!{out}"
        for part in sym.parts[1:]:
            with self.captured() as lines:
                self.now.depth += 1
                found = self.condition(part, line)
                self.now.depth -= 1
            self.put(f"if ({going}) {{")
            self.now.lines += lines
            self.put(f"    {out} = {found};")
            self.put("}")
        return out

    def condition_SIn(self, sym, line):
        value = self.value(sym.val, line)
        cmp_fn = "es_choice_tag_is" if self.is_payload_choice(sym.val) else "es_equal"
        return "(" + " || ".join(f"{cmp_fn}({value}, {self.value(option, line)})" for option in sym.options) + ")"

    def condition_SInColl(self, sym, line):
        needle, container = self.value(sym.needle, line), self.value(sym.container, line)
        return self.test(f"es_in({needle}, {container})")

    def condition_SIsNone(self, sym, line):
        return self.test(f"{self.value(sym.target, line)}.tag == ES_NOTHING")

    def condition_SIsKind(self, sym, line):
        value = self.temporary(self.value(sym.target, line))
        if sym.kind == "\0thing":
            return self.test(f"{value}.tag != ES_NOTHING && es_alive({value}).tag == ES_THING")
        if sym.kind not in self.kind_ids:
            refuse("this question about a kind", line)
        return self.test(f"{value}.tag != ES_NOTHING && es_is_kind({value}, {self.kind_ids[sym.kind]})")

    def condition_SIsWhole(self, sym, line):
        return self.test(f"es_is_whole({self.value(sym.target, line)})")

    def condition_STextTest(self, sym, line):
        left, right = self.value(sym.left, line), self.value(sym.right, line)
        return self.test(f"es_text_test({left}, {right}, '{TEXT_TESTS[sym.op]}')")

    def condition_SAdj(self, sym, line):
        kind = self.compiler.kinds.get(base(sym.kind))
        adjective = kind.adjectives.get(sym.adj) if kind is not None else None
        if adjective is None or adjective.roles:
            refuse(f"the adjective {sym.adj}", line)
        return self.is_so(kind, adjective, self.value(sym.target, line), line)

    def is_so(self, kind, adjective, thing, line):
        if adjective.stored:
            return self.test(f"es_marked({thing}, {self.marks[adjective.mark]})")
        if adjective.sym is None:
            refuse(f"the adjective {adjective.name}, which is worked out,", line)
        name = self.about_one_thing("adjective", adjective, kind, adjective.sym, True)
        return self.test(f"{name}({thing if kind.is_record else f'es_alive({thing})'})")

    def condition_SQuant(self, sym, line):
        out = self.test("true" if sym.quant in ("every", "no") else "false")
        if sym.quant not in ("every", "no", "some"):
            refuse("this condition", line)
        if sym.domain == "exists":
            group = detail_of(sym).get("group") or refuse("this condition", line)
            size = f"es_size({self.group(group, line)})"
            return self.test(f"{size} {'==' if sym.quant == 'no' else '>'} 0")
        if sym.body_cond is None:
            refuse("this condition", line)
        if sym.domain == "coll":
            items = self.value(sym.coll_sym, line)
        elif sym.domain == "kind" and sym.kind_name in self.kind_ids:
            items = self.group({"kind": sym.kind_name, "adjectives": sym.adjs, "filters": (), "link": None}, line)
        else:
            refuse("this condition", line)
        with self.each(items, sym.var_slot):
            found = self.condition(sym.body_cond, line)
            with self.indented(f"if ({'!' if sym.quant == 'every' else ''}({found})) {{"):
                self.put(f"{out} = {'true' if sym.quant == 'some' else 'false'};")
                self.put("break;")
        return out

    def condition_SPositions(self, sym, line):
        low, high = self.value(sym.low, line), self.value(sym.high, line)
        first = f"es_negative(es_floor(es_negative({low})))" if sym.low_included else f"es_add(es_floor({low}), es_int(1))"
        last = f"es_floor({high})" if sym.high_included else f"es_subtract(es_negative(es_floor(es_negative({high}))), es_int(1))"
        at, end = self.temporary(first), self.temporary(last)
        out = self.test("false" if sym.quant == "some" else "true")
        with self.indented(f"for (; es_compare({at}, {end}) <= 0; {at} = es_add({at}, es_int(1))) {{"):
            self.put(f"es_set(&{self.make_local(sym.var_slot)}, {at});")
            found = self.condition(sym.body, line)
            with self.indented(f"if (({found}) == {'false' if sym.quant == 'every' else 'true'}) {{"):
                self.put(f"{out} = {'true' if sym.quant == 'some' else 'false'};")
                self.put("break;")
        return out

    def group(self, chosen, line):
        kind = self.compiler.kinds[chosen["kind"]]
        items = self.temporary(f"es_group_list({self.kind_ids[kind.name]})")
        if not (chosen["adjectives"] or chosen["filters"] or chosen["link"]):
            return items
        out = self.temporary(f"es_list_room(es_size({items}))")
        owner = self.temporary(f"es_alive({self.value(chosen['link'][1], line)})") if chosen["link"] else None
        at = self.fresh("at")
        with self.indented(f"for (size_t {at} = 0; {at} < es_size({items}); {at}++) {{"):
            thing = self.temporary(f"es_item({items}, {at})")
            if owner:
                self.put(f"if (!es_equal(*es_field({thing}, {self.fields[chosen['link'][0]]}), {owner})) continue;")
            for word in chosen["adjectives"]:
                adjective = kind.adjectives[word]
                self.put(f"if (!{self.is_so(kind, adjective, thing, line)}) continue;")
            for slot, test in chosen["filters"]:
                self.put(f"es_set(&{self.make_local(slot)}, {thing});")
                self.put(f"if (!({self.condition(test, line)})) continue;")
            self.put(f"es_list_push({out}, {thing});")
        return out

    def statements(self, steps, line=None):
        for step in flat(steps, line):
            self.statement(step, line)

    def statement(self, step, line=None):
        line = detail_of(step).get("line") or getattr(step, "line", None) or line
        handler = getattr(self, "statement_" + type(step).__name__, None)
        if handler is None:
            refuse("this sentence", line)
        outer, self.now.line = self.now.line, line
        if type(step) is not SPromise:
            self.put(f"es_line = {self.line_id(line)};")
        with self.indented("{"), self.sentence(step, line):
            handler(step, line)
        if not isinstance(step, (SReturn, SFail, SLoopCtrl, SPromise)):
            self.put("es_tidy(f.pool);")
        self.now.line = outer

    def statement_SPromise(self, step, line):
        if step.assumptions:
            refuse("a promise that rests on an assumption", line)

    def statement_SNoop(self, step, line):
        detail = detail_of(step)
        sentence = detail.get("sentence")
        if sentence == "blank line":
            self.put(f"es_say({self.text('')}, false);")
        elif sentence == "rule":
            self.state_rule(detail["rule"], line)
        elif sentence == "example" and step.exprs:
            self.example(step, detail["subject"], line)
        elif not self.other_noop(sentence, detail, line):
            refuse("this sentence", line)

    def example(self, step, subject, line):
        with self.indented(f"if (!({self.condition(step.exprs[0], line)})) {{"):
            hint = "es_nothing()"
            if subject is not None:
                text, sym, type_ = subject
                hint = self.collected("es_join", [self.text(f"In fact, {text} is "), self.shown(sym, type_, line), self.text(".")])
            self.put(f"es_fail({self.text('This example doesn' + chr(39) + 't hold.')}, {hint}, ES_T_EXAMPLE, false);")
        self.put("es_examples();")

    def state_rule(self, rule, line):
        kind = self.compiler.kinds[rule.owner_kind]
        sym = rule.sym if rule.sym is not None else getattr(rule, "unless_nothing", None)
        if sym is None:
            refuse(f'the rule "{rule.text}"', line)
        name = self.fresh("rule")
        outer, self.now = self.now, Function({kind.name: "self"})
        self.now.line = line
        try:
            if rule.sym is None:
                self.put(f"if (es_field(self, {self.fields[rule.prop]})->tag == ES_NOTHING) goto done;")
            self.put(f"answer = {self.condition(sym, line)};")
            head = f"static bool {name}(esv self)"
            self.now.lines.insert(0, "    bool answer = true;")
            self.functions += self.function_text(head, self.now, -1, False, "done: __attribute__((unused));\n    es_leave(&f);\n    return answer;") + [""]
            self.declarations.append(head + ";")
            self.declarations.append(f"static bool {name}_stated;")
        finally:
            self.now = outer
        self.rules.append((kind.name, name, rule))
        secret = "true" if rule.prop in kind.private_fields else "false"
        shown = self.shown_or_nothing(kind.fields[rule.prop])
        self.put(f"es_state_rule({self.kind_ids[kind.name]}, {len(self.rules) - 1}, &{name}_stated, {name}, "
                 f"{self.fields[rule.prop]}, '{shown}', {secret});")

    def shown_or_nothing(self, type_):
        return self.shown_as(type_)

    def statement_SAssign(self, step, line):
        if step.lifecycle_spec is not None:
            refuse("a change of a lifecycle", line)
        held_add = bool(detail_of(step).get("held_add")) and self.has_time() and self.time_shared()
        if step.target_kind == "var":
            self.need_type(step.val_type or "nothing", line)
            if self.grows_itself(step):
                place, item = self.place(step.target, line), self.value(step.expr.arg1, line)
                with self.indented(f"if (!es_list_grow(&{place}, {item})) {{"):
                    self.store(step.target, f"es_list_add({place}, {item})", line)
                return
            is_new = bool(step.name) or str(step.target).startswith("\0inside:")
            if held_add and not is_new and step.target not in self.now.names:
                place = self.place(step.target, line)
                old_v = self.now.local()
                self.put(f"es_set(&{old_v}, {place});")
                self.store(step.target, self.value(step.expr, line), line, new=False)
                self.put(f"es_time_note_add(&{place}, es_subtract({place}, {old_v}));")
                return
            self.store(step.target, self.value(step.expr, line), line, new=is_new)
            return
        kind = self.compiler.kinds.get(base(getattr(step.target, "type_", "") or ""))
        if step.target_kind != "field" or kind is None or kind.is_record or step.prop not in kind.fields:
            refuse("this change", line)
        if held_add:
            value = self.value(step.expr, line)
            thing = self.value(step.target, line)
            old_v = self.now.local()
            fid = self.fields[step.prop]
            self.put(f"es_set(&{old_v}, *es_field({thing}, {fid}));")
            self.change(kind, thing, step.prop, value, line)
            self.put(f"es_time_note_add(es_field({thing}, {fid}), es_subtract(*es_field({thing}, {fid}), {old_v}));")
            return
        value = self.value(step.expr, line)
        thing = self.value(step.target, line)
        self.change(kind, thing, step.prop, value, line)

    def grows_itself(self, step):
        added = step.expr
        return (type(added) is SCollUpdate and added.op == "list_add" and not step.name
                and type(added.target) is SVar and added.target.slot == step.target)

    def has_list_type(self, type_):
        plain = base(self.compiler.runtime_type(type_))
        if is_list(plain):
            return True
        if is_set(plain):
            return self.has_list_type(set_item_type(plain))
        if is_map(plain):
            return any(self.has_list_type(part) for part in map_types(plain))
        return False

    def change(self, kind, thing, prop, value, line=None):
        secret = "true" if prop in kind.private_fields else "false"
        type_ = kind.fields[prop]
        if prop not in kind.private_fields and self.has_list_type(type_) and any(
                (name, prop) in self.ruled_fields for name in self.compiler.ancestors(kind.name)):
            refuse(f"changing {prop} when {kind.word} has a rule", line)
        shown = "t" if is_list(type_) or is_set(type_) or is_map(type_) else self.shown_as(type_)
        self.put(f"es_change({thing}, {self.fields[prop]}, {value}, '{shown}', {secret});")

    def statement_SSetAdj(self, step, line):
        kind = self.compiler.kinds.get(base(getattr(step.target, "type_", "") or ""))
        adjective = kind.adjectives.get(step.adj) if kind is not None else None
        if adjective is None or not adjective.stored:
            refuse(f"changing whether something is {step.adj}", line)
        self.put(f"es_mark({self.value(step.target, line)}, {self.marks[adjective.mark]}, {'true' if step.value else 'false'});")

    def statement_SOutput(self, step, line):
        if len(step.exprs) != 1:
            refuse("this way of saying something", line)
        said = self.shown(step.exprs[0], step.value_type, line)
        self.put(f"es_say({said}, {'true' if step.to_error else 'false'});")

    def statement_SCreate(self, step, line):
        detail = detail_of(step)
        kind = self.compiler.kinds[step.kind]
        if detail.get("missing", True) or kind.name not in self.kind_ids:
            refuse("this way of making a thing", line)
        named = detail.get("named")
        if step.thing_key is None and named is None:
            name = self.temporary(f"es_new_name({self.kind_ids[kind.name]}, {quoted(kind.word)})")
        else:
            self.put(f"es_new_name({self.kind_ids[kind.name]}, NULL);")
            name = self.text(step.display) if named is None else self.value(named[0], line)
        by_prop = dict(step.fields)
        order = [prop for prop in detail.get("order", ()) if prop in by_prop]
        order += [prop for prop, _ in step.fields if prop not in order]
        values = {prop: self.value(by_prop[prop], line) for prop in order}
        array = self.fresh("fields")
        self.put(f"esv {array}[] = {{{', '.join(values[prop] for prop in kind.fields) or 'es_nothing()'}}};")
        marks = 0
        for word in step.adjs or ():
            adjective = kind.adjectives.get(word)
            if adjective is None or not adjective.stored:
                refuse("this way of making a thing", line)
            marks |= 1 << self.marks[adjective.mark]
        created = f"es_create({self.kind_ids[kind.name]}, {name}, {array}, {len(values)}, UINT64_C({marks}))"
        if order != list(kind.fields):
            order_name = self.fresh("order")
            self.declarations.append(
                f"static const short {order_name}[] = {{{', '.join(str(self.fields[p]) for p in order)}, -1}};"
            )
            created = f"es_set_field_order({created}, {order_name})"
        if step.thing_key is None and step.slot is None:
            self.put(created + ";")
            return
        thing = self.temporary(created)
        if step.thing_key is not None:
            self.put(f"es_write(&{self.world_slot(('thing', step.thing_key))}, {thing});")
        if step.slot is not None:
            self.store(step.slot, thing, line, new=True)

    def statement_SPaired(self, step, line):
        refuse('"Transfer"' if detail_of(step).get("sentence") == "transfer" else
               "a change to values that are kept in both directions", line)

    def statement_SRemove(self, step, line):
        if detail_of(step).get("everything_inside", True):
            self.remove_everything_inside(step, line)
            return
        self.put(f"es_remove_thing({self.value(step.target, line)});")

    def statement_SCall(self, step, line):
        proc = step.proc
        name = self.callable(proc, line)
        args = [self.value(arg, line) for arg in step.args]
        said = quoted(f'"{proc.verb}" keeps calling itself; I stopped after {CALL_LIMIT} levels.')
        self.put(f"es_deeper({CALL_LIMIT}, {said}, {quoted('Look for the case where it can finish without using itself.')});")
        call = f"{name}({', '.join([*args, str(self.line_id(line))])})"
        if proc.return_type is None:
            self.put(call + ";")
            return
        answer = self.temporary(call)
        if step.ret_target is not None:
            kind, *rest = step.ret_target
            if kind == "var":
                self.store(rest[0], answer, line)
            elif kind == "field":
                owner, prop, kind_name, _ = rest
                self.change(self.compiler.kinds[kind_name], self.value(owner, line), prop, answer, line)
            else:
                refuse("putting an answer straight into a list or map", line)
        elif step.ret_slot is not None:
            self.store(step.ret_slot, answer, line, new=True)

    def callable(self, owner, line):
        if id(owner) in self.done:
            return self.done[id(owner)]
        verb = getattr(owner, "verb", None)
        said = verb or owner.name
        if getattr(owner.unit, "kind", None) == "library" and (owner.body is None or not owner.sym_body):
            return self.library_callable(owner, line)
        if owner.body is None or not owner.sym_body:
            refuse(f"{said}", line)
        for name in ("spends_expr", "generator_type", "traced_for_explain"):
            if getattr(owner, name, None):
                refuse(f"what {said} does", line)
        answers = owner.return_type if verb else owner.type
        name = self.done[id(owner)] = self.fresh(f"{'verb' if verb else 'work'}_{said}")
        outer, self.now = self.now, Function({}, bool(answers))
        self.now.line = owner.line
        given = []
        try:
            for param in owner.params:
                self.need_type(param.type, owner.line)
                given.append(self.fresh(param.name))
                self.put(f"es_set(&{self.make_local(param.name)}, {given[-1]});")
            if answers:
                self.need_type(answers, owner.line)
                self.now.answer = self.now.local()
            head = f"static {'esv' if answers else 'void'} {name}({', '.join([f'esv {arg}' for arg in given] + ['int call_line'])})"
            self.declarations.append(head + ";")
            self.statements(owner.sym_body, owner.line)
            self.functions += self.function_text(head, self.now, "call_line", True, self.ending(said, verb, answers)) + [""]
        finally:
            self.now = outer
        return name

    def ending(self, said, verb, answers):
        if not answers:
            return "done: __attribute__((unused));\n    es_leave(&f);"
        shown = f'"{said.capitalize()}"' if verb else f'"The {said}"'
        return (f"es_leave(&f);\n    es_fail({self.text(shown + ' finished without an answer.')}, es_nothing(), ES_T_ANSWER, false);\n"
                f"done: __attribute__((unused));\n    return es_leave_with(&f, {self.now.answer});")

    def function_text(self, head, function, call_line, deeper, ending):
        size = function.locals
        return [head + " {", f"    esv v[{max(size, 1)}] = {{{{0}}}};", "    es_frame f;",
                f"    es_enter(&f, v, {size}, {call_line}, {'true' if deeper else 'false'});", *function.lines,
                *("    " + part.strip() for part in ending.split("\n")), "}"]

    def statement_SReturn(self, step, line):
        if self.now.answers:
            if step.expr is None:
                refuse("leaving without an answer", line)
            self.put(f"es_set(&{self.now.answer}, {self.value(step.expr, line)});")
        self.leave(None)
        self.put("goto done;")

    def leave(self, loop):
        kept = self.now.leaving
        try:
            for at in range(len(kept) - 1, -1, -1):
                what, given = kept[at]
                if what == "loop" and loop is not None and given == loop:
                    return
                self.now.leaving = kept[:at]
                if what == "try":
                    self.put(f"es_tried(&{given});")
                elif what == "undo":
                    self.put(f"es_failed(&{given});")
                elif what == "either":
                    self.statements(given[0], given[1])
        finally:
            self.now.leaving = kept

    def statement_SLoopCtrl(self, step, line):
        labels = {given: label for what, given, *label in ((*entry, None) if len(entry) == 2 else entry for entry in self.now.leaving)
                  if what == "loop"}
        if step.loop_id not in labels or step.kind not in ("stop", "skip"):
            refuse("leaving this loop", line)
        self.leave(step.loop_id)
        self.put(f"goto {step.kind}_{self.loop_name(step.loop_id)};")

    def loop_name(self, loop):
        return self.done.setdefault(("loop", loop), self.fresh("loop"))

    @contextmanager
    def loop(self, step):
        name = self.loop_name(step.loop_id)
        self.now.leaving = self.now.leaving + [("loop", step.loop_id)]
        yield
        self.put(f"skip_{name}: __attribute__((unused));")
        self.put("es_tidy(f.pool);")
        self.now.leaving = self.now.leaving[:-1]

    def statement_SLoop(self, step, line):
        if step.kind == "repeat":
            times = self.temporary(f"es_times({self.value(step.count_expr, line)})", "int64_t")
            self.put("es_tidy(f.pool);")
            at = self.fresh("round")
            with self.indented(f"for (int64_t {at} = 0; {at} < {times}; {at}++) {{"):
                with self.loop(step):
                    self.statements(step.body, line)
        elif step.kind == "while":
            turns = self.temporary("0", "int64_t")
            with self.indented("for (;;) {"):
                self.put(f"es_line = {self.line_id(line)};")
                self.put(f"if (!({self.condition(step.cond, line)})) break;")
                self.put("es_tidy(f.pool);")
                said = quoted(f"This loop has gone round {LOOP_LIMIT:,} times, so I stopped it.")
                hint = quoted("Look at what its condition tests: something in the block has to change it.")
                self.put(f"if (++{turns} > {LOOP_LIMIT}) es_fail(es_words({said}), es_words({hint}), ES_T_LOOP, false);")
                with self.loop(step):
                    self.statements(step.body, line)
        elif step.kind == "each":
            self.each_loop(step, line)
        else:
            refuse("this loop", line)
        self.put(f"stop_{self.loop_name(step.loop_id)}: __attribute__((unused));")
        self.put("es_tidy(f.pool);")

    def statement_SOpaque(self, step, line):
        if self.time_opaque(step, line):
            return
        if self.for_each_together(step, line):
            return
        detail = detail_of(step)
        if detail.get("verb") and detail.get("library"):
            refuse(f'"{detail["verb"]}" from the {detail["library"]} library', line)
        refuse(step.reason or "this sentence", line)

    def each_loop(self, step, line):
        detail = detail_of(step)
        if "group" not in detail or step.item_slot is None:
            refuse("this loop", line)
        group = detail["group"]
        if group is None and step.source is None:
            refuse("this loop", line)
        source = self.now.local()
        self.put(f"es_set(&{source}, {self.group(group, line) if group else self.value(step.source, line)});")
        self.put("es_tidy(f.pool);")
        if parallel_loop(self, step, line, source):
            return
        at, place = self.fresh("at"), self.temporary("0", "int64_t")
        with self.indented(f"for (size_t {at} = 0; {at} < es_size({source}); {at}++) {{"):
            if group:
                self.put(f"if (es_thing_of(es_item({source}, {at}))->removed) continue;")
            self.put(f"{place}++;")
            self.store(step.item_slot, f"es_item({source}, {at})", line, new=True)
            if detail.get("position") is not None:
                self.store(detail["position"], f"es_int({place})", line, new=True)
            with self.loop(step):
                self.statements(step.body, line)
        self.put(f"(void){place};")

    def statement_SIf(self, step, line):
        self.branches(list(step.branches), step.else_steps, line)

    def branches(self, branches, otherwise, line):
        if not branches:
            self.statements(otherwise, line)
            return
        (cond, body), *rest = branches
        test = self.condition(cond, line)
        self.put("es_tidy(f.pool);")
        with self.indented(f"if ({test}) {{", "} else {"):
            self.statements(body, line)
        with self.indented_again():
            self.branches(rest, otherwise, line)

    @contextmanager
    def indented_again(self):
        self.now.depth += 1
        yield
        self.now.depth -= 1
        self.put("}")

    def statement_STry(self, step, line):
        if self.time_try(step, line):
            return
        if step.retry_count_sym is not None or step.retry_wait_sym is not None:
            self.try_with_retries(step, line)
            return
        if line.text.strip().rstrip(":").strip().lower() != "try":
            refuse("this kind of Try", line)
        cleanup = detail_of(step).get("cleanup")
        if cleanup is None:
            refuse("this kind of Try", line)
        if not step.always_steps:
            self.attempt(step, line)
            return
        guard = self.fresh("guard")
        self.put(f"es_attempt {guard};")
        self.put(f"es_try(&{guard}, true);")
        with self.indented(f"if (!setjmp({guard}.place)) {{", "} else {"):
            self.now.leaving = self.now.leaving + [("either", (step.always_steps, line)), ("try", guard)]
            if cleanup:
                self.statements(step.body, line)
            else:
                self.attempt(step, line)
            self.now.leaving = self.now.leaving[:-2]
            self.put(f"es_tried(&{guard});")
            self.statements(step.always_steps, line)
        with self.indented_again():
            message, hint, problem = self.keep_problem(guard)
            with self.indented("if (es_now.recoverable) {"):
                if cleanup:
                    self.clean_up(step.always_steps, line)
                else:
                    self.statements(step.always_steps, line)
            self.put(f"es_raise(&{problem}, {message}, {hint});")

    def clean_up(self, steps, line):
        """Carry out the sentences; a problem in them never hides the one they clean up after."""
        guard = self.fresh("guard")
        self.put(f"es_attempt {guard};")
        self.put(f"es_try(&{guard}, true);")
        with self.indented(f"if (!setjmp({guard}.place)) {{", "} else {"):
            self.statements(steps, line)
            self.put(f"es_tried(&{guard});")
        with self.indented_again():
            self.put(f"es_failed(&{guard});")

    def keep_problem(self, attempt):
        message, hint, problem = self.now.local(), self.now.local(), self.fresh("problem")
        self.put(f"es_failed(&{attempt});")
        self.put(f"es_set(&{message}, es_now.message);")
        self.put(f"es_set(&{hint}, es_now.hint);")
        self.put(f"es_problem {problem} = es_now;")
        self.put(f"(void){problem};")
        return message, hint, problem

    def attempt(self, step, line):
        attempt = self.fresh("attempt")
        self.put(f"es_attempt {attempt};")
        self.put(f"es_try(&{attempt}, false);")
        with self.indented(f"if (!setjmp({attempt}.place)) {{", "} else {"):
            self.now.leaving = self.now.leaving + [("try", attempt)]
            self.now.trying += 1
            self.statements(step.body, line)
            self.now.trying -= 1
            self.now.leaving = self.now.leaving[:-1]
            self.put(f"es_tried(&{attempt});")
        with self.indented_again():
            message, hint, problem = self.keep_problem(attempt)
            self.put("if (!es_now.recoverable) es_raise_now();")
            for (_, body), names in zip(step.handlers, step.caught_names):
                with self.indented(f"if ({self.caught(names)}) {{", "} else {"):
                    saved = dict(self.now.names)
                    self.now.names[PROBLEM] = message
                    self.now.names[PROBLEM_ERROR] = (message, hint, problem)
                    self.statements(body, line)
                    self.now.names = saved
            self.now.depth += 1
            self.put("es_raise_now();")
            self.now.depth -= 1
            for _ in step.handlers:
                self.put("}")

    def worth_another_attempt(self, step, problem="es_now"):
        if not step.handlers:
            return "true"
        again = "false"
        for names, ends in reversed(tuple(zip(step.caught_names, detail_of(step)["final"]))):
            again = f"(({self.caught(names, problem)}) ? {'false' if ends else 'true'} : {again})"
        return again

    def caught(self, names, problem="es_now"):
        if names is None:
            return "true"
        tests = []
        for name in names:
            if name == "failure":
                tests.append(f'{problem}.own >= 0 || !strcmp({problem}.problem, "failure")')
            elif name in PROBLEM_NAMES:
                tests.append(f"!strcmp({problem}.problem, {quoted(name)})")
            else:
                tests.append(f"{problem}.own == {self.problem_id(name)}")
        return " || ".join(tests)

    def problem_id(self, slot):
        return self.problems.setdefault(slot, len(self.problems))

    def raise_named(self, detail, line):
        if detail.get("said") is None:
            refuse("this kind of failure", line)
        said, problem = self.value(detail["said"], line), detail.get("problem")
        if detail.get("written"):
            kind, own = ("NULL", -1) if problem is None else (quoted(problem[0]), self.problem_id(problem[1]))
            self.put(f"es_fail_written({said}, {kind}, {own});")
        elif problem is None:
            self.put(f"es_fail({said}, es_nothing(), ES_T_FAIL, true);")
        else:
            self.put(f"es_fail_as({said}, {quoted(problem[0])}, {self.problem_id(problem[1])});")

    def statement_SFail(self, step, line):
        detail = detail_of(step)
        if step.kind == "again":
            if PROBLEM_ERROR not in self.now.names:
                refuse("failing again here", line)
            message, hint, problem = self.now.names[PROBLEM_ERROR]
            self.put(f"es_fail_again({message}, {hint}, &{problem});")
        elif step.kind == "end":
            if "status" not in detail:
                refuse("this way of ending the program", line)
            if detail["status"] is None:
                self.put("es_end(0);")
            else:
                self.put(f"es_end_with({self.value(detail['status'][0], line)});")
        elif step.kind is None:
            self.raise_named(detail, line)
        else:
            refuse("this kind of failure", line)

    def tables(self):
        compiler, kinds = self.compiler, self.kinds
        count = max(len(kinds), 1)
        headers = [f'#include "{name}.h"' for name in (*PROGRAM_PARTS, "es_pool")]
        out = [*headers, "#include <stdatomic.h>", "#include <string.h>", "", f"static esv g[{max(len(self.globals), 1)}];",
               f"static esv k[{max(len(self.texts), 1)}];", f"static esv big[{max(len(self.numbers), 1)}];", "", "const es_line_text es_lines[] = {"]
        for number, line in sorted(self.line_numbers.values(), key=lambda pair: pair[0]):
            head, place, after = line_heads(line, self.source_name)
            out.append(f"    {{{quoted(head)}, {quoted(place)}, {quoted(after)}, {line.number}}},")
        out += ["    {0}", "};", "const es_teaching es_teachings[] = {"]
        out += [f"    {{{quoted(kind)}, {quoted(rule)}}}," for kind, rule in map(teaching, TEACHINGS)]
        out += ["};", f"const int es_kind_count = {len(kinds)};", f"const int es_field_count = {len(self.fields)};",
                f"es_group es_groups[{count}];", f"int64_t es_made[{count}];"]
        names = ", ".join(map(quoted, self.fields)) or '""'
        out.append(f"const char *const es_field_names[] = {{{names}}};")
        out.append(f"const char *const es_kind_words[] = {{{', '.join(quoted(kind.name) for kind in kinds) or quoted('')}}};")
        flags = []
        for at, kind in enumerate(kinds):
            above = [self.kind_ids[name] for name in compiler.ancestors(kind.name) if name in self.kind_ids]
            own = list(kind.fields)
            out.append(f"static const short above_{at}[] = {{{', '.join(map(str, above))}, -1}};")
            places = [own.index(name) if name in own else -1 for name in self.fields] or [-1]
            out.append(f"static const signed char fields_{at}[] = {{{', '.join(map(str, places))}}};")
            for name in self.fields:
                flags.append((name in own and is_opt(kind.fields[name])) + 2 * (name in kind.permanent_fields))
        out.append(f"const unsigned char es_field_flags[] = {{{', '.join(map(str, flags)) or '0'}}};")
        numbers = range(len(kinds))
        out.append(f"const short *const es_kind_ancestors[] = {{{', '.join(f'above_{at}' for at in numbers) or '0'}}};")
        out.append(f"const signed char *const es_kind_fields[] = {{{', '.join(f'fields_{at}' for at in numbers) or '0'}}};")
        out.append(f"const char *const es_rule_texts[] = {{{', '.join(quoted(rule.text) for _, _, rule in self.rules) or quoted('')}}};")
        out += self.other_tables()
        self.rule_functions(out)
        return out

    def rule_functions(self, out):
        for at, kind in enumerate(self.kinds):
            head = f"static int rules_{at}(esv thing)"
            self.declarations.append(head + ";")
            body = [head + " {"]
            for name in self.compiler.ancestors(kind.name):
                for number, (owner, rule, _) in enumerate(self.rules):
                    if owner == name:
                        body.append(f"    if ({rule}_stated && !{rule}(thing)) return {number};")
            self.functions += [*body, "    (void)thing;", "    return -1;", "}", ""]
        names = ", ".join(f"rules_{at}" for at in range(len(self.kinds))) or "0"
        self.declarations.append(f"int (*const es_kind_rules[])(esv thing) = {{{names}}};")

    def first_values(self):
        out = []
        for text, place in self.texts.items():
            out.append(f"    {place} = es_hold(es_text({quoted(text)}, {len(text.encode('utf-8'))}));")
        for (above, below), place in self.numbers.items():
            out.append(f'    {place} = es_hold(es_written("{above}", "{below}"));')
        out += self.other_first_values()
        out += self.time_first_values()
        return out + ["    (void)g;", "    (void)k;", "    (void)big;", "    es_tidy(0);"]


def emit_c_program(program, source_name="program.english"):
    return CProgram(program, source_name).generate()


def build_c_program(program, output, *, source_name="program.english", **options):
    source = emit_c_program(program, source_name)
    built, command = build_source(source, PROGRAM_RUNTIME, output, **options)
    return CProgramBuild(built, source, command)
