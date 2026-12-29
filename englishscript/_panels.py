from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from fractions import Fraction
from .lexer import EnglishError, read_source


class PanelError(ValueError):
    pass


class _HandlerIdentity:
    __slots__ = ("handler",)

    def __init__(self, handler):
        self.handler = handler

    def __hash__(self):
        return id(self.handler)

    def __eq__(self, other):
        return isinstance(other, _HandlerIdentity) and self.handler is other.handler


@dataclass(frozen=True)
class Perspective:
    name: str
    provider_spec: str | None = None
    provider_family: str | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise PanelError("A panel perspective needs a name.")
        if self.provider_spec is not None and (not isinstance(self.provider_spec, str) or not self.provider_spec.strip()):
            raise PanelError("A provider specification is either omitted or nonempty text.")
        if self.provider_family is not None and (not isinstance(self.provider_family, str) or not self.provider_family.strip()):
            raise PanelError("A provider family is either omitted or nonempty text.")
        if self.provider_family is not None and self.provider_spec is None:
            raise PanelError("A provider family needs an explicit provider specification.")


@dataclass(frozen=True)
class PanelJudgeBinding:
    provider_spec: str
    provider_family: str
    judge: object

    def __post_init__(self):
        if not isinstance(self.provider_spec, str) or not self.provider_spec.strip():
            raise PanelError("A trusted judge binding needs a provider specification.")
        if not isinstance(self.provider_family, str) or not self.provider_family.strip():
            raise PanelError("A trusted judge binding needs a provider family.")
        if not callable(self.judge):
            raise PanelError("A trusted judge binding needs a callable judge.")


def validate_provider_bindings(provider_bindings):
    if provider_bindings is None:
        return {}
    if not isinstance(provider_bindings, Mapping):
        raise PanelError("Trusted panel providers must be an alias-to-binding mapping.")
    bindings = dict(provider_bindings)
    if any(not isinstance(alias, str) or not alias.strip() or not isinstance(binding, PanelJudgeBinding)
           or alias != binding.provider_spec for alias, binding in bindings.items()):
        raise PanelError("Each trusted panel provider must be keyed by its exact declared alias.")
    return bindings


@dataclass(frozen=True)
class Panel:
    name: str
    perspectives: tuple[Perspective, ...]

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise PanelError("A review panel needs a name.")
        try:
            perspectives = tuple(self.perspectives)
        except TypeError as error:
            raise PanelError("A review panel needs an iterable of perspectives.") from error
        if not perspectives:
            raise PanelError("A review panel needs at least one perspective.")
        if any(not isinstance(perspective, Perspective) for perspective in perspectives):
            raise PanelError("Every panel perspective must be a Perspective.")
        keys = [perspective.name.casefold() for perspective in perspectives]
        if len(set(keys)) != len(keys):
            raise PanelError("A review panel cannot repeat a perspective name.")
        object.__setattr__(self, "perspectives", perspectives)


@dataclass(frozen=True)
class ConsensusPolicy:
    minimum_agreement: int
    perspective_count: int

    def __post_init__(self):
        if type(self.perspective_count) is not int or self.perspective_count < 1:
            raise PanelError("A consensus policy needs at least one perspective.")
        if type(self.minimum_agreement) is not int:
            raise PanelError("The required agreement is a whole number.")
        if not 1 <= self.minimum_agreement <= self.perspective_count:
            raise PanelError("The required agreement must be between one and the number of perspectives.")
        if self.minimum_agreement * 2 <= self.perspective_count:
            raise PanelError("The required agreement must be a strict majority so two outcomes cannot both win.")

    def require_panel(self, panel):
        if not isinstance(panel, Panel):
            raise PanelError("A consensus policy needs a review panel.")
        if self.perspective_count != len(panel.perspectives):
            raise PanelError(
                f'The policy counts {self.perspective_count} perspectives, but panel "{panel.name}" has '
                f"{len(panel.perspectives)}."
            )


@dataclass(frozen=True)
class PerspectiveRequest:
    panel: str
    perspective: str
    provider_spec: str | None
    question: str
    state: object
    choices: tuple[str, ...]
    meanings: tuple[tuple[str, str], ...]
    scale: bool
    cache_key: tuple


@dataclass(frozen=True)
class Vote:
    perspective: str
    provider_spec: str | None
    choice: str | None
    cache_key: tuple


