"""Read `, giving a result` verbs and `, giving the x` calls as ordinary returning verbs.

The words are changed, never the line as written, so a message shows what the
author wrote.
"""

from dataclasses import replace

from ._sentences import sentence


def call(line):
    """`Do a thing, giving the x.` is `Do a thing and let the x be the result.`"""
    words = line.tokens[:-1]
    if line.terminator != "." or line.children:
        return line
    for at in range(len(words) - 4, 0, -1):
        if (words[at].is_punct(",") and words[at + 1].is_word("giving") and words[at + 2].is_word("the")
                and all(word.kind == "WORD" for word in words[at + 3:])):
            return sentence(line, [words[:at], "and", "let", words[at + 2:], "be", "the", "result"])
    return line


def block(line):
    """A verb that gives a result, written out as a returning verb."""
    words = line.tokens[:-1]
    if line.terminator != ":" or not words or not words[0].is_word("to") or not words[-1].is_punct(")"):
        return line
    for at in range(len(words) - 6, 0, -1):
        if (words[at].is_punct(",") and words[at + 1].is_word("giving") and words[at + 2].is_word("a")
                and words[at + 3].is_word("result") and words[at + 4].is_punct("(")):
            break
    else:
        return line
    header = sentence(line, [words[:at + 2], words[at + 4:]], ":")
    body = _body(line.children, words[at + 5:-1])
    indent = line.children[0].indent if line.children else line.indent + 2
    header.children = [*body, replace(_answer(line), indent=indent)]
    return header


def _answer(line):
    return sentence(line, ["The", "answer", "is", "the", "result"])


def _body(lines, kind):
    changed = []
    for line in lines:
        line = _split(line)
        words = line.tokens[:-1]
        if line.terminator == "." and not line.children:
            if (len(words) > 4 and words[0].is_word("set") and words[1].is_word("the")
                    and words[2].is_word("result") and words[3].is_word("to")):
                col = words[3].col
                typed = [replace(word, col=col, span_end=col) for word in kind]
                line = sentence(line, ["Let", "the", "result", "(", typed, ")", "be", words[4:]])
            elif len(words) == 1 and words[0].is_word("stop"):
                line = _answer(line)
        elif line.children:
            line.children = _body(line.children, kind)
        changed.append(line)
    return changed


def _split(line):
    """"If c, stop." and "If c, set the result to v." as blocks, so the result is given or set in them."""
    words = line.tokens[:-1]
    if line.terminator != "." or line.children or not words or not words[0].is_word("if", "otherwise"):
        return line
    for at in range(1, len(words) - 1):
        rest = [word.low for word in words[at + 1:]]
        if words[at].is_punct(",") and (rest == ["stop"] or rest[:4] == ["set", "the", "result", "to"]):
            body = replace(sentence(line, [words[at + 1:]]), indent=line.indent + 2)
            return sentence(line, [words[:at]], ":", [body])
    return line
