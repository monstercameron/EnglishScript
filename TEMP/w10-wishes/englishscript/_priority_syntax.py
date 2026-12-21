from fractions import Fraction


def is_priority_header(line):
    toks = line.tokens
    if len(toks) < 5 or not toks[0].is_word("priority") or line.terminator != ":" or toks[-1].kind != "END":
        return False
    if len(toks) >= 5 and toks[-2].is_punct(")") and toks[-3].is_word("weighted") and toks[-4].is_punct("("):
        return True
    return len(toks) >= 6 and toks[-2].is_punct(")") and toks[-3].is_word("hold") and toks[-4].is_word("must") and toks[-5].is_punct("(")


def parse_priority_header(line):
    if not is_priority_header(line):
        raise ValueError("Expected Priority <name> (must hold): or Priority <name> (weighted):")
    toks = line.tokens
    mode = "weighted" if toks[-3].is_word("weighted") else "hard"
    name_tokens = toks[1:-4] if mode == "weighted" else toks[1:-5]
    if not name_tokens:
        raise ValueError("A priority needs a name")
    name = " ".join(t.text for t in name_tokens).strip()
    if not name:
        raise ValueError("A priority needs a name")
    return name, mode


def is_weighted_objective_line(line):
    toks = line.tokens
    return (
        len(toks) >= 6
        and toks[0].is_word("maximize", "minimize")
        and toks[-1].kind == "END"
        and toks[-2].is_punct(")")
        and toks[-3].kind == "NUMBER"
        and toks[-4].is_word("weight")
        and toks[-5].is_punct("(")
    )


def parse_weighted_objective(line):
    if not is_weighted_objective_line(line):
        raise ValueError('A weighted objective ends with "(weight N)."')
    toks = line.tokens
    weight = Fraction(toks[-3].text.replace(",", ""))
    if weight <= 0:
        raise ValueError("An objective weight must be greater than zero")
    return ("max" if toks[0].is_word("maximize") else "min", weight, toks[1:-5] + [toks[-1]])