@dataclass(frozen=True)
class PanelResult:
    panel: Panel
    policy: ConsensusPolicy
    choices: tuple[str, ...]
    votes: tuple[Vote, ...]

    def __post_init__(self):
        if not isinstance(self.panel, Panel):
            raise PanelError("A panel result needs a review panel.")
        if not isinstance(self.policy, ConsensusPolicy):
            raise PanelError("A panel result needs a consensus policy.")
        self.policy.require_panel(self.panel)
        try:
            choices = tuple(self.choices)
            votes = tuple(self.votes)
        except TypeError as error:
            raise PanelError("A panel result needs iterable choices and votes.") from error
        if not choices or any(not isinstance(choice, str) or not choice.strip() for choice in choices):
            raise PanelError("A panel result needs named text choices.")
        if len(set(choices)) != len(choices):
            raise PanelError("A panel result cannot repeat a choice.")
        if len(votes) != len(self.panel.perspectives):
            raise PanelError("A panel result needs one vote for each perspective.")
        for perspective, vote in zip(self.panel.perspectives, votes):
            if not isinstance(vote, Vote):
                raise PanelError("Every panel vote must be a Vote.")
            if vote.perspective != perspective.name or vote.provider_spec != perspective.provider_spec:
                raise PanelError("Each vote must belong to its declared perspective and provider.")
            if vote.choice is not None and vote.choice not in choices:
                raise PanelError(f'Perspective "{perspective.name}" returned a choice outside the panel choices.')
            if not isinstance(vote.cache_key, tuple):
                raise PanelError("A vote cache key must be a tuple.")
        object.__setattr__(self, "choices", choices)
        object.__setattr__(self, "votes", votes)

    @property
    def counts(self):
        totals = {choice: 0 for choice in self.choices}
        for vote in self.votes:
            if vote.choice is not None:
                totals[vote.choice] = totals.get(vote.choice, 0) + 1
        return totals

    @property
    def consensus(self):
        winners = [choice for choice, count in self.counts.items() if count >= self.policy.minimum_agreement]
        if len(winners) > 1:
            raise PanelError("The policy admitted more than one consensus outcome.")
        return winners[0] if winners else None

    @property
    def agreement_met(self):
        return self.consensus is not None

    @property
    def accuracy_status(self):
        return "empirical"

    @property
    def independence_status(self):
        providers = {perspective.provider_spec for perspective in self.panel.perspectives}
        if None in providers:
            return "provider-independence-unverified"
        if len(providers) == 1:
            return "same-provider-correlated"
        families = {perspective.provider_family for perspective in self.panel.perspectives}
        if None in families:
            return "provider-independence-unverified"
        if len(families) == 1:
            return "same-provider-family-errors-may-correlate"
        return "cross-provider-errors-may-still-correlate"

    @property
    def evidence_note(self):
        return "Agreement rules are deterministic; ensemble accuracy is empirical and statistical independence is not assumed."


_PANEL_HEADER = ("has", "perspectives")


def _panel_line(value):
    if isinstance(value, str):
        try:
            lines = read_source(value)
        except EnglishError as error:
            raise PanelError(error.message) from error
        if len(lines) != 1:
            raise PanelError("Give one panel declaration at a time.")
        return lines[0]
    return value


def parse_panel_definition(value):
    line = _panel_line(value)
    tokens = line.tokens
    if line.terminator != ":" or not tokens or not tokens[0].is_word("a", "an"):
        raise PanelError('A panel declaration starts with "A <name> has perspectives:".')
    marker = next((index for index in range(1, len(tokens) - 2)
                   if tokens[index].is_word("has") and tokens[index + 1].is_word("perspectives")
                   and tokens[index + 2].kind == "END"), None)
    if marker is None:
        raise PanelError('Write "A <name> has perspectives:".')
    panel_name = " ".join(token.text for token in tokens[1:marker]).strip()
    if not panel_name:
        raise PanelError("A review panel needs a name before \"has perspectives\".")
    perspectives = []
    for child in line.children:
        if child.children or child.terminator != ".":
            raise PanelError('Each perspective is a quoted name, optionally followed by using a quoted provider alias.')
        tokens = child.tokens
        if len(tokens) == 2 and tokens[0].kind == "STRING":
            name, provider = tokens[0].value, None
        elif (len(tokens) == 4 and tokens[0].kind == "STRING" and tokens[1].is_word("using")
              and tokens[2].kind == "STRING"):
            name, provider = tokens[0].value, tokens[2].value
        else:
            raise PanelError('Write a perspective as "<role>" or "<role>" using "<provider alias>".')
        if not name.strip():
            raise PanelError("A perspective name cannot be empty.")
        if provider is not None and not provider.strip():
            raise PanelError("A provider alias cannot be empty.")
        perspectives.append(Perspective(name.strip(), provider.strip() if provider is not None else None))
    return Panel(panel_name, tuple(perspectives))


