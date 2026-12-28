"""What each thing in a program is worked out from, and the sentence that does it.

A place is a tuple: ("field", kind, property), ("var", slot, name), ("mark", kind, adjective),
("things", kind), ("answer", summary), ("param", summary, role), ("runs", summary), ("fails", summary),
("by", summary, place) for what one body writes, ("imagined",), ("random",), ("opinion", whose),
("unknown", key, what) for what is not recorded, or ("anywhere",) for what such a thing may change, or ("stops", key) for whether a sentence goes through.

The record is only trusted for what it lists. A sentence or value built from anything else is unknown,
so a new form answers "I can't tell" until it is added here."""

from collections import deque
from contextlib import contextmanager
from dataclasses import fields as parts_of, is_dataclass
from fractions import Fraction

from . import _marks, _undecided
from .lexer import EnglishError, Line, Token

STATE = ("field", "var", "mark", "things")
PLAIN = frozenset((str, int, float, bool, Fraction, Line, Token))
IMAGINED = ("imagined",)
RANDOM = ("random",)
ANYWHERE = ("anywhere",)
PROGRAM_STOPS = ("program stops",)
CLOCK = ("clock",)
ALL_SAID = ("everything said",)
SPENDING = ("spending",)
OUTSIDE = ("outside",)
GRANTS = ("grants",)
ASKS = frozenset(("SAsk", "SJudge", "SExtract"))
UNFOLLOWED = {
    "SUndoStep": "an Undo, whose changes are not recorded",
    "SRevisionAction": "a change of revision, whose effect is not recorded",
    "SSnapshotRestore": "a restored snapshot, whose changes are not recorded",
    "SPatchApply": "an applied patch, whose changes are not recorded",
}

RECORDED = frozenset("""
    SVar SConst SField SMaybeField SCmp SAssign SAugAssign SIf SFail SBin SBool SReturn SNot SCall SWorkout
    SAsk SSeq SPaired SWhether SRecord SRecordCopy SStrConcat SStrTrim SStrLen SStrSlice SStrFirstLast
    SWordCount STextTest SIsWhole SCreate SRemove SLoop SLoopCtrl SIn SInColl SCollLen SCollFirst SCollUpdate
    SListLit SSetLit SOrElse SRound SSetAdj SAdj SIsNone SIsKind SRefinementCheck SMinMax SNeg SAbs STagged
    SCond SBetween SMustSucceed SAtomic SMethodOrigin SHasOrigin SOutput STry SFilter SQuant SRowOf
    SSeedRandom SDrawInt SDrawChance SPick SShuffle
    SReadAs SConvert SMapGet SMapLit SRealRound SEachValue SOrdered SIsOrdered SExtract SAnswer SOldField SFind
    SJudge SThingGroup SSuppose SIndirectCall SKnowledgeValue SKnowledgeCheck SRealCall
    SAllowanceAmount
""".split())
STRANDS = frozenset(("At the same time", "Whichever finishes first", "For each ... at the same time"))
UNKNOWN_VALUES = frozenset(("SUnknown",))
DECLARING = frozenset("a an the there use for every to whenever when whether no only each this it its chapter section example keep".split())
DECLARED = frozenset(("rule", "unique_rule", "keep_list", "reaction", "settled", "example", "blank line",
                      "expected failure", "tried condition", "provider"))
CAN_STOP = frozenset(("SItemAt", "SRefinementCheck", "SMustSucceed", "SConvert", "SReadAs", "SCollFirst", "SRealCall",
                      "SAsk", "SJudge", "SExtract", "SDrawInt", "SFind"))


COUNTED = {"SLoop": (("count_expr", 0),), "SStrFirstLast": (("count", 0),), "SStrSlice": (("start", 1), ("end", 0))}
SURE_WHEN_WRITTEN = {"power": 1, "divisible": 1}
MAY_FAIL = frozenset(("character code", "date shift", "remainder", "square root"))


def _may_fail(node):
    """Can working out this value fail by itself, whatever it is made of?"""
    name, form = type(node).__name__, getattr(node, "detail", {}).get("exact")
    if form is not None:
        if form[0] == "rounded":
            return not (type(form[1][1]).__name__ == "SConst" and form[1][1].value > 0)
        if form[0] not in SURE_WHEN_WRITTEN:
            return form[0] in MAY_FAIL
        return not _is_written(form[1][SURE_WHEN_WRITTEN[form[0]]], 1)
    if name == "SBin" and node.op in ("/", "%", "mod", "remainder"):
        return not getattr(node.right, "value", None) if type(node.right).__name__ == "SConst" else True
    if name == "SCollUpdate":
        return node.op in ("list_set_at", "list_remove_at", "list_remove_end")
    if name in COUNTED:
        counts = ((getattr(node, part), least) for part, least in COUNTED[name])
        return any(count is not None and not _is_written(count, least) for count, least in counts)
    return name in CAN_STOP


def _is_written(node, least):
    """Is this a whole number written in the program that is `least` or more?"""
    value = getattr(node, "value", None) if type(node).__name__ == "SConst" else None
    return isinstance(value, (int, Fraction)) and value >= least and value.denominator == 1


def depends_on(*places):
    return _marks.Marks(deps=frozenset(places))


def place_of(key):
    """The place a compiler's read or change key stands for, or None for one kept inside a body. The property of
    a thing written by its name has a fourth part, which thing."""
    if key[0] == "field" and len(key) > 3 and isinstance(key[3], tuple) and key[3][0] == "thing":
        return ("field", key[1], key[2], key[3][1])
    if key[0] in ("field", "mark"):
        return (key[0], key[1], key[2])
    if key[0] == "things":
        return ("things", key[1])
    if key[0] == "var" and key[1] is not None:
        return ("var", key[1].slot, key[1].name)
    return None


def wrote(flow, key):
    """Note a write. One that isn't to a particular named thing may reach a thing of any kind under this one."""
    place = place_of(key)
    if place is None:
        return
    flow.wrote(place)
    if place[0] == "field" and len(place) == 3:
        flow.wrote(("generic", *place[1:]))


def random_used(flow, drawn):
    """A draw depends on the seed and on every draw before it, and changes what comes after."""
    if drawn:
        flow.read(depends_on(RANDOM))
    flow.wrote(RANDOM)


_part_names = {}


def _children(node):
    if isinstance(node, (tuple, list, frozenset)):
        return node
    names = _part_names.get(type(node))
    if names is None:
        names = _part_names[type(node)] = tuple(
            each.name for each in parts_of(node) if each.name not in ("line", "proc", "workout")
        ) if is_dataclass(type(node)) else ()
    return [getattr(node, name) for name in names]


def recorded(node, *read):
    """Say that what this node does or gives comes only from what the sentence notes that it reads, through the
    values in `read`, and that it changes only what the sentence notes that it changes."""
    from .prover import detailed
    return detailed(node, recorded=tuple(getattr(each, "sym", each) for each in read))


def _strands_are_followed(block):
    """Is this a block of strands, none of which leaves the verb or the loop it stands in?"""
    from .prover import _leaves
    if type(block).__name__ != "SOpaque" or block.reason.strip('"') not in STRANDS or None in block.exprs:
        return False
    loop = getattr(block.loop, "loop_id", None)
    return block.loop is not None and not _leaves(block.exprs, () if loop is None else (loop,))


