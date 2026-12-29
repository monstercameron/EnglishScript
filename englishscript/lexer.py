"""Turns source text into sentences.

EnglishScript is line-based: one sentence per line, ending in a period (or a
colon when the sentence opens an indented block). This module splits each
sentence into tokens and nests the lines by indentation. It knows nothing about
what the words mean.
"""
from __future__ import annotations

import re
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from fractions import Fraction


# ------------------------------------------------------------- teacher's marks
#
# Every problem is marked the way a teacher marks a paper: the words are
# underlined, what is wrong is said in the pupil's terms, the correction is
# written in where it is certain, and the rule is given with the section of
# docs/SYNTAX.md that teaches it. A problem names its rule by a key of RULES.

CATEGORIES = {
    # category -> the heading word of a mark, and how the tally counts it
    "spelling": ("Spelling", "of spelling"),
    "punctuation": ("Punctuation", "of punctuation"),
    "capitals": ("Capital letters", "of capital letters"),
    "grammar": ("Grammar", "of grammar"),
    "vocabulary": ("Vocabulary", "of vocabulary"),
    "meaning": ("Meaning", "of meaning"),
    "kinds": ("Kinds of value", "of kinds of value"),
    "layout": ("Layout", "of layout"),
    "borrowed": ("From another language", "from another language"),
    "style": ("Style", "of style"),
    "promises": ("Promises", "of promises"),
    "privacy": ("Privacy", "of privacy"),
    "authority": ("Authority", "of authority"),
    "evidence": ("Evidence", "of evidence"),
    "accessibility": ("Accessibility", "of accessibility"),
    "policy": ("Policy", "of policy"),
    "running": ("While running", "while running"),
}

