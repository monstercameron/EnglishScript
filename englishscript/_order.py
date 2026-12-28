"""The program's own order, for choosing among names kept in a set.

A set of names is walked by their hashes, and a set of verbs by their addresses, so the first of them differs from one
run to the next. What a message names is instead the first that the program declares."""


class ByLine(str):
    """Words that name a sentence by the number of its line, which moves when lines are added above it."""

    __slots__ = ()


class ProgramOrder:
    """Variables, then properties, worked-out values and verbs, each as declared; then blocks and moments by line."""

    def __init__(self, c):
        places = self.places = {slot: (0, at) for at, slot in enumerate(c.globals.names)}
        for at, (kind, K) in enumerate(c.kinds.items()):
            places[kind, "*"] = (1, at, -1)
            for nth, name in enumerate((*K.fields, *K.props, *K.adjectives)):
                places.setdefault((kind, name), (1, at, nth))
        for at, owner in enumerate(c.callables_by_id()):
            places[owner] = (2, at)
        for at, relation in enumerate(each for group in c.relations.values() for each in group):
            places[relation.key] = (3, at)
        for at, attempt in enumerate(c.attempts):
            places[attempt.key] = (4, attempt.line.number, 0, at)
        for at, moment in enumerate(c.timing.moments):
            places[moment.key] = (4, moment.line.number, 1, at)
            places[moment.sent] = (4, moment.line.number, 2, at)

    def __call__(self, names):
        return names if len(names) < 2 else sorted(names, key=self.place)

    def place(self, name):
        known = self.places.get(name)
        if known is not None:
            return known
        if isinstance(name, tuple) and name[0] == "explain":
            return (*self.places.get(name[1], (2,)), 0)
        return 5, "" if isinstance(name, int) else str(name)