def _read_by_strands(block):
    """What a block of strands is made of: its sentences, and for a loop what it goes through and its limit."""
    limit = getattr(block.loop, "detail", {}).get("limit_sym")
    return (*block.exprs, getattr(block.loop, "source", None), limit)


class Records:
    def __init__(self):
        self.linked = False
        self.marked = set()
        self.watching = None
        self.covered = {}
        self.lines = {}
        self.checks = []
        self.opaque = set()
        self.edges = {}
        self.roles = {}
        self.named = {}
        self.calls = {}
        self.sites = {}
        self.taken = []
        self.rules = []
        self.paired = []
        self.revised = []
        self.homes = {}
        self.touched = []
        self.ran, self.asked, self.through, self.made, self.units = [], [], [], [], []
        self.reactions = []
        self.kept = set()
        self.kept_parts = {}
        self.settled = []
        self.held = []
        self.parents = {}
        self.indexed = None
        self.strands = []
        self.open_strands = []
        self.definitions = set()
        self.leaning = []
        self.performs = {}
        self.inside = []
        self.detached_by = {}
        self.pauses = set()
        self.touching = []
        self.removals = 0
        self.setting_off = {}
        self.assumptions = []
        self.assuming = []
        self.ways_out = {}
        self.set_off_later = set()

    def edge(self, target, source, line, read_line=None):
        if target != source:
            self.edges.setdefault(target, {}).setdefault(source, (line, read_line))

    def rests_on(self, target, sources, line):
        for source in frozenset(sources).difference(self.edges.get(target, ())):
            self.edge(target, source, line)

    def key(self, line):
        if line is None:
            return None
        self.lines[id(line)] = line
        return id(line)

    def unknown(self, line, what):
        return ("unknown", self.key(line), what)

    def declare(self, summary, name, roles):
        self.named[summary] = name
        self.roles[summary] = list(roles)

    def defines(self, summary, name, sources, line):
        """A definition of one sentence, such as an adjective: its answer is what it reads."""
        self.declare(summary, name, ())
        for source in sources:
            self.edge(("answer", summary), source, line)

    def defined(self, summary, name, read, line):
        """A definition of one sentence, such as an adjective: its answer is what it reads, and wherever that can
        fail, so can the sentence that uses it."""
        self.defines(summary, name, read.marks.deps, line)
        fails = ("fails", summary)
        self.rests_on(fails, read.left.deps, line)
        if read.may_fail:
            self.rests_on(fails, read.marks.deps, line)
        self.lean(fails, read, line)
        self.touching.append((fails, read.touched, line, None))

    def made_of(self, type_, reason, *read):
        """A value that only running the program works out, from nothing but the values in `read` and what its
        sentence notes that it reads."""
        from .prover import SUnknown
        return recorded(SUnknown(type_, reason), *read)

    def by_library(self, summary, roles, line):
        """A value that a library's own code works out. What it gives and whether it fails come from what it is
        given and what was changed outside the program. As it isn't declared, `link` adds that its answer may come
        from something else too."""
        sources = (*(("param", summary, role) for role in roles), OUTSIDE)
        self.rests_on(("fails", summary), (*sources, ("runs", summary)), line)
        self.rests_on(("answer", summary), sources, line)

    def may_not_go_through(self, c, part, line):
        """This sentence can fail because of `part` of what it reads, and not because of the rest."""
        frame, owner = c.flow.frame, c.verb or c.workout
        if frame is None:
            return
        token = ("stops", self.key(line))
        self.rests_on(token, part.marks.deps | c.flow.condition().deps, line)
        frame.left |= depends_on(token)
        if owner is not None and not self.inside and not c.flow.caught():
            self.edge(("fails", owner.summary), token, line)

    def left_by(self, c, loop):
        """A sentence that ends the loop with this number stands here."""
        self.ways_out[loop] = self.ways_out.get(loop, frozenset()) | c.flow.condition().deps

    def may_go_on(self, c, condition, loop, line):
        """A "While" that goes round too often is stopped. Its condition, and what ends it early, decide that."""
        self.may_not_go_through(c, condition, line)
        if c.flow.frame is not None:
            self.rests_on(("stops", self.key(line)), self.ways_out.get(loop, ()), line)

    def grants(self, c, node, line, *read, limited=False, dated=False):
        """This sentence gives an authorization or takes one back, and is refused to some. How much of a limit is left
        rests on what was spent, and whether a date has passed on how long everything took."""
        c.flow.wrote(GRANTS)
        c.flow.may_fail()
        self.rests_on(GRANTS, (*([SPENDING] if limited else ()), *([CLOCK] if dated else ())), line)
        return recorded(node, *(each for each in read if each is not None))

    def spends(self, summary, sources, line):
        """Doing this verb takes money, and is refused where too little is left."""
        fails, runs = ("fails", summary), ("runs", summary)
        self.rests_on(SPENDING, (*sources, runs), line)
        self.rests_on(fails, (*sources, runs, SPENDING), line)

    def refused(self, summary, read, line):
        """Using this verb or value is refused, or not, because of what `read` holds."""
        fails = ("fails", summary)
        self.rests_on(fails, read.marks.deps | read.left.deps, line)
        self.lean(fails, read, line)
        self.touching.append((fails, read.touched, line, None))

    def takes(self, summary, name, params, scope):
        """Declare a verb or value, and let what its body reads of a role say so."""
        self.declare(summary, name, [each.name for each in params])
        for each in params:
            if each.name in scope.names:
                scope.names[each.name].marks |= depends_on(("param", summary, each.name))

    def removed(self, c, kind, everything_inside):
        """Whether a thing of this kind, and of any kind that goes with it, is still there."""
        gone = {kind}
        while everything_inside:
            inside = {name for name, K in c.kinds.items() for type_ in K.fields.values()
                      if any(c.is_subkind(type_.rstrip("?"), each) or c.is_subkind(each, type_.rstrip("?"))
                             for each in gone)}
            if inside <= gone:
                break
            gone |= inside
        self.removals += 1
        at = None if self.any_time(c) else self.removals
        for each in gone:
            c.flow.wrote(("gone", each, at))
        for loop in c.loops:
            loop["may_remove"] = True

    def any_time(self, c):
        """Can this sentence run before or between sentences that are written further up?"""
        return bool(c.verb or c.workout or self.inside or self.open_strands)

    def touch(self, c, frame, line, owner, fails):
        """A sentence that uses a removed thing doesn't go through. `before` says how many of the removals that are
        written at the top level come before it, or None where that says nothing."""
        before = None
        if not self.any_time(c) and not c.loops:
            own = [place[2] for place in frame.writes if place[0] == "gone" and place[2] is not None]
            before = min(own) - 1 if own else self.removals
        for kind in frame.touched:
            used = ("used", owner, kind, before)
            self.touching.append((used, (kind,), line, before))
            frame.left |= depends_on(used)
            if fails is not None:
                self.edge(fails, used, line)

    def fails_when_set_off(self, c, effects, line):
        """A reaction is defined here and runs later: what can go wrong in it counts where something sets it off. One
        that a person sets off can run at any moment, so that goes on counting from here."""
        frame = c.flow.frame
        if effects.momentary_marks or frame is None:
            return
        fails = ("fails", effects.summary)
        self.rests_on(fails, frame.left.deps | (frame.marks.deps if frame.may_fail else frozenset()), line)
        self.touching.append((fails, frame.touched, line, None))
        frame.left, frame.may_fail, frame.touched = _marks.CLEAN, False, frozenset()
        self.set_off_later.add(effects.summary)

    def may_set_off(self, c, frame, line, owner, fails, anything):
        """What this sentence changes may set a reaction off, and that may fail."""
        before = None if self.any_time(c) else len(self.reactions)
        changed = [place for place in frame.writes if place[0] in STATE or place == OUTSIDE]
        for place in (*changed, *([ANYWHERE] if anything else ())):
            found = ("sets off", owner, place, before)
            self.setting_off[found] = line
            frame.left |= depends_on(found)
            if fails is not None:
                self.edge(fails, found, line)

    def join_reactions(self):
        for found, line in self.setting_off.items():
            _, _, place, before = found
            for effects, _ in self.reactions[:before]:
                summary = effects.summary
                if summary in self.set_off_later and self.may_start(place, summary):
                    self.edge(found, ("fails", summary), line)

    def assumes(self, read, line):
        """An assumption is checked where it stands, and after every change that comes later."""
        place = ("assumption", len(self.assumptions))
        self.assumptions.append(place)
        self.rests_on(place, read.marks.deps, line)

    def may_break_an_assumption(self, c, frame, line, owner, fails):
        """A change to what an assumption reads doesn't go through where the assumption no longer holds."""
        changed = [place for place in frame.writes if place[0] in STATE]
        if not changed:
            return
        before = None if self.any_time(c) or c.loops else len(self.assumptions)
        token = ("keeps assumptions", owner, self.key(line))
        self.assuming.append((token, changed, frame.marks.deps, before, line))
        frame.left |= depends_on(token)
        if fails is not None:
            self.edge(fails, token, line)

    def join_assumptions(self):
        for token, changed, sources, before, line in self.assuming:
            for assumption in self.assumptions[:before]:
                if any(self.may_change(place, assumption) for place in changed):
                    self.rests_on(token, (*sources, assumption), line)

    def may_change(self, place, root):
        """Can a change to `place` change what `root` is read from?"""
        watched = self.watched(root)
        if place[0] != "things":
            return self.feeds(self.recomputed((place[:3],)), watched)
        kinds = [each[1] for each in watched if each[0] != "var" and each != OUTSIDE]
        return any(kind in self.wider(place[1]) or place[1] in self.wider(kind) for kind in kinds)

    def may_start(self, place, reaction):
        if place == ANYWHERE:
            return True
        if place[0] != "things":
            return self.sets_off(self.recomputed((place[:3],)), reaction)
        kinds = [each[1] for each in self.watched(("runs", reaction)) if each[0] != "var" and each != OUTSIDE]
        return not kinds or any(kind in self.wider(place[1]) or place[1] in self.wider(kind) for kind in kinds)

    def join_removed(self):
        gone = [place for place in self.edges if place[0] == "gone"]
        for token, kinds, line, before in self.touching if gone else ():
            for place in gone:
                if before is not None and place[2] is not None and place[2] > before:
                    continue
                if any(place[1] in self.wider(kind) or kind in self.wider(place[1]) for kind in kinds):
                    self.edge(token, place, line)

    def definition_used(self, flow, summary):
        """A definition is no verb, so nothing else says that using it may fail."""
        self.definitions.add(summary)
        if flow.frame is not None:
            flow.frame.left |= depends_on(("fails", summary))

    def lean(self, token, frame, line):
        """Remember the definitions that `frame` uses: if one of them can fail, `token` rests on all that is read
        there, since that says which thing it is asked about."""
        used = [place[1] for place in frame.left.deps if place[0] == "fails" and place[1] in self.definitions]
        for summary in used:
            self.leaning.append((token, summary, frame.marks.deps, line))
        return bool(used)

    def can_fail(self, summary):
        """Does anything decide whether this fails?"""
        waiting, seen = [("fails", summary)], set()
        while waiting:
            place = waiting.pop()
            if place in seen:
                continue
            if place[0] not in ("fails", "ends", "stops", "strands", "used", "sets off", "keeps assumptions"):
                return True
            seen.add(place)
            waiting.extend(self.edges.get(place, ()))
        return False

    def settle_leaning(self):
        waiting = self.leaning
        while waiting:
            failing = {summary for summary in {each[1] for each in waiting} if self.can_fail(summary)}
            if not failing:
                return
            for token, summary, sources, line in waiting:
                if summary in failing:
                    self.rests_on(token, sources, line)
            waiting = [each for each in waiting if each[1] not in failing]

    def survey(self, c, node):
        """What `node` is made of that isn't recorded: (a value nobody can follow, a sentence that may do anything,
        whether it can stop)."""
        if node is None or isinstance(node, (str, int, float, bool, Line, Token)):
            return None, None, node is None
        if id(node) in self.covered:
            return self.covered[id(node)][1]
        self.covered[id(node)] = (node, (None, "something that refers to itself, which this check can't follow", True))
        value = doing = None
        stops = False
        children = _children(node)
        name = type(node).__name__
        if isinstance(node, (tuple, list, frozenset)) or not is_dataclass(node):
            pass
        elif not (name.startswith("S") and name[1:2].isupper()):
            pass
        elif "recorded" in getattr(node, "detail", {}):
            children = node.detail["recorded"]
            stops = name == "SMayFail"
            if None in children:
                value = "a value this check can't follow"
        elif name in UNKNOWN_VALUES:
            detail = getattr(node, "detail", {})
            if not (node.nested or "exact" in detail or "calendar" in detail and not c.clock_varies):
                value, stops = "a value this check can't follow", True
        elif name == "SOpaque" and node.reason.strip('"') == "Wait":
            stops, children = True, node.exprs
        elif _strands_are_followed(node):
            children = _read_by_strands(node)
            stops = children[-1] is not None
        elif name == "SOpaque" and node.reason.strip('"') == "Every" and None not in node.exprs:
            stops, children = True, (*node.exprs, node.detail["seconds"], node.detail["cond"])
        elif name == "SOpaque" and node.reason.strip('"') == "Meanwhile" and node.loop is not None:
            children = node.exprs
        elif name == "SPromise" or name == "SMayFail" and node.reason == _undecided.MET:
            children = ()
        elif name == "SNoop":
            line = getattr(node, "line", None)
            tag = getattr(node, "detail", {}).get("sentence")
            said = (line or c.line).text.strip().lower()
            if tag not in DECLARED and said.split(" ", 1)[0] not in DECLARING and not said.startswith("for example"):
                doing = "a sentence this check does not record"
        elif name not in RECORDED:
            reason = getattr(node, "reason", None)
            doing = reason if isinstance(reason, str) else \
                UNFOLLOWED.get(name) or f"{name[1:].lower()}, which is not recorded"
        elif name == "SAdj":
            K = c.kinds.get(node.kind)
            adjective = K.adjectives.get(node.adj) if K is not None else None
            if adjective is None or not (adjective.stored or getattr(adjective.effects, "summary", None) in self.named):
                value = f'"{node.adj}", which is not recorded'
        stops = stops or _may_fail(node)
        for child in children:
            if child is None or type(child) in PLAIN:
                continue
            found = self.survey(c, child)
            value, doing, stops = value or found[0], doing or found[1], stops or found[2]
        if name == "SOpaque" and node.reason.strip('"') == "Meanwhile":
            stops = False
        found = (value, doing, stops)
        self.covered[id(node)] = (node, found)
        return found

    def doubt(self, c, sym):
        """Why the value a sentence reads can't be traced, or None."""
        if sym is None:
            return "a value this check can't follow"
        value, doing, _ = self.survey(c, sym)
        return doing or value

    def guarded(self, summary, sources, line):
        for source in sources:
            self.edge(("runs", summary), source, line)
            self.edge(("fails", summary), source, line)

    @contextmanager
    def of_strands(self, c, line, timed=True):
        """A block of strands. One that fails, or finishes first, gives up the others, so whatever decides how long
        a strand takes or whether it fails decides everything in the block. A "Try" undoes its block in the same way,
        but how long that takes matters only where it has a limit (`timed`)."""
        token = ("strands", self.key(line))
        c.flow.read(depends_on(token))
        started = []
        self.open_strands.append((token, getattr(c.verb or c.workout, "summary", None), started, timed))
        try:
            yield
        finally:
            self.open_strands.pop()
        frame = c.flow.frame
        self.rests_on(token, frame.left.deps | frame.stopped.deps, line)
        self.strands.append((token, frozenset(frame.writes), started, line))
        _undecided.after_try(c, line, frame)

    @contextmanager
    def detached(self, c, line, home, in_a_loop):
        """The block of a "Meanwhile" in the body `home`. It goes on by itself, but one that fails or ends the program
        stops everything else at its next wait, and is stopped in the same way by everything else."""
        key, frame = self.key(line), c.flow.frame
        left, stopped = frame.left, frame.stopped
        self.detached_by[key] = getattr(home, "summary", None), home is not None or in_a_loop
        self.inside.append(key)
        try:
            with c.flow.under(depends_on(("others", key))):
                yield
        finally:
            self.inside.pop()
        self.rests_on(("detached", key), (frame.left.deps | frame.stopped.deps) - self.pauses, line)
        frame.left, frame.stopped = left, stopped

    def note_what_stops(self, c, frame, line, sym):
        """What can stop the program itself, and where the work that goes on by itself can stop this."""
        owner, form = c.verb or c.workout, type(sym).__name__
        reason = sym.reason.strip('"') if form == "SOpaque" else None
        if reason == "Wait" and not frame.may_fail \
                and type(getattr(sym, "detail", {}).get("seconds")).__name__ in ("NoneType", "SConst"):
            self.pauses.add(("stops", self.key(line)))
        if owner is None and not c.flow.caught():
            self.rests_on(PROGRAM_STOPS, (frame.left.deps | frame.stopped.deps) - self.pauses, line)
            if form == "SFail":
                self.rests_on(PROGRAM_STOPS, frame.marks.deps, line)
        timed = c.timing.records[-1] if c.timing.records else None
        if timed is None or not (timed.waits or timed.lets_others_work) or reason == "Meanwhile":
            return
        self.rests_on(CLOCK, frame.marks.deps, line)
        if not self.inside:
            others = depends_on(("others", None))
            frame.left |= others
            frame.stopped |= others
            if owner is not None:
                self.rests_on(("ends", owner.summary), others.deps, line)

    def join_detached(self):
        for key, (_, repeated) in self.detached_by.items():
            others = [("detached", other) for other in self.detached_by if other != key or repeated]
            self.rests_on(("others", key), (PROGRAM_STOPS, *others), None)
            self.rests_on(("others", None), (("detached", key),), None)

    def takes_time(self, owner, sources, line):
        """How long a sentence of `owner` takes rests on `sources`."""
        if owner is not None:
            self.rests_on(("pace", owner), sources, line)
        for token, holder, _, timed in self.open_strands:
            if holder is owner and timed:
                self.rests_on(token, sources, line)

    def join_strands(self):
        """A verb done by a strand or in a "Try", or a reaction it sets off, can fail there too."""
        for token, writes, started, line in self.strands:
            bodies = set().union(*map(self.bodies_after, started))
            for effects, _ in self.reactions:
                if self.sets_off(self.recomputed(place[:3] for place in writes), effects.summary):
                    bodies |= {effects.summary, *self.bodies_after(effects.summary)}
            for body in sorted(bodies, key=lambda each: each.number):
                self.edge(token, ("fails", body), line)
                self.edge(token, ("asks", body), line)
            for key, (home, _) in self.detached_by.items():
                if home in bodies:
                    self.edge(("others", key), token, line)

    def judge(self, c, frame, line, sym):
        """Before what a sentence writes is recorded: say what about it isn't known."""
        owner = c.verb or c.workout
        value, doing, stops = self.survey(c, sym)
        stops = stops or frame.may_fail
        steps = _undecided.steps_summary(c)
        self.homes[self.key(line)] = getattr(owner, "summary", steps)
        if type(sym).__name__ == "SRevisionAction":
            self.revised.append((sym.target, line))
        if type(sym).__name__ == "SOutput":
            alone = owner is None or getattr(owner, "verb", "").startswith("whenever")
            said = ("said", None if alone else owner.summary)
            for source in frame.marks.deps:
                self.edge(said, source, line)
        if sym is None:
            doing = "a sentence this check does not record"
        fails = None if owner is None or c.flow.caught() or self.inside else ("fails", owner.summary)
        unrecorded = owner is not None and not c.flow.within_a_recorded_body()
        if type(sym).__name__ == "SFail" and sym.kind == "end" and owner is not None and not self.inside:
            if getattr(owner, "verb", "").startswith("whenever"):
                doing = '"End the program." in a reaction, whose effect on what comes after is not followed'
            else:
                ends = ("ends", owner.summary)
                self.edge(ends, ("runs", owner.summary), line)
                for source in frame.marks.deps | c.flow.condition().deps:
                    self.edge(ends, source, line)
        if unrecorded:
            value = value or "a block that runs for a reason this check does not record"
        if value or doing:
            unknown = self.unknown(line, doing or value)
            c.flow.read(depends_on(unknown))
        if doing:
            self.opaque.add(getattr(owner, "summary", steps))
            for source in frame.marks.deps:
                self.edge(ANYWHERE, source, line)
        timed = c.timing.records[-1] if c.timing.records else None
        if timed is not None and (timed.waits or timed.lets_others_work):
            self.takes_time(getattr(owner, "summary", None), frame.marks.deps, line)
        writes = [place for place in frame.writes if place[0] in ("field", "things")]
        token = ("stops", self.key(line))
        if not frame.caught and self.lean(token, frame, line):
            frame.left |= depends_on(token)
            if fails is not None:
                self.edge(fails, token, line)
        if frame.touched and not frame.caught:
            self.touch(c, frame, line, getattr(owner, "summary", None), fails)
        if not frame.caught:
            self.may_break_an_assumption(c, frame, line, getattr(owner, "summary", None), fails)
        if c.reactive and not frame.caught:
            self.may_set_off(c, frame, line, getattr(owner, "summary", None), fails, bool(doing))
        if doing or not frame.caught and (stops or writes):
            frame.superseded = frozenset(place for place in frame.marks.deps if place[0] == "stops")
            for earlier in frame.superseded:
                self.edge(token, earlier, line)
            frame.left |= depends_on(token)
            if line.text.strip().lower().startswith(("wait ", "every ")):
                frame.stopped |= depends_on(token)
            if fails is not None:
                self.edge(fails, token, line)
            self.checks.append((token, frozenset(place[1] for place in writes), frame.marks.deps, stops or bool(doing),
                                line))
        if type(sym).__name__ in ASKS:
            self.rests_on(SPENDING, frame.marks.deps, line)
            self.edge(token, SPENDING, line)
        self.note_what_stops(c, frame, line, sym)

    def written(self, flow, frame, line, owner, sources):
        for place in frame.writes:
            if place[0] == "fails" and flow.caught():
                continue
            targets = [place]
            if place[0] == "things":
                targets += [("field-of", place[1])]
            if owner is not None and place[0] in STATE:
                targets.append(("by", owner, place))
            parts = self.kept_parts.get(id(line))
            if parts is None or place != ("things", parts[0]):
                self.written_from(flow, frame, line, targets, sources)
                continue
            kind, shared, own = parts
            shared = shared | (frozenset(sources) - frozenset().union(*own.values()))
            self.written_from(flow, frame, line, targets, shared)
            for name, read in own.items():
                field = ("field", kind, name)
                owned = [field] if owner is None else [field, ("by", owner, field)]
                self.written_from(flow, frame, line, owned, shared | read)

    def written_from(self, flow, frame, line, targets, sources):
        for source in sources:
            if frame.confirmed and source[0] in ("opinion", "report"):
                continue
            where = None
            for target in targets:
                if target == source:
                    continue
                known = self.edges.setdefault(target, {})
                if source not in known:
                    where = where or (line, flow.origin_of(source))
                    known[source] = where

    def call(self, caller, callee, arguments, pc, line, caught=False):
        if caller is not None:
            self.calls.setdefault(caller, {})[callee] = True
        self.roles.setdefault(callee, [role for role, _ in arguments])
        self.sites.setdefault(callee, set()).add(self.key(line))
        for role, sources in arguments:
            self.rests_on(("param", callee, role), sources, line)
            self.rests_on(("param", callee, role), pc, line)
        self.rests_on(("runs", callee), pc, line)
        self.takes_time(caller, (("pace", callee),), line)
        for _, holder, started, _ in self.open_strands:
            if holder is caller:
                started.append(callee)
        if self.inside:
            return
        if caller is not None:
            self.edge(("ends", caller), ("ends", callee), line)
        if caller is not None and not caught:
            self.edge(("fails", caller), ("fails", callee), line)

    def take(self, summary):
        if summary not in self.taken:
            self.taken.append(summary)

    def performed(self, owner, given, name, count, line):
        """What stands for the verbs that a "Perform" in `owner` can run, until `link` finds which they are."""
        key = self.key(line), name
        if key not in self.performs:
            self.performs[key] = (_marks.Summary(), line, [])
        summary, _, ways = self.performs[key]
        ways.append((owner, given))
        self.declare(summary, name, ["value"] if count == 1 else [f"value in place {at + 1}" for at in range(count)])
        return summary

    def link(self, c):
        """Join what is only known once every body is compiled: providers, verbs as values, rules that stop."""
        if self.linked:
            return
        self.linked = True
        self.parents = {name: kind.parent for name, kind in c.kinds.items()}
        for token, kinds, sources, stops, line in self.checks:
            checked = [kind for kind in kinds if any(
                K.rules or K.history_rules for other, K in c.kinds.items()
                if c.is_subkind(kind, other) or c.is_subkind(other, kind))]
            checked += [rule.kind for rule in c.unique_rules if rule.kind in kinds]
            if stops or checked:
                for source in (*sources, *(("field", kind, "*") for kind in checked)):
                    self.edge(token, source, line)
        for summary, _, ways in self.performs.values():
            summary.stands_for = list(dict.fromkeys(
                verb for owner, given in ways for verb in c.passed_verbs.may_run(c, self.held, owner, given)))
        for summary in list(self.roles):
            for impl in summary.stands_for:
                self.edge(("answer", summary), ("answer", impl), None)
                self.edge(("runs", impl), ("runs", summary), None)
                self.edge(("fails", summary), ("fails", impl), None)
                self.edge(("ends", summary), ("ends", impl), None)
                self.edge(("pace", summary), ("pace", impl), None)
                self.calls.setdefault(summary, {})[impl] = True
                for role, other in zip(self.roles.get(summary, ()), self.roles.get(impl, ())):
                    self.edge(("param", impl, other), ("param", summary, role), None)
        self.watching = {}
        self.join_strands()
        self.join_detached()
        self.join_removed()
        self.join_reactions()
        self.join_assumptions()
        self.watching = None
        self.rests_on(ALL_SAID, [place for place in self.edges if place[0] == "said"], None)
        _undecided.join(c)
        self.settle_leaning()
        for place in {source for sources in self.edges.values() for source in sources}:
            if place[0] in ("answer", "fails") and place[1] not in self.named and not place[1].stands_for:
                if place[0] == "answer":
                    self.edge(place, ("unknown", None, "a definition this check does not record"), None)

    def wider(self, kind):
        """`kind` and every kind it is a kind of."""
        chain = [kind]
        while self.parents.get(chain[-1]) is not None:
            chain.append(self.parents[chain[-1]])
        return chain

    def reaching(self, place):
        """The written places a read of this property may see. A thing of a narrower kind is one of the wider kind
        too, and what is written to one thing by its name is not read from another."""
        if self.indexed != len(self.edges):
            self.indexed, self.fields, self.created = len(self.edges), {}, []
            for target in self.edges:
                if target[0] == "field":
                    self.fields.setdefault(target[2], []).append(target)
                elif target[0] == "field-of":
                    self.created.append(target)
        _, kind, prop, *thing = place
        above = self.wider(kind)
        written = [t for targets in self.fields.values() for t in targets] if prop == "*" else \
            [*self.fields.get(prop, ()), *self.fields.get("*", ())]
        for other in written:
            _, its, _, *named = other
            narrower = not thing and kind in self.wider(its)
            if named and (named == thing or narrower) or not named and (its in above or narrower):
                yield other

    def sources_of(self, place):
        yield from self.edges.get(place, {}).items()
        if place[0] == "by" and place[2][0] == "field":
            for other in self.reaching(place[2]):
                yield from self.edges.get(("by", place[1], other), {}).items()
        if place[0] == "field":
            for other in self.reaching(place):
                yield from self.edges[other].items()
            above = self.wider(place[1])
            for target in self.created:
                if target[1] in above or place[1] in self.wider(target[1]):
                    yield from self.edges[target].items()
        if place[0] in STATE or place == OUTSIDE:
            yield from ((source, where) for source, where in [(ANYWHERE, (None, None))] if ANYWHERE in self.edges)

    def turn(self, item):
        """Where a source comes among those of one place: by what it is, then as the program declares it, then by line."""
        source, (line, _) = item
        owner = source[1] if len(source) > 1 else None
        if source[0] in ("stops", "unknown", "strands", "detached", "others"):
            owner = self.lines.get(owner)
        return (repr(source[:1] + source[2:]), getattr(owner, "number", 0), str(owner) if isinstance(owner, str) else "",
                getattr(line, "number", 0))

    def search(self, starts, wanted, through_state=True, avoid=(), sources_of=None):
        """The shortest way from one of `starts` back to a place that is `wanted`, or None."""
        sources_of = sources_of or self.sources_of
        came_from = {start: None for start in starts}
        waiting = deque(starts)
        while waiting:
            place = waiting.popleft()
            for source, where in sorted(sources_of(place), key=self.turn):
                if source in came_from or source[0] in avoid:
                    continue
                came_from[source] = (place, where)
                if wanted(source):
                    steps, at = [], source
                    while came_from[at] is not None:
                        towards, where = came_from[at]
                        steps.append((towards, at, where))
                        at = towards
                    return source, steps[::-1]
                if through_state or source[0] not in STATE:
                    waiting.append(source)
        return None

    def run_in_a_block(self):
        """The bodies that a "Try:" or a strand runs, so that something goes on after they fail."""
        return {source[1] for target, sources in self.edges.items() if target[0] == "strands"
                for source in sources if source[0] == "asks"}

    def behind(self, starts, stops=(), avoid=()):
        """Every place that these rest on, up to what is stored, and up to the `stops`."""
        waiting = sorted((place for place in starts if place[0] not in avoid), key=str)
        seen = dict.fromkeys(waiting)
        while waiting:
            place = waiting.pop()
            if place[0] in STATE or place in stops:
                continue
            for source, _ in self.sources_of(place):
                if source not in seen and source[0] not in ("anywhere", "unknown") and source[0] not in avoid:
                    seen[source] = None
                    waiting.append(source)
        return seen

    def resting_on(self, starts, wanted, through_state=True):
        """Each place reached from `starts` that rests on a `wanted` one, with the first such one."""
        users, seen, waiting = {}, set(starts), sorted(starts, key=str)
        for place in waiting:
            if not through_state and place[0] in STATE:
                continue
            for source, _ in self.sources_of(place):
                if source[0] in ("anywhere", "unknown"):
                    continue
                users.setdefault(source, []).append(place)
                if source not in seen:
                    seen.add(source)
                    waiting.append(source)
        found = {}
        for source in sorted(filter(wanted, seen), key=str):
            marking = [source]
            while marking:
                place = marking.pop()
                if place not in found:
                    found[place] = source
                    marking.extend(users.get(place, ()))
        return found

    def reached_by(self, summary):
        seen, waiting = [], [summary]
        while waiting:
            each = waiting.pop()
            if each not in seen:
                seen.append(each)
                waiting.extend(self.calls.get(each, ()))
        return seen

    def bodies_after(self, summary):
        """Every body that can write because `summary` ran: what it calls, what runs once everything has settled, and
        the reactions that their changes, and theirs, set off, with what those call."""
        bodies = set(self.reached_by(summary))
        for settled in self.settled:
            bodies.update(self.reached_by(settled))
        waiting = [effects.summary for effects, _ in self.reactions]
        while True:
            written = self.recomputed(target[2][:3] for target in self.edges
                                      if target[0] == "by" and target[1] in bodies)
            started = [each for each in waiting if self.sets_off(written, each)]
            if not started:
                return bodies
            for reaction in started:
                waiting.remove(reaction)
                for target, sources in self.edges.items():
                    if ("runs", reaction) not in sources:
                        continue
                    if target[0] == "by":
                        bodies.add(target[1])
                    elif target[0] == "runs":
                        bodies.update(self.reached_by(target[1]))

    def watched(self, place):
        """What is stored that `place` is read from, directly or through a definition."""
        if self.watching is not None and place in self.watching:
            return self.watching[place]
        seen, waiting, watched = set(), [place], []
        while waiting:
            for source, _ in self.sources_of(waiting.pop()):
                if source in seen:
                    continue
                seen.add(source)
                if source[0] in STATE or source == OUTSIDE:
                    watched.append(source)
                elif source[0] == "answer":
                    waiting.append(source)
        if self.watching is not None:
            self.watching[place] = watched
        return watched

    def feeds(self, written, watched):
        if OUTSIDE in watched and OUTSIDE in self.edges:
            return True
        return any(self.same_stored(one, other) for one in watched for other in written)

    def recomputed(self, written):
        """`written`, with every kept property that a change to one of them works out again."""
        written = set(written)
        waiting = [(each, self.watched(each)) for each in self.kept - written]
        while True:
            fed = [(each, watched) for each, watched in waiting if self.feeds(written, watched)]
            if not fed:
                return written
            for item in fed:
                waiting.remove(item)
                written.add(item[0])

    def sets_off(self, written, reaction):
        """Can a change to one of `written` be what the reaction watches? One that watches nothing stored always may."""
        watched = self.watched(("runs", reaction))
        return not watched or self.feeds(written, watched)

    def same_stored(self, one, other):
        if one[0] != other[0]:
            return False
        if one[0] == "var":
            return one == other
        related = one[1] in self.wider(other[1]) or other[1] in self.wider(one[1])
        return related and (one[0] == "things" or one[2] == other[2] or "*" in (one[2], other[2]))

    def describe(self, place):
        sort = "field" if place[0] == "generic" else place[0]
        if sort == "mark":
            return f"whether the {place[1]} is {place[2]}"
        if sort == "field":
            return f"the {place[1]}'s {'name' if place[2] == '*' else place[2]}"
        if sort == "var":
            return f'"{place[2]}"'
        if sort == "things":
            return f"which {place[1]} things there are"
        if sort == "imagined":
            return "an imagined outcome"
        if sort == "random":
            return "what is drawn at random"
        if sort in ("said", "everything said"):
            return "what is said"
        if sort == "report":
            return f"a person's own report ({place[1]})"
        if sort == "opinion":
            return f"an unconfirmed opinion ({place[1]})"
        if sort == "param":
            return f'the {place[2]} given to "{self.named.get(place[1], "a verb")}"'
        if sort == "answer":
            return f'the answer of "{self.named.get(place[1], "a definition")}"'
        if sort == "runs":
            return f'whether "{self.named.get(place[1], "a reaction")}" runs'
        if sort == "ends":
            return f'whether "{self.named.get(place[1], "a verb")}" ends the program'
        if sort == "fails":
            return f'whether "{self.named.get(place[1], "a verb")}" fails'
        if sort == "asks":
            line = getattr(place[1], "line", None)
            meeting = f"the sentence on line {line.number}" if line is not None else \
                f'"{self.named.get(place[1], "a reaction")}"'
            return f"whether {meeting} meets an open question"
        if sort == "pace":
            return f'how long "{self.named.get(place[1], "a verb")}" takes'
        if sort == "strands":
            return f"how the block on line {self.lines[place[1]].number} comes out"
        if sort == "gone":
            return f"which {place[1]} things have been removed"
        if sort == "used":
            return f"whether a sentence uses a removed {place[2]}"
        if sort == "sets off":
            return "whether a reaction to a change goes through"
        if sort in ("assumption", "keeps assumptions"):
            return "whether an assumption still holds"
        if sort == "spending":
            return "how much of an allowance is left"
        if sort == "grants":
            return "who is authorized to do what"
        if sort == "outside":
            return "what is in the files and folders outside the program"
        if sort == "clock":
            return "what time it is"
        if sort == "detached":
            return f'whether the "Meanwhile:" on line {self.lines[place[1]].number} stops the program'
        if sort in ("others", "program stops"):
            return "whether anything has stopped the program"
        if sort == "by":
            return self.describe(place[2])
        if sort == "stops":
            line = self.lines[place[1]]
            if line.text.strip().lower().startswith("wait "):
                return f"when the wait on line {line.number} is over"
            return f"whether the sentence on line {line.number} goes through"
        if sort == "anywhere":
            return "what something not recorded may have changed"
        return place[2]

    def shared(self, steps):
        """What to add when a path goes into a definition's answer and out through what one of its calls gave."""
        entered = {source[1] for _, source, _ in steps if source[0] == "answer"}
        for target, _, (line, _) in steps:
            if target[0] == "param" and target[1] in entered and len(self.sites.get(target[1], ())) > 1:
                name = self.named.get(target[1], "it")
                return (f'. Every call of "{name}" is judged together, so the call on line {line.number} counts for '
                        "the others too")
        return ""

    def path(self, steps, lines):
        told = []
        for target, source, (line, read_line) in steps:
            if line is None:
                continue
            said = f'line {line.number} "{line.text.strip()}"'
            if read_line is not None and read_line is not line:
                said += f', reached through line {read_line.number} "{read_line.text.strip()}",'
            told.append(f"{said} makes {self.describe(target)} depend on {self.describe(source)}")
        return "; ".join(told) + self.shared(steps)