RULES = {
    # key: (category, the rule to remember, the section of docs/SYNTAX.md)
    # Punctuation
    "period": ("punctuation", "A sentence ends with a period.", "1"),
    "colon": ("punctuation", "A sentence that opens a block ends with a colon, and its block is indented under it.", "1"),
    "no_colon": ("punctuation", "Only a sentence that opens a block ends with a colon: If, Otherwise, For each, "
                                "Repeat, While, Try, To and Whenever.", "1"),
    "quotes": ("punctuation", "Text goes between double quotes.", "2"),
    "fill_in": ("punctuation", "A fill-in goes between braces inside the quotes, and holds one value.", "2"),
    "brackets": ("punctuation", "Every opening bracket has a closing one.", "5.3"),
    "number_form": ("punctuation", "A comma in a number marks thousands: it is followed by exactly three digits, "
                                   "and the number does not start with 0 and a comma.", "2"),
    "marks": ("punctuation", "A sentence is made of words, numbers, quoted text and the marks . , : ( ) + - * / $ %.", "1"),
    "question": ("punctuation", "A program gives instructions; it does not ask questions.", "6"),
    "list_commas": ("punctuation", 'Items in a list are separated by commas, with "and" before the last.', "4.1"),
    # Capital letters
    "capital": ("capitals", "A sentence starts with a capital letter.", "1"),
    # Layout
    "one_line": ("layout", "Each sentence goes on a line of its own.", "1"),
    "empty": ("layout", "A line holds one whole sentence.", "1"),
    "indent": ("layout", "Sentences in the same block line up, and a block is indented further than the "
                         "sentence that opens it.", "1"),
    "tabs": ("layout", "Indent with spaces, not tabs.", "1"),
    "stray_indent": ("layout", "Only a sentence that ends with a colon has sentences indented under it.", "1"),
    "empty_block": ("layout", "A sentence that ends with a colon has at least one sentence indented under it.", "1"),
    "top_level": ("layout", "Definitions are written at the top level, never inside a block.", "4"),
    "otherwise": ("layout", '"Otherwise" comes straight after an "If" block, at the same indent as the "If".', "8.1"),
    "try": ("layout", 'A "Try:" block is followed straight away by an "If that fails:" block, at the same indent.', "8.5"),
    "shares_first": ("layout", '"This chapter shares ..." is the first sentence of its file.', "9.6"),
    "chosen": ("layout", "A sentence that settles a choice on purpose may not contradict a rule.", "8.7"),
    "undecided": ("layout", 'An undecided question is asked by its own words, as the whole condition of an "If".', "8.7"),
    "held": ("layout", "While a question is open, a sentence that needs its answer waits, and is done again once "
                       "it is decided.", "8.7"),
    # Vocabulary
    "unknown": ("vocabulary", "A name is introduced by an earlier sentence before it is used.", "3"),
    "unknown_kind": ("vocabulary", 'A kind is described with "A ... has ..." before it is used.', "4.1"),
    "unknown_property": ("vocabulary", "A thing has only the properties its kind was described with, and those "
                                       "worked out for it.", "5.2"),
    "unknown_adjective": ("vocabulary", "An adjective is defined for a kind before it is used.", "4.3"),
    "unknown_verb": ("vocabulary", 'A verb is taught with "To ...:" before it is used.', "9.1"),
    "unknown_variable": ("vocabulary", 'A variable is made with "Let" before it is used.', "7.1"),
    "reserved": ("vocabulary", "A new name cannot use a word that EnglishScript already uses.", "3"),
    "names": ("vocabulary", "A name is made of words: letters, digits and underscores, starting with a letter.", "3"),
    "namespaces": ("vocabulary", "A word that is an adjective is not also the name of a kind, a thing, a variable, a "
                                 "role or a loop's thing, and no name begins with one.", "3"),
    "kind_variable": ("meaning", "Inside a block, a variable or role may have a kind's name only when it holds a "
                                 'thing of that kind, so that "the dragon" means a dragon either way.', "5.1"),
    "kind_names":("vocabulary", "Every kind has its own name and its own plural, shared with no other kind.", "4.1"),
    "taken":("vocabulary", "A name has one meaning: it cannot be given a second one while the first is in view.", "3"),
    "described_once": ("vocabulary", 'A kind is described once with "has"; more properties are added with '
                                     '"also has".', "4.1"),
    "more_properties": ("vocabulary", 'A kind is given more properties ("also has") and starting values ("starts '
                                      'with") in the file that describes it, before any thing of the kind is '
                                      'made, and its properties are all described before its starting values.',
                        "4.1"),
    "types": ("vocabulary", "A type is number, money, text, percent, yes or no, a list, or a kind already "
                            "described.", "2"),
    "library": ("vocabulary", 'A library is used with "Use the <name> library.", and its name is one word of '
                              "letters.", "9.4"),
    "chapter": ("vocabulary", 'A chapter is used with "Use the <name> chapter." or "Use the <name> chapter of the '
                              '<book> book.", and its name is made of plain words.', "9.6"),
    "shared": ("vocabulary", "A file can say only its own names and those shared by the chapters and libraries "
                             "it uses.", "9.6"),
    "share_list": ("vocabulary", "A chapter lists only names it defines at its top level, each with one meaning.", "9.6"),
    "library_fault": ("vocabulary", "A library's own sentences have to be readable, like a program's.", "9.4"),
    # Grammar
    "verb_first": ("grammar", "A sentence begins with its verb, or is a definition.", "11"),
    "sentence_form": ("grammar", "Each kind of sentence has a fixed form, word for word.", "11"),
    "article": ("grammar", 'A noun takes an article: "a dragon", "an age", "the dragon".', "4.2"),
    "a_an": ("grammar", 'Write "an" before a vowel sound and "a" before any other sound.', "4.1"),
    "is_are": ("grammar", 'Write "is" after one thing and "are" after several.', "6"),
    "comparison": ("grammar", 'A comparison is written "is", "is not", "is more than", "is less than", '
                              '"is at least" or "is at most".', "6"),
    "contraction": ("grammar", 'A contraction is written out in full, such as "is not" for "isn\'t".', "6"),
    "linking_word": ("grammar", 'Each verb has its own linking word: "Add ... to", "Subtract ... from", '
                                '"Multiply ... by", "Divide ... by", "Set ... to".', "7.2"),
    "verb_roles": ("grammar", "A verb is used with the roles it was taught, each after its own linking word.", "9.2"),
    "number_agreement": ("grammar", 'A group of things is written in the plural, such as "dragons"; '
                                    '"For each" takes the singular.', "5.5"),
    "value_needed": ("grammar", "A value is a number, money, a percentage, quoted text, a name, or a phrase "
                                "made from them.", "5"),
    "definition_form": ("grammar", 'A definition starts with its kind: "A dragon has ...", "A dragon is ... when ...", '
                                   '"A dragon can be ..." or "A dragon\'s ... is never ...".', "4"),
    "plural_form": ("grammar", 'A plural that is not formed by rule is stated in brackets after the kind\'s name, '
                               'where the kind is described: "A person (plural people) has ..."', "4.1"),
    "kind_form":("grammar", 'A kind is described as "A <kind> has a <property> (<type>) and a <property> '
                             '(<type>)."', "4.1"),
    "some_plural": ("grammar", '"some" is the article of a property with a plural name, a list or an amount: "some '
                               'moves (list of text)", "some loot (number)"; another property takes "a" or "an".', "4.1"),
    "starts_form": ("grammar", 'Starting values are given as "A <kind> starts with a <property> of <value> and a '
                               '<property> of <value>.", each value written out, once.', "4.2"),
    "thing_form": ("grammar", 'A thing is made as "There is a <kind> called <Name> whose <property> is '
                              '<value>."', "4.2"),
    "adjective_form": ("grammar", 'An adjective is defined as "A <kind> is <adjective> when <condition>." or '
                                  '"A <kind> can be <adjective>."', "4.3"),
    "property_form": ("grammar", 'A worked-out property is defined as "The <property> of a <kind> is <value>."', "4.4"),
    "rule_form": ("grammar", 'A rule is written "A <kind>\'s <property> is never ..." or "... is always ...".', "4.5"),
    "history_rule": ("grammar", 'A rule about history is written "A <kind>\'s <property> may never decrease.", "Once a '
                                '<kind> is <adjective>, it may never become <adjective>." or "A <kind> may never '
                                'become <adjective> before it is <adjective>."', "4.5"),
    "relation": ("grammar", 'A relation is described as "A <kind> (<name>) <words> a <kind> (<name>) when '
                            '<condition>.", or with each way it can hold on its own line after "when:".', "4.3"),
    "let_form": ("grammar", 'A variable is made as "Let <name> be <value>."', "7.1"),
    "ask_form": ("grammar", 'A question is asked as "Ask <text> and let <name> (<type>) be the reply."', "7.6"),
    "file_form": ("grammar", 'Text is written to a file as "Write <text> to the file <name>."', "7.7"),
    "loop_form": ("grammar", 'A loop is written "For each <kind>:", "Repeat <number> times:" or '
                             '"While <condition>:".', "8.2"),
    "leaving_form": ("grammar", 'A block is left with "Stop.", "Stop repeating.", "Skip this round.", '
                                '"Skip this <thing>." or "End the program."', "8.4"),
    "fail_form": ("grammar", 'A problem of the program\'s own is raised with "Fail because <text>."', "8.5"),
    "verb_form": ("grammar", 'A verb is taught as "To <verb> a <kind> <linking word> a <kind>:", with a '
                             "linking word before each role after the first.", "9.1"),
    "workout_form": ("grammar", 'A worked-out value is taught as "To work out the <name> (<type>) of a <kind>:".', "9.3"),
    "reaction_form": ("grammar", 'A reaction is written "Whenever a <kind> becomes <adjective>:" or '
                                 '"Whenever <Name> becomes <adjective>:".', "9.5"),
    "use_form": ("grammar", 'A library or chapter is used with "Use the <name> library.", "Use the <name> '
                            'chapter." or "Use the <name> chapter of the <book> book."', "9.6"),
    "shares_form": ("grammar", 'A chapter lists what it shares as "This chapter shares only <name> and <name>." '
                               'or "This chapter shares nothing."', "9.6"),
    "has_form": ("grammar", 'A missing property is tested with "<thing> has a <property>" or "<thing> has no '
                            '<property>".', "2"),
    "new_thing": ("grammar", 'A new thing is made with "There is a new ..." or as the whole value of "Let".', "7.5"),
    # Meaning
    "value_order": ("meaning", 'A phrase that could be grouped two ways is written with brackets: "or else", '
                               '"whether" and a group\'s "whose" do not stand beside + - * / or "and" and "or" '
                               "without them.", "5.3"),
    "pronoun":("meaning", "A pronoun (it, its, they, them, their) points at the one thing in view, so there has "
                           "to be exactly one.", "5.1"),
    "the_noun": ("meaning", '"The" with a kind points at the one such thing in view, so there has to be exactly '
                            "one.", "5.1"),
    "and_or": ("meaning", '"And" and "or" are not mixed without brackets, and a "not" before "and" or "or" '
                          "needs brackets to say how much it turns round.", "6"),
    "of_link": ("meaning", '"Of" between two kinds needs exactly one property that links them.', "5.5"),
    "maybe_nothing": ("meaning", "A value that may be nothing is checked before it is used.", "2"),
    "nothing_checks": ("meaning", "Only a value that may be nothing needs checking for nothing.", "2"),
    "one_loop": ("meaning", '"Stop repeating" and "Skip" need exactly one loop around them to leave.', "8.4"),
    "place": ("meaning", "Some sentences belong inside a particular block, and mean nothing anywhere else.", "8.4"),
    "undo_step": ("meaning", 'A step holds only what "Undo" can put back, or what a "To compensate for" sentence '
                             'answers.', "8.6"),
    "answer_place": ("meaning", '"The answer is ..." is said only inside a "To work out ...:" block.', "9.3"),
    "answer_paths": ("meaning", 'Every way through a "To work out" block ends with "The answer is ...".', "9.3"),
    "working_out": ("meaning", "Working something out only works it out: it does not say, make, change or "
                               "remove anything.", "9.3"),
    "changeable": ("meaning", 'Only a variable or a stored property can be changed, and not one made with "always".', "7.2"),
    "rule_reads": ("meaning", "A rule is checked when its thing's stored properties change, so it may depend only on "
                              'what cannot change behind its back: values written out, variables made with "always", '
                              "and the thing's own stored properties.", "4.5"),
    "ambiguous_name":("meaning", "Every name in view has one meaning, so that each phrase reads one way.", "3"),
    # Kinds of value
    "arith": ("kinds", "Arithmetic needs values that go together: money with money, and plain numbers with plain "
                       "numbers or money.", "5.3"),
    "compare_kinds": ("kinds", "Only values of the same kind can be compared, and only numbers, money, "
                               "percentages, times, dates and measures can be more or less than each other.", "6"),
    "fit": ("kinds", "A property, variable, role or answer holds only the kind of value it was described with.", "2"),
    "text_only": ("kinds", "Text is worked on only as text: a number or money is not text.", "5.6"),
    "list": ("kinds", "A list holds values of one kind, numbered from 1. It is written out only as the whole value "
                      'of "Let", "Set", "For each ... in", a "whose" part or "The answer is", and cannot yet be said or '
                      "compared.", "2"),
    "percent": ("kinds", "A percentage is taken of a number or of money.", "5.4"),
    "props_of": ("kinds", "Only a thing has properties and adjectives.", "5.2"),
    "yes_no_property": ("kinds", "A yes-or-no fact about a thing is an adjective, not a property.", "4.3"),
    # From another language
    "say": ("borrowed", 'Things are shown with "Say".', "7.3"),
    "else": ("borrowed", '"Otherwise" and "Otherwise if" follow an "If" block.', "8.1"),
    "then": ("borrowed", 'A condition ends with a colon, not with "then".', "8.1"),
    "return": ("borrowed", 'A worked-out value gives its answer with "The answer is ...".', "9.3"),
    "remove": ("borrowed", 'A thing is taken out of the world with "Remove".', "7.5"),
    "make": ("borrowed", 'A thing is made with "There is a new ...".', "7.5"),
    "define": ("borrowed", 'A verb is taught with "To ...:" and a value worked out with "To work out ...:".', "9.1"),
    "variable": ("borrowed", 'A variable is made with "Let", and needs no type word.', "7.1"),
    "set": ("borrowed", 'A variable is changed with "Set ... to ...".', "7.1"),
    "increase": ("borrowed", 'Numbers and money are changed with "Add ... to" and "Subtract ... from".', "7.2"),
    "ask": ("borrowed", 'The person at the keyboard is asked with "Ask ... and let ... be the reply."', "7.6"),
    "use": ("borrowed", 'A library is used with "Use the <name> library."', "9.4"),
    "loop": ("borrowed", 'Loops are written "For each ...:", "Repeat ... times:" and "While ...:".', "8.3"),
    "block_end": ("borrowed", "A block ends where its indentation ends.", "1"),
    "leave": ("borrowed", 'A loop is left with "Stop repeating.", a round skipped with "Skip this round.", and '
                          'the program ended with "End the program."', "8.4"),
    "symbols": ("borrowed", 'Conditions are tested with "is" and joined with the words "and", "or" and "not".', "6"),
    "call": ("borrowed", "A verb is used as a sentence, and a worked-out value as a phrase.", "9.2"),
    "values": ("borrowed", 'The yes-or-no values are "yes" and "no", and a missing value is "nothing".', "2"),
    "semicolon": ("borrowed", "Each sentence goes on a line of its own.", "1"),
    # Style (warnings)
    "unused": ("style", "Whatever a program makes, it uses; what it never uses can be taken out.", "3"),
    "endless_kind": ("style", "A kind whose required property is a thing of its own kind can never be made: give "
                              'that property "if any".', "2"),
    "unreachable": ("style", "A sentence straight after one that always leaves its block is never carried out.", "8.4"),
    # While running
    "rule_broken": ("running", 'A change that would break a "never" or "always" rule is refused, and the program '
                               'stops unless a "Try" catches it.', "4.5"),
    "example": ("running", 'A "For example" or "Expect" sentence has to hold when it is reached.', "7.4"),
    "example_block": ("grammar", 'Inside an Example, "The model replies:", "The judge replies:" and "The person '
                                 'replies:" list one reply on each line, and "Report" puts a figure in the test '
                                 'report.', "7.4"),
    "expected_failure": ("grammar", '"Expect that to fail." stands in an Example, straight after the sentence that '
                                    'should fail.', "7.4"),
    "expected_words": ("grammar", '"What is said" is what an Example has said since its first sentence, one line for '
                                  'each time something is said.', "7.4"),
    "case_file": ("running", "A file of cases is a JSON list of rows, and each row gives every value the example asks "
                             "for, written as a value of its kind.", "7.4"),
    "zero": ("running", "Nothing can be divided by zero.", "5.3"),
    "choices_form": ("grammar", 'A set of choices is written "A mood is one of sleepy, grumpy or content.": the '
                                'choices separated by commas, with "or" before the last.', "4.6"),
    "choice": ("kinds", "A value of a set of choices is one of the choices listed where the set is described.",
               "4.6"),
    "shared_choice": ("meaning", "A choice that several sets have is read as one of the set that its other side "
                                 "says: a value it is compared with, the property or variable it is put in, or the "
                                 "role it fills.", "4.6"),
    "fact_column": ("grammar", 'A fact table column that holds choices names its set in brackets in the heading, as '
                               'in "effect (effect)".', "4.7"),
    "keyed_table": ("grammar", 'A fact table looked up by several keys is headed "The <table> give a <column> '
                               '(<type>) for a <key> (<type>) <linking word> a <key> (<type>):", and its rows and '
                               "lookups write the keys with the same linking words, in the same order.", "4.7"),
    "must_succeed": ("grammar", '"or else fail because <text>" ends the whole value of "Let" or "Set", after a value '
                                "that may be nothing.", "2"),
    "adjective_roles": ("grammar", "An adjective that takes roles is followed by them, each after its linking word, "
                                   "in the order of its definition; it is worked out each time, so it can't be "
                                   "stored, watched or put in front of a kind.", "4.3"),
    "next_choice": ("grammar", '"the next choice after <value>" and "the choice before <value>" step through the '
                               "value's set of choices, and are nothing at its ends.", "4.6"),
    "between": ("grammar", '"<value> is between <low> and <high>" counts both ends.', "6"),
    "pattern_form": ("grammar", 'A pattern is described as "A <name> looks like <piece>, <piece> and <piece>.", '
                                "each piece a quoted text, a piece of one character, a counted piece, \"perhaps\", "
                                '"one of", "any text", "the start", "the end" or another pattern; "called the <name>" '
                                "names the text a piece matched.", "5.8"),
    "pattern_use": ("grammar", 'A pattern is used as "<text> matches a <pattern>", "contains a <pattern>", "the '
                               '<pattern> in <text>", "the <patterns> in <text>" or "<text> with each <pattern> '
                               'replaced by <text>".', "5.8"),
    "verb_words": ("grammar", 'A verb is every word after "To" up to the first "a", "an", linking word or colon, '
                              'and may go on with "the" and plain words that name what it does.', "9.1"),
    "case_form": ("grammar", 'A case of "Depending on" or "Choose the answer by" writes one value for each subject, '
                             'joined by "and", and may end with ", when <condition>".', "8.1"),
    "blank_line": ("grammar", '"Say a blank line." is a whole sentence, and says an empty line.', "7.3"),
    "rounded_whole": ("grammar", 'A number is rounded to a whole number with "rounded", "rounded up" or "rounded '
                                 'down"; money and percentages say their step with "to the nearest".', "5.3"),
    "problem_kind": ("vocabulary", "A problem is a broken rule, a division by zero, a missing file, a refused "
                                   "removal, a removed thing, a bad count, a missing item, a missing entry, a bad number, a bad "
                                   "reply, no model, a library problem, a timeout, an interruption, no web, a "
                                   "missing page, a refused request, a failed request or a failure, or a "
                                   "kind of problem the program "
                                   'names with "<kind> is a kind of problem."', "8.5"),
    "problem_kind_form": ("grammar", 'A program names a kind of problem at the top level, as "A missing move is a '
                                     'kind of problem.", and raises one with "Fail because of a missing move, saying '
                                     '<text>."', "8.5"),
    "these_lines": ("grammar", 'A text of several lines is written "these lines:", with one quoted text on each '
                               "indented line, as the whole value of Let, Set, The answer is or use.", "5.6"),
    "model_form": ("grammar", 'A model is asked as "Ask the model <text> [about <value>] and let <name> (<type>) be '
                              'the reply."', "7.8"),
    "judge_form": ("grammar", 'A judgement is asked for as "Judge <text> about <value> and let <name> (percent) be '
                              'the chance.", "... and let <name> (<set of choices>) be the verdict." or "... be '
                              'the grade."', "7.8"),
    "meaning_form": ("grammar", 'A choice is given a meaning for the judge as "For a <set of choices>, <choice> '
                                'means <text>.", once.', "7.8"),
    "bad_reply": ("running", "A model's reply is read as the type that was asked for, and a judgement has to give "
                             "a chance from 0 to 1 for what was asked.", "7.8"),
    "no_model": ("running", "A program can ask a model only when one is listening.", "7.8"),
    "model_fault": ("running", "A fault in the listener connected as the model is the listener's, not the "
                               "program's.", "7.8"),
    "keep_rounds": ("running", "Kept values are kept in step at the end of each turn, and must settle within ten "
                               "rounds.", "9.5"),
    "kept": ("meaning", 'A value made with "Keep" is kept in step by its own sentence, is not changed in any '
                        "other way, and is worked out again when the turn ends.", "9.5"),
    "keep_form": ("grammar", "A value is kept with \"Keep each <kind>'s <property> as ...\", \"Keep <thing>'s "
                             "<property> as ...\" or \"Keep each <kind> <adjective> when ...\".", "9.5"),
    "verb_shapes": ("vocabulary", "A verb may have several shapes only if they differ in their linking words: which "
                                  "verb a sentence uses never depends on its values.", "9.1"),
    "count": ("running", "A count of times or of letters is a whole number, and not negative.", "8.3"),
    "rounding": ("running", "A value is rounded to a step of more than nothing; a negative number has no square "
                            "root, and is raised only to a whole power.", "5.3"),
    "file": ("running", "A file that is read has to be there, and a file that is written has to be writable.", "7.7"),
    "missing_item": ("running", "An item can be changed only where there is one: the items of a list are numbered "
                                "from 1 to the number of items.", "2"),
    "missing_entry": ("running", "An entry in a map can be updated in place only when that key is already present; "
                                 'insert a new entry with "Set the entry for ... in ... to ...".', "16"),
    "removed": ("running", "A removed thing cannot be used, and a thing cannot be removed while a property that "
                           'is not "if any" points at it.', "7.5"),
    "fail": ("running", '"Fail because" stops the program, unless a "Try" around it catches the problem.', "8.5"),
    "loop_limit": ("running", 'A "While" loop has to end: I stop one after 1,000,000 rounds.', "8.3"),
    "depth": ("running", "A verb or a worked-out value may use itself up to 2,000 levels deep, and reactions "
                         "may set off reactions up to 200 levels deep.", "9.1"),
    "library_run": ("running", "A library's own fault is the library's, not the program's.", "9.4"),
    "conversion": ("kinds", 'A value is read as another type with "as": text as a number, money, a percent, yes or '
                            "no, a choice or a pattern; a number as money and money as a number; a choice as a number "
                            "and a number as a choice; and anything but a list as text.", "5.9"),
    "time": ("kinds", 'A length of time is a number written out with "second", "seconds", "minute", "minutes", '
                      '"hour" or "hours" after it.', "12.1"),
    "wait_form": ("grammar", 'A wait is written "Wait for <time>." or "Wait until <condition>.", and a timer '
                             '"Every <time> until <condition>:".', "12.2"),
    "strands": ("meaning", 'Strands started with "At the same time" or "Whichever succeeds first" may not change what '
                           "another of them reads or changes, and each keeps its own variables.", "12.7"),
    "strand_place": ("meaning", '"Meanwhile", "At the same time" and the waits belong where time may pass: not in "To '
                                'work out", a reaction, or, for "Meanwhile", a "Try" block.', "12.4"),
    "try_within": ("grammar", 'A Try with a limit is written "Try within <time>:", "Try while <condition>:" or "Try '
                              'within <time> while <condition>:".', "8.5"),
    "timeout": ("running", 'A "Try within" is given up at its wait when its time is up.', "8.5"),
    "place_values": ("meaning", "Each place carries out its own sentences. Values can be sent from one to another; "
                                "things, maps and verbs can't.", "18"),
    "network_outage": ("running", "A crossing to another place could not be completed because of a network outage.", "18"),
    "interruption": ("running", 'A "Try while" is given up at its wait once its condition no longer holds.', "8.5"),
    "stuck": ("running", "Every strand that waits for a condition needs something left that could make it hold.",
              "12.7"),
    "web_form": ("grammar", 'A web request is written "Ask the web for <address> and let <name> (<type>) be the '
                            'reply." or "Send <value> to <address>."', "9.4"),
    "no_web": ("running", "A program can reach a web address only when the web is open to it.", "9.4"),
    "missing_page": ("running", "The requested web address had nothing at it.", "9.4"),
    "refused_request": ("running", "The web site refused the request.", "9.4"),
    "failed_request": ("running", "The web request failed or did not answer.", "9.4"),
    "intent": ("grammar", 'Say what a verb is for with "The purpose of <verb> is to ...", what it has to achieve under '
                         '"A successful <verb> requires:" and what it has to avoid under "<Verb> must never:". Each line is '
                         'an exact condition, or a note for a person to check.', "18"),
    "promise_form": ("grammar", 'A promise is written "In every case, <condition>.", "This verb works only when '
                                '<condition>.", "This verb changes only <targets>.", "By the end, <condition>." '
                                'or "Each time round, <condition>."', "15"),
    "promise_broken": ("promises", "A promise holds for every answer a judge, a model or a person could give, and "
                                   "for every value a verb is given.", "15.1"),
    "promise_unknown": ("promises", "A promise must be provable from what the program says.", "15.1"),
    "pin": ("evidence", "A change is judged against the version that was reviewed, so that version has to match its pin.",
            "18.9"),
    "merge": ("running", "Changes that don't go together by themselves are combined by a person, and then the combined "
                         "version is checked.", "18.9"),
    "promise_changes": ("promises", 'A verb with "This verb changes only" may change only the targets it lists, '
                                    "including through verbs it uses and reactions it sets off.", "15.2"),
    "promise_precondition": ("promises", 'Every use of a verb or worked-out value that has "works only when" must '
                                         "show that its condition holds.", "15.2"),
    "promise_rule": ("promises", "A never or always rule should hold for every change to that property.", "15.3"),
    "privacy": ("privacy", "A private or confidential value cannot be shared with a judge, a model, the web, a file, JSON, or a failure message.", "4.1"),
    "confirmation": ("privacy", "A value that came from a model or a judge is confirmed with the user before it is kept and used again.", "18"),
    "role_view": ("privacy", 'A view is written "A <role> view of a <kind> shows:", with one property on each line below, such as "Its total.".', "18"),
    "effect": ("meaning", "A condition that chooses which things a model is asked about only reads the program's own values.", "18"),
    "permanent": ("meaning", "A permanent property is set when the thing is made and cannot be changed afterwards.", "4.1"),
    "capability": ("promises", "A verb can use only the capabilities it allows, and cannot use any capability it forbids.", "15"),
    "atomic": ("meaning", 'A "Together as one change:" block may change only the program\'s own state and cannot wait or produce external effects.', "8.5"),
    "counterfactual": ("meaning", 'A "Suppose:" or "Consider these possibilities:" block runs in an isolated snapshot and cannot wait, end the program, or produce unmocked external effects.', "8.5"),
    "refinement": ("kinds", "A constrained value type names a base type together with a rule that every value of that type must obey.", "2"),
    "contract": ("promises", "A provider that fulfills a contract must supply every required verb and worked-out value and keep every behavioral promise.", "15"),
    "authority": ("authority", "An action governed by authority rules requires an authorized actor and respects every denial and spending limit.", "18.3"),
    "evidence": ("evidence", "Verified evidence and real-world state cannot be established from an unconfirmed opinion or imagined value alone.", "18.3"),
    "accessibility": ("accessibility", "Page looks and controls should meet contrast, labelling, and captioning rules.", "9.4"),
    "policy": ("policy", "A policy block has one default rule and non-overlapping same-tier rules, and rewritable verbs keep pure sealed contracts.", "15"),
    "unauthorized_action": ("running", "An actor can carry out an authority-guarded action only when permitted by the active rules and authorizations.", "18.3"),
    "ungrounded_extraction": ("running", "An extracted value must appear word-for-word in its source text.", "7.8"),
    "exhausted_allowance": ("running", "An action cannot spend more than its active allowance allows.", "15"),
    "missing_solution": ("running", "A search succeeds only when values exist that satisfy every rule.", "15"),
    "search_limit": ("running", "A search stops when it reaches its step or branch limit.", "15"),
    "rewind": ("meaning", 'The world is put back from a snapshot only in a program without "Whenever" or "Keep".', "18.12"),
    "broken_assumption": ("running", "A formal assumption must hold when declared and whenever values it mentions change.", "15"),
    "forbidden_policy": ("running", "A policy refuses any case matched by a Refuse rule.", "15"),
    "unmet_quality": ("running", "A composed value must meet its quality threshold within its attempts.", "7.8"),
    "ambiguous_obligation": ("running", "An obligation lookup must match one unique open obligation.", "15"),
    "missing_obligation": ("running", "Discharging or waiving an obligation requires a matching open obligation.", "15"),
    "scan_limit": ("running", "A semantic scan stops before exceeding its judged-item limit.", "7.8"),
    "model_budget": ("running", "A model call stops when it reaches its tool-call limit.", "7.8"),
    "unbounded_optimization": ("running", "An optimization must have a finite best value.", "15"),
    "explain": ("meaning", '"Explain" works on a result returned by a verb, worked-out value, or policy.', "15"),
}


