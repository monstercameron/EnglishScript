import re
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

BOX = """A box has a PRIVATEsize (number) and a bulk (number).
There is a box called Tin whose size is 9 and whose bulk is 9.
"""
CRATE = """A crate has a weight (number), a mass (number) and a verified heft (verified evidence of number, if any).
There is a crate called Amber whose weight is 1 and whose mass is 2.
"""
STORE = "Set Amber's weight to VALUE."
SIZE = "A crate's weight may never depend on BOX's size.\n"
PLAIN = "Let the gist be Tin's bulk.\n"
MARKED = "Let the gist be Tin's size.\n"
IMAGINED = "Imagine guess (number):\n  The answer is 9.\nLet the gist be guess.\n"
JUDGED = ('Judge "Is it heavy?" about "stone" and let the hunch (percent) be the chance.\n'
          "Let the gist be the hunch / 10%.\n")
REPORTED = 'Ask "Size?" and let the gist (self-reported evidence of number) be the reply.\n'
MARKS = {
    "imagined": (IMAGINED, PLAIN, "", STORE, "imagined"),
    "imagined dep": (IMAGINED, PLAIN, "A crate's weight may never depend on an imagined outcome.\n", STORE, "imagined"),
    "opinion": (JUDGED, PLAIN, "No model's opinion alone may establish a crate's weight.\n", STORE, "opinion"),
    "opinion dep": (JUDGED, PLAIN, "A crate's weight may never depend on an unconfirmed opinion.\n", STORE, "opinion"),
    "private": (MARKED, PLAIN, "", STORE, "private"),
    "unverified": (REPORTED, "Let the gist be 9.\n", "", "Establish Amber's verified heft using VALUE.",
                   "self-report|unverified"),
    "undecided": (MARKED, PLAIN, SIZE + "It is undecided whether:\n  Heavy crates count.\n"
                  "Until decided:\n  Set Amber's weight to 1.\n",
                  'If VALUE is 9:\n  If heavy crates count, say "y".', "may never depend"),
    "never depend": (MARKED, PLAIN, SIZE, STORE, "may never depend"),
    "depends only": (MARKED, PLAIN, "", "To weigh a crate:\n"
                     "  The crate's weight depends only on the crate's mass and BOX's bulk.\n"
                     "  Set the crate's weight to VALUE.\nWeigh Amber.", "depends only on"),
}
A_VARIABLE = ("imagined", "imagined dep", "opinion", "opinion dep", "unverified")
TWIN = "To work out the twin (number) of a part (number):\n  The answer is the part.\n"
FETCH = "To fetch a part (number), giving (number):\n  The answer is the part.\n"


def indented(text):
    return "".join(f"  {line}\n" for line in text.split("\n"))


def value(before, said):
    """`said` is the marked value, after the sentences `before` it."""
    return lambda sink: ({}, "CRATEBOXES" + before + "RULE" + sink(said) + "\n")


def block(before, said, opens, after=""):
    """`said` is the marked value inside the block that `opens` here."""
    return lambda sink: ({}, "CRATEBOXES" + before + "RULE" + opens + indented(sink(said)) + after)


def chapter(use, said, files=None, pre="", post=""):
    """`said` is the marked value of the desk chapter, which goes on with `post`."""
    return lambda sink: ({"desk": "BOXES" + post, **(files or {})}, use + "CRATE" + pre + "RULE" + sink(said) + "\n")


