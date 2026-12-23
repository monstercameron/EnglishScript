from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from fractions import Fraction

from .lexer import EnglishError
from .runtime import parse_date


_NUMBER = re.compile(
    r"(?<![\w.])(?:\$|€|£|¥)?[+-]?(?:\d{1,3}(?:[,.]\d{3})+|\d+)(?:[,.]\d+)?"
    r"(?:\s*(?:USD|EUR|GBP|JPY|CAD|AUD|CHF))?%?(?!\w)", re.IGNORECASE,
)
_ENGLISH_MONTHS = "January February March April May June July August September October November December Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_SPANISH_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre setiembre octubre noviembre diciembre".split()
_MONTHS_EN = {name.casefold(): index for index, month in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"), 1
) for name in (month, month[:3])}
_MONTHS_ES = {name: index for index, name in enumerate(_SPANISH_MONTHS, 1)}
_DATE = re.compile(
    r"(?<!\w)(?:"
    r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4}|"
    rf"(?:{'|'.join(_ENGLISH_MONTHS)})\s+\d{{1,2}}(?:st|nd|rd|th)?[,]?\s+\d{{4}}|"
    rf"\d{{1,2}}\s+de\s+(?:{'|'.join(_SPANISH_MONTHS)})\s+de\s+\d{{4}}"
    r")(?!\w)", re.IGNORECASE,
)
_SUPPORTED_DATE_LOCALES = {"en-us": "month-first", "en-gb": "day-first", "es": "day-first", "es-es": "day-first", "es-co": "day-first"}
_SUPPORTED_NUMBER_LANGUAGES = {"en", "es"}
_WORD = re.compile(r"[^\W_]+", re.UNICODE)

_EN_WORDS = {
    **{word: value for value, words in enumerate((
        ("zero",), ("one",), ("two",), ("three",), ("four",), ("five",), ("six",), ("seven",), ("eight",), ("nine",),
        ("ten",), ("eleven",), ("twelve",), ("thirteen",), ("fourteen",), ("fifteen",), ("sixteen",), ("seventeen",),
        ("eighteen",), ("nineteen",), ("twenty",), ("thirty",), ("forty",), ("fifty",), ("sixty",), ("seventy",), ("eighty",), ("ninety",),
    )) for word in words},
}
_ES_WORDS = {
    **{word: value for value, words in enumerate((
        ("cero",), ("uno",), ("dos",), ("tres",), ("cuatro",), ("cinco",), ("seis",), ("siete",), ("ocho",), ("nueve",),
        ("diez",), ("once",), ("doce",), ("trece",), ("catorce",), ("quince",), ("dieciseis",), ("diecisiete",),
        ("dieciocho",), ("diecinueve",), ("veinte",),
    )) for word in words},
    "veintiuno": 21, "veintiun": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23,
    "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26, "veintisiete": 27,
    "veintiocho": 28, "veintinueve": 29,
    "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60,
    "setenta": 70, "ochenta": 80, "noventa": 90,
}


def word_count(text):
    return len(text.split())


def _normal_number(token):
    token = token.strip()
    marker = ""
    for symbol, code in (("$", "USD"), ("€", "EUR"), ("£", "GBP"), ("¥", "JPY")):
        if token.startswith(symbol):
            marker = code
            token = token[len(symbol):].strip()
            break
    code_match = re.search(r"\s*(USD|EUR|GBP|JPY|CAD|AUD|CHF)%?$", token, re.IGNORECASE)
    if code_match:
        marker = code_match.group(1).upper()
        token = token[:code_match.start()].strip()
    percent = token.endswith("%")
    if percent:
        token = token[:-1]
    sign = ""
    if token[:1] in ("+", "-"):
        sign, token = token[0], token[1:]
    if "," in token and "." in token:
        decimal = "," if token.rfind(",") > token.rfind(".") else "."
        grouping = "." if decimal == "," else ","
        token = token.replace(grouping, "").replace(decimal, ".")
    elif "," in token or "." in token:
        separator = "," if "," in token else "."
        pieces = token.split(separator)
        if len(pieces) > 1 and all(len(piece) == 3 for piece in pieces[1:]):
            token = "".join(pieces)
        else:
            token = "".join(pieces[:-1]) + "." + pieces[-1]
    try:
        number = Fraction(sign + token)
    except (ValueError, ZeroDivisionError):
        return None
    return marker, percent, number