def group_read(c, kind, link=None):
    """What gathering the things of a kind reads: which there are, and whose they are."""
    family = _family(c, kind)
    places = [("things", each) for each in family]
    if link is not None:
        places += [("field", each, link) for each in family]
    return depends_on(*places)


def mark_read(c, kind, adjective):
    """What asking a stored adjective reads: nothing for one worked out, whose definition says."""
    c.dependencies.asked.append((c.line, adjective))
    if not (adjective.stored or adjective.local):
        return _marks.CLEAN
    return depends_on(*(("mark", each, adjective.mark or adjective.name) for each in _family(c, kind)))


def key_read(c, kind, name, worked):
    """What putting things in order by a property reads."""
    places = [("field", each, name) for each in _family(c, kind)]
    summary = getattr(getattr(worked, "effects", worked), "summary", None)
    if summary is not None:
        places.append(("answer", summary))
    return depends_on(*places)


def watched(c, triggers, summary, line, timed):
    """Why a reaction runs at all: what its triggers watch."""
    records = c.dependencies
    records.declare(summary, line.text.strip().rstrip(":"), ())
    for K, _, adjective, _, _, _ in triggers:
        if adjective.mark and adjective.mark.startswith("\0change:"):
            places = [("field", *each[:2]) for each in adjective.field_deps if isinstance(each, tuple)]
        elif adjective.effects is not None:
            places = [("answer", adjective.effects.summary)]
        else:
            places = [("mark", each, adjective.mark or adjective.name) for each in _family(c, K.name)]
        for place in places:
            records.edge(("runs", summary), place, line)
    if timed:
        records.edge(("runs", summary), records.unknown(line, "timing, which is not recorded"), line)
    return depends_on(("runs", summary))


