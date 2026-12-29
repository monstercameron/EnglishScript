"""What to write instead of a word that English has and EnglishScript hasn't, or of a shortened condition."""

import re

BACK = {"that", "this", "these", "those", "him", "her", "his", "hers", "he", "she"}
PERSON = {"him", "her", "his", "hers", "he", "she"}
MOST = {"most": "largest", "highest": "largest", "biggest": "largest", "greatest": "largest",
        "least": "smallest", "lowest": "smallest", "fewest": "smallest"}
CONDITION = re.compile(r'(?:.*(?:\b(?:if|when|while|whether|until|where|and|or|otherwise)|[,(]))\s+'
                       r'([^,()]+?) (is|are) (not )?([\w-]+) (and|or) $', re.I)


def back_word(c, s, tok):
    """"that", "him": no word refers back to a sentence, and a person in view is "it"."""
    if tok.low not in BACK:
        return
    seen = [b.name for b in c.scope.visible().values() if b.focus and "\0" not in b.name]
    following = s.peek(1 if s.peek() is tok else 0)
    owned = tok.low in ("his", "her", "hers") and following.kind == "WORD" and following.low in c.member_names
    if len(seen) == 1 and (tok.low in PERSON or tok.low in ("this", "that")):
        said = f'"the {seen[0]}\'s {following.text}"' if owned else f'"the {seen[0]}"'
        it = f'"its {following.text}"' if owned else '"it"'
        s.fail(f'EnglishScript has no "{tok.text}" for the thing in view.', tok, hint=f"Write {said}, or {it}.",
               teach="pronoun")
    first = f'Say which: {", ".join(f"the {name}" for name in seen)}.\n' if seen and tok.low in PERSON else ""
    s.fail(f'"{tok.text}" doesn\'t refer back to anything.', tok, teach="pronoun",
           hint=first + 'Name a value where it is made, such as "Let the share be ...", and then write "the share".')


def another_plural(word, kinds):
    """The hint for "wolves" beside a kind called wolf, whose plural is formed by rule."""
    from .compiler import IRREGULAR, plural_hint_for
    low = word.lower()
    for one, _plural in kinds:
        last = one.split(" ")[-1]
        head = one[:len(one) - len(last)]
        forms = {IRREGULAR.get(last)}
        if last.endswith("f"):
            forms.add(last[:-1] + "ves")
        if last.endswith("fe"):
            forms.add(last[:-2] + "ves")
        if last.endswith("o"):
            forms.add(last + "es")
        if low in {head + form for form in forms if form}:
            return plural_hint_for(low, kinds)
    return None


def shortened_adjectives(c, s, tok):
    """"If Nib is sleeping or scared": the whole condition is said again after "or"."""
    found = CONDITION.match(s.line.text[:tok.col])
    if found is None or found[4].lower() not in c.adjective_names:
        return
    subject, verb, no, first, join = found.groups()
    no = no or ""
    again = f"{subject} {verb} "
    if no:
        s.fail(f'It is not clear whether "not" also covers "{tok.text}".', tok, teach="and_or",
               hint=f"  (1) neither: {again}not {first} and {again}not {tok.text}\n"
                    f"  (2) {again}not {first} {join} {again}{tok.text}\nWrite the one you mean.")
    s.fail(f'After "{join}" comes a whole condition, so say "{subject} {verb}" again.', tok, teach="and_or",
           hint=f"Write: {again}{first} {join} {again}{tok.text}")


def shortened_not(s, left, first, op, token, value):
    """"is not 1 or 2": neither, or one of two conditions."""
    if not first.startswith("is not "):
        return
    whole = f"{left.text} {first}"
    if op.low == "or":
        s.fail(f'It is not clear whether "not" also covers "{value}".', token, teach="and_or",
               hint=f"  (1) neither: {whole} and {left.text} is not {value}\n"
                    f"  (2) {whole} or {left.text} is {value}\nWrite the one you mean.")
    s.fail(f'After "{op.low}" comes a whole comparison, so say "{left.text}" again.', token,
           hint=f"Write: {whole} {op.low} {left.text} is not {value}", teach="comparison")


def pronoun_with_property(c, s, tok, candidates):
    """Two things in view, and "its hoard", which only some of them have."""
    if tok.low not in ("its", "their"):
        return candidates
    owners = [b for b in candidates if c.match_member(s, b.type) or c.owned_workout(s, b.type)]
    if len(owners) != 1:
        return owners or candidates
    count, member = (c.match_member(s, owners[0].type) or c.owned_workout(s, owners[0].type))[1], s.peek()
    said = s.line.text[member.col:s.peek(count - 1).end]
    s.fail(f'"{tok.text}" needs one thing in view, and here there are {len(candidates) if len(candidates) > 2 else "two"}.',
           tok, hint=f'Write "the {owners[0].name}\'s {said}".', teach="pronoun")


def picked_by_most(c, s, noun_count, word):
    """"the goblin with the most loot"."""
    ahead = [s.peek(noun_count + k) for k in range(4)]
    if ahead[0].is_word("with") and ahead[1].is_word("the") and ahead[2].low in MOST and ahead[3].kind == "WORD":
        from .compiler import swap
        right = MOST[ahead[2].low]
        s.fail(f'"With the {ahead[2].text}" is written "with the {right}".', ahead[2],
               hint=f"Write: the {word} with the {right} {ahead[3].text}", teach="the_noun",
               fix=swap(s.line, ahead[2].col, ahead[2].end, right))