def _fold_word(word):
    return "".join(char for char in unicodedata.normalize("NFD", word.casefold())
                   if unicodedata.category(char) != "Mn")


def _spoken_number(tokens, start, language):
    words = _EN_WORDS if language == "en" else _ES_WORDS
    first = words.get(tokens[start])
    if language == "es" and tokens[start] == "mil":
        return 1000, 1
    if language == "es" and first is not None and 1 <= first <= 9 and start + 1 < len(tokens) and tokens[start + 1] == "mil":
        return first * 1000, 2
    if language == "en" and first is not None and 1 <= first <= 9 and start + 1 < len(tokens) and tokens[start + 1] == "thousand":
        return first * 1000, 2
    if first is None:
        return None, 0
    if first >= 20 and first % 10 == 0 and start + 1 < len(tokens):
        next_index = start + 1
        if language == "es":
            if tokens[next_index] != "y" or next_index + 1 >= len(tokens):
                return first, 1
            next_index += 1
        unit = words.get(tokens[next_index])
        if unit is not None and 1 <= unit <= 9:
            return first + unit, next_index - start + 1
    return first, 1


def _word_numbers(text, languages):
    tokens = [_fold_word(match.group(0)) for match in _WORD.finditer(text)]
    found = Counter()
    index = 0
    while index < len(tokens):
        readings = []
        for language in languages:
            value, width = _spoken_number(tokens, index, language)
            if value is not None:
                readings.append((value, width))
        if not readings:
            index += 1
            continue
        width = max(reading[1] for reading in readings)
        values = {value for value, count in readings if count == width}
        if len(values) == 1:
            value = values.pop()
            marker = ""
            percent = False
            unit_index = index + width
            if unit_index < len(tokens):
                unit = tokens[unit_index]
                currency_units = {
                    "dollar": "USD", "dollars": "USD", "usd": "USD",
                    "euro": "EUR", "euros": "EUR", "eur": "EUR",
                    "pound": "GBP", "pounds": "GBP", "gbp": "GBP",
                    "yen": "JPY", "jpy": "JPY",
                    "dolar": "USD", "dolares": "USD", "libra": "GBP", "libras": "GBP",
                }
                if unit in currency_units:
                    marker = currency_units[unit]
                    width += 1
                elif unit in {"percent", "percentage"}:
                    percent = True
                    width += 1
                elif unit == "per" and unit_index + 1 < len(tokens) and tokens[unit_index + 1] == "cent":
                    percent = True
                    width += 2
                elif language == "es" and unit == "por" and unit_index + 1 < len(tokens) and tokens[unit_index + 1] == "ciento":
                    percent = True
                    width += 2
            found[(marker, percent, Fraction(value))] += 1
        else:
            found[("ambiguous-number-words", tuple(tokens[index:index + width]))] += 1
        index += width
    return found


def _validated_number_languages(languages):
    normalized = tuple(dict.fromkeys(language.casefold().replace("_", "-") for language in languages))
    unknown = set(normalized) - _SUPPORTED_NUMBER_LANGUAGES
    if unknown:
        raise ValueError("number languages must be explicitly selected from 'en' and 'es'")
    return normalized


def _numbers(text, number_languages=(), *, exclude_dates=False, date_locale=None):
    number_languages = _validated_number_languages(number_languages)
    if exclude_dates:
        for match in _DATE.finditer(text):
            text = text[:match.start()] + " " * (match.end() - match.start()) + text[match.end():]
    numeric = Counter(
        value for match in _NUMBER.finditer(text)
        if (value := _normal_number(match.group(0))) is not None
    )
    numeric.update(_word_numbers(text, number_languages))
    return numeric