PROBLEM_KINDS = {
    "rule_broken": "broken rule", "zero": "division by zero", "file": "missing file", "count": "bad count",
    "missing_item": "missing item", "missing_entry": "missing entry", "rounding": "bad number", "fail": "failure",
    "removed": "removed thing", "bad_reply": "bad reply", "no_model": "no model", "timeout": "timeout",
    "network_outage": "network outage",
    "interruption": "interruption", "no_web": "no web", "missing_page": "missing page",
    "refused_request": "refused request", "failed_request": "failed request",
    "unauthorized_action": "unauthorized action", "ungrounded_extraction": "ungrounded extraction",
    "exhausted_allowance": "exhausted allowance", "missing_solution": "missing solution",
    "search_limit": "search limit", "broken_assumption": "broken assumption",
    "forbidden_policy": "forbidden policy action", "unmet_quality": "unmet quality goal",
    "ambiguous_obligation": "ambiguous obligation", "missing_obligation": "missing obligation",
    "scan_limit": "scan limit", "model_budget": "model budget",
    "unbounded_optimization": "unbounded optimization",
}
PROBLEM_NAMES = ("broken rule", "division by zero", "missing file", "refused removal", "removed thing",
                 "bad count", "missing item", "missing entry", "bad number", "bad reply", "no model",
                 "library problem", "timeout", "network outage", "interruption", "no web", "missing page", "refused request",
                 "failed request", "failure",
                 "unauthorized action", "ungrounded extraction", "exhausted allowance", "missing solution",
                 "search limit", "broken assumption", "forbidden policy action", "unmet quality goal",
                 "ambiguous obligation", "missing obligation", "scan limit", "model budget",
                 "unbounded optimization", "patch conflict", "open question")