def panel_definition_ahead(c, s):
    if s.line.terminator != ":" or not s.peek().is_word("a", "an"):
        return False
    return any(s.peek(i).is_word("has") and s.peek(i + 1).is_word("perspectives")
               and s.peek(i + 2).kind == "END" for i in range(1, len(s.toks) - 2))


def define_panel(c, s):
    try:
        panel = parse_panel_definition(s.line)
    except PanelError as error:
        s.fail(str(error), s.peek(), teach="judge_form")
    key = panel.name.casefold()
    if any(name == key and c.can_see(unit, key) for name, _, unit in c.panel_definitions):
        s.fail(f'The review panel "{panel.name}" is already defined.', s.peek(), teach="taken")
    c.needs_block(s, True)
    s.i = len(s.toks) - 1
    c.end(s)
    c.panel_definitions.append((key, panel, c.unit))


def assess_ahead(c, s):
    if not s.peek().is_word("assess"):
        return False
    return any(s.peek(i).is_word("with") and s.peek(i + 1).is_word("the")
               for i in range(1, len(s.toks) - 2))


def _choice_text(value):
    return " ".join(value.split()).casefold() if isinstance(value, str) else None


def _canonical_choice(choice_set, value, perspective):
    key = _choice_text(value)
    for canonical, display in zip(choice_set.choices, choice_set.displays):
        if key == _choice_text(display):
            return canonical
    raise PanelError(f'Perspective "{perspective}" returned a choice outside the declared set.')


def _display_choice(choice_set, canonical):
    return choice_set.displays[choice_set.choices.index(canonical)]


def _provider_choice(world, panel, perspective, question, state, choice_set, judge, scripted=None):
    from .compiler import _NeedAnswer, bad_judgement, judgement_of, judge_request, metered_call, metered_answer
    validation_request = judge_request(question, state, choice_set, False)
    meanings = validation_request["meanings"]
    request = perspective_request(panel, perspective, question, state, choice_set.displays,
                                  meanings, handler=judge)
    key = request.cache_key
    if scripted is not None:
        world.asked_about(scripted, "asked")
    if key in world.answers:
        if scripted is not None:
            world.asked_about(scripted, "cached")
        return world.answers[key]

    def choice_from(answer):
        if answer is None:
            return None
        if isinstance(answer, str):
            for display in validation_request["choices"]:
                if _choice_text(answer) == _choice_text(display):
                    return display
            raise bad_judgement(f"it should be one of {', '.join(validation_request['choices'])}", answer)
        return judgement_of(answer, validation_request)[0]

    if world.awaiting and scripted is None:
        async def fetch():
            answer = await metered_answer(world, "judge", judge, request)
            world.answers[key] = choice_from(answer)
        raise _NeedAnswer(fetch)
    answer = metered_call(world, "judge", judge, request)
    choice = choice_from(answer)
    world.answers[key] = choice
    return choice


