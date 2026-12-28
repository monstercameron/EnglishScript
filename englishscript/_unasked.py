from .lexer import EnglishError

MOST_SENTENCES = 10_000_000


class Limit:
    """The `trace` of a run made to check or compare a program, which nobody asked to run. It counts the
    sentences carried out, so it gives up at the same one on every machine; `said` is then why."""

    def __init__(self, most):
        self.most, self.left, self.said, self.outermost = most, most, None, None

    def __call__(self, depth, file, line, sentence, *_):
        if depth == 0:
            self.outermost = file, line, sentence
        self.left -= 1
        if self.left >= 0:
            return
        if self.said is None:
            file, line, sentence = self.outermost or (file, line, sentence)
            where = f"line {line}" if file is None else f"line {line} of {file}"
            self.said = (f'I stopped running this after {self.most:,} sentences, while carrying out "{sentence}" '
                         f'on {where}. It may never finish.')
        raise EnglishError(self.said, stage="run")