def statement(c, s):
    from .prover import SNoop
    parse_never_depends(c, s, None)
    step = lambda env: None
    step.sym = SNoop()
    return step


def never_depends_ahead(s):
    words = [t.low for t in s.toks]
    return any(words[i:i + 4] in (["may", "never", "depend", "on"], ["must", "never", "depend", "on"])
               for i in range(1, len(words) - 3))


def _phrase(tokens):
    words = " ".join(t.low for t in tokens).replace(" 's ", "'s ").split()
    while words and words[0] in ("the", "a", "an"):
        words = words[1:]
    return " ".join(words)


def _things(s):
    """Parts joined by commas, "and" and "or"."""
    found = []
    while not s.at_end():
        part = []
        while not s.at_end() and not s.peek().is_punct(",") and not s.at_word("and", "or"):
            part.append(s.next())
        if not part:
            break
        found.append(_phrase(part))
        if s.eat_punct(","):
            s.eat_word("and", "or")
        elif not s.eat_word("and", "or"):
            break
    return found


def parse_never_depends(c, s, owner):
    subject = []
    while not (s.at_end() or s.at_words("may", "never", "depend", "on") or s.at_words("must", "never", "depend", "on")):
        subject.append(s.next())
    if s.at_word("must"):
        s.fail('A rule about what may not happen says "may never", so write "may never depend on".', s.peek(),
               teach="privacy", fix=s.replace(s.peek(), "may"))
    for _ in range(4):
        s.next()
    forbidden = _things(s)
    block = not forbidden and s.line.terminator == ":"
    c.needs_block(s, block)
    if block:
        from .compiler import Sentence
        for child in s.line.children:
            item = Sentence(child)
            forbidden.extend(_things(item))
            c.end(item)
    else:
        c.end(s)
    if not forbidden or not subject:
        s.fail('Name what it is and then what it may never depend on, such as "A loan\'s status may never '
               'depend on the applicant\'s nickname.".', s.toks[0], teach="privacy")
    c.dependencies.rules.append((owner, _phrase(subject), tuple(forbidden), s.line))


