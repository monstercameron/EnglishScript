from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import math
import re

from ._distill import (
    FieldCondition,
    RuleProposal,
    _FALLBACK_EFFECTS,
    _canonical_inputs,
    _input_fingerprint,
    _valid_dataset,
)
from ._revision import _contract_is_intact
from .pgre import SealedContract, VerbSlot


@dataclass(frozen=True)
class MinedProposal:
    proposal: RuleProposal
    support: int
    distinct_values: int


def _number(value):
    if type(value) not in (int, float, Fraction, Decimal):
        raise ValueError('Numeric examples require finite numeric values, not booleans or text.')
    if type(value) is float and not math.isfinite(value):
        raise ValueError('Numeric examples must be finite.')
    if type(value) is Decimal and not value.is_finite():
        raise ValueError('Numeric examples must be finite.')
    return Fraction(str(value)) if type(value) is float else Fraction(value)


def _validate_input(value, kind):
    if kind in ('number', 'money', 'percent'):
        return _number(value)
    if kind == 'text' and type(value) is str:
        return value
    if kind == 'yes or no' and type(value) is bool:
        return value
    if type(value) is str:
        return value
    raise ValueError('The training corpus does not match the supported sealed input types.')


def _bounded(value):
    return abs(value.numerator) <= 10**12 and value.denominator <= 10**12