WAYS = {
    'bare name': value('', 'gist'),
    'the x': value('', 'the gist'),
    'capitals': value('', 'The Gist'),
    'let again': value('Let the copy be the gist.\n', 'the copy'),
    'set again': value('Let the copy be 1.\nSet the copy to the gist.\n', 'the copy'),
    'add to': value('Let the copy be 0.\nAdd the gist to the copy.\n', 'the copy'),
    'brackets': value('', '(the gist)'),
    'sum': value('', 'the gist + 0'),
    'chapter': chapter('Use the desk chapter.\n', 'the gist'),
    'alias': chapter('Use the desk chapter as Desk.\n', "Desk's gist"),
    'alias in brackets': chapter('Use the desk chapter as Desk.\n', "(Desk's gist)"),
    'alias sum': chapter('Use the desk chapter as Desk.\n', "Desk's gist + 0"),
    'alias, let': chapter('Use the desk chapter as Desk.\n', 'the copy', pre="Let the copy be Desk's gist.\n"),
    'alias of alias': chapter(
        'Use the hall chapter as Hall.\n',
        "Hall's copy",
        {'hall': "Use the desk chapter as Desk.\nLet the copy be Desk's gist.\n"}),
    'shared again': chapter(
        'Use the hall chapter.\n',
        'the copy',
        {'hall': 'This chapter shares only copy.\nUse the desk chapter.\nLet the copy be the gist.\n'}),
    'alias, worked out': chapter(
        'Use the desk chapter as Desk.\n',
        "Desk's view",
        post='To work out the view (number):\n  The answer is the gist.\n'),
    'alias, worked out with': chapter(
        'Use the desk chapter as Desk.\n',
        "Desk's twin of Desk's gist",
        post='To work out the twin (number) of a part (number):\n  The answer is the part.\n'),
    'alias, verb': chapter(
        'Use the desk chapter as Desk.\n',
        'the copy',
        post='To fetch a part (number), giving (number):\n  The answer is the part.\n',
        pre=('In Desk, fetch 1 and let the copy be the result.\n'
        "In Desk, fetch Desk's gist and set the copy to the result.\n")),
    'alias, property': chapter('Use the desk chapter as Desk.\n', "Desk's Tin's PROP"),
    'alias, list': chapter(
        'Use the desk chapter as Desk.\n',
        "(the first of Desk's gists or else 1)",
        post='Let the gists be a list of the gist.\n'),
    'property': value('', "Tin's PROP"),
    'of property': value('', 'the PROP of Tin'),
    'through a thing': value('Let the holder be Tin.\n', "the holder's PROP"),
    'role': block('', 'the part', 'To load a part (number):\n', 'Load the gist.\n'),
    'role with': block('', 'the part', 'To load a crate by a part (number):\n', 'Load Amber by the gist.\n'),
    'role thing': block('', "the box's PROP", 'To load for a box:\n', 'Load for Tin.\n'),
    'role thing its': block('', 'its PROP', 'To load for a box:\n', 'Load for Tin.\n'),
    'loop thing': block('', "the box's PROP", 'For each box:\n'),
    'loop thing its': block('', 'its PROP', 'For each box:\n'),
    'loop item': block('', 'the part', 'For each part among the gist:\n'),
    'loop named': block('', "the pack's PROP", 'For each pack in boxes:\n'),
    'repeat': block('', '9', 'Repeat the gist times:\n'),
    'list first': value('Let the bag be a list of the gist.\n', '(the first of the bag or else 1)'),
    'list item 1': value('Let the bag be a list of the gist.\n', '(item 1 of the bag or else 1)'),
    'list add': value(
        'Let the bag be an empty list of numbers.\nAdd the gist to the bag.\n',
        '(the last of the bag or else 1)'),
    'list total': value('Let the bag be a list of the gist.\n', 'the total of the bag'),
    'list count': value(
        'Let the bag be a list of the gist.\n',
        'the number of items in (the bag where each item is 9)'),
    'group total': value('', 'the total PROP of boxes'),
    'map': value(
        'Let the chart be an empty map from text to number.\nSet the entry for "a" in the chart to the gist.\n',
        '(the entry for "a" in the chart or else 1)'),
    'record': value(
        'A note is a record with:\n  a part (number).\nLet the slip be a note whose part is the gist.\n',
        "the slip's part"),
    'worked out': value('To work out the view (number):\n  The answer is the gist.\n', 'the view'),
    'worked out of': value(
        "To work out the view (number) of a box:\n  The answer is the box's PROP.\n",
        'the view of Tin'),
    'worked property': value('The view of a box is its PROP.\n', "Tin's view"),
    'worked with': value(
        'To work out the twin (number) of a part (number):\n  The answer is the part.\n',
        'the twin of the gist'),
    'verb result': value(
        'To fetch a part (number), giving (number):\n  The answer is the part.\n'
        'Fetch the gist and let the copy be the result.\n',
        'the copy'),
    'verb result set': value(
        'To fetch, giving (number):\n  The answer is the gist.\nLet the copy be 1.\n'
        'Fetch and set the copy to the result.\n',
        'the copy'),
    'verb value': value(
        'To fetch a part (number), giving (number):\n  The answer is the part.\n'
        'Let the job be the verb fetch.\nPerform the job with the gist and let the copy be the result.\n',
        'the copy'),
    'pure value': value(
        'To work out the twin (number) of a part (number):\n  The answer is the part.\n',
        '(the result of (the worked-out value twin) with the gist)'),
    'transformed': value(
        'To work out the twin (number) of a part (number):\n  The answer is the part.\n'
        'Let the bag be a list of the gist.\n',
        '(the first of (the bag transformed by (the worked-out value twin)) or else 1)'),
    'handed verb': block(
        '',
        'the part',
        'To load a part (number):\n',
        'To run a job (verb taking (number)):\n  Perform the job with the gist.\nRun the verb load.\n'),
    'revised verb': value(
        'To fetch a part (number), giving (number):\n  This verb may be rewritten.\n'
        '  This verb changes nothing.\n  This verb produces no external effects.\n  This verb never fails.\n'
        '  By the end, the answer is the part.\n  The answer is the part.\nA revision called other for fetch:\n'
        '  The answer is the part + 0.\nInstall other.\nFetch the gist and let the copy be the result.\n',
        'the copy'),
    'renamed property': value(
        'A revision called field for box:\n  Rename PROP to girth.\nInstall field.\n',
        "Tin's girth"),
    'text': value('Let the note be "{the gist}".\n', '(the note as a number or else 1)'),
    'text direct': value('', '("{the gist}" as a number or else 1)'),
    'text length': value('', 'the length of "{the gist}"'),
    'json': value('Let the raw be the json of the gist.\n', '(the raw from json as (number) or else 1)'),
    'or else': value('Let the hole (number, if any) be nothing.\n', '(the hole or else the gist)'),
    'if value': value('', '(the gist if 1 is 1, otherwise 1)'),
    'if other': value('', '(1 if 1 is 2, otherwise the gist)'),
    'if condition': value('', '(9 if the gist is 9, otherwise 1)'),
    'in an if': block('', '9', 'If the gist is 9:\n'),
    'clamped': value('', 'the gist clamped between 0 and 10'),
    'rounded': value('', 'the gist rounded to the nearest 1'),
    'larger': value('', 'the larger of the gist and 1'),
    'answer by': value(
        'To work out the view (number) of a part (number):\n  Choose the answer by the part:\n'
        '    For 9, use 9.\n    Otherwise, use 1.\n',
        'the view of the gist'),
    'adjective': value('A box is large when its PROP is at least 5.\n', '(9 if Tin is large, otherwise 1)'),
    'while': block('Let the turn be 0.\n', '9', 'While the turn is less than the gist:\n', '  Add 9 to the turn.\n'),
    'fail reason': block(
        '',
        '(the problem as a number or else 1)',
        'Try:\n  Fail because "{the gist}".\nIf that fails:\n'),
    'together': block('', 'the gist', 'Together as one change:\n'),
    'in try': block('', 'the gist', 'Try:\n', 'If that fails:\n  Say "n".\n'),
    'map key': value(
        'Let the chart be an empty map from number to number.\nSet the entry for the gist in the chart to 9.\n',
        '(the entry for 9 in the chart or else 1)'),
    'map lookup': value(
        'Let the chart be an empty map from number to number.\nSet the entry for 9 in the chart to 9.\n',
        '(the entry for the gist in the chart or else 1)'),
    'set': value('Let the bag be a set of the gist.\n', 'the number of items in the bag'),
    'sorted': value('Let the bag be a list of the gist.\n', '(the first of (the bag in order) or else 1)'),
    'kept property': value(
        'A tag has a note (number).\nThere is a tag called Red whose note is 9.\n'
        "Keep each tag's note as the gist.\n",
        "Red's note"),
    'kept condition': value(
        'A tag has a note (number).\nA tag can be hot.\nThere is a tag called Red whose note is 9.\n'
        'Keep each tag hot when the gist is 9.\n',
        '(9 if Red is hot, otherwise 1)'),
    'reply asked about': value('Ask "Is it {the gist}?" and let the copy (number) be the reply.\n', 'the copy'),
    'example cell': block('', 'the part', 'Example "x" for each part in (a list of the gist):\n'),
    'example body': block('', 'the gist', 'Example "x":\n'),
    'reaction': block(
        'A tag has a note (number).\nThere is a tag called Red whose note is 1.\n',
        'the gist',
        "Whenever a tag's note changes:\n",
        "Set Red's note to 2.\n"),
    'reaction value': block(
        'A tag has a note (number).\nThere is a tag called Red whose note is 1.\n',
        "the tag's note",
        "Whenever a tag's note changes:\n",
        "Set Red's note to the gist.\n"),
    'meanwhile': block('', 'the gist', 'Meanwhile:\n', 'Wait for 1 second.\n'),
    'at the same time': block('', 'the gist', 'At the same time:\n'),
    'waited': value('Wait for 1 second.\n', 'the gist'),
    'new thing': value(
        'A tag has a note (number).\nThere is a tag called Red whose note is the gist.\n',
        "Red's note"),
    'new thing let': value(
        'A tag has a note (number).\nLet the slip be a new tag whose note is the gist.\n',
        "the slip's note"),
    'thing name': value(
        'A tag has a note (number).\nLet the slip be a new tag called "{the gist}" whose note is 1.\n',
        '("{the slip}" as a number or else 1)'),
    'list property': value(
        'A bin has some notes (list of numbers).\n'
        'There is a bin called Pail whose notes are a list of the gist.\n',
        "(the first of Pail's notes or else 1)"),
    'held verb': value(
        FETCH + "A desk has a job (verb taking (number), giving (number)).\nThere is a desk called Oak whose job is the verb fetch.\nPerform Oak's job with the gist and let the copy be the result.\n",
        'the copy'),
    'choice payload': value(
        'An outcome is one of:\n  good with a part (number).\n  bad.\n'
        'Let the result kind be good whose part is the gist.\nLet the copy be 1.\n'
        "Depending on the result kind:\n  For good:\n    Set the copy to the result kind's part.\n  For bad:\n"
        '    Say "n".\n',
        'the copy'),
    'choice picked': value(
        'A mood is one of calm or wild.\nLet the air be (calm if the gist is 9, otherwise wild).\n',
        '(9 if the air is calm, otherwise 1)'),
    'quantifier': block('Let the bag be a list of the gist.\n', '9', 'If at least one part in the bag is 9:\n'),
    'answer early': value(
        'To work out the view (number):\n  If the gist is 9:\n    The answer is 9.\n  The answer is 1.\n',
        'the view'),
    'repeat step': value('Let the copy be 0.\nRepeat the gist times:\n  Add 1 to the copy.\n', 'the copy'),
    'while step': value(
        'Let the copy be 0.\nWhile the copy is less than the gist:\n  Add 1 to the copy.\n',
        'the copy'),
    'set in if': value('Let the copy be 1.\nIf the gist is 9:\n  Set the copy to 9.\n', 'the copy'),
    'set by verb': value('Let the copy be 1.\nTo mark:\n  Set the copy to the gist.\nMark.\n', 'the copy'),
    'whose': value('', '(the number of boxes whose PROP is 9)'),
    'where': value('', 'the number of (boxes where its PROP is 9)'),
    'ordered': block('', '9', 'For each box in order of PROP:\n'),
    'either way': block('', 'the gist', 'Try:\n  Say "a".\nEither way:\n'),
    'step': block('', 'the gist', 'Do as a step called "one":\n'),
    'twin in text': value(TWIN + 'Let the note be "{the twin of the gist}".\n', '(the note as a number or else 1)'),
    'date': value(
        'Let the due be the gist days after the date "2026-03-01".\n',
        'the days from the date "2026-03-01" to the due'),
    'two chapters deep': chapter(
        'Use the hall chapter as Hall.\n',
        "Hall's view",
        {'hall': "Use the desk chapter as Desk.\nTo work out the view (number):\n  The answer is Desk's gist.\n"}),
    'alias text': chapter('Use the desk chapter as Desk.\n', '("{Desk\'s gist}" as a number or else 1)'),
    'alias or else': chapter(
        'Use the desk chapter as Desk.\nLet the hole (number, if any) be nothing.\n',
        "(the hole or else Desk's gist)"),
    'alias if': chapter('Use the desk chapter as Desk.\n', "(9 if Desk's gist is 9, otherwise 1)"),
    'alias record': chapter(
        'Use the desk chapter as Desk.\n',
        "Desk's slip's part",
        post='A note is a record with:\n  a part (number).\nLet the slip be a note whose part is the gist.\n'),
    'alias thing property': chapter(
        'Use the desk chapter as Desk.\n',
        "the copy's PROP",
        pre="Let the copy be Desk's Tin.\n"),
    'alias verb value': chapter(
        'Use the desk chapter as Desk.\n',
        'the copy',
        post=FETCH + 'Let the job be the verb fetch.\n',
        pre="Perform Desk's job with Desk's gist and let the copy be the result.\n"),
    'alias group': chapter('Use the desk chapter as Desk.\n', "the total PROP of Desk's boxes"),
    'alias adjective': chapter(
        'Use the desk chapter as Desk.\n',
        "(9 if Desk's Tin is large, otherwise 1)",
        post='A box is large when its PROP is at least 5.\n'),
    'alias worked property': chapter(
        'Use the desk chapter as Desk.\n',
        "Desk's Tin's view",
        post='The view of a box is its PROP.\n'),
    'alias map': chapter(
        'Use the desk chapter as Desk.\n',
        "(the entry for 9 in Desk's chart or else 1)",
        post=('Let the chart be an empty map from number to number.\nSet the entry for 9 in the chart to the gist.\n')),
    'chapter set': chapter(
        'Use the desk chapter.\n',
        'the copy',
        post='Let the copy be 1.\nTo mark:\n  Set the copy to the gist.\n',
        pre='Mark.\n'),
    'alias set': chapter(
        'Use the desk chapter as Desk.\n',
        "Desk's copy",
        post='Let the copy be 1.\nTo mark:\n  Set the copy to the gist.\n',
        pre='In Desk, mark.\n'),
    'find': block(
        'Find a chosen (whole number between 0 and 100) where:\n  chosen is at most gist.\nMaximize chosen.\n'
        'If none exists:\n  Fail because "none".\n',
        '9',
        'If chosen is more than 1:\n'),
    'find value': value(
        'Find a chosen (whole number between 0 and 100) where:\n  chosen is at most gist.\nMaximize chosen.\n'
        'If none exists:\n  Fail because "none".\n',
        'chosen'),
    'settled': block(
        'A tag has a note (number).\nThere is a tag called Red whose note is 1.\n',
        'the gist',
        'Whenever everything has settled:\n',
        "Set Red's note to 2.\n"),
    'name of a thing': value(
        'A tag has a note (number).\nLet the slip be a new tag called "{the gist}" whose note is 1.\n',
        "(the slip's name as a number or else 1)"),
    'stored adjective': value(
        'A tag has a note (number).\nA tag can be hot.\nThere is a tag called Red whose note is 1.\n'
        'If the gist is 9, now Red is hot.\n',
        '(9 if Red is hot, otherwise 1)'),
    'adjective count': value(
        'A tag has a note (number).\nA tag can be hot.\nThere is a tag called Red whose note is 1.\n'
        'If the gist is 9, now Red is hot.\n',
        'the number of hot tags'),
    'property then if': block(
        "A tag has a note (number).\nThere is a tag called Red whose note is 1.\nSet Red's note to the gist.\n",
        '9',
        "If Red's note is 9:\n"),
    'number made': value(
        'A tag has a note (number).\nIf the gist is 9:\n  There is a new tag whose note is 1.\n',
        'the number of tags'),
    'lifecycle': value(
        'A tag has a note (number).\nA tag begins as open.\nA tag may move from open to closed.\n'
        'There is a tag called Red whose note is 1.\nIf the gist is 9, now Red is closed.\n',
        '(9 if Red is closed, otherwise 1)'),
    'every': block(
        'Let the copy be 1.\nLet the turn be 0.\nEvery 1 second until the turn is 1:\n'
        '  Set the copy to the gist.\n  Set the turn to 1.\n',
        'the copy',
        'If 1 is 1:\n'),
    'race': value(
        'Let the copy be 1.\nWhichever succeeds first:\n  Set the copy to the gist.\n  Wait for 5 seconds.\n',
        'the copy'),
    'list change': value(
        'Let the bag be a list of 1.\nSet item 1 of the bag to the gist.\n',
        '(item 1 of the bag or else 1)'),
    'list removed': value(
        'Let the bag be a list of 9 and 1.\nRemove the gist from the bag.\n',
        'the number of items in the bag'),
    'contains': value('Let the bag be a list of 9 and 1.\n', '(9 if the bag contains the gist, otherwise 1)'),
    'may be nothing': value('Let the copy (number, if any) be the gist.\n', 'the copy'),
    'through two': value(
        'A tag has an owner (box).\nThere is a tag called Red whose owner is Tin.\n',
        "Red's owner's PROP"),
    'on a place': block(
        'A shelf has a note (number).\nA shelf lives on the server.\nThere is a shelf called Oak whose note is 1.\n'
        'Let the copy be 1.\nTo cross:\n  Try:\n    On the server:\n      Set the copy to the gist.\n'
        '  If that fails because of a network outage:\n    Say "off".\nCross.\n',
        'the copy',
        'If 1 is 1:\n'),
    'at a place': value(
        'A shelf has a note (number).\nA shelf lives on the server.\nThere is a shelf called Oak whose note is 1.\n'
        'To cross:\n  Try:\n    On the server:\n      Set Oak\'s note to the gist.\n'
        '  If that fails because of a network outage:\n    Say "off".\nCross.\n',
        "Oak's note"),
    'property added': value(
        'A revision called field for box:\n  Add a girth (number) starting as 1.\nInstall field.\n'
        "Set Tin's girth to the gist.\n",
        "Tin's girth"),
    'start of property added': value(
        'A revision called field for box:\n  Add a girth (number) starting as 0 when its PROP is at most 1, otherwise 9.\n'
        'Install field.\n',
        "Tin's girth"),
    'named result': value(
        'To fetch a part (number), giving a result (number):\n  Set the result to the part.\n'
        'Fetch the gist and let the copy be the result.\n',
        'the copy'),
    'giving the total': value(FETCH + 'Fetch the gist, giving the total.\n', 'the total'),
    'if, answer': value(
        'To fetch a part (number), giving (number):\n  If the part is 9, answer 9.\n  The answer is 1.\n'
        'Fetch the gist and let the copy be the result.\n',
        'the copy'),
    'promised answer': value(
        'To fetch a part (number), giving (number):\n  By the end, the answer is the part.\n  The answer is the part.\n'
        'Fetch the gist and let the copy be the result.\n',
        'the copy'),
    'choose the answer': value(
        'To work out the grade (number) of a part (number):\n  Choose the answer by the part:\n    For 9, use 9.\n'
        '    Otherwise, use 1.\n',
        '(the grade of the gist)'),
    'worked out of a thing': value(
        "To work out the area (number) of a box:\n  The answer is the box's PROP.\n", "Tin's area"),
    'queue': value(
        'Let the line (queue of numbers) be an empty queue of numbers.\nAdd the gist to the back of the line.\n'
        'Take the first of the line as the item.\n',
        'the item'),
    'with positions': block(
        'Let the bag be a list of the gist.\n', "the part's value", 'For each part in the bag with their positions:\n'),
    'position of it': value(
        'Let the bag be a list of 0, the gist and 2.\nLet the copy be 1.\nFor each part in the bag with their positions:\n'
        "  If the part's value is 9, set the copy to the part's position.\n",
        'the copy'),
    'tally': value(
        'A mood is one of glad or sad.\nLet the board be an empty tally of moods.\n'
        'Add the gist to the count of glad in the board.\n',
        '(the count of glad in the board)'),
    'only one': value('Let the bag be a list of the gist.\n', '(the only one of the bag, if any or else 1)'),
    'their, loop': block('', 'their PROP', 'For each box:\n'),
    'their, role': block('', 'their PROP', 'To load for a box:\n', 'Load for Tin.\n'),
    'when it starts': block('', 'the gist', 'When the program starts:\n'),
    'page wording': value(
        'Use the page library.\nThere is a note called Tally whose wording is "0".\nSet Tally\'s wording to "{the gist}".\n',
        "(Tally's wording as a number or else 1)"),
    'page level': value(
        'Use the page library.\nThere is a gauge called Bar whose level is the gist.\n', "Bar's level"),
    'page hidden': value(
        'Use the page library.\nThere is a note called Tally whose wording is "0".\nIf the gist is 9, now Tally is hidden.\n',
        '(9 if Tally is hidden, otherwise 1)'),
    'page row': value(
        'Use the page library.\nThere is a table called Grid.\nThere is a row called First whose table is Grid.\n'
        'Add "{the gist}" to First\'s words.\n',
        '((the first of First\'s words or else "1") as a number or else 1)'),
}
DEPENDS_ONLY = ("alias, property", "property", "of property", "worked out of")
NO_FAIR_CONTROL = {
    'imagined dep': (
        'transformed', 'revised verb', 'json', 'settled', 'property added',
    ),
    'opinion dep': (
        'transformed', 'revised verb', 'json', 'settled', 'property added',
    ),
    'private': (
        'reply asked about',
    ),
    'unverified': (
        'on a place', 'at a place',
        'alias, worked out', 'alias, worked out with', 'alias, verb', 'role', 'role with', 'worked out',
        'worked with', 'verb result', 'verb result set', 'verb value', 'handed verb', 'revised verb',
        'kept property', 'reply asked about', 'reaction', 'reaction value', 'meanwhile', 'new thing',
        'new thing let', 'list property', 'held verb', 'set by verb', 'twin in text', 'two chapters deep',
        'alias verb value', 'chapter set', 'alias set', 'settled',
        'property added', 'named result', 'giving the total', 'promised answer', 'page wording', 'page level', 'page row',
    ),
    'undecided': (
        'transformed', 'revised verb', 'renamed property', 'json', 'together', 'meanwhile', 'where', 'step',
        'settled', 'property added', 'start of property added',
    ),
    'never depend': (
        'transformed', 'revised verb', 'renamed property', 'json', 'where', 'settled',
        'property added', 'start of property added',
    ),
}
INNER = {
    'bare': ('', '', 'SOURCE'),
    'let': ('', 'Let the copy be SOURCE.', 'the copy'),
    'let twice': ('', 'Let the copy be SOURCE.\nLet the other be the copy.', 'the other'),
    'holder': ('', 'Let the holder be the box.', "the holder's PROP"),
    'of': ('', '', 'the PROP of the box'),
    'twin': (TWIN, '', 'the twin of SOURCE'),
    'view': ("To work out the view (number) of a box:\n  The answer is the box's PROP.\n", '', 'the view of the box'),
    'property': ('The view of a box is its PROP.\n', '', "the box's view"),
    'fetch': (FETCH, 'Fetch SOURCE and let the copy be the result.', 'the copy'),
    'verb value': (
        FETCH,
        'Let the job be the verb fetch.\nPerform the job with SOURCE and let the copy be the result.',
        'the copy'),
    'pure': (TWIN, '', '(the result of (the worked-out value twin) with SOURCE)'),
    'list': ('', 'Let the bag be a list of SOURCE.', '(the first of the bag or else 1)'),
    'map': (
        '',
        'Let the chart be an empty map from text to number.\nSet the entry for "a" in the chart to SOURCE.',
        '(the entry for "a" in the chart or else 1)'),
    'text': ('', 'Let the note be "{SOURCE}".', '(the note as a number or else 1)'),
    'if': ('', '', '(9 if SOURCE is 9, otherwise 1)'),
    'if set': ('', 'Let the copy be 1.\nIf SOURCE is 9, set the copy to 9.', 'the copy'),
    'adjective': ('A box is large when its PROP is at least 5.\n', '', '(9 if the box is large, otherwise 1)'),
    'or else': ('', 'Let the hole (number, if any) be nothing.', '(the hole or else SOURCE)'),
    'problem': (
        '',
        'Let the copy be 1.\nTry:\n  Fail because "{SOURCE}".\nIf that fails:\n  Set the copy to (the problem as a number or else 1).',
        'the copy'),
    'global': ('Let the shelf be 1.\n', 'Set the shelf to SOURCE.', 'the shelf'),
    'role': (
        "To put a part (number) on a crate:\n  Set the crate's weight to the part.\n",
        'Put SOURCE on the crate.',
        "the crate's weight"),
    'record': (
        'A note is a record with:\n  a part (number).\n',
        'Let the slip be a note whose part is SOURCE.',
        "the slip's part"),
}


