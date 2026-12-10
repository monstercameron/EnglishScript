import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TestVariablesScopingAndDisambiguation(unittest.TestCase):
    def test_let_always_set_and_arithmetic_mutations(self):
        src = (
            "Let the tax rate always be 10%.\n"
            "Let the total be 10.\n"
            "Add 5 to the total.\n"
            "Subtract 1 from the total.\n"
            "Multiply the total by 2.\n"
            "Divide the total by 4.\n"
            "Let label (text, if any) be nothing.\n"
            'Set label to "done".\n'
            'Say "{the total}|{the tax rate of $50}|{label}".\n'
        )
        self.assertEqual(run_output(src), ["7|$5|done"])
        assert_clean_lint(self, src)

    def test_let_always_and_immutable_target_refusals(self):
        for label, src in [
            (
                "set_always_var",
                "Let the cap always be 10.\n"
                "Set the cap to 20.\n",
            ),
            (
                "add_always_var",
                "Let the cap always be 10.\n"
                "Add 1 to the cap.\n",
            ),
            (
                "subtract_always_var",
                "Let the cap always be 10.\n"
                "Subtract 1 from the cap.\n",
            ),
            (
                "multiply_always_var",
                "Let the cap always be 10.\n"
                "Multiply the cap by 2.\n",
            ),
            (
                "divide_always_var",
                "Let the cap always be 10.\n"
                "Divide the cap by 2.\n",
            ),
            (
                "let_nothing_without_type",
                "Let missing be nothing.\n",
            ),
            (
                "set_type_mismatch",
                "Let x be 5.\n"
                'Set x to "five".\n',
            ),
            (
                "set_verb_role",
                "To bump a count (number):\n"
                "  Set the count to 9.\n",
            ),
            (
                "set_loop_var",
                "Let nums be a list of 1 and 2.\n"
                "For each n in nums:\n"
                "  Set n to 9.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_set_except_ordering_guards_lazy_eval_and_list_item(self):
        src = (
            "Let score be 0.\n"
            "Set score to 10, except:\n"
            "  Use 20 for 10 when score is 0.\n"
            "  Use 30 for 10.\n"
            "Say score.\n"
            "Let scores be a list of 1, 2 and 3.\n"
            "Set item 2 of scores to 20, except:\n"
            "  Use 99 for 20 when score is 20.\n"
            'Say scores joined with ",".\n'
            "Let denom be 0.\n"
            "Let safe be 5.\n"
            "Set safe to 1, except:\n"
            "  Use 7 for 1.\n"
            "  Use (1 / denom) for 1.\n"
            "Say safe.\n"
        )
        self.assertEqual(run_output(src), ["20", "1,99,3", "7"])
        assert_clean_lint(self, src)

        assert_refused(
            self,
            "Let x be 1.\n"
            "Set x to 10, except:\n"
            '  Use "bad" for 10.\n',
        )
        assert_refused(
            self,
            "Let x be 1.\n"
            "Set x to 10, except:\n"
            '  Use 2 for "ten".\n',
        )

    def test_no_shadowing_and_block_scoping(self):
        good = (
            "If 1 is 1:\n"
            "  Let temp be 10.\n"
            "  Say temp.\n"
            "If 2 is 2:\n"
            "  Let temp be 20.\n"
            "  Say temp.\n"
        )
        self.assertEqual(run_output(good), ["10", "20"])
        assert_clean_lint(self, good)

        for label, src in [
            (
                "duplicate_top_level_let",
                "Let total be 1.\n"
                "Let total be 2.\n",
            ),
            (
                "inner_shadows_outer_top_var",
                "Let total be 1.\n"
                "If 1 is 1:\n"
                "  Let total be 2.\n",
            ),
            (
                "inner_shadows_outer_block_var",
                "If 1 is 1:\n"
                "  Let x be 1.\n"
                "  If 2 is 2:\n"
                "    Let x be 2.\n",
            ),
            (
                "var_dies_after_block",
                "If 1 is 1:\n"
                "  Let local_only be 5.\n"
                "Say local_only.\n",
            ),
            (
                "verb_local_shadows_role",
                "To act on a count (number):\n"
                "  Let count be 5.\n",
            ),
            (
                "loop_local_shadows_loop_var",
                "Let nums be a list of 1 and 2.\n"
                "For each n in nums:\n"
                "  Let n be 5.\n",
            ),
            (
                "var_shadows_named_thing",
                "A dragon has an age (number).\n"
                "There is a dragon called Smaug whose age is 771.\n"
                "Let Smaug be 5.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_kind_name_variable_rules_inside_block_vs_top_level(self):
        good = (
            "A dragon has an age (number).\n"
            "To hatch:\n"
            "  Let the dragon be a new dragon whose age is 0.\n"
            "  Say the dragon's age.\n"
            "Hatch.\n"
            "If 1 is 1:\n"
            "  Let the dragon be a new dragon whose age is 3.\n"
            "  Say the dragon's age.\n"
        )
        self.assertEqual(run_output(good), ["0", "3"])

        for label, src in [
            (
                "kind_name_wrong_type_in_block",
                "A dragon has an age (number).\n"
                "If 1 is 1:\n"
                "  Let the dragon be 5.\n",
            ),
            (
                "kind_name_wrong_kind_in_block",
                "A dragon has an age (number).\n"
                "A knight has a courage (number).\n"
                "There is a knight called Gawain whose courage is 8.\n"
                "If 1 is 1:\n"
                "  Let the dragon be Gawain.\n",
            ),
            (
                "kind_name_at_top_level_even_right_kind",
                "A dragon has an age (number).\n"
                "Let the dragon be a new dragon whose age is 1.\n",
            ),
            (
                "kind_name_at_top_level_number",
                "A dragon has an age (number).\n"
                "Let the dragon be 5.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_the_prop_of_owner_vs_in_scope_variable_ambiguity_refusal(self):
        ambig_role = (
            "A knight has a rank (number).\n"
            "There is a knight called Gawain whose rank is 1.\n"
            "To review a rank (number):\n"
            "  Say the rank of Gawain.\n"
        )
        assert_refused(self, ambig_role)

        ambig_var = (
            "A knight has a rank (number).\n"
            "There is a knight called Gawain whose rank is 1.\n"
            "Let rank be 9.\n"
            "Say the rank of Gawain.\n"
        )
        assert_refused(self, ambig_var)

        disambiguated = (
            "A knight has a rank (number).\n"
            "There is a knight called Gawain whose rank is 1.\n"
            "Let rank be 9.\n"
            'Say "{Gawain\'s rank}|{rank}".\n'
        )
        self.assertEqual(run_output(disambiguated), ["1|9"])

    def test_phrase_boundary_disambiguation_starts_with_joined_with_is_in(self):
        src = (
            'Let the word be "apple".\n'
            "Let the word starts be 1.\n"
            'If the word starts with "a":\n'
            "  Say the word starts.\n"
            "\n"
            "Let the scores be a list of 3, 1 and 2.\n"
            "Let the scores joined be 99.\n"
            'Say the scores joined with ", ".\n'
            "Say the scores joined.\n"
            "\n"
            "Let item_val be 3.\n"
            "If item_val is in the scores:\n"
            '  Say "in_list".\n'
        )
        self.assertEqual(run_output(src), ["1", "3, 1, 2", "99", "in_list"])

    def test_phrase_boundary_disambiguation_in_order_of_where_converted_to_same_values(self):
        src = (
            "A knight has a courage (number).\n"
            "There is a knight called Gawain whose courage is 8.\n"
            "There is a knight called Robin whose courage is 2.\n"
            "Let the roster be all knights.\n"
            "Let the roster where be 77.\n"
            "Let brave ones be (the roster where its courage is more than 5).\n"
            'Say "{the number of items in brave ones}|{the roster where}".\n'
            "\n"
            "Let the price be €10.\n"
            "Let the price converted be 44.\n"
            "Let usd_price be the price converted to USD at 1.2.\n"
            'Say "{usd_price}|{the price converted}".\n'
            "\n"
            "Let first_k be Gawain.\n"
            "Let second_k be Robin.\n"
            "If first_k has the same values as second_k:\n"
            '  Say "wrong".\n'
            "Otherwise:\n"
            '  Say "diff_values".\n'
            "\n"
            "Let ordered be the roster in order of courage.\n"
            "Say the first of ordered.\n"
        )
        self.assertEqual(run_output(src), ["1|77", "$12|44", "diff_values", "Robin"])

    def test_phrase_boundary_disambiguation_unbracketed_where_in_let(self):
        src = (
            "A knight has a courage (number).\n"
            "There is a knight called Gawain whose courage is 8.\n"
            "There is a knight called Robin whose courage is 2.\n"
            "Let the roster be all knights.\n"
            "Let the roster where be 77.\n"
            "Let brave ones be the roster where its courage is more than 5.\n"
            'Say "{the number of items in brave ones}|{the roster where}".\n'
        )
        self.assertEqual(run_output(src), ["1|77"])

    def test_double_reading_ambiguity_refusals(self):
        for label, src in [
            (
                "rounded_ambiguity",
                "Let x be 5.\n"
                "Let x rounded be 10.\n"
                "Say x rounded.\n",
            ),
            (
                "trimmed_ambiguity",
                'Let the word be "apple".\n'
                'Let the word trimmed be "apple".\n'
                'If the word trimmed is "apple":\n'
                '  Say "both".\n',
            ),
            (
                "total_of_ambiguity_with_worked_out",
                "To work out the total (number) of a nums (list of numbers):\n"
                "  The answer is 42.\n"
                "Let xs be a list of 1 and 2.\n"
                "Say the total of xs.\n",
            ),
            (
                "blank_line_ambiguity",
                'Let the blank line be "hello".\n'
                "Say a blank line.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src, "two ways")

    def test_reserved_words_refused_in_all_groups(self):
        reserved_samples = [
            "a",
            "an",
            "the",
            "it",
            "its",
            "they",
            "them",
            "their",
            "let",
            "set",
            "add",
            "subtract",
            "multiply",
            "divide",
            "say",
            "if",
            "repeat",
            "while",
            "there",
            "stop",
            "skip",
            "end",
            "now",
            "remove",
            "ask",
            "write",
            "try",
            "fail",
            "use",
            "whenever",
            "number",
            "money",
            "text",
            "percent",
            "yes",
            "no",
            "list",
            "of",
            "is",
            "are",
            "be",
            "has",
            "called",
            "whose",
            "when",
            "each",
            "all",
            "otherwise",
            "example",
            "name",
            "nothing",
            "any",
            "else",
            "answer",
            "whether",
            "can",
            "in",
            "new",
            "reply",
            "problem",
            "items",
            "becomes",
            "not",
            "and",
            "or",
            "never",
            "always",
            "than",
            "less",
            "more",
            "greater",
            "least",
            "most",
            "divisible",
            "plus",
            "minus",
            "times",
            "divided",
            "with",
            "to",
            "from",
            "against",
            "for",
            "by",
            "on",
            "at",
            "into",
            "onto",
            "about",
            "over",
            "under",
            "as",
            "through",
            "toward",
            "towards",
            "upon",
        ]
        for word in reserved_samples:
            with self.subTest(word=word):
                assert_refused(self, f"Let {word} be 1.\n")

    def test_reserved_word_inside_multi_word_name_refused(self):
        for label, src in [
            ("reserved_in_var", "Let red with blue be 1.\n"),
            ("reserved_in_kind", "A dark and stormy has a size (number).\n"),
            ("reserved_in_prop", "A box has a number of sides (number).\n"),
            ("reserved_in_thing", "A box has a size (number).\nThere is a box called Box with Lid whose size is 1.\n"),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_free_contextual_words_allowed_as_names(self):
        free_words = [
            "total",
            "item",
            "first",
            "last",
            "second",
            "minute",
            "model",
            "judge",
            "keep",
            "these",
            "round",
            "program",
            "file",
            "letter",
            "length",
            "words",
            "lines",
            "chapter",
            "book",
            "library",
            "shares",
            "only",
            "settled",
            "either",
            "way",
            "because",
            "joined",
            "empty",
            "remainder",
            "rounded",
            "nearest",
            "power",
            "square",
            "root",
            "larger",
            "smaller",
            "absolute",
            "value",
            "starts",
            "ends",
            "comes",
            "before",
            "after",
            "plural",
            "done",
            "fails",
            "chance",
            "verdict",
            "grade",
            "likelihood",
            "means",
            "also",
            "some",
            "next",
            "choice",
            "between",
            "blank",
            "line",
            "looks",
            "like",
            "matches",
            "match",
            "digit",
            "space",
            "capital",
            "small",
            "quote",
            "anything",
            "thing",
            "kind",
        ]
        lines = []
        for idx, word in enumerate(free_words, start=1):
            lines.append(f"Let {word} be {idx}.")
        lines.append(f'Say "{{total}},{{item}},{{first}},{{last}},{{second}},{{minute}},{{model}},{{judge}},{{keep}},{{these}}".')
        src = "\n".join(lines) + "\n"
        self.assertEqual(run_output(src), ["1,2,3,4,5,6,7,8,9,10"])

    def test_free_contextual_words_as_kind_and_property_names(self):
        src = (
            "A model has a total (number), a first (text) and a judge (number).\n"
            'There is a model called Alpha whose total is 12, whose first is "hi" and whose judge is 9.\n'
            'Say "{Alpha\'s total}|{Alpha\'s first}|{Alpha\'s judge}".\n'
        )
        self.assertEqual(run_output(src), ["12|hi|9"])

    def test_compound_mutation_division_by_zero_and_type_errors(self):
        assert_runtime_error(
            self,
            "Let x be 10.\n"
            "Divide x by 0.\n",
            "zero",
        )
        assert_refused(
            self,
            'Let s be "hi".\n'
            'Add "there" to s.\n',
        )
        assert_refused(
            self,
            "Let x be 5.\n"
            "Add $1 to x.\n",
        )
        assert_refused(
            self,
            "Let p be $10.\n"
            "Multiply p by $2.\n",
        )

    def test_variable_with_optional_the_prefix_interchangeable(self):
        src = (
            "Let the score be 5.\n"
            "Add 3 to score.\n"
            "Set the score to score * 2.\n"
            'Say "{score}|{the score}".\n'
        )
        self.assertEqual(run_output(src), ["16|16"])
        assert_clean_lint(self, src)

    def test_sibling_branch_scoping_and_try_block_scoping(self):
        src = (
            "If 1 is 2:\n"
            "  Let branch_val be 10.\n"
            "  Say branch_val.\n"
            "Otherwise:\n"
            "  Let branch_val be 20.\n"
            "  Say branch_val.\n"
            "Try:\n"
            "  Let inner_val be 5.\n"
            '  Fail because "boom".\n'
            "If that fails:\n"
            "  Let inner_val be 99.\n"
            "  Say inner_val.\n"
        )
        self.assertEqual(run_output(src), ["20", "99"])

        assert_refused(
            self,
            "Try:\n"
            "  Let inner_only be 5.\n"
            '  Fail because "boom".\n'
            "If that fails:\n"
            "  Say inner_only.\n",
        )

    def test_set_except_fallback_and_property_target_and_single_base_eval(self):
        src = (
            "A knight has a purse (money).\n"
            "There is a knight called Gawain whose purse is $10.\n"
            "Set Gawain's purse to $50, except:\n"
            "  Use $99 for $20.\n"
            "Say Gawain's purse.\n"
            "Let calls be 0.\n"
            "To work out the tag (number) of a n (number):\n"
            "  The answer is the n + 1.\n"
            "Let result be 0.\n"
            "Set result to (the tag of 4), except:\n"
            "  Use 100 for 5 when calls is 1.\n"
            "  Use 200 for 5.\n"
            "Say result.\n"
        )
        self.assertEqual(run_output(src), ["$50", "200"])

    def test_multi_word_variable_up_to_12_words_and_13_word_refusal(self):
        twelve = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu"
        src = (
            f"Let {twelve} be 42.\n"
            f"Add 8 to {twelve}.\n"
            f"Say {twelve}.\n"
        )
        self.assertEqual(run_output(src), ["50"])

        thirteen = twelve + " nu"
        assert_refused(
            self,
            f"Let {thirteen} be 1.\n"
            f"Say {thirteen}.\n",
        )


if __name__ == "__main__":
    unittest.main()
