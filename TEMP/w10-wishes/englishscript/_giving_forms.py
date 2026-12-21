"""Lower result-output statements to ordinary returning verbs."""

from __future__ import annotations

import re


_DECLARATION = re.compile(
    r"^(?P<indent>[ \t]*)To (?P<name>.+?), giving a result \((?P<type>[^\n]+?)\):\s*$",
    re.IGNORECASE,
)
_CALL = re.compile(
    r"^(?P<indent>[ \t]*)(?P<call>.+?), giving (?P<result>the [A-Za-z][A-Za-z0-9 _'-]*?)\.(?P<ending>\r?\n)?$",
    re.IGNORECASE,
)
_ASSIGN_RESULT = re.compile(r"^(?P<indent>[ \t]*)Set the result to (?P<value>.+?)\.(?P<ending>\r?\n)?$", re.IGNORECASE)


def lower(source: str) -> str:
    """Translate effectful result declarations and call statements.

    A declaration of the form ``To do a thing, giving a result (T):`` becomes
    an ordinary returning verb. Each ``Set the result to V.`` in its body
    becomes a local result binding. A former ``Stop.`` returns that binding,
    and fallthrough returns it at the end of the verb. Calls written
    ``Do a thing, giving the result.`` become the existing
    returning-verb form ``Do a thing and let the result be the result.``.

    Declaration and call lowering are independent, so they can be applied to
    separate chapters before those chapters are assembled.
    """
    lines = source.splitlines(keepends=True)
    output = []
    in_declaration = False
    declaration_indent = 0
    declaration_body_indent = 2

    for line in lines:
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line
        declaration = _DECLARATION.match(body)
        if in_declaration and body.strip():
            indentation = len(body) - len(body.lstrip(" \t"))
            if indentation <= declaration_indent:
                output.append(f"{' ' * declaration_body_indent}The answer is the result.{ending}")
                in_declaration = False
        if declaration:
            in_declaration = True
            declaration_indent = len(declaration.group("indent").expandtabs(8))
            declaration_body_indent = declaration_indent + 2
            result_type = declaration.group("type")
            body = (f"{declaration.group('indent')}To {declaration.group('name')}, "
                    f"giving ({declaration.group('type')}):")

        if in_declaration:
            assignment = _ASSIGN_RESULT.match(body + ending)
            if assignment:
                indent = assignment.group("indent")
                value = assignment.group("value")
                output.append(f"{indent}Let the result ({result_type}) be {value}.{ending}")
                continue
            if re.match(r"^[ \t]*Stop\.[ \t]*$", body, re.IGNORECASE):
                indent = body[:len(body) - len(body.lstrip(" \t"))]
                output.append(f"{indent}The answer is the result.{ending}")
                continue

        call = _CALL.match(body + ending)
        if call:
            output.append(
                f"{call.group('indent')}{call.group('call')} and let {call.group('result')} "
                f"be the result.{call.group('ending') or ''}"
            )
        else:
            output.append(body + ending)

    if in_declaration:
        ending = "\r\n" if source.endswith("\r\n") else "\n" if source.endswith("\n") else ""
        indent = " " * declaration_body_indent
        output.append(f"{indent}The answer is the result.{ending}")

    return "".join(output)
