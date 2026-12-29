"""Why a value is private."""


class ByType(str):
    """A reason that says no more than that a value's type, or what it holds, has private properties.

    Any other reason says that something private went into the value, or that nothing here knows why it is private.
    """


def fullest(reasons):
    """Of the reasons why one value is private, the first that says more than a type does, else the first there is."""
    given = [reason for reason in reasons if reason]
    return next((reason for reason in given if not isinstance(reason, ByType)), given[0] if given else None)


def says_more(kept, new):
    """Whether `new` should take the place of `kept` when both say why one value is private."""
    return bool(new) and isinstance(kept, ByType) and not isinstance(new, ByType)