def _kind_named(c, word, line):
    """The kind that the file of `line` means by `word`. "Alias's kind" is one from a chapter used under another
    name, and a word two files away that could be either means neither."""
    unit = getattr(line, "unit", None) or c.main
    alias, _, rest = word.partition("'s ")
    if rest and alias in unit.aliases:
        unit, word = unit.aliases[alias], rest
    named = [(name, K) for name, K in c.kinds.items() if K.word.lower() == word or name == word]
    own = [name for name, K in named if K.unit is unit]
    used = [name for name, K in named if K.unit in unit.uses and K.unit not in unit.aliases.values()]
    found = own or used or [name for name, _ in named]
    return found[0] if own or used or len(found) == 1 else None


def _variables_named(c, phrase, line):
    """The places of the variables that the file of `line` means by `phrase`: its own, or else those of the chapters
    it uses. "Alias's name" is one from a chapter used under another name."""
    unit = getattr(line, "unit", None) or c.main
    alias, _, rest = phrase.partition("'s ")
    if rest and alias in unit.aliases:
        unit, phrase = unit.aliases[alias], rest
    named = [binding for binding in c.globals.names.values() if binding.name.lower() == phrase]
    own = [binding for binding in named if binding.unit is unit]
    used = [binding for binding in named if binding.unit in unit.uses and binding.unit not in unit.aliases.values()]
    return [("var", binding.slot, binding.name) for binding in own or used or named]


