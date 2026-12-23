""""a" or "an", by the sound the next word starts with. Where the spelling doesn't tell (most words
starting with "u", and with "h"), only the words listed are judged."""

SOUNDS_LIKE_A = {  # start with a vowel letter, but with the sound of "y" or "w"
    "one", "once", "ones", "ouija", "unit", "units", "unity", "user", "users", "use", "used", "uses", "useful",
    "usual", "usually", "usage", "union", "unions", "unique", "universe", "university", "universal",
    "uniform", "unicorn", "unicorns", "utensil", "utility", "uranium", "utopia", "ukulele", "eulogy",
    "euro", "euros", "european", "eucalyptus", "ewe", "ewes", "unanimous", "uterus", "urine",
}
SOUNDS_LIKE_AN = {"hour", "hours", "hourly", "honest", "honestly", "honour", "honor", "honourable", "honorable",
                  "heir", "heirs", "heiress", "herb", "herbs"}
SURELY_AN_PREFIXES = ("un", "up", "um", "ug", "ul", "us", "ut", "ur")  # "an umbrella", "an upper", "an urn"


def article_for(word):
    """"a" or "an" for a word, or None when it can't be told from the spelling."""
    low = word.lower()
    if len(low) < 2 or not low.isalpha() or (word.isupper() and len(word) > 1):
        return None  # a single letter, or an abbreviation such as "FBI"
    if not "a" <= low[0] <= "z":
        return None  # a letter outside unaccented English ("élan"): its sound can't be told from it
    if low in SOUNDS_LIKE_A:
        return "a"
    if low in SOUNDS_LIKE_AN:
        return "an"
    if low[0] in "aio":
        return "an"
    if low[0] == "e":
        return None if low.startswith(("eu", "ew")) else "an"
    if low[0] == "u":
        if low.startswith("uni") or low.startswith(("usu", "use", "uti", "ura", "uri", "ure", "uto")):
            return None
        return "an" if low.startswith(SURELY_AN_PREFIXES) else None
    if low[0] == "h":
        return None if low.startswith(("hon", "hou", "hei", "her")) else "a"
    return "a"