def assess_statement(c, s):
    from ._examples import named_judge
    from .compiler import Sentence, is_opt, base, is_map, map_types, no_model, judgement_group, judge_request, ask_judge
    from .prover import (SAssign, SBin, SCmp, SCollUpdate, SCond, SConst, SJudge, SMapGet, SMapLit, SOrElse,
                         SPanelCountInputs, SSeq, SUnknown, SVar)

    if "assess" in c.procs:
        s.fail('This could be your verb "assess" or a panel assessment. Rename the verb so the sentence reads one way.',
               s.peek(), teach="ambiguous_name")
    c.no_change_here(s, "ask for a panel assessment")
    split = None
    panel = None
    for index in range(1, len(s.toks) - 2):
        if not s.toks[index].is_word("with") or not s.toks[index + 1].is_word("the"):
            continue
        for key, candidate, unit in sorted(c.panel_definitions,
                                           key=lambda item: len(item[0].split()), reverse=True):
            if not c.can_see(unit, key):
                continue
            words = key.split()
            start = index + 2
            if start + len(words) < len(s.toks) and all(
                    s.toks[start + offset].is_word(word) for offset, word in enumerate(words)):
                split, panel = (index, start + len(words)), candidate
                break
        if panel is not None:
            break
    if panel is None:
        s.fail('After "Assess <subject> with the", name a declared review panel.', teach="judge_form")
    subject_tokens = s.toks[1:split[0]]
    if not subject_tokens:
        s.fail('After "Assess" comes the subject the panel will review.', teach="judge_form")
    subject_sentence = Sentence(s.line, list(subject_tokens) + [s.toks[-1]])
    if subject_sentence.at_words("the", "image", "in", "the", "file"):
        for _ in range(5):
            subject_sentence.next()
        path_e = c.file_name(subject_sentence)
        c.check_disclosure_sink(subject_sentence, path_e, "a judge")
        subject_imagined = bool(getattr(path_e, "imagined", False) or c.pc_imagined_stack)
        path_fn = path_e.fn
        from .compiler import project_read, read_image
        state_fn = lambda env: read_image(project_read(env, path_fn(env)))
        state_sym = None
        c.last_state_sym = None
    else:
        subject_value = c.expr(subject_sentence)
        c.need(subject_sentence, subject_value)
        c.check_disclosure_sink(subject_sentence, subject_value, "a judge")
        state_sym = subject_value.sym
        c.last_state_sym = state_sym
        subject_imagined = bool(getattr(subject_value, "imagined", False) or c.pc_imagined_stack)
        written = c.written_state(subject_value.type)
        if written is None:
            subject_sentence.fail_span(
                f"A question is about text, a thing, a record, a choice, a date or a collection, but {subject_value.text} is {c.describe(subject_value.type)}.",
                subject_value.span,
                hint='To hand over another value, fill it into a text, such as "{the count}".',
                teach="judge_form",
            )
        value_fn = subject_value.fn
        state_fn = lambda env: written(value_fn(env))
    if not subject_sentence.at_end():
        subject_sentence.fail("This part is not one value for the panel to review.", teach="judge_form")
    question_subject = " ".join(token.text for token in subject_tokens)
    s.i = split[1]
    s.expect_word("requiring", teach="judge_form")
    s.expect_word("at", teach="judge_form")
    s.expect_word("least", teach="judge_form")
    minimum = s.next()
    if minimum.kind != "NUMBER" or not isinstance(minimum.value, (int, Fraction)) or minimum.value.denominator != 1:
        s.fail("The agreement threshold is a whole number.", minimum, teach="judge_form")
    s.expect_word("of", teach="judge_form")
    count = s.next()
    if count.kind != "NUMBER" or not isinstance(count.value, (int, Fraction)) or count.value.denominator != 1:
        s.fail("The panel size is a whole number.", count, teach="judge_form")
    s.expect_word("in", teach="judge_form")
    s.expect_word("agreement", teach="judge_form")
    try:
        policy = ConsensusPolicy(int(minimum.value), int(count.value))
        policy.require_panel(panel)
    except PanelError as error:
        s.fail(str(error), minimum, teach="judge_form")
    usage = 'Write "and let decision (approval, if any) be the consensus".'
    s.expect_word("and", hint=usage, teach="judge_form")
    s.expect_word("let", hint=usage, teach="judge_form")
    decision_name, decision_toks, decision_type, type_tok = c.reply_name(s, usage, "judge_form")
    if not is_opt(decision_type) or base(decision_type) not in c.choice_sets:
        s.fail("The consensus is one of a choice set, and may be nothing when no threshold is met.", type_tok,
               teach="types")
    choice_set = c.choice_sets[base(decision_type)]
    for word in ("be", "the", "consensus"):
        s.expect_word(word, hint=usage, teach="judge_form")
    breakdown = None
    totals = None
    reply_names = {decision_name}
    while s.eat_word("and"):
        s.expect_word("let", hint=usage, teach="judge_form")
        reply_name, reply_toks, reply_type, reply_type_tok = c.reply_name(s, usage, "judge_form")
        if reply_name in reply_names:
            s.fail(f'"{reply_name}" already names another reply in this assessment.', reply_toks[0], teach="taken")
        reply_names.add(reply_name)
        s.expect_word("be", hint=usage, teach="judge_form")
        s.expect_word("the", hint=usage, teach="judge_form")
        if s.eat_word("breakdown"):
            if breakdown is not None:
                s.fail("A panel assessment can return only one breakdown.", reply_toks[0], teach="taken")
            if reply_type != "list of text":
                s.fail("A perspective breakdown is a list of text.", reply_type_tok, teach="types")
            breakdown = (reply_name, reply_toks, reply_type)
        elif s.at_words("vote", "counts"):
            s.next()
            s.next()
            if totals is not None:
                s.fail("A panel assessment can return only one map of vote counts.", reply_toks[0], teach="taken")
            expected_map = f"map from {choice_set.name} to number"
            if not is_map(reply_type) or map_types(reply_type) != (choice_set.name, "number"):
                s.fail(f"The vote counts are {expected_map}.", reply_type_tok, teach="types")
            totals = (reply_name, reply_toks, reply_type)
        else:
            s.fail('After "be the", say "breakdown" or "vote counts".', teach="judge_form")
    c.end(s)
    c.record_effect("judge", s.line)
    decision_slot = c.bind_reply(s, decision_name, decision_toks, decision_type, "a panel consensus",
                                 integrity="opinion", integrity_from="a judge panel")
    breakdown_slot = c.bind_reply(s, *breakdown, source="a panel breakdown", integrity="opinion",
                                  integrity_from="a judge panel") if breakdown else None
    totals_slot = c.bind_reply(s, *totals, source="the panel vote counts", integrity="opinion",
                               integrity_from="a judge panel") if totals else None
    if subject_imagined:
        for slot in (decision_slot, breakdown_slot, totals_slot):
            if slot is None:
                continue
            binding = c.scope.names.get(slot)
            if binding is not None:
                binding.imagined = True
    c.asking = True
    vote_slots = [f"\0judge-panel:{c.uid()}:{index}" for index, _ in enumerate(panel.perspectives)]
    state_slot = f"\0judge-panel-state:{c.uid()}"
    vote_steps = []
    for slot, perspective in zip(vote_slots, panel.perspectives):
        qtext = (f"Assess {question_subject} with the {panel.name}. Perspective: {perspective.name}. "
                 f"Choose one of: {', '.join(choice_set.displays)}. Treat this as one perspective, not as a claim of independence.")
        state_text = " ".join(token.low if token.kind == "WORD" else token.text for token in subject_tokens)

        def prepare(env, question=qtext):
            return judge_request(question, env.vars[state_slot], choice_set, False)

        def finish(env, found, slot=slot):
            env.vars[slot] = found[0]

        def vote_step(env, slot=slot, question=qtext, perspective=perspective):
            world = env.world
            active_judge = world.active_handler("judge")
            script = None if perspective.provider_spec is None else named_judge(world, perspective.provider_spec)
            if script is not None:
                env.vars[slot] = _provider_choice(world, panel, perspective, question, env.vars[state_slot],
                                                  choice_set, script.reply, script.channel)
            elif perspective.provider_spec is not None and active_judge is None:
                binding = world.panel_providers[perspective.provider_spec]
                env.vars[slot] = _provider_choice(world, panel, perspective, question,
                                                   env.vars[state_slot], choice_set, binding.judge)
            else:
                env.vars[slot] = ask_judge(world, question, env.vars[state_slot], choice_set)[0]

        vote_step.line = s.line
        vote_step.judging = {"state": (tuple(state_text.split()), None), "sets": [slot], "reads": set(),
                             "prepare": prepare, "finish": finish}
        vote_step.sym = SJudge(slot, None, f"the {perspective.name} vote", None, None, state_sym, qtext,
                               state_text, choice_set, False, s.line,
                               may_abstain=perspective.provider_spec is not None, canonical_choices=True)
        vote_steps.append(vote_step)
    grouped_votes = judgement_group(vote_steps)
    has_provider_aliases = any(perspective.provider_spec is not None for perspective in panel.perspectives)

    def step(env):
        world = env.world
        active_judge = world.active_handler("judge")
        provider_bindings = validate_provider_bindings(getattr(world, "panel_providers", None))
        world.panel_providers = provider_bindings
        if has_provider_aliases and active_judge is None:
            missing = [perspective.provider_spec for perspective in panel.perspectives
                       if perspective.provider_spec is not None
                       and perspective.provider_spec not in provider_bindings]
            if missing:
                raise PanelError(f'No trusted judge is bound for provider alias "{missing[0]}".')
        has_unbound = any(perspective.provider_spec is None for perspective in panel.perspectives)
        if (active_judge is None and (not has_provider_aliases or has_unbound)
                and world.judge is None and world.judges is None):
            raise no_model()
        env.vars[state_slot] = state_fn(env)
        if has_provider_aliases:
            for vote_step in vote_steps:
                vote_step(env)
        else:
            grouped_votes(env)
        votes = []
        for slot, perspective in zip(vote_slots, panel.perspectives):
            display_vote = env.vars[slot]
            vote = None if display_vote is None else _canonical_choice(choice_set, display_vote, perspective.name)
            votes.append(Vote(perspective.name, perspective.provider_spec, vote, ("runtime",)))
        result = PanelResult(panel, policy, tuple(choice_set.choices), tuple(votes))
        env.vars[decision_slot] = result.consensus
        if breakdown_slot is not None:
            env.vars[breakdown_slot] = [f"{vote.perspective}: "
                                        f"{_display_choice(choice_set, vote.choice) if vote.choice is not None else 'nothing'}"
                                        for vote in result.votes]
        if totals_slot is not None:
            env.vars[totals_slot] = result.counts

    step.line = s.line
    nested = tuple(vote.sym for vote in vote_steps)
    outcome_count = 1
    for perspective in panel.perspectives:
        outcome_count *= len(choice_set.choices) + int(perspective.provider_spec is not None)
        if outcome_count > 1024:
            break
    proof_space_exceeds_limit = outcome_count > 1024
    if totals_slot is not None and not proof_space_exceeds_limit:
        map_type = totals[2]
        map_expr = SMapLit(map_type)
        for choice in choice_set.choices:
            count_expr = SConst(0, "number")
            for slot, perspective in zip(vote_slots, panel.perspectives):
                vote_type = choice_set.name + "?" if perspective.provider_spec is not None else choice_set.name
                vote_expr = SVar(slot, f"the {perspective.name} vote", vote_type)
                is_choice = SCmp("==", vote_expr, SConst(choice, choice_set.name))
                contribution = SCond(is_choice, SConst(1, "number"), SConst(0, "number"), "number")
                count_expr = SBin("+", count_expr, contribution, "number")
            map_expr = SCollUpdate("map_set", map_expr, SConst(choice, choice_set.name), count_expr,
                                   map_type, s.line)
        public_totals = SAssign("var", totals_slot, None, map_expr, s.line,
                                name=totals[0], val_type=map_type, expr_text="the panel vote counts")
        totals_var = SVar(totals_slot, totals[0], map_type)
        consensus_expr = SConst(None, decision_type)
        for choice in reversed(choice_set.choices):
            count = SOrElse(SMapGet(totals_var, SConst(choice, choice_set.name), "number?"),
                            SConst(0, "number"), "number")
            enough_votes = SCmp(">=", count, SConst(policy.minimum_agreement, "number"))
            consensus_expr = SCond(enough_votes, SConst(choice, choice_set.name), consensus_expr, decision_type)
        decision_assignment = SAssign("var", decision_slot, None, consensus_expr, s.line,
                                      name=decision_name, val_type=decision_type, expr_text="the panel consensus")
        symbols = [*nested, public_totals, decision_assignment]
    elif totals_slot is not None:
        count_slots = [f"\0judge-panel-count:{c.uid()}:{index}" for index, _ in enumerate(choice_set.choices)]
        count_labels = tuple(f"votes for {_display_choice(choice_set, choice)}" for choice in choice_set.choices)
        count_inputs = SPanelCountInputs(tuple(count_slots), count_labels, len(panel.perspectives),
                                         sum(perspective.provider_spec is None for perspective in panel.perspectives),
                                         len(panel.perspectives), s.line)
        count_values = [SVar(slot, f"the {label}", "number")
                        for slot, label in zip(count_slots, count_labels)]
        map_type = totals[2]
        map_expr = SMapLit(map_type)
        for choice, count_expr in zip(choice_set.choices, count_values):
            map_expr = SCollUpdate("map_set", map_expr, SConst(choice, choice_set.name), count_expr,
                                   map_type, s.line)
        public_totals = SAssign("var", totals_slot, None, map_expr, s.line,
                                name=totals[0], val_type=map_type, expr_text="the panel vote counts")
        totals_var = SVar(totals_slot, totals[0], map_type)
        consensus_expr = SConst(None, decision_type)
        for choice in reversed(choice_set.choices):
            count = SOrElse(SMapGet(totals_var, SConst(choice, choice_set.name), "number?"),
                            SConst(0, "number"), "number")
            enough_votes = SCmp(">=", count, SConst(policy.minimum_agreement, "number"))
            consensus_expr = SCond(enough_votes, SConst(choice, choice_set.name), consensus_expr, decision_type)
        decision_assignment = SAssign("var", decision_slot, None, consensus_expr, s.line,
                                      name=decision_name, val_type=decision_type, expr_text="the panel consensus")
        symbols = [count_inputs, public_totals, decision_assignment]
    else:
        decision_unknown = SUnknown(decision_type, "consensus is computed from panel votes", nested)
        symbols = [*nested, SAssign("var", decision_slot, None, decision_unknown, s.line,
                                    name=decision_name, val_type=decision_type, expr_text="the panel consensus")]
    if breakdown_slot is not None:
        breakdown_unknown = SUnknown("list of text", "breakdown is computed from panel votes", nested)
        symbols.append(SAssign("var", breakdown_slot, None, breakdown_unknown, s.line,
                               name=breakdown[0], val_type="list of text", expr_text="the panel breakdown"))
    step.sym = SSeq(tuple(symbols))
    if has_provider_aliases:
        from .compiler import asking
        asking(step)
    return step