def _family(c, kind):
    return [other for other in c.kinds
            if (c.is_subkind(other, kind) or c.is_subkind(kind, other)) and (not other.startswith("\0") or other == kind)]


def _property_places(c, phrase, owner, line, sorts=("field", "mark")):
    if "'s " not in phrase:
        return None
    head, prop = phrase.rsplit("'s ", 1)
    kind = _kind_named(c, head, line)
    if kind is None and owner is not None:
        kind = next((p.type for p in owner.params if p.name.lower() == head and p.type in c.kinds), None)
    if kind is None:
        return None
    family = _family(c, kind)
    if prop == "name":
        return [("field", each, name) for each in family for name in ("name", "*")]
    if not any(prop in c.kinds[each].fields or prop in c.kinds[each].marks for each in family
               if hasattr(c.kinds[each], "marks")) and not any(prop in c.kinds[each].fields for each in family):
        return None
    return [(sort, each, prop) for each in family for sort in sorts]


def _above(c, subject, owner, places, line):
    """A rule about a kind of thing is not about a particular thing of a wider kind."""
    head = subject.rsplit("'s ", 1)[0]
    kind = _kind_named(c, head, line)
    if kind is None:
        return places
    return [("generic", *place[1:]) if place[0] == "field" and place[1] != kind and c.is_subkind(kind, place[1])
            else place for place in places]


