from __future__ import annotations

from ..prover import (SAtomic, SCall, SDrawChance, SDrawInt, SIf, SLoop, SPick, SSeedRandom, SSeq, SShuffle, STry,
                      detail_of)


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


LIBRARY_FUNCS = {
    ("system", "command line arguments", False): "es_sys_cli_args",
    ("system", "current folder", False): "es_sys_current_folder",
    ("system", "environment value", False): "es_sys_env",
    ("system", "parent folder", False): "es_sys_parent_folder",
    ("system", "filename", False): "es_sys_filename",
    ("system", "file stem", False): "es_sys_file_stem",
    ("system", "file extension", False): "es_sys_file_extension",
    ("system", "path", False): "es_sys_path_join",
    ("system", "base64", False): "es_sys_base64",
    ("system", "decoded base64", False): "es_sys_decoded_base64",
    ("system", "sha256", False): "es_sys_sha256",
    ("dynamics", "resulting position", False): "es_dyn_position",
    ("dynamics", "resulting velocity", False): "es_dyn_velocity",
    ("dynamics", "boundary crossing", False): "es_dyn_crossing",
}


class Libraries:
    """Library definitions, pure library workouts, deterministic random, and atomic blocks in C."""

    supports = frozenset({"libraries"})

    def survey_libraries(self):
        for name, (module, use_line) in self.compiler.libraries.items():
            if callable(getattr(module, "live", None)):
                _refuse(f"the {name} library", use_line)
            if callable(getattr(module, "finish", None)) and name != "vulkan":
                _refuse(f"the {name} library", use_line)

    def has_random(self):
        return "random" in self.compiler.libraries

    def other_noop(self, sentence, detail, line):
        if super().other_noop(sentence, detail, line):
            return True
        if sentence is None and "tensors" in self.compiler.libraries:
            _refuse("tensors", line)
        return False

    def statement_SMutate(self, step, line):
        if getattr(step, "kind", None) == "file":
            _refuse("writing to a file", line)
        _refuse("this change", line)

    def top_statement(self, sym, line=None):
        if self.has_random() and not getattr(self, "_lib_rng_inited", False):
            if self.has_any_reactive() and not getattr(self, "_rx_inited", False):
                self._rx_inited = True
                self.put("es_reactions_init();")
            self._lib_rng_inited = True
            self.put("es_libraries_init();")
        super().top_statement(sym, line)

    def library_callable(self, owner, line):
        verb = getattr(owner, "verb", None)
        said = verb or owner.name
        lib = owner.unit.name
        c_fn = LIBRARY_FUNCS.get((lib, said, bool(verb)))
        if c_fn is None:
            _refuse(f'"{said}" from the {lib} library', line)
        answers = owner.return_type if verb else owner.type
        for param in owner.params:
            self.need_type(param.type, owner.line)
        if answers:
            self.need_type(answers, owner.line)
        name = self.done[id(owner)] = self.fresh(f"lib_{lib}_{said}")
        given = [self.fresh(param.name) for param in owner.params]
        head = f"static {'esv' if answers else 'void'} {name}({', '.join([f'esv {arg}' for arg in given] + ['int call_line'])})"
        self.declarations.append(head + ";")
        call = f"{c_fn}({', '.join(given)})"
        body = [
            head + " {",
            "    es_frame f;",
            "    es_enter(&f, NULL, 0, call_line, true);",
            f"    return es_leave_with(&f, {call});" if answers else f"    {call};\n    es_leave(&f);",
            "}",
            "",
        ]
        self.functions += body
        return name

    def _ensure_seed_analysis(self):
        if hasattr(self, "_seeded_steps"):
            return
        self._seeded_steps = set()
        self._unseeded_steps = set()
        self._seed_seen_calls = set()
        top = tuple(getattr(step, "sym", None) for step in self.program.steps)
        self._walk_seed(top, False)

    def _walk_seed(self, steps, seeded):
        for step in steps:
            if step is None:
                continue
            kind = type(step)
            if kind is SSeq:
                seeded = self._walk_seed(step.steps, seeded)
            elif kind is SSeedRandom:
                seeded = True
            elif kind in (SDrawInt, SDrawChance, SPick, SShuffle):
                (self._seeded_steps if seeded else self._unseeded_steps).add(id(step))
            elif kind is SAtomic:
                seeded = self._walk_seed(step.body, seeded)
            elif kind is STry:
                self._walk_seed(step.body, seeded)
                for _, fb in step.handlers:
                    self._walk_seed(fb, seeded)
                self._walk_seed(step.always_steps, seeded)
            elif kind is SIf:
                outcomes = [self._walk_seed(body, seeded) for _, body in step.branches]
                if step.else_steps:
                    outcomes.append(self._walk_seed(step.else_steps, seeded))
                    seeded = all(outcomes)
            elif kind is SLoop:
                self._walk_seed(step.body, seeded)
            elif kind is SCall and getattr(step.proc, "sym_body", None):
                key = (id(step.proc), seeded)
                if key not in self._seed_seen_calls:
                    self._seed_seen_calls.add(key)
                    after = self._walk_seed(step.proc.sym_body, seeded)
                    seeded = after
        return seeded

    def _need_seeded(self, step, what, line):
        self._ensure_seed_analysis()
        if id(step) not in self._seeded_steps or id(step) in self._unseeded_steps:
            _refuse(f'"{what}" without seeding randomness first', line)

    def _store_random_result(self, step, answer, line):
        if step.ret_target is not None:
            kind, *rest = step.ret_target
            if kind == "var":
                self.store(rest[0], answer, line)
            elif kind == "field":
                owner, prop, kind_name, _ = rest
                self.change(self.compiler.kinds[kind_name], self.value(owner, line), prop, answer, line)
            else:
                _refuse("putting a random result straight into a list or map", line)
        elif step.ret_slot is not None:
            self.store(step.ret_slot, answer, line, new=True)

    def statement_SSeedRandom(self, step, line):
        val = self.value(step.val, line)
        fn = "es_rng_seed_text" if detail_of(step).get("from_text") else "es_rng_seed_num"
        self.put(f"{fn}({val});")

    def statement_SDrawInt(self, step, line):
        self._need_seeded(step, "Draw", line)
        lo, hi = self.value(step.lo, line), self.value(step.hi, line)
        ans = self.temporary(f"es_rng_draw_int({lo}, {hi})")
        self._store_random_result(step, ans, line)

    def statement_SDrawChance(self, step, line):
        self._need_seeded(step, "Draw", line)
        ans = self.temporary("es_rng_draw_chance()")
        self._store_random_result(step, ans, line)

    def statement_SPick(self, step, line):
        self._need_seeded(step, "Pick", line)
        self.need_type(step.item_type, line)
        src = self.value(step.source, line)
        ans = self.temporary(f"es_rng_pick({src})")
        self._store_random_result(step, ans, line)

    def statement_SShuffle(self, step, line):
        self._need_seeded(step, "Shuffle", line)
        if step.target is None:
            _refuse("shuffling this list", line)
        kind, *rest = step.target
        if kind == "var":
            slot = rest[0]
            shuffled = self.temporary(f"es_rng_shuffle({self.place(slot, line)})")
            self.store(slot, shuffled, line)
        elif kind == "field":
            owner_sym, prop, kind_name, _ = rest
            thing = self.temporary(self.value(owner_sym, line))
            shuffled = self.temporary(f"es_rng_shuffle(*es_field({thing}, {self.fields[prop]}))")
            self.change(self.compiler.kinds[kind_name], thing, prop, shuffled, line)
        else:
            _refuse("shuffling this list", line)
