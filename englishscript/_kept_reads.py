"""A kept value is worked out again when the turn ends. Reading one after something it is worked out from has
changed, and before that, would give an answer that was never true, so the sentence that reads it is refused."""

from ._lenses import _thing_kind
from .lexer import EnglishError

NEW = "new"
UNDONE = ("suppose", "consider", "look ahead", "imagine")
LOOPS = ("for each", "repeat", "while")
STRANDS = ("at the same time", "whichever finishes first", "every ")
PLACES = ("field", "mark", "things", "var")
TURNS = ("example", "inside ", "when the program starts")


class Keep:
    def __init__(self, target, line):
        self.target, self.line, self.needs, self.at_once = target, line, [], False

    def aimed(self, owner):
        return self.target[:3] + (owner,) if self.target[0] in ("field", "mark") else self.target


class Stale:
    def __init__(self, compiler):
        from .compiler import same_place
        records = compiler.dependencies
        self.c, self.same = compiler, same_place
        self.reads, self.changes, self.calls, self.asked, self.hits = {}, {}, {}, {}, {}
        for how, key, line in records.touched:
            if line is not None and key[0] in PLACES:
                kept = self.reads if how is None else self.changes
                kept.setdefault(spot(line), {})[key, how] = None
        self.put_back_only_what_is_written()
        for line, callee, tags, variables in records.ran:
            self.calls.setdefault(spot(line), {})[id(callee), *variables.items()] = callee, tags, variables
        for line, asked in records.asked:
            self.asked.setdefault(spot(line), {})[id(asked)] = asked
        self.through = {}
        for line, name, slot in records.through:
            self.through.setdefault((spot(line), name), set()).add(slot)
        self.made = {spot(line): slot for line, slot in records.made}
        owners = [*(proc for _, proc in compiler.procs.every()), *(each for _, each in compiler.workouts.every())]
        self.definitions = {id(each.line) for each in owners if each.line is not None}
        self.reactions = [(kind, effects) for kind, effects in compiler.reaction_effects]
        self.definitions |= {id(effects.line) for _, effects in self.reactions}
        self.settled = {id(effects.line) for effects in getattr(compiler, "settled_effects", ()) if hasattr(effects, "line")}
        self.keeps = self.kept_values()
        self.stack, self.walked = set(), {}
        self.triggers = {}
        for kind, effects, adjectives in compiler.reaction_integrity_records:
            self.triggers.setdefault(id(effects), []).extend((kind, adjective) for adjective in adjectives)
        self.running = self.runs_while_keeping()

    def put_back_only_what_is_written(self):
        """An "Undo" is noted as changing every property there is, but a step holds only what some sentence changes."""
        undoing = {spot(line) for line in getattr(self.c, "undo_lines", ())}
        if not undoing:
            return
        written = {key for how, key, line in self.c.dependencies.touched
                   if how is not None and key[0] in ("field", "mark") and (line is None or spot(line) not in undoing)}

        def is_written(key):
            return any(key[0] == each[0] and key[2] == each[2] or "*" in (key[2], each[2]) for each in written
                       if key[1] == each[1] or self.c.is_subkind(key[1], each[1]) or self.c.is_subkind(each[1], key[1]))
        for each in undoing & self.changes.keys():
            self.changes[each] = {(key, how): None for key, how in self.changes[each]
                                  if key[0] not in ("field", "mark") or is_written(key)}

    def fired_by(self, effects):
        """The kept values whose working out sets this reaction off, or None when something else can too."""
        each = [self.watching(kind, adjective) for kind, adjective in self.triggers.get(id(effects), ())]
        return set().union(*each) if each and all(each) else None

    def watching(self, kind, adjective):
        """The kept values one trigger watches, when what it watches is kept."""
        if (adjective.mark or "").startswith("\0change:"):
            watched = {("field", name) for _, name in adjective.field_deps}
        elif adjective.stored:
            watched = {("mark", adjective.mark)}
        else:
            return set()
        return {number for number, keep in enumerate(self.keeps)
                if not keep.at_once and (keep.target[0], keep.target[2]) in watched
                and (keep.target[1] == kind or self.c.is_subkind(keep.target[1], kind)
                     or self.c.is_subkind(kind, keep.target[1]))}

    def runs_while_keeping(self):
        """The reactions that working out kept values can set off, directly or through what they change."""
        changed = {(keep.target[0], keep.target[2]) for keep in self.keeps}
        found, grown = set(), True
        while grown:
            grown = False
            for _, effects in self.reactions:
                triggers = self.triggers.get(id(effects), ())
                if id(effects) in found or not any(
                        not (adjective.stored or (adjective.mark or "").startswith("\0change:"))
                        or ("mark", adjective.mark) in changed
                        or any(("field", name) in changed for _, name in adjective.field_deps)
                        for _, adjective in triggers):
                    continue
                found.add(id(effects))
                changed |= {(key[0], key[2]) for key, _, _ in effects.changes if key[0] in ("field", "mark")}
                grown = True
        return found

    def fed_by(self, number):
        return [other for other, keep in enumerate(self.keeps)
                if any(self.same(keep.aimed(None), need, False) for need in self.keeps[number].needs)]

    def in_order(self, number):
        """Whether one pass over the kept values, in the order written, leaves this one worked out."""
        return all(other < number and self.in_order(other) for other in self.fed_by(number))

    def upset(self, number, reaction):
        """Whether another reaction can have changed something kept values read by the time this one is worked out."""
        for _, effects in self.reactions:
            fired = self.fired_by(effects)
            if effects is reaction or id(effects) not in self.running or fired and min(fired) > number:
                continue
            if any(key[0] in PLACES and self.same(key, need, False)
                   for key, _, _ in effects.changes for keep in self.keeps for need in keep.needs):
                return True
        return False

    def worked_out_for(self, effects):
        """The kept values that are up to date when this reaction starts, or None when it can start mid-turn."""
        fired = self.fired_by(effects)
        if fired is None:
            return None
        ready = []
        for number in fired:
            done = {number}
            if self.keeps[number].target[3] is None and not self.upset(number, effects):
                done |= {earlier for earlier in range(number) if self.in_order(earlier)}
            ready.append(done)
        return set.intersection(*ready)

    def kept_values(self):
        named = {(id(line), prop): slot for (slot, prop), line in self.c.kept_things.items()}
        linked = {(owner[1] if owner[0] == "kind" else _thing_kind(self.c, owner[1]), name)
                  for owner, name in self.c.links if owner is not None}
        keeps = []
        for effects in getattr(self.c, "keeper_effects", ()):
            target, _, line = effects.changes[0]
            if target[0] not in ("field", "mark"):
                continue
            slot = named.get((id(line), target[2]))
            keeps.append(Keep(target[:3] + (("thing", slot) if slot is not None else None,), line))
            keeps[-1].needs = self.needs(line, set())
            keeps[-1].at_once = target[0] == "field" and target[1:3] in linked
        return keeps

    def needs(self, line, seen):
        """Everything working out this sentence reads, through the definitions and values it uses."""
        if id(line) in seen:
            return []
        seen.add(id(line))
        found = [key for key, _ in self.reads.get(spot(line), ()) if key[0] not in ("field", "mark") or key[2] != "*"]
        for callee, _, _ in self.calls.get(spot(line), {}).values():
            for each in under(callee.line):
                found += self.needs(each, seen)
        kinds = {key[1] for key, _ in self.reads.get(spot(line), ()) if key[0] == "field" and key[2] == "*"}
        for asked in self.asked.get(spot(line), {}).values():
            if getattr(asked, "stored", False):
                found += [("mark", kind, asked.mark or asked.name, None) for kind in kinds]
            else:
                found += self.defined(asked, seen)
        for child in line.children:
            found += self.needs(child, seen)
        return found

    def defined(self, asked, seen):
        if getattr(asked, "line", None) is not None:
            return self.needs(asked.line, seen)
        effects = getattr(asked, "effects", None)
        found = []
        for key, line in getattr(effects, "reads", ()):
            found += [key] if key[0] in PLACES and (key[0] not in ("field", "mark") or key[2] != "*") else []
            found += self.needs(line, seen)
        return found

    def check(self):
        lines = self.c.dependencies.units
        self.block(lines, {}, None, frozenset(), alone=True)
        return sorted(self.hits.values(), key=lambda hit: (hit[0].number, hit[0].indent))

    def block(self, lines, stale, tags, fresh, alone=False):
        at = 0
        while at < len(lines):
            line, chain = lines[at], [lines[at]]
            text = line.text.strip().lower()
            follow = "otherwise" if text.startswith("if ") else "if that fails" if text.startswith("try") else None
            while follow and at + len(chain) < len(lines) and lines[at + len(chain)].text.strip().lower().startswith(follow):
                chain.append(lines[at + len(chain)])
            at += len(chain)
            incoming = {} if alone else stale
            after = self.one(chain[0], dict(incoming), tags, fresh)
            for other in chain[1:]:
                after = {**after, **self.one(other, dict(incoming), tags, fresh)}
            if text.startswith(("if ", *LOOPS)) and not any(
                    each.text.strip().lower().startswith(("otherwise:", "otherwise,")) for each in chain[1:]):
                after = {**incoming, **after}
            if spot(line) in self.made:
                fresh = fresh | {self.made[spot(line)]}
            if not alone:
                stale = after
        return stale

    def one(self, line, stale, tags, fresh):
        text = line.text.strip().lower()
        if id(line) in self.definitions or id(line) in self.settled or text.startswith(TURNS):
            self.block(line.children, {}, None, frozenset(), alone=text.startswith(TURNS))
            return stale
        written = set()
        if text.startswith(("set ", "now ")):
            written = {key for key, _ in self.changes.get(spot(line), ())}
        if stale and not text.startswith(("wait until", *STRANDS)):
            for key, _ in self.reads.get(spot(line), ()):
                if key not in written and not (key[0] in ("field", "mark") and key[2] == "*"):
                    if not self.through.get((spot(line), key[2] if len(key) > 2 else None), set()) & fresh:
                        self.read(stale, line, retag(key, tags))
            for asked in self.asked.get(spot(line), {}).values():
                self.ask(stale, line, asked, tags, fresh)
        for callee, roles, variables in self.calls.get(spot(line), {}).values():
            stale = self.call(callee, stale, {
                role: NEW if variables.get(role) in fresh else retag_owner(owner, tags) for role, owner in roles.items()})
        if text.startswith("wait "):
            stale = {}
        for key, how in self.changes.get(spot(line), ()):
            if len(key) > 3 and key[3] is None and self.through.get((spot(line), key[2]), set()) & fresh:
                continue
            key = retag(key, tags)
            self.change(stale, line, key)
            stale = self.react(stale, key, how)
        if line.children:
            if text.startswith("meanwhile"):
                self.block(line.children, {}, tags, fresh)
                return stale
            if text.startswith(STRANDS):
                self.block(line.children, {}, tags, fresh, alone=not text.startswith("every "))
                return {}
            after = self.block(line.children, dict(stale), tags, fresh)
            if after and text.startswith(LOOPS):
                after = self.block(line.children, dict(after), tags, fresh)
            if not text.startswith(UNDONE):
                stale = after
        return stale

    def call(self, callee, stale, tags):
        line = callee.line
        if line is None or id(line) in self.stack:
            return stale
        known = id(line), tuple(sorted(map(repr, stale))), tuple(sorted(map(repr, tags.items())))
        if known not in self.walked:
            self.stack.add(id(line))
            self.walked[known] = self.block(line.children, dict(stale), tags, frozenset())
            self.stack.discard(id(line))
        return dict(self.walked[known])

    def react(self, stale, key, how):
        before = stale
        for kind, effects in self.reactions:
            line = effects.line
            if effects.debounced or id(line) in self.stack or key[0] not in ("field", "mark") \
                    or not self.c.sets_off([(key, how)], kind, effects):
                continue
            ready = self.worked_out_for(effects)
            self.stack.add(id(line))
            given = {each: since for each, since in stale.items()
                     if ready is None or each[0] not in ready or since is not before.get(each)}
            stale = {**stale, **self.block(line.children, given, None, frozenset())}
            self.stack.discard(id(line))
        return stale

    def change(self, stale, line, key, seen=()):
        if key[0] in ("field", "mark") and key[3] == NEW:
            return
        for number, keep in enumerate(self.keeps):
            need = next((need for need in keep.needs if self.same(key, need, False)), None)
            if number in seen or need is None:
                continue
            owner = keep.target[3]
            over_all = any(each[0] == "things" and each[1] == keep.target[1] for each in keep.needs)
            if owner is None and not over_all and need[0] in ("field", "mark") and need[3] is None \
                    and need[1] == keep.target[1]:
                owner = key[3]
            stale[number, owner] = line, key
            self.change(stale, line, keep.aimed(owner), (*seen, number))

    def read(self, stale, line, key):
        if key[0] in ("field", "mark") and key[3] == NEW:
            return
        for (number, owner), (since, changed) in stale.items():
            keep = self.keeps[number]
            if not keep.at_once and self.same(keep.aimed(owner), key, False):
                self.hits.setdefault((spot(line), number), (line, since, keep, changed))

    def ask(self, stale, line, asked, tags, fresh):
        if self.through.get((spot(line), None), set()) & fresh:
            return
        sites = {retag_owner(key[3], tags) for key, _ in self.reads.get(spot(line), ())
                 if key[0] == "field" and key[2] == "*"}
        owner = sites.pop() if len(sites) == 1 else None
        kind = getattr(asked, "owner_kind", None)
        name = getattr(asked, "mark", None)
        if name is not None:
            for keep in self.keeps:
                if keep.target[0] == "mark" and keep.target[2] == name:
                    self.read(stale, line, ("mark", keep.target[1], name, owner))
        for key in self.defined(asked, set()):
            if key[0] in ("field", "mark") and key[3] is None and (kind is None or key[1] == kind):
                key = key[:3] + (owner,)
            self.read(stale, line, key)