def _names_one(c, phrase, rule):
    """Why a rule written about one named thing is refused, or None if this is not about one."""
    head, _, prop = phrase.partition("'s ")
    thing = c.names.get(head)
    if thing is None or not prop:
        return None
    display, kind = thing
    word = c.kinds[kind].word
    every = ("An " if word[:1].lower() in "aeiou" else "A ") + word + "'s " + prop
    return ('"' + display + "'s " + prop + '" is about one ' + word + ". A rule of this sort is about every one "
            'of a kind: write "' + rule.replace("@", every) + '".')


def _definition_places(c, phrase, records):
    return [("answer", summary) for summary, name in records.named.items() if name.lower() == phrase]


def _subject_places(c, owner, subject, line):
    records = c.dependencies
    if owner is not None and subject in ("answer", "this value", "this verb"):
        return [("answer", owner.summary)]
    words = subject.split()
    if words[0] == "whether" and "is" in words:
        at = words.index("is")
        kind = _kind_named(c, _strip(words[1:at]), line)
        adjective = " ".join(words[at + 1:])
        if kind is not None:
            stored = next((K.adjectives[adjective] for name, K in c.kinds.items()
                           if c.is_subkind(kind, name) and adjective in K.adjectives), None)
            adjective = getattr(stored, "mark", None) or adjective
            found = [("mark", each, adjective) for each in _family(c, kind) if ("mark", each, adjective) in records.edges]
            found += [("field", each, adjective) for each in _family(c, kind)
                      if any(t[:3] == ("field", each, adjective) for t in records.edges)]
            return found + _definition_places(c, adjective, records)
    places = _property_places(c, subject, owner, line)
    found = places and _above(c, subject, owner, places, line) or _definition_places(c, subject, records)
    if not found:
        found = _variables_named(c, subject, line)
    return found


