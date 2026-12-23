from __future__ import annotations

from ..compiler import ASKABLE, base
from ..prover import detail_of


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


class Asking:
    """Questions to the person at the keyboard, in the C translation."""

    supports = frozenset({"asks"})

    def statement_SAsk(self, step, line):
        if step.source == "model":
            _refuse("asking a model", line)
        if step.source != "ask":
            _refuse("this kind of question", line)
        detail = detail_of(step)
        if detail.get("plain") is not True or detail.get("question") is None:
            _refuse("asking for this kind of reply", line)
        kind = base(self.compiler.runtime_type(step.type_))
        if kind not in ASKABLE:
            _refuse(f"asking for {kind}", line)
        code = {"text": "t", "number": "n", "money": "m", "percent": "p", "yes or no": "b"}[kind]
        prompt = self.value(detail["question"], line)
        reply = self.temporary(f"es_ask({prompt}, '{code}')")
        self.store(step.slot, reply, line, new=True)