PROBLEMS_SET_ASIDE = ()


def classify(message, stage):
    """The rule of a problem that was not given one: the general rule for its stage."""
    return "fail" if stage == "run" else "sentence_form"


def rule_line(rule, see):
    """'The rule: a sentence ends with a period. (See section 1.)'"""
    first = rule.split(" ", 1)[0]
    if not (rule.startswith('"') or first in ("EnglishScript", "I") or first[1:2].isupper()):
        rule = rule[:1].lower() + rule[1:]
    return f"The rule: {rule} (See section {see}.)"


def correction_under(sentence, col, width, fixed):
    """The words that take the place of the underlined ones, if the correction
    changes nothing else; otherwise None."""
    if fixed is None or col is None:
        return None
    before, after = sentence[:col], sentence[col + max(1, width):]
    if not fixed.startswith(before) or not fixed.endswith(after) or len(fixed) < len(before) + len(after):
        return None
    words = fixed[len(before):len(fixed) - len(after)]
    return words if words.strip() else None


def mark(category, where, sentence, col, width, message, hint, rule, see, fixed, warning=False, notes=()):
    """A problem as a teacher marks it. `fixed` is the corrected line, when it is
    this line and certain; `notes` are lines about where it happened."""
    head = CATEGORIES.get(category, CATEGORIES["grammar"])[0]
    if warning:
        head += ", a suggestion"
    out = [f"{head} ({where}):" if where else f"{head}:"]
    correction = None
    if sentence is not None:
        lead = len(sentence) - len(sentence.lstrip())
        out += ["", "    " + sentence.strip()]
        if col is not None:
            pad = "    " + " " * max(0, col - lead)
            out.append(pad + "^" * max(1, width))
            correction = correction_under(sentence, col, width, fixed)
            if correction is not None:
                out.append(pad + correction.strip())
    out += ["", "  " + message]
    if hint:
        out.extend("  " + h for h in hint.split("\n"))
    if fixed is not None and correction is None and fixed.strip() not in (hint or "") \
            and fixed.strip() != (sentence or "").strip():
        out.append("  Write: " + fixed.strip())
    out.extend("  " + note for note in notes)
    if rule:
        out.append("  " + rule_line(rule, see))
    return "\n".join(out)


def as_written(said):
    """A name as its author wrote it, without the mark that keeps one file's private name apart from another's."""
    return re.sub("\0[0-9]*", "", said) if said else said


def own_words(said, unit):
    """What the author would call each name that the compiler made for a longer sentence of this file."""
    stand_ins = getattr(unit, "stand_ins", None)
    if not said or not stand_ins:
        return said
    names = "|".join(map(re.escape, sorted(stand_ins, key=len, reverse=True)))

    def own(found):
        name = stand_ins[found[1].lower()]
        return name[:1].upper() + name[1:] if found[0][0].isupper() else name

    return re.sub(rf"(?:\bthe )?\b({names})\b", own, said, flags=re.IGNORECASE)


def sentence_on(line):
    """The sentence on this line as its author wrote it, also when the compiler reads other sentences in its place."""
    text = line.text.strip()
    whole = line.original_at(None)
    row = line.source_map.line_text(whole.line) if whole is not None else None
    if row is None and (line.split or line.rewritten):
        rows = [segment[1] for segment in line.segments] or [line.raw or line.text]
        row = " ".join(_strip_comment(each).strip() for each in rows)
    return (row or "").strip() or own_words(text, line.unit)


def mark_rewritten(lines, written, read):
    """Note the lines that were read from another sentence than the one written there."""
    before, after = written.splitlines(), read.splitlines()
    if written == read or len(before) != len(after):
        return
    waiting = list(lines)
    while waiting:
        line = waiting.pop()
        waiting += line.children
        if line.source_map is None and 0 < line.number <= len(before) and before[line.number - 1] != after[line.number - 1]:
            line.raw, line.rewritten, line.segments = before[line.number - 1], True, []


def _where_in(row, text, col, width):
    """(col, width) in the written line `row` of what stands at `col` in `text`, the sentence
    the compiler read in its place; or None where the words were not written there."""
    part = text[col:col + max(1, width or 1)].strip()
    if not part:
        return None
    read = list(re.finditer(r"\w+", text))
    written = list(re.finditer(r"\w+", row))
    first = next((k for k, word in enumerate(read) if word.start() <= col < word.end()), None)
    if first is not None:
        matcher = SequenceMatcher(None, [word[0].lower() for word in read], [word[0].lower() for word in written],
                                  autojunk=False)
        last = max(k for k, word in enumerate(read) if word.start() < col + max(1, width or 1))
        for block in matcher.get_matching_blocks():
            if block.size > 1 and block.a <= first < block.a + block.size:
                at = written[block.b + first - block.a]
                end = written[block.b + min(last, block.a + block.size - 1) - block.a]
                return at.start(), end.end() - at.start()
    found = list(re.finditer(rf"(?<!\w){re.escape(part)}(?!\w)", row, re.IGNORECASE))
    return (found[0].start(), len(found[0][0])) if len(found) == 1 else None


@contextmanager
def first_of_two():
    """Marks an error of the first of two programs that a tool reads."""
    try:
        yield
    except EnglishError as error:
        error.in_first = True
        raise


rendered = None


class EnglishError(Exception):
    """A problem with a program, phrased for the person who wrote it.

    `teach` is a key of RULES, which gives the problem its category, the rule
    to remember and the section that teaches it; `category` may override the
    category (a misspelt name keeps the rule of an unknown one). `fix` is the
    corrected line, when the correction is certain: its text, for the line of
    the problem, or (Line, text) for another line.
    """

    def __init__(self, message, line=None, col=None, width=1, hint=None, stage="compile", recoverable=False,
                 teach=None, fix=None, category=None, problem=None, own=None):
        message, hint = as_written(message), as_written(hint)
        super().__init__(message)
        self.problem = problem  # the kind of problem, for "the problem is a ...", when not told by `teach`
        self.own = own
        self.message = message
        self.line = line
        self.col = col
        self.width = width
        self.hint = hint
        self.stage = stage  # "compile" or "run"
        # A problem in the world (a broken rule, a missing file) that "Try:" may
        # recover from, as opposed to a fault in the program itself.
        self.recoverable = recoverable
        self.trace = []
        self.fix_text = fix
        self.teach(teach or classify(message, stage), category)

    @property
    def message(self):
        return own_words(self._message, getattr(getattr(self, "line", None), "unit", None))

    @message.setter
    def message(self, said):
        self._message = said

    @property
    def hint(self):
        return own_words(self._hint, getattr(getattr(self, "line", None), "unit", None))

    @hint.setter
    def hint(self, said):
        self._hint = said

    def __str__(self):
        return self.message

    @property
    def kind(self):
        """What kind of problem this is, as "the problem is a ..." names it (section 8.5)."""
        if self.problem is not None:
            return self.problem
        return PROBLEM_KINDS.get(self.key, "failure")

    def teach(self, key, category=None):
        """Give the problem the rule `key` (and perhaps another category)."""
        self.key = key
        found, self.rule, self.see = RULES[key]
        self.category = category or ("running" if self.stage == "run" else found)
        return self

    @property
    def fix(self):
        """{"line": number, "text": the line as it should be}, or None."""
        found = self.fix_text
        if found is None:
            return None
        line, text = found if isinstance(found, tuple) else (self.line, found)
        return line.corrected(text) if line is not None else None

    def _placed(self):
        if self.line is None:
            return None, None, self.col, self.width
        if self.line.source_map is None:
            return self.line.physical_at(self.col, self.width)
        original = self.line.marked_at(self.col, self.width)
        if original is None:
            return None, None, None, 1
        return original.line, self.line.source_map.line_text(original.line), original.column, original.width

    def as_dict(self):
        line, sentence, col, width = self._placed()
        chapter = chapter_of(self.line)
        file = chapter.file if chapter is not None else None
        if self.line is not None and self.line.library:
            file = f"the {self.line.library} library"
        return {"line": line, "col": col, "width": width, "kind": "error", "message": self.message, "hint": self.hint,
                "sentence": sentence, "file": file, "category": self.category, "rule": self.rule, "see": self.see,
                "fix": self.fix}

    def render(self, filename=None, location=True):
        if rendered is not None:
            rendered.append((self, filename))
        lang = (
            getattr(self, "language", None)
            or getattr(getattr(self.line, "source_map", None), "language", None)
            or getattr(getattr(self.line, "unit", None), "source_language", None)
        )
        if lang == "es":
            from ._languages import render_english_error_es
            return render_english_error_es(self, filename=filename, location=location)
        chapter = chapter_of(self.line)
        where = None
        line_number, sentence, col, width = self._placed()
        if self.line is not None:
            if line_number is not None:
                where = f"line {line_number}"
                if self.line.library:
                    where = f"{where} of the {self.line.library} library"
                elif chapter is not None:
                    where = f"{chapter.file}, {where}"
                elif filename:
                    where = f"{filename}, {where}"
        notes = [f"(while doing {place(caller)}: {sentence_on(caller)})" for caller in self.trace]
        if chapter is not None and chapter.used_at is not None:
            used = chapter.used_at
            notes.append(f"({chapter.title[:1].upper() + chapter.title[1:]} is used at "
                         f"{place(used, filename)}: {sentence_on(used)})")
        fix = self.fix
        fixed = fix["text"] if fix is not None and self.line is not None and fix["line"] == line_number \
            and not isinstance(self.fix_text, tuple) else None
        return mark(self.category, where if location else None, sentence, col, width, self.message,
                    self.hint, self.rule, self.see, fixed, notes=notes)


