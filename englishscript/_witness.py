"""What a failed proof keeps: whose promise it was, and the state and values that break it."""

from dataclasses import dataclass


@dataclass(eq=False)
class Witness:
    owner: object
    state: object
    model: dict