class EveryWay(unittest.TestCase):
    """However a marked value is reached, it is refused where the mark forbids it, and the same program with a plain
    value runs. A cell without a fair control, whose plain program is refused too, is named in NO_FAIR_CONTROL."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def program(self, way, mark, marked):
        harmful, plain, rule, sink, _ = MARKS[mark]
        files, program = WAYS[way](lambda said: sink.replace("VALUE", said))
        box = "a Desk's box" if way.startswith("alias") and way != "alias of alias" else "the box"

        def filled(text):
            for name, meant in (("CRATE", CRATE), ("BOXES", BOX + (harmful if marked else plain)), ("RULE", rule),
                                ("BOX's", box + "'s"), ("PROP", "size" if marked else "bulk"),
                                ("PRIVATE", "private " if mark == "private" else "")):
                text = text.replace(name, meant)
            return text
        for name, text in files.items():
            (self.folder / f"{name}.english").write_text(filled(text), encoding="utf-8")
        return filled(program)

    def compiled(self, way, mark, marked):
        return compile_source(self.program(way, mark, marked), folder=str(self.folder))

    def check(self, mark):
        for way in WAYS:
            if mark in A_VARIABLE and "PROP" in "".join(map(str, WAYS[way](str))):
                continue
            if way in NO_FAIR_CONTROL.get(mark, ()) or mark == "depends only" and way not in DEPENDS_ONLY:
                continue
            with self.subTest(way):
                with self.assertRaises(EnglishError) as caught:
                    self.compiled(way, mark, True)
                self.assertRegex(caught.exception.message, MARKS[mark][-1])
                self.compiled(way, mark, False).run([].append, simulated=True, seed=1, ask=lambda question: "9")

    def test_changing_only(self):
        self.check_inside_a_verb("Changing only the box's size may never change the crate's weight.",
                                 "[Cc]hanging only", ())

    def test_depends_only_inside_a_verb(self):
        self.check_inside_a_verb("The crate's weight depends only on the crate's mass and the box's bulk.",
                                 "depends only on", ("view", "property", "adjective", "global", "role"))

    def check_inside_a_verb(self, promise, says, without_a_fair_control):
        for way, (before, inside, said) in INNER.items():
            for prop in ("size", "bulk")[:1 if way in without_a_fair_control else 2]:
                body = (inside + "\n" if inside else "") + f"Set the crate's weight to {said}."
                program = (CRATE + BOX.replace("PRIVATE", "") + before + "To weigh a crate for a box:\n"
                           + indented(promise + "\n" + body) + "Weigh Amber for Tin.\n")
                program = program.replace("SOURCE", "the box's PROP").replace("PROP", prop)
                with self.subTest(way, prop=prop):
                    if prop == "size":
                        with self.assertRaisesRegex(EnglishError, says):
                            compile_source(program)
                    else:
                        compile_source(program).run([].append)


for each in MARKS:
    setattr(EveryWay, "test_" + re.sub(r"\W+", "_", each), lambda self, mark=each: self.check(mark))


THINGS = """A crate has a weight (number) and a mass (number).
There is a crate called Amber whose weight is 1 and whose mass is 2.
A box has a size (number) and a bulk (number).
There is a box called Tin whose size is 9 and whose bulk is 9.
"""
NEVER = "A crate's weight may never depend on the box's size.\n"
READ = "Set Amber's weight to (the problem as a number or else 1)."


class TheProblem(unittest.TestCase):
    """What a failure's text was made from is known of "the problem"."""

    def refused(self, source, says):
        with self.assertRaisesRegex(EnglishError, says):
            compile_source(source)

    def runs(self, source, *expected):
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, list(expected))

    def test_its_text_is_followed(self):
        for shape in ('Try:\n  Fail because "{{{0}}}".\nIf that fails:\n  {1}\n',
                      'Try:\n  Try:\n    Fail because "{{{0}}}".\n  If that fails:\n    Fail again.\n'
                      'If that fails:\n  {1}\n',
                      'Try:\n  Try:\n    Fail because "{{{0}}}".\n  If that fails because of a timeout:\n    Say "late".\n'
                      'If that fails:\n  {1}\n',
                      'Try:\n  Try:\n    Fail because "{{{0}}}".\n  If that fails:\n    Fail because the problem.\n'
                      'If that fails:\n  {1}\n'):
            with self.subTest(shape):
                self.refused(THINGS + NEVER + shape.format("Tin's size", READ), "may never depend on")
                self.runs(THINGS + NEVER + shape.format("Tin's bulk", READ) + "Say Amber's weight.\n", "9")

    def test_an_unrelated_failure_inside_is_not_the_problem(self):
        self.runs(THINGS + NEVER + 'Try:\n  Try:\n    Fail because "{Tin\'s size}".\n  If that fails:\n    Say "x".\n'
                  '  Fail because "7".\nIf that fails:\n  ' + READ + "\nSay Amber's weight.\n", "x", "7")

    def test_a_report_in_it_is_no_evidence(self):
        crate = ("A crate has a verified heft (verified evidence of text, if any).\nThere is a crate called Amber.\n"
                 'Ask "Size?" and let the claim (self-reported evidence of text) be the reply.\n')
        self.refused(crate + 'Try:\n  Fail because "{the claim}".\nIf that fails:\n'
                     "  Establish Amber's verified heft using the problem.\n", "self-reported evidence")

    def test_a_list_of_reports_can_be_made(self):
        out = []
        compile_source('Ask "Size?" and let the claim (self-reported evidence of number) be the reply.\n'
                       "Let the bag be a list of the claim.\nSay the number of items in the bag.\n"
                       ).run(out.append, ask=lambda question: "9")
        self.assertEqual(out, ["1"])