def chapter_of(line):
    """The chapter a line is from, or None for a line of the program or of a library."""
    unit = getattr(line, "unit", None)
    return unit if unit is not None and getattr(unit, "kind", None) == "chapter" else None


def place(line, filename=None):
    """'line 7', or 'almanac/feasts.english, line 7' for a line of a chapter."""
    chapter = chapter_of(line)
    if chapter is not None:
        return f"{chapter.file}, line {line.number}"
    if line.library:
        return f"line {line.number} of the {line.library} library"
    # The program's own file is named as the chapters are: by its name, not its whole path.
    filename = getattr(getattr(line, "unit", None), "file", None) or filename
    if filename:
        return f"{filename}, line {line.number}"
    return f"line {line.number}"


@dataclass
class Token:
    kind: str  # WORD NUMBER MONEY PERCENT STRING POS PUNCT END
    text: str
    col: int
    value: object = None
    span_end: int | None = None
    source_text: str | None = None

    @property
    def low(self):
        return self.text.lower()

    @property
    def end(self):
        return self.span_end if self.span_end is not None else self.col + len(self.text)

    def is_word(self, *words):
        return self.kind == "WORD" and self.low in words

    def is_punct(self, *marks):
        return self.kind == "PUNCT" and self.text in marks


class WrittenNumber(int):
    """The number of a line as the compiler reads it, which a message shows as the number of the line as written."""

    def __new__(cls, number, written):
        self = super().__new__(cls, number)
        self.written = written
        return self

    def __format__(self, spec):
        return format(self.written, spec)

    def __getnewargs__(self):
        return int(self), self.written


@dataclass
class Line:
    number: int
    text: str
    indent: int
    tokens: list = field(default_factory=list)
    terminator: str = "."
    children: list = field(default_factory=list, repr=False)
    library: str = None  # the library whose SOURCE this line is from, if any
    unit: object = None  # the file it is from (compiler.Unit): the program, a chapter or a library
    # Only when the linter reads a program with problems in its layout:
    broken: bool = False  # its words couldn't be read, so it is not compiled
    carried: bool = False  # carried over by "behaves like" from the description of another kind
    thing_row: tuple = None  # for a row of a table of things, what its heading says
    unfinished: bool = False  # it had no period or colon
    stray: bool = False  # sentences are indented under it, but it doesn't open a block
    raw: str = None  # the line as written, comment included, for corrections
    after: object = field(default=None, repr=False)
    question: bool = False
    end_number: int = 0
    depth: int = None  # how far in it stands when it was indented with tabs, in spaces
    segments: list = field(default_factory=list, repr=False)
    source_map: object = field(default=None, repr=False)
    source_offsets: list = field(default_factory=list, repr=False)
    math_symbols: bool = False
    split: bool = False  # half of a written line that stands as a head and its block; columns are as written
    rewritten: bool = False  # `text` stands for the other sentence that `raw` holds

    def written_row(self):
        """The line as the person wrote it, with its indent, where `text` is only part of it or stands for it."""
        return (self.raw if self.raw is not None else self.text) if self.split or self.rewritten else self.text

    def sentence_col(self, col):
        """`col`, or where this sentence's words begin when `col` is the indent of a body that follows a comma."""
        if self.split and col == self.indent and self.tokens and self.tokens[0].col > col:
            return self.tokens[0].col
        return col

    def physical_at(self, col, width=1):
        col = self.sentence_col(col)
        default_text = self.raw if self.raw is not None else self.text
        if self.rewritten:
            found = None if col is None else _where_in(default_text, self.text, col, width)
            whole = len(default_text) - len(default_text.lstrip())
            at, wide = found or (whole, max(1, len(_strip_comment(default_text).rstrip()) - whole))
            return self.number, default_text, at, wide
        if not self.segments or col is None:
            return self.number, default_text, col, width
        for phys_num, phys_raw, j_start, j_end, phys_indent in self.segments:
            if j_start <= col <= j_end:
                phys_col = phys_indent + (col - j_start)
                max_w = max(1, len(phys_raw) - phys_col)
                return phys_num, phys_raw, phys_col, min(max(1, width or 1), max_w)
        phys_num, phys_raw, j_start, j_end, phys_indent = self.segments[-1]
        phys_col = min(len(phys_raw), phys_indent + max(0, col - j_start))
        return phys_num, phys_raw, phys_col, max(1, width or 1)

    def corrected(self, new):
        """{"line": number, "text": the line its author wrote with this correction made}, or None when a
        front end rewrote the sentence and the words to change were not all written there."""
        if self.source_map is None:
            return {"line": self.number, "text": new}
        if getattr(self.source_map, "language", None):
            whole = self.original_at(0, len(self.text))
            return {"line": whole.line, "text": new} if whole is not None and not whole.synthetic else None
        old = self.raw if self.raw is not None else self.text
        shared = min(len(old), len(new))
        start = next((k for k in range(shared) if old[k] != new[k]), shared)
        kept = next((k for k in range(shared - start) if old[-k - 1] != new[-k - 1]), shared - start)
        end = len(old) - kept
        if self.segments or end == start == 0:
            return None
        origin = self.original_at(start, end - start) if end > start else self.original_at(start - 1)
        row = self.source_map.line_text(origin.line) if origin is not None and not origin.synthetic else None
        if row is None:
            return None
        at = origin.column if end > start else origin.column + 1
        return {"line": origin.line, "text": row[:at] + new[start:len(new) - kept] + row[at + end - start:]}

    def marked_at(self, col, width=1):
        """original_at for the mark of a problem: words that were not in the text as written are
        marked at the nearest of their line that were."""
        found = self.original_at(col, width)
        if found is not None and found.synthetic and col is not None:
            row = self.source_map.line_text(found.line)
            at = None if row is None else _where_in(row, self.text, col, width)
            if at is not None:
                return type(found)(found.line, at[0], at[1], True)
        if found is not None or self.source_map is None or col is None:
            return found
        places = [self.original_at(at) for at in range(len(self.source_offsets))]
        written = [(abs(at - col), at) for at, place in enumerate(places) if place is not None and not place.synthetic]
        return places[min(written)[1]] if written else self.original_at(None)

    def original_at(self, col, width=1):
        if self.source_map is None:
            return None
        if col is None:
            origins = [self.source_map.locate(offset, 1) for offset in self.source_offsets if offset is not None]
            origins = [origin for origin in origins if origin is not None]
            if not origins or len({origin.line for origin in origins}) != 1:
                return None
            line = origins[0].line
            source_line = self.source_map.line_text(line)
            if source_line is None:
                return None
            return type(origins[0])(line, 0, len(source_line), any(origin.synthetic for origin in origins))
        if col < 0:
            return None
        if col >= len(self.source_offsets):
            last = self.original_at(len(self.source_offsets) - 1) if self.source_offsets else None
            if last is None or last.synthetic:
                return last
            return type(last)(last.line, last.column + last.width, 0)
        offsets = self.source_offsets[col:min(len(self.source_offsets), col + max(1, width))]
        if not offsets or offsets[0] is None:
            return None
        span = self.source_map.locate(offsets[0], len(offsets))
        if span is None:
            return None
        if len(offsets) > 1:
            expected = list(range(offsets[0], offsets[0] + len(offsets)))
            if offsets != expected:
                return None
        return span


_RESERVED_S_WORDS = frozenset({
    "its", "is", "as", "has", "yes", "less", "plus", "minus", "times",
    "items", "becomes", "towards", "always",
})

_BLOCK_OPENER_SINGLE = frozenset({
    "if", "otherwise", "repeat", "while", "try", "to", "whenever",
    "inside", "meanwhile", "whichever", "every",
    "using", "suppose", "consider", "possibility", "provided", "policy",
    "imagine", "propose", "inputs", "examples", "counterexamples",
})

_BLOCK_OPENER_PAIR = frozenset({
    ("for", "each"), ("depending", "on"), ("choose", "the"), ("together", "as"),
    ("acting", "as"), ("within", "an"), ("at", "any"), ("compared", "with"),
    ("match", "each"), ("accept", "when"), ("test", "cases"), ("borderline", "examples"),
    ("in", "an"), ("if", "none"),
})

_BODY_SENTENCE_SINGLE = frozenset({
    "say", "let", "set", "add", "subtract", "multiply", "divide",
    "if", "otherwise", "repeat", "while", "try", "stop", "skip", "end",
    "now", "remove", "ask", "judge", "write", "fail", "wait", "send",
    "perform", "depending", "choose", "meanwhile", "whichever", "every",
    "together", "using", "suppose", "consider", "provided", "imagine",
    "propose", "release", "establish", "authorize", "revoke", "explain",
    "recognize", "extract", "assess", "compare", "rank", "adapt",
    "interpret", "confirm", "verify", "install", "restore", "compose",
    "discharge", "waive", "escalate", "request", "save", "maximize", "minimize", "carry", "transfer",
})

_BODY_SENTENCE_PAIR = frozenset({
    ("for", "each"), ("for", "example"), ("the", "answer"), ("in", "every"),
    ("this", "verb"), ("this", "value"), ("by", "the"), ("on", "success"),
    ("on", "failure"), ("each", "time"), ("each", "recursive"),
    ("there", "is"), ("at", "the"), ("acting", "as"), ("within", "an"),
    ("record", "that"), ("carry", "out"), ("the", "proposal"), ("look", "up"),
    ("only", "pair"), ("keep", "the"), ("accept", "when"), ("if", "none"),
    ("guided", "by"), ("find", "a"), ("find", "an"), ("find", "whole"),
})


def _has_unclosed_quote(text):
    in_string = False
    for ch in text:
        if ch == '"':
            in_string = not in_string
    return in_string


def _paren_depth(text):
    depth = 0
    in_string = False
    for ch in text:
        if ch == '"':
            in_string = not in_string
        elif not in_string:
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
    return depth


def _is_block_opener_start(text):
    words = text.lstrip().split()
    if not words:
        return False
    first = words[0].lower().rstrip(":.,")
    second = words[1].lower().rstrip(":.,") if len(words) > 1 else ""
    if first in _BLOCK_OPENER_SINGLE:
        return True
    if (first, second) in _BLOCK_OPENER_PAIR:
        return True
    if first == "prefer" and len(words) == 1 and words[0].rstrip().endswith(":"):
        return True
    if first == "at" and len(words) >= 2 and words[1].startswith('"'):
        return True
    if first == "at" and len(words) >= 4 and [w.lower().rstrip(":.,") for w in words[:4]] == ["at", "the", "same", "time"]:
        return True
    if first == "for" and len(words) >= 3 and second.replace(",", "").isdigit() and words[2].lower().rstrip(":.,") == "generated":
        return True
    if first == "find" and words[-1].lower().rstrip(":") == "where":
        return True
    return False


