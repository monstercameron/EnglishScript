"""Whether a sentence failed says something about what it read, to whoever goes on after that."""

from . import _marks, _policy_syntax as policy


def outcome(c, deps, body=None):
    """A stand-in, followed like a variable, for whether the sentences with these marks went through. Where `body`
    says whose, it only counts if something goes on after that body has failed."""
    if not deps:
        return frozenset()
    return frozenset((c.outcomes.setdefault((body, deps), ("outcome", len(c.outcomes))),))


def outcomes_so_far(c):
    """Whether an earlier sentence failed, or left this body, decides whether this one is reached."""
    first, handled, tries = c.body_starts
    owner, frames, handled = c.workout or c.verb, c.flow.frames[first:], c.handled_outcomes[handled:]
    left = frozenset().union(*handled, *(frame.left.deps for frame in frames))
    if c.trying > tries or handled:
        return outcome(c, left)
    if owner is None:
        return frozenset()
    stopped = frozenset().union(*(frame.stopped.deps for frame in frames))
    return outcome(c, stopped) | outcome(c, left - stopped, owner.summary)


def undone_when_it_fails(c, changed, called, deps, line):
    """What a "Try:" changed is put back if it fails, so all of that tells whether it did."""
    found = outcome(c, deps)
    if not found:
        return
    c.undone_calls.append((c.workout or c.verb, tuple(called), (found, frozenset(), frozenset(), frozenset()), line))
    for each in changed:
        if isinstance(each, tuple):
            c.field_write_deps.append((each, found, frozenset(), frozenset(), line.number))
        else:
            each.global_deps |= found


def reactions_set_off(c):
    """Each reaction to an adjective or a change as (its body, what tells whether it runs, its line)."""
    for kind, effects, adjectives in c.reaction_integrity_records:
        for adj in adjectives:
            fields = frozenset(getattr(adj, "field_deps", ())) | {policy.adjective_place(kind, adj.mark or adj.name)}
            yield effects.body_of, (frozenset(getattr(adj, "global_deps", ())), frozenset(),
                                    frozenset(getattr(adj, "call_deps", ())), fields), effects.line


def follow_calls(c):
    """What a verb or a reaction changes also tells whether it was run at all. Gives (what is changed, what tells) for
    a person's own reports, and records what tells of a failure for opinions too."""
    calls = [(targets, deps, line) for _, targets, deps, _, _, _, line, _ in c.e5_pc_call_sites]
    calls += [(targets, deps, line) for _, targets, deps, line in c.undone_calls]
    calls += [((body,), deps, line) for body, deps, line in reactions_set_off(c)]
    followed = {}
    for targets, (globals_, _, called, fields), line in calls:
        outcomes = frozenset(each for each in globals_ if isinstance(each, tuple) and each[0] == "outcome")
        for proc in {id(each): each for target in targets for each in policy._collect_reachable_procs(c, target)}.values():
            slots, keys = getattr(proc, "written_globals_set", ()), getattr(proc, "written_fields_set", ())
            for place in (*slots, *(("field", key) for key in keys)):
                followed.setdefault(place, set()).add((globals_, fields, called))
            if outcomes:
                for slot in slots:
                    if slot in c.globals.names:
                        c.globals.names[slot].global_deps |= outcomes
                c.field_write_deps += [(key, outcomes, frozenset(), frozenset(), line.number) for key in keys]
    return followed


def check_after_reactions(c, lint=None):
    """Refuse a change that is only reached because a reaction set off earlier, or in a "Try:", didn't fail on an
    imagined value."""
    records, known = c.dependencies, {}
    failing = {("fails", effects.summary) for _, effects, _ in c.reaction_integrity_records
               if _marks.comes_from_imagined(_marks.used(effects.body_of.summary.failing), known)}
    if not failing:
        return
    records.link(c)
    reached = frozenset().union(*(deps for deps, _ in c.flow.after_reactions))
    imagined = records.resting_on(reached, failing.__contains__, through_state=False)
    for deps, error in c.flow.after_reactions:
        if imagined.keys().isdisjoint(deps):
            continue
        if lint is None:
            raise error
        lint.add(error, "error")


def guards_evidence(c):
    """Whether this program says anywhere that an opinion isn't enough. Without that, only who acts is checked, and an
    outcome holds an opinion just where the sentence that may fail reads one itself: in a large program, what may fail
    because of something stored long ago is nearly everything."""
    return bool(c.establish_checks or c.no_opinion_establish_rules or c.contract_integrity_checks
                or getattr(c, "chapter_verified_verbs", ()))


NOT_READ = frozenset(("param", "runs", "sets off", "used", "others", "detached", "ends", "program stops", "clock", "pace",
                      "spending", "keeps assumptions"))


def settle_outcomes(c):
    """What decided each outcome, as a variable that this check can follow like any other."""
    from .compiler import Binding, is_verified_type

    records = c.dependencies
    if not c.attempts or not c.outcomes or not records.marked:
        return {}
    records.link(c)
    answers = {("answer", owner.summary): (number, owner) for number, owner in c.callables_by_id().items()}
    checked = {place for place, (_, owner) in answers.items()
               if is_verified_type(getattr(owner, "return_type", None) or getattr(owner, "type", None) or "")}
    settled, tried = {}, records.run_in_a_block()
    avoid = () if guards_evidence(c) else NOT_READ
    for (body, deps), slot in c.outcomes.items():
        if body is not None and body not in tried:
            continue
        told = settled[slot] = Binding("what happened", "yes or no", slot=slot)
        globals_, calls, fields = set(), set(), set()
        for place in records.behind(deps, checked):
            if place[0] == "report":
                told.integrity, told.integrity_from = "self-reported", said_of_outcome(slot, place[1])
            elif place[0] == "var":
                globals_.add(place[1])
            elif place[0] in ("field", "mark", "things"):
                fields.add(stored_key(place))
            elif place in answers:
                calls.add(answers[place][0])
        judged = next((place for place in records.behind(deps, checked, avoid) if place[0] == "opinion"), None)
        if judged is not None:
            told.integrity, told.integrity_from = "opinion", said_of_outcome(slot, judged[1])
        told.global_deps, told.call_deps, told.field_deps = map(frozenset, (globals_, calls, fields))
    return settled


def stored_key(place):
    """Where the evidence check keeps what the dependency record calls a property, an adjective or a kind's things."""
    if place[0] == "things":
        return place[1], "*things"
    return place[1:3] if place[0] == "field" else policy.adjective_place(*place[1:3])


def said_of_outcome(slot, source):
    outcome_of = "the success or failure of a step that uses "
    return source if not isinstance(slot, tuple) or slot[0] != "outcome" or source.startswith(outcome_of) \
        else outcome_of + source