def _number_differences(output, source, number_languages=(), *, exclude_dates=False, date_locale=None):
    source_counts = _numbers(source, number_languages, exclude_dates=exclude_dates, date_locale=date_locale)
    output_counts = _numbers(output, number_languages, exclude_dates=exclude_dates, date_locale=date_locale)
    if source_counts == output_counts:
        return ()
    return ("Preserve exactly the source's number, amount, and percentage occurrences. "
            "The output must not add, omit, or duplicate them.",)


def _parse_named_date(raw):
    spanish = re.fullmatch(r"(\d{1,2})\s+de\s+([\wáéíóúüñ]+)\s+de\s+(\d{4})", raw, re.IGNORECASE)
    if spanish:
        day, month, year = spanish.groups()
        month_number = _MONTHS_ES.get(_fold_word(month))
        if month_number is None:
            return None
        try:
            return date(int(year), month_number, int(day)).isoformat()
        except ValueError:
            return None
    english = re.fullmatch(r"([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(\d{4})", raw, re.IGNORECASE)
    if english:
        month, day, year = english.groups()
        month_number = _MONTHS_EN.get(month.casefold())
        if month_number is None:
            return None
        try:
            return date(int(year), month_number, int(day)).isoformat()
        except ValueError:
            return None
    return None


def _validated_date_locale(locale):
    if locale is None:
        return None
    normalized = locale.casefold().replace("_", "-")
    if normalized not in _SUPPORTED_DATE_LOCALES:
        raise ValueError("date locale must be explicit: 'en-US', 'en-GB', 'es', 'es-ES', or 'es-CO'")
    return _SUPPORTED_DATE_LOCALES[normalized]


def _dates(text, locale=None):
    order = _validated_date_locale(locale)
    found = Counter()
    for match in _DATE.finditer(text):
        raw = match.group(0)
        named = _parse_named_date(raw)
        if named is not None:
            found[named] += 1
            continue
        iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
        if iso:
            try:
                found[date(int(iso[1]), int(iso[2]), int(iso[3])).isoformat()] += 1
            except ValueError:
                found["literal:" + raw.casefold()] += 1
            continue
        slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw)
        if slash and order is None:
            found["literal:" + raw.casefold()] += 1
            continue
        if slash:
            first, second, year = map(int, slash.groups())
            month, day_value = (first, second) if order == "month-first" else (second, first)
            try:
                found[date(year, month, day_value).isoformat()] += 1
            except ValueError:
                found["literal:" + raw.casefold()] += 1
            continue
        parsed = parse_date(raw)
        if parsed is None:
            for date_format in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y"):
                try:
                    parsed = datetime.strptime(raw, date_format).date()
                    break
                except ValueError:
                    continue
        found[parsed.isoformat() if parsed is not None else "literal:" + raw.casefold()] += 1
    return found


def _term_in(text, term):
    if not term:
        return False
    before = r"(?<!\w)" if term[0].isalnum() or term[0] == "_" else ""
    after = r"(?!\w)" if term[-1].isalnum() or term[-1] == "_" else ""
    return re.search(before + re.escape(term) + after, text) is not None


def _present_terms(source, terms):
    return tuple(term for term in terms if _term_in(source, term))