def _looks_like_body_sentence(text):
    stripped = text.lstrip()
    if not stripped or not stripped[0].isupper():
        return False
    words = stripped.split()
    first = words[0].lower().rstrip(":.,")
    if first in _BODY_SENTENCE_SINGLE:
        return True
    if len(words) > 1:
        second = words[1].lower().rstrip(":.,")
        if (first, second) in _BODY_SENTENCE_PAIR:
            return True
    return False


_QUANTIFIER_START = re.compile(r"(?:∀|∃|\\forall\b|\\exists\b|\b(?:forall|exists)\b)(?P<domain>[^.:]*):$")


def _quantifier_opens(text):
    """Whether a line ends with a quantifier and its range, whose condition is on the next line."""
    found = _QUANTIFIER_START.search(text)
    if found is None:
        return False
    depth, seen = 0, False
    for token in re.findall(r"∈|\bin\b|\\in\b|[\[\](),]|[^\s\[\](),∈]+", found["domain"]):
        depth += (token in "[(") - (token in "])")
        seen = seen or token in ("∈", "in", "\\in")
        if seen and depth == 0 and token == ",":
            return False
    return seen


def _can_continue_onto(joined, base_indent, nxt_text, nxt_blank, nxt_tab):
    if nxt_blank or nxt_tab:
        return False
    if _indent_of(nxt_text) <= base_indent:
        return False
    if _has_unclosed_quote(joined):
        return False
    if joined.endswith((".", ":")):
        return False
    if joined.endswith("?") and joined.lstrip().split()[0].lower() in QUESTION_WORDS:
        return False
    unclosed_paren = _paren_depth(joined) > 0
    if joined.endswith((" has", " starts with", " is a record with")) and nxt_text.lstrip().startswith(("A ", "An ")):
        return False
    if not unclosed_paren and (joined.endswith('"') or _is_block_opener_start(joined)):
        stripped_nxt = nxt_text.lstrip()
        if _looks_like_body_sentence(nxt_text):
            return False
        if stripped_nxt and stripped_nxt[0].isupper() and stripped_nxt.endswith((".", ":", '"')):
            return False
    return True


TOKEN_RE = re.compile(
    r"""
    (?P<STRING>"(?:[^"]|"")*")
  | (?P<MONEY>[$€£¥][0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[$€£¥][0-9]+(?:\.[0-9]+)?)
  | (?P<PERCENT>[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?%|[0-9]+(?:\.[0-9]+)?%)
  | (?P<NUMBER>[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)
  | (?P<POS>'s\b)
  | (?P<WORD>[^\W\d_]\w*)
  | (?P<MATH_DOMAIN>∞)
  | (?P<DEGREE>°)
  | (?P<MATH><=>|!=|=>|\|\||[@×√≤≥≠∧∨¬∈∉⊆⇒⇔∀∃∏→·|])
  | (?P<PUNCT><=|>=|[()\[\]+\-*/<>=,.:])
  | (?P<WS>\s+)
    """,
    re.VERBOSE,
)


CONTRACTIONS = {
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "can't": "cannot", "won't": "will not",
    "hasn't": "has not", "haven't": "have not", "hadn't": "had not", "shouldn't": "should not",
    "couldn't": "could not", "wouldn't": "would not", "mustn't": "must not", "i'm": "I am",
    "you're": "you are", "we're": "we are", "they're": "they are", "i'll": "I will", "you'll": "you will",
    "we'll": "we will", "they'll": "they will", "it'll": "it will", "i've": "I have", "you've": "you have",
    "we've": "we have", "they've": "they have", "i'd": "I would", "you'd": "you would",
}


def swap(line, start, end, new):
    """The line as written, with its characters from `start` to `end` replaced by `new`."""
    text = line.raw if getattr(line, "raw", None) is not None else line.text
    if getattr(line, "split", False) and line.sentence_col(start) != start:
        start = line.sentence_col(start)
        if text[start:start + 1].islower() and "'" not in new.split(" ", 1)[0]:
            new = new[:1].lower() + new[1:]
    return text[:start] + new + text[end:]


def _contraction(text, pos):
    """(start, end, word, in full) for a contraction such as "isn't" around `pos`, or None."""
    start = pos
    while start > 0 and text[start - 1].isalpha():
        start -= 1
    end = pos + 1
    while end < len(text) and text[end].isalpha():
        end += 1
    word = text[start:end]
    full = CONTRACTIONS.get(word.lower())
    if full is None or start == pos:
        return None
    if word[:1].isupper() and not full.startswith("I "):
        full = full[:1].upper() + full[1:]
    return start, end, word, full


def _lone_quote(text, pos, line, end):
    """The problem of a quote with no partner: a text that never ends, or one that never began."""
    if pos > 0 and not text[pos - 1].isspace() and text[pos - 1] != "(" and (
            pos + 1 >= len(text) or not text[pos + 1].isalnum()):
        return EnglishError("This quotation has no opening quote.", line, pos, 1,
                            'A text starts with a " too, where its words begin.', teach="quotes")
    body, fix = text.rstrip(), None
    whole = len(text[:pos].split()) == 1
    if end == len(text) and "#" not in body[pos:] and len(body) > pos + 1 and (body[-1] not in ".:," or whole):
        fix = swap(line, 0, len(body), body + '"')
    return EnglishError("This quotation has no closing quote.", line, pos, 1,
                        'A text ends with a second ", where its words end.', teach="quotes", fix=fix)


PAIRS = {"[": "]", "{": "}", "<": ">"}
TYPE_IN_BRACKETS = re.compile(r"[\[{<]\s*((?:number|money|text|percent|date|time|yes or no|(?:list|set) of [a-z ]+)(?:, if any)?)\s*[\]}>]")


def _other_brackets(text, pos):
    """The hint for "[...]" or "{...}" written where round brackets belong, or None."""
    close = text.find(PAIRS[text[pos]], pos + 1)
    inside = text[pos + 1:close].strip() if close > pos else ""
    if not inside or any(ch in inside for ch in '"[]{}<>()'):
        return None
    before = text[:pos].split()
    if pos > 0 and text[pos - 1].isalnum():
        if inside.isdigit():
            return f'An item of a list is found by its place: "the first of {before[-1]}", or "item 2 of {before[-1]}".'
        return (f'What a map holds is found by its key: "the entry for {inside} in the {before[-1]}".\n'
                f'An item of a list is found by its place: "the first of {before[-1]}", or "item 2 of {before[-1]}".')
    if "," in inside or before and before[-1].lower() in ("be", "to", "is", "=") and text[close + 1:].strip() in ("", "."):
        items = [item.strip() for item in inside.split(",") if item.strip()]
        listed = " and ".join(filter(None, (", ".join(items[:-1]), items[-1])))
        return f'A list is written out in words: "a list of {listed}".'
    return f'EnglishScript has round brackets only: write "({inside})".'


def _symbol_advice(text, pos, line):
    """(message, hint, rule, start, width, fix) for a character EnglishScript doesn't
    use, often borrowed from another programming language."""
    ch, nxt = text[pos], text[pos + 1:pos + 2]
    at_end = not text[pos + 1:].strip()
    if ch != "'" and '"' in text[pos:] and text.count('"') % 2:
        lone = _lone_quote(text, text.rindex('"'), line, len(text))
        if "opening" in lone.message:
            return lone.message, lone.hint, "quotes", lone.col, 1, None
    if ch == "$" and nxt == "-":
        digits = re.match(r"\$-([\d,]*\d(?:\.\d+)?)?", text[pos:])
        amount = digits[1] or "1"
        return ('The minus of an amount of money is written before the "$".', f'Write "-${amount}".', "marks", pos,
                len(digits[0]), swap(line, pos, pos + len(digits[0]), f"-${amount}") if digits[1] else None)
    if ch == "!" and nxt == "=":
        return ('EnglishScript doesn\'t use "!=".',
                'To test that two values differ, write "is not": "If the count is not 3:".', "symbols", pos, 2, None)
    if ch in "!?" and at_end:
        name = "an exclamation mark" if ch == "!" else "a question mark"
        return (f"A sentence ends with a period, not with {name}.", None, "period", pos, 1,
                swap(line, pos, pos + 1, "."))
    if ch == "!":
        return ('EnglishScript doesn\'t use "!".',
                'To turn a condition round, write "not" in front of it: "If not Smaug is ancient:".', "symbols", pos,
                2 if nxt == "!" else 1, None)
    if ch == "&":
        return ('EnglishScript doesn\'t use "&".', 'To join two conditions, write "and": "If x is 1 and y is 2:".',
                "symbols", pos, 2 if nxt == "&" else 1, None)
    if ch == "|":
        return ('EnglishScript doesn\'t use "|".', 'To offer two conditions, write "or": "If x is 1 or y is 2:".',
                "symbols", pos, 2 if nxt == "|" else 1, None)
    if ch == ";":
        return ('EnglishScript doesn\'t use ";".', "Write one sentence per line, and end each with a period.",
                "semicolon", pos, 1, None)
    if ch == "{" and "∈" in text[pos:].split("}")[0]:
        return (
            'The math form in braces, such as {x * 2 for x ∈ scores}, needs EnglishScript 1.25. or later.',
            'Write "EnglishScript 1.25." on the first line of the file.',
            "sentence_form", pos, 1, None,
        )
    if ch == "{" and re.match(r'\{\s*"[^"]*"\s*:', text[pos:]):
        return ('EnglishScript doesn\'t use "{" outside quotes.',
                'A lookup by key is a map, made empty and then filled: Let the totals be an empty map from text to '
                'number.\nThen: Set the entry for "eggs" in the totals to 2.', "marks", pos, 1, None)
    if ch in PAIRS:
        hint = _other_brackets(text, pos)
        if hint:
            typed = TYPE_IN_BRACKETS.match(text, pos)
            fix = swap(line, pos, typed.end(), f"({typed[1]})") if typed else None
            where = " outside quotes" if ch == "{" else " for brackets" if ch == "<" else ""
            return f'EnglishScript doesn\'t use "{ch}"{where}.', hint, "marks", pos, typed.end() - pos if typed else 1, fix
    if ch in "{}":
        return (
            f'EnglishScript doesn\'t use "{ch}" outside quotes.',
            "A block is the sentences indented under a line that ends with a colon,\n"
            "and it ends where the indentation ends. Braces are only for fill-ins inside quotes.",
            "block_end", pos, 1, None,
        )
    if ch == "'":
        found = _contraction(text, pos)
        if found:
            start, end, word, full = found
            return (f'I don\'t read contractions: "{word}" is written out in full, as "{full}".', None,
                    "contraction", start, end - start, swap(line, start, end, full))
        close = text.find("'", pos + 1)
        inside = text[pos + 1:close] if close > pos else None
        # Repeat their text only where it can't be misread inside double quotes.
        safe = inside is not None and not any(ch in inside for ch in '"{}')
        example = f'"{inside}"' if safe else '"..."'
        fix = swap(line, pos, close + 1, example) if safe else None
        return ("Text goes between double quotes, not single ones.", f"Write {example}.", "quotes", pos, 1, fix)
    return (f'EnglishScript doesn\'t use "{ch}".', "A sentence holds words, numbers, quoted text and the marks "
            ". , : ( ) + - * / $ %.", "marks", pos, 1, None)