def _freeze(value):
    if value is None or isinstance(value, (str, bool, int, Fraction)):
        return (type(value).__name__, value)
    if isinstance(value, float):
        return ("float", value.hex())
    if isinstance(value, dict):
        pairs = [(_freeze(key), _freeze(item)) for key, item in value.items()]
        return ("mapping", tuple(sorted(pairs, key=repr)))
    if isinstance(value, (tuple, list)):
        return ("sequence", tuple(_freeze(item) for item in value))
    if isinstance(value, (set, frozenset)):
        return ("set", tuple(sorted((_freeze(item) for item in value), key=repr)))
    raise PanelError(f"The judge state contains an unstable cache value of type {type(value).__name__}.")


def perspective_request(panel, perspective, question, state, choices, meanings=None, scale=False,
                        handler=None):
    if not isinstance(panel, Panel) or not isinstance(perspective, Perspective):
        raise PanelError("A perspective request needs a declared panel perspective.")
    if not any(candidate.name == perspective.name and candidate.provider_spec == perspective.provider_spec
               for candidate in panel.perspectives):
        raise PanelError("The requested perspective is not part of this panel.")
    if not isinstance(question, str) or not question.strip():
        raise PanelError("A panel question needs nonempty text.")
    if type(scale) is not bool:
        raise PanelError("A panel scale flag must be yes or no.")
    if handler is not None and not callable(handler):
        raise PanelError("A panel judge must be callable.")
    try:
        options = tuple(choices)
    except TypeError as error:
        raise PanelError("A panel vote needs iterable choices.") from error
    if not options or any(not isinstance(choice, str) or not choice.strip() for choice in options):
        raise PanelError("A panel vote needs named text choices.")
    if len(set(options)) != len(options):
        raise PanelError("A panel vote needs distinct, named choices.")
    if meanings is not None and not isinstance(meanings, Mapping):
        raise PanelError("Choice meanings must be a mapping.")
    meaning_map = meanings or {}
    if any(not isinstance(key, str) or not isinstance(value, str) for key, value in meaning_map.items()):
        raise PanelError("Choice meanings must map text choices to text meanings.")
    meanings_key = tuple(sorted(meaning_map.items()))
    if any(key not in options for key, _ in meanings_key):
        raise PanelError("A choice meaning must belong to one of the panel choices.")
    provider = perspective.provider_spec
    cache_key = (
        "judge-panel", panel.name.casefold(), perspective.name.casefold(), provider,
        perspective.provider_family, _HandlerIdentity(handler) if handler is not None else None,
        str(question), _freeze(state), options, meanings_key, bool(scale),
    )
    framed_question = (
        f"Panel: {panel.name}.\nPerspective: {perspective.name}.\n"
        f"Treat this as one perspective, not as a claim of independence.\nQuestion: {question}"
    )
    return PerspectiveRequest(panel.name, perspective.name, provider, framed_question, state, options,
                              meanings_key, bool(scale), cache_key)