def violations(output, source, *, max_words=None, preserve_numbers=False, preserve_dates=False,
               terms=(), glossary=None, number_languages=(), date_locale=None):
    number_languages = _validated_number_languages(number_languages)
    _validated_date_locale(date_locale)
    failures = []
    if max_words is not None and word_count(output) > max_words:
        failures.append(f"Use at most {max_words} words; the reply has {word_count(output)}.")
    if preserve_numbers:
        failures.extend(_number_differences(output, source, number_languages,
                                            exclude_dates=preserve_dates, date_locale=date_locale))
    if preserve_dates and _dates(source, date_locale) != _dates(output, date_locale):
        failures.append("Preserve exactly the source's dates; do not add, omit, or change a date.")
    missing_terms = [term for term in _present_terms(source, terms) if not _term_in(output, term)]
    if missing_terms:
        failures.append("Preserve these exact terms: " + ", ".join(missing_terms) + ".")
    for key, target in (glossary or {}).items():
        if _term_in(source, key) and not _term_in(output, target):
            failures.append(f'Use "{target}" for glossary term "{key}".')
    return tuple(failures)


def _source_boundary(s, start):
    toks = s.toks
    for index in range(start, len(toks) - 1):
        if index + 1 < len(toks) and toks[index].is_word("and") and toks[index + 1].is_word("let"):
            return index
        if index + 2 < len(toks) and toks[index].is_word("in") and toks[index + 1].is_word("at") and toks[index + 2].is_word("most"):
            return index
        if toks[index].is_word("in") and toks[index + 1].kind == "STRING":
            return index
        if toks[index].is_word("preserving", "using", "into", "without"):
            return index
    return len(toks) - 1


def _read_source(c, s, start, usage):
    from .compiler import Sentence

    end = _source_boundary(s, start)
    sub = Sentence(s.line, s.toks[start:end] + [s.toks[-1]])
    source = c.expr(sub)
    if not sub.at_end():
        sub.fail("Give one piece of text to work with.", sub.peek(), hint=usage, teach="model_form")
    s.i = start + sub.i
    c.need(s, source)
    if not c.fits(source.type, "text"):
        s.fail_span(f"The source is text, but {source.text} is {c.describe(source.type)}.", source.span, teach="types")
    return source


def _read_terms(s, terms):
    while True:
        if s.peek().kind != "STRING":
            s.fail('After "preserving", give quoted terms, or say "all numbers" or "all dates".',
                   s.peek(), teach="model_form")
        term_tok = s.next()
        term = term_tok.value
        if not term:
            s.fail("A protected term cannot be empty.", term_tok, teach="model_form")
        terms.append(term)
        if s.at_words("and", "let"):
            return
        if s.eat_punct(",") or s.eat_word("and"):
            continue
        return


def _read_preservation(s, constraints, terms):
    s.expect_word("preserving", teach="model_form")
    if s.eat_word("all"):
        while True:
            if s.eat_word("numbers", "number"):
                constraints["numbers"] = True
            elif s.eat_word("dates", "date"):
                constraints["dates"] = True
            elif s.at_word("product") and s.peek(1).is_word("names"):
                s.next()
                s.next()
                constraints["product_names"] = True
            else:
                s.fail('After "preserving all", name "numbers", "dates" or "product names".', s.peek(), teach="model_form")
            if s.at_words("and", "let"):
                return
            if not (s.eat_word("and") or s.eat_punct(",")):
                return
    _read_terms(s, terms)