SUPERSCRIPTS = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁽⁾ᵃᵇᵏᵐⁿᵖᵗˣʸᶻ", "0123456789+-()abkmnptxyz"))


def first_superscript(text, start, end):
    """Where the word that starts here is cut short by a raised character."""
    if not text[start].isalpha():
        return end
    return next((i for i in range(start, end) if text[i] in SUPERSCRIPTS), end)


def superscript_at(text, start, end):
    """Where the raised characters that start here end, or None."""
    if start == 0 or text[start] not in SUPERSCRIPTS or text[start - 1].isspace():
        return None
    return next((i for i in range(start, end) if text[i] not in SUPERSCRIPTS), end)


def power_tokens(raised, col, line):
    plain = "(" + "".join(SUPERSCRIPTS[ch] for ch in raised) + ")"
    words = "raised to the power of " + (plain[1:-1] if raised.isdigit() else plain)
    return [Token(token.kind, token.text, col, token.value, col + len(raised), raised)
            for token in tokenize(words, line, 0, len(words))]


def tokenize(text, line, start, end, partial=None, *, math_symbols=False):
    """Tokens for text[start:end]. Columns are positions in the whole line.

    If `partial` is a list, the tokens read before a problem are left in it.
    """
    tokens = [] if partial is None else partial
    pos = start
    while pos < end:
        if math_symbols:
            power = superscript_at(text, pos, end)
            if power is not None:
                tokens.extend(power_tokens(text[pos:power], pos, line))
                pos = power
                continue
        m = TOKEN_RE.match(text, pos, end if not math_symbols else first_superscript(text, pos, end))
        if not m:
            if (text[pos] == "'" and tokens and tokens[-1].kind == "WORD"
                    and tokens[-1].end == pos and tokens[-1].low.endswith("s")
                    and len(tokens[-1].text) >= 2 and tokens[-1].low not in _RESERVED_S_WORDS
                    and (pos + 1 >= end or (not text[pos + 1].isalpha() and text[pos + 1] not in ("_", "'")))):
                tokens.append(Token("POS", "'", pos))
                pos += 1
                continue
            if text[pos] == '"':
                raise _lone_quote(text, pos, line, end)
            message, hint, rule, at, width, fix = _symbol_advice(text, pos, line)
            raise EnglishError(message, line, at, width, hint, teach=rule, fix=fix)
        kind, raw = m.lastgroup, m.group()
        if math_symbols and raw == "Σ" and re.match(r"\s*(?:\(|[^\W\d_]\w*\s+∈)", text[m.end():end]):
            kind = "MATH"
        if not math_symbols and (kind in ("MATH", "MATH_DOMAIN", "DEGREE") or raw in ("[", "]")
                                 or raw == "<" and TYPE_IN_BRACKETS.match(text, pos)):
            message, hint, rule, at, width, fix = _symbol_advice(text, pos, line)
            raise EnglishError(message, line, at, width, hint, teach=rule, fix=fix)
        if kind in ("NUMBER", "MONEY", "PERCENT") and "," in raw and raw.lstrip("$€£¥").startswith("0"):
            raise EnglishError(f'"{raw}" has a comma in the wrong place: a comma marks thousands, as in 1,000.',
                               line, pos, len(raw), "Write the number without the comma.", teach="number_form",
                               fix=swap(line, pos, pos + len(raw), raw.replace(",", "").lstrip("0") or "0")
                               if kind == "NUMBER" else None)
        if kind != "WS":
            value = None
            if kind == "NUMBER":
                value = Fraction(raw.replace(",", ""))
            elif kind == "MONEY":
                value = Fraction(raw[1:].replace(",", ""))
            elif kind == "PERCENT":
                value = Fraction(raw[:-1].replace(",", "")) / 100
            elif kind == "STRING":
                if "\x00" in raw:
                    nul_at = pos + raw.index("\x00")
                    raise EnglishError('EnglishScript doesn\'t use "\\x00".', line, nul_at, 1,
                                       "Take the NUL character out of the quoted text.", teach="marks")
                value = raw[1:-1].replace('""', '"')
            if kind == "DEGREE":
                tokens.append(Token("WORD", "degrees", pos, span_end=pos + 1, source_text=raw))
            else:
                tokens.append(Token(kind, raw, pos, value))
        pos = m.end()
    if math_symbols:
        from ._math_notation import normalize
        tokens[:] = normalize(tokens)
    return tokens


def _strip_comment(raw):
    in_string = False
    for i, ch in enumerate(raw):
        if ch == '"':
            in_string = not in_string
        elif ch == "#" and not in_string:
            return raw[:i]
    return raw


def _straight_apostrophes(line):
    if "’" not in line:
        return line
    chars, in_string, in_fill_in, i = list(line), False, False, 0
    while i < len(chars):
        ch = chars[i]
        if ch == '"' and not in_fill_in:
            in_string = not in_string
        elif in_string and ch == "{" and not in_fill_in:
            if line[i + 1:i + 2] == "{":
                i += 1
            else:
                in_fill_in = True
        elif ch == "}":
            in_fill_in = False
        elif ch == "’" and (in_fill_in or not in_string):
            chars[i] = "'"
        i += 1
    return "".join(chars)


_QUOTED_TEXT = re.compile(r'"(?:[^"\n]|"")*"')
_SET_BUILDER = re.compile(r"\{[^{}\n]*∈")


def read_source(source, library=None, problems=None, unit=None, source_map=None, math_symbols=None,
                inherited_version=None):
    """Source text -> top-level Lines, each with its indented children.

    `library` names the library whose SOURCE this is, so that its lines are
    never mistaken for lines of the program. `unit` is the file the text is
    from (a compiler.Unit), kept on every line.

    Without `problems`, the first problem with the layout is raised. With a
    list, every problem is added to it and reading carries on, for the linter:
    a line whose words can't be read is kept, marked `broken`, with the tokens
    read before the problem; a line with no period is read as if it had one
    (or a colon, if the next line is indented further).
    """
    def report(error):
        if problems is None:
            raise error
        problems.append(error)

    # Curly quotes are read as straight ones; a correction (EnglishError.fix) is made to the line
    # as written, so `raw` keeps them. Each is one character for one, so the columns agree.
    # Inside a quoted text, a curly apostrophe stays as it was written.
    if source_map is None and _SET_BUILDER.search(_QUOTED_TEXT.sub('""', source)):
        from . import _comprehensions, _equations
        symbols = bool(math_symbols or getattr(inherited_version, "math_symbols", False))
        equations = _equations.lower_with_map(source, math_symbols=symbols)
        source_map = _comprehensions.lower_with_map(equations or source, math_symbols=symbols) or equations
        if source_map is not None:
            source = source_map.text
    as_written = source.splitlines()
    if math_symbols is None:
        header = None
        for physical in source.splitlines():
            first = _strip_comment(physical).strip()
            if not first:
                continue
            header = re.fullmatch(r"EnglishScript\s+([0-9]+)\.([0-9]+)\.", first, re.IGNORECASE)
            break
        math_symbols = (tuple(map(int, header.groups())) >= (1, 25) if header
                        else getattr(inherited_version, "math_symbols", False))
    if source_map is not None and source_map.text != source:
        raise ValueError("The source map text must match the source passed to read_source.")
    source = "\n".join(_straight_apostrophes(line) for line in
                       source.replace("“", '"').replace("”", '"').split("\n"))
    source_line_offsets = []
    if source_map is not None:
        source_offset = 0
        for physical in source.splitlines(keepends=True):
            source_line_offsets.append(source_offset)
            source_offset += len(physical)
        if source and not source.endswith(("\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")):
            source_line_offsets.append(source_offset)
    written = []
    blank_since = False
    for number, straight in enumerate(source.splitlines(), 1):
        line_offset = source_line_offsets[number - 1] if source_map is not None else 0
        if not straight.strip():
            blank_since = True
            continue
        text = _strip_comment(straight).rstrip()
        if text.strip():
            raw = as_written[number - 1] if number <= len(as_written) else straight
            written.append((number, raw, text, blank_since, line_offset))
            blank_since = False
    lines = []
    k = 0
    while k < len(written):
        number, raw, text, _, line_offset = written[k]
        origins = source_map.positions[line_offset:line_offset + len(text)] if source_map is not None else ()
        origin = next(filter(None, origins), None)
        if origin is not None:
            number = WrittenNumber(number, origin.line)
        indent = len(text) - len(text.lstrip())
        end_number = number
        joined_any = False
        segments = [(number, raw, indent, len(text), indent)]
        source_offsets = list(range(line_offset, line_offset + len(text))) if source_map is not None else []
        if "\t" not in text[:indent]:
            while k + 1 < len(written):
                nxt_num, nxt_raw, nxt_text, nxt_blank, nxt_offset = written[k + 1]
                nxt_indent = _indent_of(nxt_text)
                nxt_tab = "\t" in nxt_text[:nxt_indent]
                if nxt_tab and _can_continue_onto(text, indent, nxt_text, nxt_blank, False):
                    tab_line = Line(nxt_num, nxt_text, nxt_indent, library=library, unit=unit, raw=nxt_raw)
                    report(EnglishError("This line is indented with a tab.", tab_line, 0, nxt_indent,
                                        "Indent it with spaces instead.", teach="tabs"))
                    j_start = len(text) + 1
                    piece = nxt_text.lstrip()
                    text = text + " " + piece
                    if source_map is not None:
                        source_offsets.extend([None] + list(range(nxt_offset + nxt_indent, nxt_offset + len(nxt_text))))
                    segments.append((nxt_num, nxt_raw, j_start, len(text), nxt_indent))
                    end_number = nxt_num
                    joined_any = True
                    k += 1
                    continue
                if math_symbols and not nxt_blank and not nxt_tab and nxt_indent > indent and _quantifier_opens(text):
                    text = text[:-1] + ","
                elif not _can_continue_onto(text, indent, nxt_text, nxt_blank, nxt_tab):
                    break
                j_start = len(text) + 1
                piece = nxt_text.lstrip()
                text = text + " " + piece
                if source_map is not None:
                    source_offsets.extend([None] + list(range(nxt_offset + nxt_indent, nxt_offset + len(nxt_text))))
                segments.append((nxt_num, nxt_raw, j_start, len(text), nxt_indent))
                end_number = nxt_num
                joined_any = True
                k += 1
        line = Line(number, text, indent, library=library, unit=unit, raw=None if joined_any else raw,
                    end_number=end_number, segments=segments if joined_any else [], source_map=source_map,
                    source_offsets=source_offsets, math_symbols=math_symbols)
        if lines:
            lines[-1].after = line
        lines.append(line)
        if "\t" in text[:indent]:
            line.depth = _tab_depth(line, written)
            report(EnglishError("This line is indented with a tab.", line, 0, indent, "Indent it with spaces instead.",
                                teach="tabs", fix=None if joined_any else swap(line, 0, indent, " " * line.depth)))
            line.broken = True
        words = text.split()
        if text.endswith("?") and words[0].lower() in QUESTION_WORDS:
            line.question = True
            text = text[:-1].rstrip() + "."
            line.text = text
        tokens = []
        try:
            tokenize(text, line, indent, len(text), tokens, math_symbols=math_symbols)
        except EnglishError as error:
            report(error)
            line.broken = True
            line.terminator = ":" if text.endswith(":") else "."
            tokens.append(Token("END", "", len(text)))
            line.tokens = tokens
            k += 1
            continue
        if len(tokens) > 2 and tokens[0].is_word("otherwise") and tokens[1].is_punct(",") and tokens[2].is_word("if"):
            del tokens[1]
        if _two_sentences(line, tokens, report):
            line.broken = True
            line.terminator = ":" if text.endswith(":") else "."
            tokens.append(Token("END", "", len(text)))
            line.tokens = tokens
            k += 1
            continue
        last = tokens[-1]
        end_col = len(text)
        if last.is_punct(".", ":"):
            line.terminator = last.text
            end_col = last.col
            tokens.pop()
        elif last.kind != "STRING":
            opens = k + 1 < len(written) and _indent_of(written[k + 1][2]) > indent
            mark_ = ":" if opens else "."
            report(EnglishError(NO_COLON if opens else NO_PERIOD, line, len(text), 1, teach="colon" if opens else "period",
                                fix=None if joined_any else swap(line, len(text), len(text), mark_)))
            line.unfinished = True
        if not tokens:
            report(EnglishError("This line has a period but no sentence.", line, indent, 1,
                                "Write the sentence in front of the period, or take the line out.", teach="empty"))
            line.broken = True
        tokens.append(Token("END", "", end_col))
        line.tokens = tokens
        k += 1
    # A sentence with no period or colon opens a block if the next one is indented further.
    for line, after in zip(lines, lines[1:]):
        if line.unfinished and after.indent > line.indent:
            line.terminator = ":"
    return _nest(lines, report)


