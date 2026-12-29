import tempfile
import unittest
from pathlib import Path

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class FakeModel:
    def __init__(self, reply="ok"):
        self.reply = reply

    def __call__(self, question, state, shape, complaint):
        return self.reply


class TestKindsInheritancePropertiesAndPermanence(unittest.TestCase):
    def test_kind_has_also_has_and_starts_with(self):
        src = (
            "A mood is one of calm, alert or fierce.\n"
            "A guardian has a post (text) and a level (number).\n"
            "A guardian also has a mood (mood) and some badges (list of text).\n"
            'A guardian starts with a post of "gate", a level of 1 and a mood of calm.\n'
            "There is a guardian called Ward.\n"
            "There is a guardian called Pike whose level is 5 and whose mood is alert.\n"
            'Add "iron" to Ward\'s badges.\n'
            'Say "{Ward\'s post}|{Ward\'s level}|{Ward\'s mood}|{the number of items in Ward\'s badges}".\n'
            'Say "{Pike\'s post}|{Pike\'s level}|{Pike\'s mood}|{the number of items in Pike\'s badges}".\n'
        )
        self.assertEqual(run_output(src), ["gate|1|calm|1", "gate|5|alert|0"])
        assert_clean_lint(self, src)

    def test_also_has_and_starts_with_ordering_refusals(self):
        for label, src in [
            (
                "also_has_after_thing",
                "A wizard has a level (number).\n"
                "There is a wizard called Merlin whose level is 9.\n"
                "A wizard also has a staff (text).\n",
            ),
            (
                "also_has_after_starts_with",
                "A wizard has a level (number).\n"
                "A wizard starts with a level of 1.\n"
                "A wizard also has a staff (text).\n",
            ),
            (
                "starts_with_after_thing",
                "A wizard has a level (number).\n"
                "There is a wizard called Merlin whose level is 9.\n"
                "A wizard starts with a level of 1.\n",
            ),
            (
                "duplicate_starts_with_prop",
                "A wizard has a level (number).\n"
                "A wizard starts with a level of 1.\n"
                "A wizard starts with a level of 2.\n",
            ),
            (
                "starts_with_fillin_refused",
                "Let n be 5.\n"
                "A wizard has a title (text).\n"
                'A wizard starts with a title of "{n}".\n',
            ),
            (
                "has_twice_on_same_kind",
                "A wizard has a level (number).\n"
                "A wizard has a title (text).\n",
            ),
            (
                "duplicate_property_in_also_has",
                "A wizard has a level (number).\n"
                "A wizard also has a level (number).\n",
            ),
            (
                "also_has_unknown_kind",
                "A phantom also has a level (number).\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_multi_word_kinds_up_to_12_words(self):
        twelve = "one two three four five six seven eight nine ten eleven twelve"
        src = (
            f"A {twelve} has a code (number).\n"
            f"There is a {twelve} called Alpha whose code is 7.\n"
            f"Say the number of {twelve}s.\n"
            f"For each {twelve}:\n"
            f"  Say its code.\n"
        )
        self.assertEqual(run_output(src), ["1", "7"])

        thirteen = twelve + " thirteen"
        src_13 = (
            f"A {thirteen} has a code (number).\n"
            f"There is a {thirteen} called Beta whose code is 8.\n"
        )
        assert_refused(self, src_13)

    def test_irregular_and_multi_word_plurals(self):
        src = (
            "A child (plural children) has an age (number).\n"
            "A store shelf (plural store shelves) has a capacity (number).\n"
            "A fox has a speed (number).\n"
            "A pony has a height (number).\n"
            "There is a child called Ada whose age is 8.\n"
            "There is a store shelf called Top whose capacity is 12.\n"
            "There is a fox called Reynard whose speed is 30.\n"
            "There is a pony called Pip whose height is 11.\n"
            'Say "{the number of children},{the number of store shelves},{the number of foxes},{the number of ponies}".\n'
        )
        self.assertEqual(run_output(src), ["1,1,1,1"])
        assert_clean_lint(self, src)

        assert_refused(
            self,
            "A child (plural children) has an age (number).\n"
            "Say the number of childs.\n",
        )
        assert_refused(
            self,
            "A child has an age (number).\n"
            "Say the number of children.\n",
            "plural",
        )

    def test_duplicate_kind_and_plural_collisions(self):
        for label, src in [
            (
                "bus_and_buse",
                "A bus has a route (number).\n"
                "A buse has a route (number).\n",
            ),
            (
                "ax_and_axe",
                "An ax has a weight (number).\n"
                "An axe has a weight (number).\n",
            ),
            (
                "sheep_plural_sheep",
                "A sheep (plural sheep) has a weight (number).\n",
            ),
            (
                "singular_equals_existing_plural",
                "A dragon has an age (number).\n"
                "A dragons has a size (number).\n",
            ),
            (
                "irregular_plural_equals_other_singular",
                "A deer has an age (number).\n"
                "A stag (plural deer) has an age (number).\n",
            ),
            (
                "shared_irregular_plural",
                "A mouse (plural mice) has a size (number).\n"
                "A vole (plural mice) has a size (number).\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_inheritance_chain_and_root_thing(self):
        src = (
            "A ghost is a kind of thing.\n"
            "A creature has an age (number).\n"
            "A creature starts with an age of 1.\n"
            "A creature is elder when its age is at least 50.\n"
            "The decade of a creature is its age / 10.\n"
            "A creature's age is never less than 0.\n"
            "A beast is a kind of creature.\n"
            "A beast has a claws (number).\n"
            "A drake is a kind of beast.\n"
            "A drake has a flame (number).\n"
            "There is a ghost called Casper.\n"
            "There is a drake called Ember whose age is 60, whose claws is 4 and whose flame is 9.\n"
            "There is a beast called Fang whose claws is 3.\n"
            'Say "{the number of ghosts}|{the number of creatures}|{the number of elder creatures}".\n'
            'Say "{Ember\'s decade}|{Fang\'s age}".\n'
        )
        self.assertEqual(run_output(src), ["1|2|1", "6|1"])
        assert_clean_lint(self, src)

        assert_runtime_error(
            self,
            "A creature has an age (number).\n"
            "A creature's age is never less than 0.\n"
            "A drake is a kind of creature.\n"
            "There is a drake called Ember whose age is 5.\n"
            "Subtract 10 from Ember's age.\n",
            "rule",
        )

    def test_subkind_refuses_redefining_parent_property_and_bad_parents(self):
        for label, src in [
            (
                "redefine_in_has",
                "A person has an age (number).\n"
                "A knight is a kind of person.\n"
                "A knight has an age (number).\n",
            ),
            (
                "redefine_in_also_has",
                "A person has an age (number).\n"
                "A knight is a kind of person.\n"
                "A knight has a rank (text).\n"
                "A knight also has an age (text).\n",
            ),
            (
                "redefine_grandparent_prop",
                "A creature has an age (number).\n"
                "A beast is a kind of creature.\n"
                "A drake is a kind of beast.\n"
                "A drake has an age (number).\n",
            ),
            (
                "unknown_parent",
                "A drake is a kind of nonexistent.\n",
            ),
            (
                "extend_record",
                "A point is a record with an x (number).\n"
                "A pixel is a kind of point.\n",
            ),
            (
                "extend_choice_set",
                "A mood is one of calm or wild.\n"
                "A supermood is a kind of mood.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_is_a_kind_narrowing_including_optional_vars_and_props(self):
        src = (
            "A person (plural people) has a rating (number).\n"
            "A paladin is a kind of person.\n"
            "A paladin has a crest (text).\n"
            "A bard is a kind of person.\n"
            "A bard has a lute (text).\n"
            "A party has a leader (person, if any).\n"
            'There is a paladin called Roland whose rating is 9 and whose crest is "Sun".\n'
            'There is a bard called Lyra whose rating is 6 and whose lute is "Oak".\n'
            "There is a party called Guild whose leader is Roland.\n"
            "There is a party called Empty.\n"
            "For each party:\n"
            "  If its leader is a paladin:\n"
            '    Say "paladin:{its leader\'s crest}".\n'
            "  Otherwise:\n"
            '    Say "not paladin".\n'
            "Let guest (person, if any) be Lyra.\n"
            "If guest is a bard:\n"
            '  Say "bard:{guest\'s lute}".\n'
            "Let inline_crest be Guild's leader's crest if Guild's leader is a paladin, otherwise \"none\".\n"
            "Say inline_crest.\n"
        )
        self.assertEqual(
            run_output(src),
            ["paladin:Sun", "not paladin", "bard:Oak", "Sun"],
        )

        assert_refused(
            self,
            "A person has an age (number).\n"
            "A paladin is a kind of person.\n"
            "A paladin has a crest (text).\n"
            'There is a paladin called Roland whose age is 30 and whose crest is "Sun".\n'
            "Let who (person) be Roland.\n"
            "Say who's crest.\n",
        )

    def test_some_plural_properties_valid_and_refused(self):
        src = (
            "A bag has some items_list (list of text), some coins (number) and a some (number).\n"
            "There is a bag called Pack whose coins is 10 and whose some is 3.\n"
            'Add "rope" to Pack\'s items_list.\n'
            'Say "{Pack\'s coins}|{Pack\'s some}|{the number of items in Pack\'s items_list}".\n'
        )
        self.assertEqual(run_output(src), ["10|3|1"])

        for bad_prop in ("level", "boss", "status", "axis"):
            with self.subTest(prop=bad_prop):
                assert_refused(self, f"A hero has some {bad_prop} (text).\n")
                self.assertEqual(run_output(f'A hero has some {bad_prop} (number).\nSay "ok".\n'), ["ok"])

    def test_yes_or_no_property_refused(self):
        for label, src in [
            ("in_has", "A gate has an open (yes or no).\n"),
            ("in_also_has", "A gate has a width (number).\nA gate also has an open (yes or no).\n"),
            ("optional_yes_or_no", "A gate has an open (yes or no, if any).\n"),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src, "can be")

    def test_if_any_optional_properties_and_chained_nothing(self):
        src = (
            "A horse has a speed (number).\n"
            "A squire has a mount (horse, if any).\n"
            "There is a horse called Bolt whose speed is 40.\n"
            "There is a squire called Wat whose mount is Bolt.\n"
            "There is a squire called Tom.\n"
            'Say "{Tom\'s mount}|{Tom\'s mount\'s speed or else 0}".\n'
            'Say "{Wat\'s mount}|{Wat\'s mount\'s speed or else 0}".\n'
            "If Tom has no mount and Wat has a mount:\n"
            '  Say "checked".\n'
            "If Tom's mount is nothing and Wat's mount is not nothing:\n"
            '  Say "nothing checked".\n'
            "If Tom's mount is Bolt:\n"
            '  Say "wrong".\n'
            "If Tom's mount is not Bolt:\n"
            '  Say "safe is not".\n'
        )
        self.assertEqual(
            run_output(src),
            ["nothing|0", "Bolt|40", "checked", "nothing checked", "safe is not"],
        )
        assert_clean_lint(self, src)

        assert_refused(
            self,
            "A horse has a speed (number).\n"
            "A squire has a mount (horse, if any).\n"
            "There is a squire called Tom.\n"
            "Say Tom's mount's speed + 1.\n",
        )
        assert_refused(
            self,
            "A squire has a score (number, if any).\n"
            "There is a squire called Tom.\n"
            "If Tom's score is more than 0:\n"
            '  Say "x".\n',
        )

    def test_nothing_narrowing_across_control_flow_and_guards(self):
        src = (
            "A node has a label (text) and a next (node, if any).\n"
            'There is a node called Tail whose label is "C".\n'
            'There is a node called Middle whose label is "B" and whose next is Tail.\n'
            'There is a node called Head whose label is "A" and whose next is Middle.\n'
            "\n"
            "To work out the guarded (text) of a maybe (node, if any):\n"
            "  If the maybe is nothing:\n"
            '    The answer is "none".\n'
            "  The answer is the maybe's label.\n"
            "\n"
            "To inspect a maybe (node, if any):\n"
            '  If the maybe is nothing or the maybe\'s label is "Z":\n'
            '    Say "skip".\n'
            "    Stop.\n"
            "  Say the maybe's label.\n"
            "\n"
            "If Head has a next and Head's next has a next:\n"
            '  Say "{Head\'s next\'s label}->{Head\'s next\'s next\'s label}".\n'
            "If Tail's next is nothing:\n"
            '  Say "c end".\n'
            "Otherwise:\n"
            "  Say Tail's next's label.\n"
            "Let cur (node, if any) be Head.\n"
            'Let out be "".\n'
            "While cur is not nothing:\n"
            '  Set out to "{out}{cur\'s label}".\n'
            "  Set cur to cur's next.\n"
            "Say out.\n"
            "Say the guarded of Tail.\n"
            "Say the guarded of nothing.\n"
            "Inspect Middle.\n"
            "Inspect nothing.\n"
        )
        self.assertEqual(
            run_output(src),
            ["B->C", "c end", "ABC", "C", "none", "B", "skip"],
        )

    def test_nothing_narrowing_invalidation_after_verb_remove_or_whenever(self):
        verb_invalidates = (
            "A horse has a speed (number).\n"
            "A squire has a mount (horse, if any).\n"
            "There is a horse called Bolt whose speed is 40.\n"
            "There is a squire called Wat whose mount is Bolt.\n"
            "To dismount:\n"
            "  Set Wat's mount to nothing.\n"
            "If Wat has a mount:\n"
            "  Dismount.\n"
            "  Say Wat's mount's speed + 1.\n"
        )
        assert_refused(self, verb_invalidates)

        remove_invalidates = (
            "A horse has a speed (number).\n"
            "A squire has a mount (horse, if any).\n"
            "There is a horse called Bolt whose speed is 40.\n"
            "There is a squire called Wat whose mount is Bolt.\n"
            "If Wat has a mount:\n"
            "  Remove Bolt.\n"
            "  Say Wat's mount's speed + 1.\n"
        )
        assert_refused(self, remove_invalidates)

        whenever_invalidates = (
            "A horse has a speed (number).\n"
            "A squire has a mount (horse, if any) and a gold (number).\n"
            "There is a horse called Bolt whose speed is 40.\n"
            "There is a squire called Wat whose mount is Bolt and whose gold is 0.\n"
            "A squire is rich when its gold is at least 10.\n"
            "Whenever a squire becomes rich:\n"
            "  Set the squire's mount to nothing.\n"
            "If Wat has a mount:\n"
            "  Add 20 to Wat's gold.\n"
            "  Say Wat's mount's speed + 1.\n"
        )
        assert_refused(self, whenever_invalidates)

        loop_mutation_invalidates = (
            "A squire has a bonus (number, if any).\n"
            "There is a squire called Wat whose bonus is 5.\n"
            "If Wat has a bonus:\n"
            "  Repeat 2 times:\n"
            "    Say Wat's bonus + 1.\n"
            "    Set Wat's bonus to nothing.\n"
        )
        assert_refused(self, loop_mutation_invalidates)

    def test_permanent_property_refused_on_all_mutations(self):
        for label, src in [
            (
                "set",
                "A badge has a permanent code (text).\n"
                'There is a badge called B1 whose code is "X".\n'
                'Set B1\'s code to "Y".\n',
            ),
            (
                "add_number",
                "A badge has a permanent serial_num (number).\n"
                "There is a badge called B1 whose serial_num is 1.\n"
                "Add 1 to B1's serial_num.\n",
            ),
            (
                "subtract_number",
                "A badge has a permanent serial_num (number).\n"
                "There is a badge called B1 whose serial_num is 5.\n"
                "Subtract 1 from B1's serial_num.\n",
            ),
            (
                "multiply_number",
                "A badge has a permanent serial_num (number).\n"
                "There is a badge called B1 whose serial_num is 5.\n"
                "Multiply B1's serial_num by 2.\n",
            ),
            (
                "divide_number",
                "A badge has a permanent serial_num (number).\n"
                "There is a badge called B1 whose serial_num is 10.\n"
                "Divide B1's serial_num by 2.\n",
            ),
            (
                "add_to_list",
                "A badge has some permanent tags (list of text).\n"
                'There is a badge called B1 whose tags are a list of "a".\n'
                'Add "b" to B1\'s tags.\n',
            ),
            (
                "remove_from_list",
                "A badge has some permanent tags (list of text).\n"
                'There is a badge called B1 whose tags are a list of "a".\n'
                'Remove "a" from B1\'s tags.\n',
            ),
            (
                "set_item_of_list",
                "A badge has some permanent tags (list of text).\n"
                'There is a badge called B1 whose tags are a list of "a".\n'
                'Set item 1 of B1\'s tags to "b".\n',
            ),
            (
                "set_except",
                "A badge has a permanent code (text).\n"
                'There is a badge called B1 whose code is "X".\n'
                'Set B1\'s code to "X", except:\n'
                '  Use "Y" for "X".\n',
            ),
            (
                "keep",
                "A badge has a permanent code (text) and a num (number).\n"
                'There is a badge called B1 whose code is "X" and whose num is 1.\n'
                'Keep each badge\'s code as "{its num}".\n',
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src, "permanent")

    def test_permanent_refused_on_record_field(self):
        assert_refused(
            self,
            "A point is a record with a permanent x (number).\n",
            "permanent",
        )
        assert_refused(
            self,
            "A point is a record with:\n"
            "  a permanent x (number).\n",
            "permanent",
        )

    def test_permanent_if_any_entity_ref_refuses_remove_on_target(self):
        src = (
            "A team has a title (text).\n"
            "A member has a permanent team (team, if any).\n"
            'There is a team called Alpha whose title is "Alpha".\n'
            'There is a team called Beta whose title is "Beta".\n'
            "There is a member called Sam whose team is Alpha.\n"
            "There is a member called Lou.\n"
            "Remove Beta.\n"
            "Try:\n"
            "  Remove Alpha.\n"
            "If that fails because of a refused removal:\n"
            '  Say "blocked:{Sam\'s team}".\n'
        )
        self.assertEqual(run_output(src), ["blocked:Alpha"])

    def test_permanent_inherited_in_subkind_cannot_be_mutated(self):
        src = (
            "A vessel has a permanent hull_id (text).\n"
            "A frigate is a kind of vessel.\n"
            "A frigate has a cannons (number).\n"
            'There is a frigate called Defiant whose hull_id is "H-1" and whose cannons is 12.\n'
            'Set Defiant\'s hull_id to "H-2".\n'
        )
        assert_refused(self, src, "permanent")

    def test_private_and_confidential_readable_internally_and_sibling_safe(self):
        src = (
            "A user has a title (text), a private secret_code (text) and a confidential pin (number).\n"
            'There is a user called Ada whose title is "Ada", whose secret_code is "s3cr3t" and whose pin is 1234.\n'
            'If Ada\'s secret_code is "s3cr3t" and Ada\'s pin is 1234:\n'
            '  Say "ok:{Ada\'s title}".\n'
            "Let pub_json be the json of (Ada's title).\n"
            "Say pub_json.\n"
        )
        self.assertEqual(run_output(src), ["ok:Ada", '"Ada"'])
        assert_clean_lint(self, src)

    def test_private_refused_at_json_and_fail_because(self):
        for label, src in [
            (
                "json_of_private_prop",
                "A user has a private secret (text).\n"
                'There is a user called Ada whose secret is "x".\n'
                "Say the json of (Ada's secret).\n",
            ),
            (
                "json_of_confidential_prop",
                "A user has a confidential secret (text).\n"
                'There is a user called Ada whose secret is "x".\n'
                "Say the json of (Ada's secret).\n",
            ),
            (
                "json_of_whole_entity_with_private",
                "A user has a title (text) and a private secret (text).\n"
                'There is a user called Ada whose title is "Ada" and whose secret is "x".\n'
                "Say the json of Ada.\n",
            ),
            (
                "fail_because_with_private",
                "A user has a private secret (text).\n"
                'There is a user called Ada whose secret is "x".\n'
                'Fail because "leaked {Ada\'s secret}".\n',
            ),
            (
                "or_else_fail_because_with_private",
                "A user has a private secret (text) and a note (text, if any).\n"
                'There is a user called Ada whose secret is "x".\n'
                'Let v be Ada\'s note or else fail because "bad {Ada\'s secret}".\n',
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src, "private")

    def test_private_refused_at_file_writes_and_non_private_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = str(Path(tmp, "out.txt")).replace("\\", "/")
            for label, src in [
                (
                    "write_to_file",
                    "A user has a private secret (text).\n"
                    'There is a user called Ada whose secret is "x".\n'
                    f'Write Ada\'s secret to the file "{out_path}".\n',
                ),
                (
                    "add_to_file",
                    "A user has a confidential secret (text).\n"
                    'There is a user called Ada whose secret is "x".\n'
                    f'Add Ada\'s secret to the file "{out_path}".\n',
                ),
                (
                    "store_into_public_prop",
                    "A user has a private secret (text) and a bio (text).\n"
                    'There is a user called Ada whose secret is "x" and whose bio is "".\n'
                    "Set Ada's bio to Ada's secret.\n",
                ),
                (
                    "init_public_prop_from_private",
                    "A user has a private secret (text) and a bio (text).\n"
                    'There is a user called Ada whose secret is "x" and whose bio is "".\n'
                    'There is a user called Bob whose secret is "y" and whose bio is Ada\'s secret.\n',
                ),
                (
                    "add_private_to_public_list_prop",
                    "A user has a private secret (text) and some notes (list of text).\n"
                    'There is a user called Ada whose secret is "x".\n'
                    "Add Ada's secret to Ada's notes.\n",
                ),
                (
                    "store_into_private_prop_allowed_check",
                    "A user has a private secret (text) and a bio (text).\n"
                    'There is a user called Ada whose secret is "x" and whose bio is "".\n'
                    "Set Ada's bio to (Ada's secret trimmed).\n",
                ),
            ]:
                with self.subTest(label=label):
                    assert_refused(self, src, "private")

        allowed_private_to_private = (
            "A user has a private secret (text) and a confidential backup (text).\n"
            'There is a user called Ada whose secret is "x" and whose backup is "".\n'
            "Set Ada's backup to Ada's secret.\n"
            'If Ada\'s backup is "x":\n'
            '  Say "copied privately".\n'
        )
        self.assertEqual(run_output(allowed_private_to_private), ["copied privately"])

    def test_private_refused_through_worked_out_props_and_subkind(self):
        for label, src in [
            (
                "worked_out_prop_launder",
                "A user has a private secret (text).\n"
                "The shadow of a user is its secret.\n"
                'There is a user called Ada whose secret is "x".\n'
                "Say the json of (Ada's shadow).\n",
            ),
            (
                "subkind_inherits_private",
                "A user has a private secret (text).\n"
                "An admin is a kind of user.\n"
                'There is an admin called Root whose secret is "top".\n'
                "Say the json of (Root's secret).\n",
            ),
            (
                "inline_conditional_taint",
                "A user has a private secret (text).\n"
                'There is a user called Ada whose secret is "x".\n'
                'Let v be Ada\'s secret if 1 is 1, otherwise "clean".\n'
                "Say the json of v.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src, "private")

    def test_private_on_record_field_and_union_payload(self):
        rec_safe = (
            "A credential is a record with a label (text) and a private key (text).\n"
            'Let c be a credential whose label is "prod" and whose key is "k99".\n'
            "Say the json of (c's label).\n"
        )
        self.assertEqual(run_output(rec_safe), ['"prod"'])

        rec_leak = (
            "A credential is a record with a label (text) and a private key (text).\n"
            'Let c be a credential whose label is "prod" and whose key is "k99".\n'
            "Say the json of (c's key).\n"
        )
        assert_refused(self, rec_leak, "private")

        union_leak = (
            "An auth is one of:\n"
            "  guest.\n"
            "  signed with a label (text) and a confidential hash (text).\n"
            'Let tok (auth) be signed whose label is "u1" and whose hash is "h1".\n'
            "Depending on tok:\n"
            "  For signed:\n"
            "    Say the json of (tok's hash).\n"
            "  For guest:\n"
            '    Say "g".\n'
        )
        assert_refused(self, union_leak, "private")

    def test_private_and_permanent_combined_modifier(self):
        src = (
            "A vault has a permanent private key (text) and a label (text).\n"
            'There is a vault called V1 whose key is "K-1" and whose label is "Main".\n'
            'If V1\'s key is "K-1":\n'
            "  Say V1's label.\n"
        )
        self.assertEqual(run_output(src), ["Main"])

        assert_refused(
            self,
            "A vault has a permanent private key (text).\n"
            'There is a vault called V1 whose key is "K-1".\n'
            'Set V1\'s key to "K-2".\n',
            "permanent",
        )
        assert_refused(
            self,
            "A vault has a permanent private key (text).\n"
            'There is a vault called V1 whose key is "K-1".\n'
            "Say the json of (V1's key).\n",
            "private",
        )


if __name__ == "__main__":
    unittest.main()
