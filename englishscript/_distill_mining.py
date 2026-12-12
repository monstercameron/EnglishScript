from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import math
import re

from ._distill import FieldCondition, RuleProposal, _canonical_inputs, _input_fingerprint, _valid_dataset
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


def mine_proposals(slot, confirmed, *, trusted_confirmers, minimum_support=100, maximum_proposals=16):
    if type(slot) is not VerbSlot or type(slot.sealed_contract) is not SealedContract:
        raise ValueError('Mining requires an intact sealed verb slot.')
    contract = slot.sealed_contract
    if not _contract_is_intact(contract) or slot.verb_id != contract.verb_id:
        raise ValueError('Mining requires an intact sealed verb slot.')
    if contract.changes_only or contract.allowed_effects:
        raise ValueError('Mining requires a no-mutation, no-effect sealed contract.')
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
    if contract.return_type not in ('number', 'money', 'percent'):
        raise ValueError('Mining currently supports numeric, money, or percent results.')
    names = [name.lower() for _, name, _ in contract.params]
    if (len(set(names)) != len(names) or any(not re.fullmatch(r'[a-z][a-z0-9]*(?: [a-z][a-z0-9]*)*', name)
                                             for name in names)):
        raise ValueError('The sealed parameter names are not supported by the miner.')
    types = {name.lower(): kind.lower() for _, name, kind in contract.params}
    rows = {}
    for row in confirmed:
        normalized = _canonical_inputs(row.inputs)
        if normalized is None:
            raise ValueError('Every training example must use unique, canonical input names.')
        if set(normalized) != set(names):
            raise ValueError('Every training example must provide exactly the sealed inputs.')
        values = {name: _validate_input(normalized[name], types[name]) for name in names}
        output = _number(row.expected)
        fingerprint = _input_fingerprint(row.inputs)
        if fingerprint in rows and rows[fingerprint][1] != output:
            raise ValueError('Conflicting confirmed outputs share the same input.')
        rows[fingerprint] = (values, output)
    if len(rows) < minimum_support:
        raise ValueError('The confirmed training corpus lacks enough distinct inputs.')
    data = tuple(rows[key] for key in sorted(rows, key=repr))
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