class StoredForAKind(unittest.TestCase):
    """An opinion or a report that is stored as an adjective or a name is still one."""

    TAGS = ("A crate has a weight (number) and a verified heft (verified evidence of text, if any).\n"
            "There is a crate called Amber whose weight is 1.\nA tag has a note (number).\nA tag can be hot.\n"
            "A tag can be cold.\nA badge is a kind of tag.\nThere is a tag called Red whose note is 9.\n"
            "There is a badge called Bel whose note is 9.\n")
    JUDGE = ('Judge "Is it heavy?" about "stone" and let the hunch (percent) be the chance.\n' + TAGS
             + "No model's opinion alone may establish a crate's weight.\n")
    READ = "Set Amber's weight to (9 if Red is hot, otherwise 1).\n"

    def refused(self, source, says):
        with self.assertRaisesRegex(EnglishError, says):
            compile_source(source)

    def test_an_opinion(self):
        now = "If the hunch is more than 50%, now Red is hot.\n"
        heat = "To heat a tag by a chance (percent):\n  If the chance is more than 50%, now the tag is hot.\n"
        grow = "Whenever a tag becomes hot:\n  Set Amber's weight to 9.\n"
        keep = "Keep each tag hot when the hunch is more than 50%.\n"
        for program in (now + self.READ, keep + self.READ, now + "Set Amber's weight to the number of hot tags.\n",
                        now + "Set Amber's weight to (9 if Bel is hot, otherwise 1).\n",
                        now + "A tag is big when it is hot.\nSet Amber's weight to (9 if Red is big, otherwise 1).\n",
                        "If the hunch is more than 50%:\n  There is a new hot tag whose note is 1.\n" + self.READ,
                        heat + "Heat Red by the hunch.\n" + self.READ, grow + now, grow + keep):
            with self.subTest(program):
                self.refused(self.JUDGE + program, "opinion")
        for program in (now.replace("hot", "cold") + self.READ, heat + "Heat Red by 60%.\n" + self.READ,
                        "Keep each tag hot when 1 is 1.\n" + self.READ):
            with self.subTest(program):
                compile_source(self.JUDGE + program)

    def test_a_report(self):
        ask = 'Ask "Name?" and let the claim (self-reported evidence of text) be the reply.\n' + self.TAGS
        new = "Let the slip be a new tag called {} whose note is 1.\n"
        named = 'If the slip\'s name is "x":\n  Establish Amber\'s verified heft using "x".\n'
        hot = 'If Red is hot:\n  Establish Amber\'s verified heft using "x".\n'
        for program in ('If the claim is "x", now Red is hot.\n' + hot, new.format("the claim") + named,
                        new.format("the claim") + 'Establish Amber\'s verified heft using "{the slip}".\n',
                        new.format("the claim") + 'Let the found be the tag called "x".\n'
                        'If the found is not nothing:\n  Establish Amber\'s verified heft using "x".\n'):
            with self.subTest(program):
                self.refused(ask + program, "self-report")
        compile_source(ask + "Now Red is hot.\n" + hot)
        compile_source(ask + new.format('"x"') + named)


if __name__ == "__main__":
    unittest.main()