def language_task(c, s):
    usage = 'Write: Summarize the message in at most 100 words and let brief (text) be the result.'
    task = s.next().low
    start = s.i
    source = _read_source(c, s, start, usage)
    constraints = {"numbers": False, "dates": False, "product_names": False}
    terms = []
    max_words = None
    glossary_expr = None
    tone = None
    language = None
    empirical = None
    while not s.at_words("and", "let"):
        if s.at_words("in", "at", "most"):
            for _ in range(3):
                s.next()
            count_expr = c.primary(s)
            c.need(s, count_expr)
            if c.base_prim(count_expr.type) != "number" or not count_expr.literal:
                s.fail_span('"in at most" needs a fixed whole number of words.', count_expr.span, teach="count")
            count = count_expr.fn(None)
            if count.denominator != 1 or not (1 <= count <= 100000):
                s.fail_span('"in at most" needs a whole number from 1 through 100,000.', count_expr.span, teach="count")
            max_words = int(count)
            if not s.eat_word("words", "word"):
                s.expect_word("words", teach="model_form")
        elif s.at_word("in") and s.peek(1).kind == "STRING":
            s.next()
            tone_expr = c.primary(s)
            c.need(s, tone_expr)
            if tone_expr.type != "text" or not tone_expr.literal:
                s.fail_span('The rewrite tone must be quoted text.', tone_expr.span, teach="fit")
            tone = tone_expr.fn(None)
        elif s.at_word("into"):
            s.next()
            language_expr = c.primary(s)
            c.need(s, language_expr)
            if language_expr.type != "text" or not language_expr.literal:
                s.fail_span('The target language must be quoted text.', language_expr.span, teach="fit")
            language = language_expr.fn(None)
        elif s.at_words("preserving", "all", "unresolved", "concerns"):
            for _ in range(4):
                s.next()
            empirical = "concerns"
        elif s.at_word("preserving"):
            _read_preservation(s, constraints, terms)
        elif s.at_word("using"):
            s.next()
            s.eat_word("the", "a", "an")
            glossary_expr = c.primary(s)
            c.need(s, glossary_expr)
            from .compiler import is_map, map_types

            if not is_map(glossary_expr.type):
                s.fail_span("A glossary is a map from text to text.", glossary_expr.span, teach="types")
            key_type, value_type = map_types(glossary_expr.type)
            if key_type != "text" or value_type != "text":
                s.fail_span("A glossary is a map from text to text.", glossary_expr.span, teach="types")
        elif s.at_words("without", "changing", "its", "meaning"):
            for _ in range(4):
                s.next()
            empirical = "meaning"
        else:
            s.fail('I do not know this language-task constraint. Use "in at most", "preserving", "using", "into" or "without changing its meaning".',
                   s.peek(), hint=usage, teach="model_form")
    s.expect_word("and", hint=usage, teach="model_form")
    s.expect_word("let", hint=usage, teach="model_form")
    name, toks, result_type, type_tok = c.reply_name(s, usage, "model_form", after="and let")
    if result_type != "text":
        s.fail_span("A summary, rewrite or translation is text.", (type_tok.col, s.prev_end(type_tok.col)), teach="types")
    for word in ("be", "the", "result"):
        s.expect_word(word, hint=usage, teach="model_form")
    c.end(s)
    c.check_disclosure_sink(s, source, "a model")
    if glossary_expr is not None:
        c.check_disclosure_sink(s, glossary_expr, "a model")
    slot = c.bind_reply(s, name, toks, "text", source="the model's constrained prose",
                        integrity="opinion", integrity_from="a model")
    if source.protected or glossary_expr is not None and glossary_expr.protected:
        c.propagate_privacy(c.scope.names[slot], source, glossary_expr)
    if task == "translate" and not language:
        s.fail("Translate needs a target language in quotes.", s.toks[0], teach="model_form")
    if task == "rewrite" and not tone:
        tone = "clear and faithful to the source"
    if task == "summarize" and (tone or language):
        s.fail("Summarize does not take a rewrite tone or target language.", s.toks[0], teach="model_form")
    if task == "translate" and tone:
        s.fail("Translate does not take a rewrite tone.", s.toks[0], teach="model_form")
    if task == "rewrite" and language:
        s.fail("Rewrite does not take a target language.", s.toks[0], teach="model_form")
    if constraints["product_names"] and glossary_expr is None:
        s.fail('To preserve product names, give a glossary with each product name as a key and its required spelling as the value.',
               s.toks[0], hint='Use "preserving all product names using the glossary".', teach="model_form")
    source_fn = source.fn
    glossary_fn = glossary_expr.fn if glossary_expr is not None else None
    c.asking = True
    c.record_effect("model", s.line)
    if empirical:
        c.record_effect("judge", s.line)
    constraint_names = []
    if max_words is not None:
        constraint_names.append(f"at most {max_words} words")
    if constraints["numbers"]:
        constraint_names.append("numeric values, locale separators, and common English or Spanish number words")
    if constraints["dates"]:
        constraint_names.append("all dates")
    if terms:
        constraint_names.append("all protected terms verbatim")
    if constraints["product_names"]:
        constraint_names.append("product names listed in the glossary")
    if glossary_expr is not None:
        constraint_names.append("the active glossary entries")
    task_label = {"summarize": "Summarize", "rewrite": "Rewrite", "translate": "Translate"}[task]

    def step(env):
        from . import compiler

        if env.world.model is None and env.world.active_handler("model") is None:
            raise compiler.no_model()
        if empirical and (env.world.judge is None and env.world.judges is None
                          and env.world.active_handler("judge") is None):
            raise EnglishError(
                'This task requires a judge to check the meaning or unresolved concerns. Supply a judge when running the program.',
                s.line, stage="run", recoverable=True, problem="missing judge", teach="unmet_quality")
        original = source_fn(env)
        glossary = dict(glossary_fn(env).pairs) if glossary_fn is not None else {}
        active_terms = list(terms)
        active_terms = _present_terms(original, active_terms)
        product_entries = {key: value for key, value in glossary.items()
                           if constraints["product_names"] and _term_in(original, key)}
        prompt = f"{task_label} the supplied text."
        if task == "translate":
            prompt = f"Translate the supplied text into {language}."
        elif task == "rewrite":
            prompt = f"Rewrite the supplied text in this tone: {tone}."
        if max_words is not None:
            prompt += f" Use at most {max_words} words."
        if constraints["numbers"]:
            prompt += " Preserve every number and currency amount; locale separators or common English/Spanish number words may change only when the numeric value stays the same."
        if constraints["dates"]:
            prompt += " Preserve every date."
        if active_terms:
            prompt += " Preserve these exact terms verbatim: " + ", ".join(active_terms) + "."
        if constraints["product_names"]:
            prompt += " Preserve each product named by a glossary key in the source, using its mapped spelling."
        if empirical == "meaning":
            prompt += " Preserve the meaning of the source."
        elif empirical == "concerns":
            prompt += " Preserve every unresolved concern raised in the source."
        if glossary:
            prompt += " Use these glossary mappings exactly: " + "; ".join(f"{key} = {value}" for key, value in glossary.items()) + "."
        prompt += " Return only the finished text."
        where_text = " and ".join(constraint_names) if constraint_names else "a useful, faithful response"

        def fits(reply):
            return not violations(reply, original, max_words=max_words,
                                  preserve_numbers=constraints["numbers"],
                                  preserve_dates=constraints["dates"], terms=active_terms,
                                  glossary=glossary if not constraints["product_names"] else product_entries,
                                  number_languages=("en", "es") if constraints["numbers"] else ())

        result = compiler.ask_model(env.world, prompt, original, c.reply_shape("text"),
                                    where_check=fits, where_text=where_text)
        if empirical:
            about = "Source:\n" + original + "\n\nCandidate:\n" + result
            quality_question = (
                "Did the candidate preserve every unresolved concern from the source? Give your chance."
                if empirical == "concerns" else
                "Did the candidate preserve the meaning of the source? Give your chance."
            )
            score = compiler.ask_judge(env.world,
                                       quality_question,
                                       about, None)[0]
            if score < Fraction(4, 5):
                quality_name = "unresolved concerns" if empirical == "concerns" else "the source's meaning"
                raise EnglishError(f"The judge did not find enough evidence that the candidate preserves {quality_name}.",
                                   s.line, stage="run", recoverable=True, problem="quality goal", teach="unmet_quality")
        env.vars[slot] = result

    from .prover import SAsk, SCmp, SConst, SVar, SWordCount

    limit = None if max_words is None else SCmp("<=", SWordCount(SVar(slot, name, "text")),
                                                SConst(Fraction(max_words), "number"))
    step.sym = SAsk(slot, name, "model", "text", s.line, where_sym=limit)
    return step