NO_PERIOD = "This sentence has no period at the end."
NO_COLON = "This sentence opens a block, so it needs a colon at the end."
# Words a question starts with. "Is Smaug ancient?" is explained by the compiler.
QUESTION_WORDS = {
    "is", "are", "does", "do", "did", "can", "has", "have", "was", "were", "will", "should", "could",
    "would", "shall", "may", "what", "who", "which", "how", "why", "where",
}
# Sentences that open a block, by their first word ("For example" is not one).
OPENERS = (
    "if", "otherwise", "for", "repeat", "while", "try", "to", "whenever", "together", "inside",
    "using", "suppose", "consider", "possibility", "provided", "policy", "imagine", "propose",
    "inputs", "examples", "counterexamples",
)


def _indent_of(text):
    return len(text) - len(text.lstrip())


def _two_sentences(line, tokens, report):
    """Report a line with a sentence after a period or a colon, such as
    "Tax Smaug. Tax Glaurung." or "If x is 1: Say 2.". Returns True if it has one."""
    cuts = [k for k, (tok, after) in enumerate(zip(tokens, tokens[1:]))
            if tok.is_punct(".", ":") and after.kind == "WORD" and after.col > tok.end]
    if not cuts:
        return False
    text = line.text
    k = cuts[0]
    second = tokens[k + 1]
    if tokens[k].text == ":":
        inner = " " * (line.indent + 2)
        report(EnglishError(
            "The sentences of a block go on the lines under it, not on the same line.", line, second.col,
            len(text) - second.col,
            "Write:\n    " + text[line.indent:tokens[k].end].strip() + "\n    " + inner[line.indent:]
            + text[second.col:].strip(), teach="one_line"))
        return True
    parts, start = [], line.indent
    for cut in cuts:
        parts.append(text[start:tokens[cut].end].strip())
        start = tokens[cut + 1].col
    parts.append(text[start:].strip())
    report(EnglishError(
        f"This line holds {len(parts) if len(parts) > 2 else 'two'} sentences.", line, second.col,
        len(text) - second.col, "Each goes on a line of its own:\n" + "\n".join("    " + part for part in parts),
        teach="one_line"))
    return True


def _raise(error):
    raise error


def _tab_depth(line, written):
    """The spaces that the tabs in front of a line stand for: each is one step of the file's own blocks."""
    gap = line.text[:line.indent]
    steps = [_indent_of(entry[2]) for entry in written if entry[2][:1] == " "]
    return gap.count("\t") * min(steps, default=2) + gap.count(" ")


def _depth(line):
    return line.indent if line.depth is None else line.depth


def _moved(line, depth):
    """The line with its indent changed, or None for a sentence that goes on over several lines."""
    return None if line.segments else swap(line, 0, line.indent, " " * depth)


def _nest(lines, report=_raise):
    root = []
    stack = [(0, root)]  # (indent, the list sentences at that indent go into)
    prev = None
    steps = Counter(_depth(b) - _depth(a) for a, b in zip(lines, lines[1:]) if _depth(b) > _depth(a))
    step = max(steps, key=steps.get, default=2)
    for line in lines:
        depth = _depth(line)
        if prev is None:
            if depth:
                report(EnglishError("The first sentence of a file starts at the left edge, with no spaces "
                                    "in front of it.", line, 0, line.indent, teach="indent", fix=_moved(line, 0)))
                stack = [(depth, root)]
        elif depth > _depth(prev):
            if prev.terminator != ":" and not _answers(prev, line):
                alone = line.after is None or _depth(line.after) <= _depth(prev)
                report(EnglishError(
                    "This line is indented, but the sentence above it does not open a block.",
                    line, 0, line.indent,
                    hint="If it belongs to the sentence above, end that sentence with a colon.\n"
                         "If not, take away the spaces in front of this line.",
                    teach="stray_indent", fix=_moved(line, _depth(prev)) if alone and not _line_is_opener(prev) else None,
                ))
                prev.stray = True  # its "block" is never compiled
            stack.append((depth, prev.children))
        else:
            levels = sorted({level for level, _ in stack}, key=lambda level: abs(level - depth))
            popped = None
            while len(stack) > 1 and stack[-1][0] > depth:
                popped = stack.pop()
            if popped and len(popped[1]) == 1 and popped[0] - stack[-1][0] != step == depth - stack[-1][0]:
                first = popped[1][0]
                report(EnglishError(
                    "This line does not line up with the sentences after it.", first, 0, max(1, first.indent),
                    "Start it in the same column as the sentences of the block it belongs to.",
                    teach="indent", fix=_moved(first, depth)))
                stack.append((depth, popped[1]))
            elif stack[-1][0] != depth:
                near = len(levels) < 2 or abs(levels[0] - depth) < abs(levels[1] - depth)
                report(EnglishError(
                    "This line does not line up with any sentence above it.",
                    line, 0, max(1, line.indent),
                    "Start it in the same column as the sentences of the block it belongs to.",
                    teach="indent", fix=_moved(line, levels[0]) if near else None,
                ))
                if depth < stack[0][0]:
                    stack[0] = (depth, root)
                else:  # treat this indent as one more level of the same block
                    stack.append((depth, stack[-1][1]))
        stack[-1][1].append(line)
        prev = line
    _check_blocks(root, report, min(steps) if steps else 2)
    return root


def _answers(question, line):
    """Is `line` the "Answer with" that opens the block under a "Who ...?" question?"""
    return (question.question and question.tokens[0].is_word("who") and len(line.tokens) > 1
            and line.tokens[0].is_word("answer") and line.tokens[1].is_word("with"))


def _line_is_opener(line):
    toks = line.tokens
    if not toks:
        return False
    first = toks[0]
    if first.is_word(*OPENERS) and not (len(toks) > 1 and toks[1].is_word("example")):
        return True
    if len(toks) > 1 and (first.low, toks[1].low) in _BLOCK_OPENER_PAIR:
        return True
    if first.is_word("when") or first.is_word("prefer") and len(toks) == 2:
        return True
    if first.is_word("there") and len(toks) > 2 and toks[1].is_word("are"):
        return True
    if first.is_word("at") and len(toks) >= 2 and toks[1].kind == "STRING":
        return True
    if first.is_word("find", "let") and len(toks) >= 3 and toks[-2].is_word("where"):
        return True
    if first.is_word("ask") and len(toks) >= 6:
        words = [t.low for t in toks[:-1]]
        if words[:6] == ["ask", "the", "model", "for", "a", "verified"]:
            return True
        if "allowing" in words and words[-1] == "to":
            return True
    return False


def _check_blocks(lines, report=_raise, step=2):
    for line in lines:
        if line.terminator == ":" and not line.children and not line.broken:
            opens = _line_is_opener(line)
            colon = len(line.text) - 1
            lines_ahead = len(line.tokens) > 2 and line.tokens[-3].is_word("these") and line.tokens[-2].is_word("lines")
            if lines_ahead and not opens:
                report(EnglishError('"these lines:" needs its lines under it, each a quoted text, indented.', line,
                                    colon, 1, teach="these_lines"))
            elif not opens:
                report(EnglishError(
                    "This sentence does not open a block, so it ends with a period, not a colon.",
                    line, colon, 1, teach="no_colon", fix=swap(line, colon, colon + 1, "."),
                ))
            else:
                after, fix = line.after, None
                if (after is not None and after.indent == line.indent and not after.broken and after.tokens
                        and not after.tokens[0].is_word("otherwise", "to", "whenever", "use", "this", "there", "a", "an")
                        and not (after.tokens[0].is_word("if") and after.tokens[1].is_word("that"))):
                    raw = after.raw if after.raw is not None else after.text
                    fix = (after, " " * (line.indent + step) + raw.lstrip())
                report(EnglishError(
                    "This sentence ends with a colon, so it opens a block, but nothing is indented under it.",
                    line, colon, 1,
                    "Indent the sentences that belong to it under it.", teach="empty_block", fix=fix,
                ))
        _check_blocks(line.children, report, step)