def spot(line):
    """One sentence, together with the sentences written inside it, as in "If it is, set it."."""
    return id(line.unit), line.library, line.number


def under(line):
    yield line
    for child in line.children:
        yield from under(child)


def retag_owner(owner, tags):
    if tags is not None and isinstance(owner, tuple) and owner[0] == "role":
        return tags.get(owner[1])
    return owner


def retag(key, tags):
    return key[:3] + (retag_owner(key[3], tags),) if key[0] in ("field", "mark") else key


def refusals(compiler):
    if not getattr(compiler, "keeper_effects", None):
        return []
    found = []
    for line, since, keep, changed in Stale(compiler).check():
        kind = compiler.kinds[keep.target[1]].word
        value = keep.target[2] if keep.target[0] == "field" else None
        if value is None:
            value = next((name for name, adjective in compiler.kinds[keep.target[1]].adjectives.items()
                          if adjective.mark == keep.target[2]), keep.target[2])
        said = f"the {kind}'s {value}" if keep.target[0] == "field" else f'whether the {kind} is "{value}"'
        found.append(EnglishError(
            f'This reads {said}, which line {since.number} ("{since.text.strip()}") has just made out of date: '
            f'it is worked out again only when the turn ends (line {keep.line.number}: "{keep.line.text.strip()}").',
            line, line.indent, max(1, len(line.text.strip())), teach="kept",
            hint=f"Read it after the turn has ended, work it out here as line {keep.line.number} does, or save it "
                 f"in a \"Let\" before line {since.number} if the old value is the one you want."))
    return found