def _affine_source(name, slope, intercept):
    denominator = math.lcm(slope.denominator, intercept.denominator)
    multiplier = slope.numerator * (denominator // slope.denominator)
    offset = intercept.numerator * (denominator // intercept.denominator)
    if denominator > 10**12 or abs(multiplier) > 10**12 or abs(offset) > 10**12:
        return None
    expression = f'(the {name} * {multiplier})'
    if offset > 0:
        expression += f' + {offset}'
    elif offset < 0:
        expression += f' - {abs(offset)}'
    if denominator != 1:
        expression = f'({expression}) / {denominator}'
    return f'The answer is {expression}.'


def _constant_answer_source(value, return_type):
    if return_type == 'yes or no':
        if type(value) is not bool:
            return None
        return f'The answer is {"yes" if value else "no"}.'
    if return_type == 'text':
        if type(value) is not str or '\\' in value or '"' in value or '\n' in value or '\r' in value:
            return None
        return f'The answer is "{value}".'
    if type(value) is str and re.fullmatch(r'[a-z][a-z0-9 ]*', value.strip().lower()):
        return f'The answer is {value.strip()}.'
    return None


def _mine_classification_proposals(contract, names, types, data, minimum_support, maximum_proposals):
    proposals = {}
    for name in sorted(names):
        kind = types[name]
        if kind == 'text':
            token_rows = {}
            for values, output in data:
                tokens = set(re.findall(r'[a-z]{3,}', values[name].lower()))
                for token in tokens:
                    token_rows.setdefault(token, set()).add(output)
            for token in sorted(token_rows):
                outputs = token_rows[token]
                if len(outputs) != 1:
                    continue
                matched = [values[name] for values, _ in data if token in values[name].lower()]
                if len(matched) < minimum_support:
                    continue
                if any(output != next(iter(outputs)) for values, output in data if token in values[name].lower()):
                    continue
                source = _constant_answer_source(next(iter(outputs)), contract.return_type)
                if source is None:
                    continue
                guard = FieldCondition(name, 'contains', token)
                key = (source, name, 'contains', token)
                proposals[key] = MinedProposal(RuleProposal(source, guard), len(matched), len(set(matched)))
        if kind in ('text', 'yes or no') or kind not in ('number', 'money', 'percent'):
            by_val = {}
            for values, output in data:
                by_val.setdefault(values[name], []).append(output)
            for val, outs in by_val.items():
                if len(outs) < minimum_support or len(set(outs)) != 1:
                    continue
                source = _constant_answer_source(outs[0], contract.return_type)
                if source is None:
                    continue
                guard = FieldCondition(name, 'equals', val)
                key = (source, name, 'equals', val)
                proposals[key] = MinedProposal(RuleProposal(source, guard), len(outs), 1)
    ordered = sorted(
        proposals.values(),
        key=lambda result: (-result.support, result.proposal.guard.field,
                            result.proposal.guard.operator, str(result.proposal.guard.value),
                            result.proposal.source),
    )
    return tuple(ordered[:maximum_proposals])


def mine_proposals(slot, confirmed, *, trusted_confirmers, minimum_support=100, maximum_proposals=16):
    if type(slot) is not VerbSlot or type(slot.sealed_contract) is not SealedContract:
        raise ValueError('Mining requires an intact sealed verb slot.')
    contract = slot.sealed_contract
    if not _contract_is_intact(contract) or slot.verb_id != contract.verb_id:
        raise ValueError('Mining requires an intact sealed verb slot.')
    if contract.changes_only or not (contract.allowed_effects <= _FALLBACK_EFFECTS):
        raise ValueError('Mining requires a no-mutation sealed contract with at most model or judge fallback effects.')
    if type(minimum_support) is not int or minimum_support < 2:
        raise ValueError('Mining needs at least two distinct confirmed inputs.')
    if type(maximum_proposals) is not int or not 1 <= maximum_proposals <= 100:
        raise ValueError('The proposal limit must be between 1 and 100.')
    if not _valid_dataset(slot, confirmed, 'training', trusted_confirmers):
        raise ValueError('Mining requires a training dataset sealed for this contract.')
    confirmed = confirmed.rows
    if type(trusted_confirmers) is not dict or any(
        type(name) is not str or type(key) is not bytes or len(key) < 32
        for name, key in trusted_confirmers.items()
    ):
        raise ValueError('Trusted confirmation keys must be supplied.')
    if len({row.example_id for row in confirmed}) != len(confirmed):
        raise ValueError('Training example identities must be unique.')
    names = [name.lower() for _, name, _ in contract.params]
    if (len(set(names)) != len(names) or any(not re.fullmatch(r'[a-z][a-z0-9]*(?: [a-z][a-z0-9]*)*', name)
                                             for name in names)):
        raise ValueError('The sealed parameter names are not supported by the miner.')
    types = {name.lower(): kind.lower() for _, name, kind in contract.params}
    numeric_return = contract.return_type in ('number', 'money', 'percent')
    if not numeric_return and contract.return_type is None:
        raise ValueError('Mining requires a sealed return type.')
    rows = {}
    for row in confirmed:
        normalized = _canonical_inputs(row.inputs)
        if normalized is None:
            raise ValueError('Every training example must use unique, canonical input names.')
        if set(normalized) != set(names):
            raise ValueError('Every training example must provide exactly the sealed inputs.')
        values = {name: _validate_input(normalized[name], types[name]) for name in names}
        if numeric_return:
            output = _number(row.expected)
        elif contract.return_type == 'yes or no':
            if type(row.expected) is not bool:
                raise ValueError('Yes-or-no examples require boolean outputs.')
            output = row.expected
        else:
            if type(row.expected) is not str:
                raise ValueError('Text and choice examples require string outputs.')
            output = row.expected
        fingerprint = _input_fingerprint(row.inputs)
        if fingerprint in rows and rows[fingerprint][1] != output:
            raise ValueError('Conflicting confirmed outputs share the same input.')
        rows[fingerprint] = (values, output)
    if len(rows) < minimum_support:
        raise ValueError('The confirmed training corpus lacks enough distinct inputs.')
    data = tuple(rows[key] for key in sorted(rows, key=repr))
    if not numeric_return:
        return _mine_classification_proposals(contract, names, types, data, minimum_support, maximum_proposals)
    proposals = {}
    for name in sorted(names):
        if types[name] != contract.return_type:
            continue
        by_value = {}
        for values, output in data:
            value = values[name]
            if value in by_value and by_value[value] != output:
                by_value = None
                break
            by_value[value] = output
        if not by_value or len(by_value) < 2:
            continue
        points = sorted(by_value.items())
        (previous_value, previous_output), (last_value, last_output) = points[-2:]
        slope = (last_output - previous_output) / (last_value - previous_value)
        intercept = last_output - slope * last_value
        if not _bounded(slope) or not _bounded(intercept):
            continue
        candidate_support = max(minimum_support, 2 if intercept == 0 else 4)
        suffix_start = len(points) - 2
        while suffix_start > 0:
            value, output = points[suffix_start - 1]
            if output != slope * value + intercept:
                break
            suffix_start -= 1
        support = len(points) - suffix_start
        if support < candidate_support:
            continue
        threshold = points[suffix_start][0]
        if intercept and contract.return_type in ('money', 'percent'):
            continue
        guard = FieldCondition(name, 'at_least', threshold)
        source = _affine_source(name, slope, intercept)
        if source is None:
            continue
        key = (source, name, threshold)
        proposals[key] = MinedProposal(RuleProposal(source, guard), support, support)
    ordered = sorted(proposals.values(), key=lambda result: (-result.support,
                     result.proposal.guard.field, result.proposal.guard.value, result.proposal.source))
    return tuple(ordered[:maximum_proposals])