def _choice(answer):
    if isinstance(answer, tuple) and len(answer) >= 1:
        return answer[0]
    return answer


def assess(panel, policy, question, state, choices, judge, *, meanings=None, scale=False, cache=None,
           judge_many=None, provider_bindings=None):
    if not isinstance(panel, Panel):
        raise PanelError("A panel assessment needs a review panel.")
    if not isinstance(policy, ConsensusPolicy):
        raise PanelError("A panel assessment needs a consensus policy.")
    policy.require_panel(panel)
    if cache is not None and not isinstance(cache, MutableMapping):
        raise PanelError("A panel cache must be a mutable mapping.")
    if provider_bindings is not None and not isinstance(provider_bindings, Mapping):
        raise PanelError("Trusted provider bindings must be a mapping.")
    try:
        option_names = tuple(choices)
    except TypeError as error:
        raise PanelError("A panel vote needs iterable choices.") from error
    bindings = provider_bindings or {}
    if any(not isinstance(key, str) or not isinstance(value, PanelJudgeBinding) or key != value.provider_spec
           for key, value in bindings.items()):
        raise PanelError("Each trusted provider binding must be keyed by its exact provider specification.")
    resolved = []
    effective_perspectives = []
    for perspective in panel.perspectives:
        if perspective.provider_spec is None:
            handler = judge_many if judge_many is not None else judge
            effective = perspective
        else:
            binding = bindings.get(perspective.provider_spec)
            if binding is None:
                raise PanelError(f'No trusted judge is bound for provider "{perspective.provider_spec}".')
            if perspective.provider_family is not None and perspective.provider_family != binding.provider_family:
                raise PanelError(f'The trusted binding for "{perspective.provider_spec}" has a different provider family.')
            handler = binding.judge
            effective = Perspective(perspective.name, perspective.provider_spec, binding.provider_family)
        if not callable(handler):
            raise PanelError("A panel assessment needs a callable judge for every perspective.")
        request = perspective_request(panel, effective, question, state, option_names, meanings, scale,
                                     handler=handler)
        resolved.append((request, handler, effective))
        effective_perspectives.append(effective)
    if judge_many is not None and not callable(judge_many):
        raise PanelError("A batch judge must be callable.")
    if judge_many is not None and any(perspective.provider_spec is not None for perspective in panel.perspectives):
        raise PanelError("A batch judge cannot choose trusted providers for panel perspectives.")
    resolved_panel = Panel(panel.name, tuple(effective_perspectives))
    requests = [request for request, _, _ in resolved]
    missing = [request for request in requests if cache is None or request.cache_key not in cache]
    new_answers = {}
    if missing and judge_many is not None:
        answers = list(judge_many(missing))
        if len(answers) != len(missing):
            raise PanelError("The batch judge returned a different number of answers than requests.")
        new_answers.update((request.cache_key, answer) for request, answer in zip(missing, answers))
    elif missing:
        handlers = {request.cache_key: handler for request, handler, _ in resolved}
        answers = [handlers[request.cache_key](request) for request in missing]
        new_answers.update((request.cache_key, answer) for request, answer in zip(missing, answers))
    answer_by_key = {request.cache_key: cache[request.cache_key] for request in requests if cache is not None and
                     request.cache_key in cache}
    answer_by_key.update(new_answers)
    votes = []
    for perspective, request in zip(resolved_panel.perspectives, requests):
        answer = answer_by_key[request.cache_key]
        value = _choice(answer)
        if value is not None and value not in option_names:
            raise PanelError(
                f'Perspective "{perspective.name}" returned {value!r}, outside the panel choices.'
            )
        votes.append(Vote(perspective.name, perspective.provider_spec, value, request.cache_key))
    if cache is not None:
        cache.update(new_answers)
    return PanelResult(resolved_panel, policy, option_names, tuple(votes))