def _strip(words):
    while words and words[0] in ("the", "a", "an"):
        words = words[1:]
    return " ".join(words)


def _wanted(c, owner, thing, line):
    if thing == "imagined outcome":
        return lambda place: place == IMAGINED
    if thing == "unconfirmed opinion":
        return lambda place: place[0] == "opinion"
    if owner is not None:
        role = next((p for p in owner.params if p.name.lower() == thing), None)
        if role is not None:
            return lambda place: place == ("param", owner.summary, role.name)
    places = _property_places(c, thing, owner, line)
    if places is None:
        places = _variables_named(c, thing, line)
    if not places:
        return None
    return lambda place: place[:3] in places


def _named(thing):
    return f"an {thing}" if thing in ("imagined outcome", "unconfirmed opinion") else f"the {thing}"


def _why(records, unknown):
    _, key, what = unknown
    line = records.lines.get(key)
    if line is None:
        return f"it goes through {what}."
    return f'line {line.number} "{line.text.strip()}" uses {what}.'


def _problem(message, line):
    return EnglishError(message, line, line.indent, max(1, len(line.text.strip())), teach="privacy")


def never_depends_findings(c):
    records = c.dependencies
    for owner, subject, forbidden, line in records.rules:
        said = subject if subject.startswith("whether") else f"the {subject}"
        starts = _subject_places(c, owner, subject, line)
        if not starts and subject.split()[0] != "whether" and _property_places(c, subject, owner, line) is None:
            one = _names_one(c, subject, "@ may never depend on ...")
            if one is not None:
                yield _problem(one, line)
                continue
            yield _problem(f'I don\'t know what "{said}" is here, so I can\'t check what it depends on.', line)
            continue
        definite, doubtful = False, None
        for thing in forbidden:
            wanted = _wanted(c, owner, thing, line)
            if wanted is None:
                definite = True
                one = _names_one(c, thing, "... may never depend on @")
                if one is not None:
                    yield _problem(one, line)
                    continue
                yield _problem(f'I don\'t know what "{thing}" is, so I can\'t check that {said} never depends on it.',
                               line)
                continue
            found = records.search(starts, wanted, avoid=("anywhere", "unknown"))
            if found is None:
                doubtful = doubtful or thing
                continue
            definite = True
            source, steps = found
            yield _problem(
                f'{said[0].upper()}{said[1:]} depends on {records.describe(source)}, which it "may never depend on": '
                f"{records.path(steps, line)}.", line)
        unknown = None if definite or doubtful is None else records.search(starts, lambda place: place[0] == "unknown")
        if unknown is not None:
            yield _problem(f"I can't tell whether {said.removeprefix('whether ')} depends on {_named(doubtful)}: "
                           f"{_why(records, unknown[0])}", line)


def only_depends_findings(c):
    """What "depends only on" forbids but its own body never reads: it came through a helper."""
    records = c.dependencies
    for owner, is_workout, target_kind, target_desc, allowed, line in c.depends_only_rules:
        subject = _strip(target_desc.lower().split())
        if target_kind == "answer" or subject in ("this value", "this verb"):
            starts = [("answer", owner.summary)]
        else:
            places = _property_places(c, subject, owner, line)
            if places is None:
                yield _problem(f'I don\'t know what "{target_desc}" is here, so I can\'t check what it depends on. '
                               'Write "The answer depends only on ..." or name a property.', line)
                continue
            bodies = records.bodies_after(owner.summary)
            starts = [("by", each, place) for each in bodies for place in places]
            starts += [place for place in places if any(records.same_stored(place, kept) for kept in records.kept)]
        permitted, names, whole = set(), set(), set()
        if starts[0][0] == "by":
            permitted.update(places)
        for thing in allowed:
            thing = _strip(thing.split())
            names.add(thing)
            permitted.update(_property_places(c, thing, owner, line) or ())
            for role in owner.params:
                if role.name.lower() == thing and role.type in c.kinds:
                    whole.update(_family(c, role.type))

        read = owner.read_sources if target_kind == "answer" else owner.target_write_sources.get(subject, ())
        direct = {name.lower() for name in read}
        for name in read:
            permitted.update(_property_places(c, name.lower(), owner, line) or ())

        def unlisted(place):
            if place[0] not in STATE or place[:3] in permitted:
                return False
            if place[0] == "var" and place[2].lower() in direct:
                return False
            if place[0] == "var":
                return place[2].lower() not in names
            return place[1] not in whole

        found = records.search(starts, unlisted, through_state=False, avoid=("anywhere", "unknown"))
        if not found:
            unknown = records.search(starts, lambda place: place[0] == "unknown", through_state=False)
            ran = records.reached_by(owner.summary) if starts[0][0] == "answer" else records.bodies_after(owner.summary)
            opaque = next((each for each in ran if each in records.opaque), None)
            if unknown is not None or opaque is not None:
                why = _why(records, unknown[0]) if unknown else "something it does is not recorded."
                yield _problem(f"I can't tell whether {target_desc} depends only on what is listed: {why}", line)
        else:
            source, steps = found
            yield _problem(
                f'{target_desc[0].upper()}{target_desc[1:]} also depends on {records.describe(source)}, which is not '
                f'listed in "depends only on": {records.path(steps, line)}.', line)


def check(c, lint=None):
    if not c.depends_only_rules and not c.dependencies.rules:
        return
    c.dependencies.link(c)
    findings = [*never_depends_findings(c)]
    if lint is None or not any("depends only on" in problem.message for problem in lint.problems):
        findings += only_depends_findings(c)
    for error in findings:
        if lint is None:
            raise error
        lint.add(error, "error")
