import unittest

from englishscript import EnglishError, compile_source


class ComponentSlotTests(unittest.TestCase):
    def test_two_instances_fill_each_named_slot_with_distinct_children(self):
        source = '''Use the page library.
A look called Body Look has:
  Background is "#fff".
A modal box is a kind of panel.
A modal box has slots body and actions.
Inside each modal box:
  Place body here, dressed as Body Look.
  Place actions here.
There is a modal box called First whose title is "First".
There is a modal box called Second whose title is "Second".
Inside First:
  Inside body:
    There is a paragraph called First Message whose wording is "alpha".
  Inside actions:
    There is a button called First Action whose label is "one".
Inside Second:
  Inside body:
    There is a paragraph called Second Message whose wording is "beta".
  Inside actions:
    There is a button called Second Action whose label is "two".
'''
        world = compile_source(source).run(lambda _: None, testing=True)
        first, second = world.named["first"], world.named["second"]
        first_slots, second_slots = world.component_slots[id(first)], world.component_slots[id(second)]
        self.assertIsNot(first_slots["body"], second_slots["body"])
        self.assertEqual(first_slots["body"].fields["look"], "body look")
        self.assertIs(first_slots["body"], world.named["first message"].fields["panel"])
        self.assertIs(second_slots["body"], world.named["second message"].fields["panel"])
        self.assertIs(first_slots["actions"], world.named["first action"].fields["panel"])
        self.assertIs(second_slots["actions"], world.named["second action"].fields["panel"])
        self.assertEqual(
            {thing.name for thing in world.thing_parts[id(first)]},
            {"First's body", "First's actions", "First Message", "First Action"},
        )
        self.assertEqual(
            {thing.name for thing in world.thing_parts[id(second)]},
            {"Second's body", "Second's actions", "Second Message", "Second Action"},
        )

    def test_component_must_place_every_declared_slot_once(self):
        missing = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body and actions.
Inside each modal box:
  Place body here.
'''
        duplicate = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
  Place body here.
'''
        with self.assertRaisesRegex(EnglishError, 'does not place its declared slot "actions"'):
            compile_source(missing)
        with self.assertRaisesRegex(EnglishError, 'placed more than once'):
            compile_source(duplicate)

    def test_instance_must_fill_every_declared_slot_once(self):
        missing = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body and actions.
Inside each modal box:
  Place body here.
  Place actions here.
There is a modal box called First.
Inside First:
  Inside body:
    There is a paragraph called Message whose wording is "x".
'''
        duplicate = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
There is a modal box called First.
Inside First:
  Inside body:
    There is a paragraph called Message whose wording is "x".
  Inside body:
    There is a paragraph called Other whose wording is "y".
'''
        with self.assertRaisesRegex(EnglishError, 'slot "actions" has not been filled'):
            compile_source(missing)
        with self.assertRaisesRegex(EnglishError, 'filled more than once'):
            compile_source(duplicate)

    def test_named_instance_cannot_omit_its_slot_block(self):
        source = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
There is a modal box called First.
'''
        with self.assertRaisesRegex(EnglishError, 'needs an "Inside" block'):
            compile_source(source)

    def test_slot_declaration_without_any_component_layout_fails_at_compile_time(self):
        source = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
There is a modal box called First.
Inside First:
  Inside body:
    There is a paragraph called Message whose wording is "x".
'''
        with self.assertRaisesRegex(EnglishError, 'no component layout places it'):
            compile_source(source)

    def test_slot_declarations_and_fills_cannot_be_conditional_or_suspend(self):
        conditional_placement = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  If 1 is 1:
    Place body here.
'''
        conditional_fill = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
There is a modal box called First.
Inside First:
  If 1 is 1:
    Inside body:
      There is a paragraph called Message whose wording is "x".
'''
        suspended_fill = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
There is a modal box called First.
Inside First:
  Inside body:
    Wait for 1 second.
    There is a paragraph called Message whose wording is "x".
'''
        with self.assertRaisesRegex(EnglishError, 'directly inside its component'):
            compile_source(conditional_placement)
        with self.assertRaisesRegex(EnglishError, 'directly inside its named component'):
            compile_source(conditional_fill)
        with self.assertRaisesRegex(EnglishError, 'cannot wait'):
            compile_source(suspended_fill)

    def test_slot_filling_inside_an_uncalled_verb_is_not_counted(self):
        source = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
There is a modal box called First.
To fill the modal later:
  Inside First:
    Inside body:
      There is a paragraph called Message whose wording is "x".
'''
        with self.assertRaisesRegex(EnglishError, "top-level .*Inside.*block"):
            compile_source(source)

    def test_entire_slot_filling_block_inside_condition_is_not_counted(self):
        source = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
There is a modal box called First whose title is "First".
If First's title is "First":
  Inside First:
    Inside body:
      There is a paragraph called Message whose wording is "x".
'''
        with self.assertRaisesRegex(EnglishError, "top-level .*Inside.*block"):
            compile_source(source)

    def test_direct_slots_allow_nonstandard_indentation_depth(self):
        source = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
    Place body here.
There is a modal box called First.
Inside First:
    Inside body:
        There is a paragraph called Message whose wording is "x".
'''
        world = compile_source(source).run(lambda _: None, testing=True)
        self.assertIs(world.component_slots[id(world.named["first"])]["body"],
                      world.named["message"].fields["panel"])

    def test_private_text_cannot_be_projected_into_a_public_slot(self):
        source = '''Use the page library.
A modal box is a kind of panel.
A modal box has slots body.
Inside each modal box:
  Place body here.
A customer has a confidential secret (text).
There is a customer called Ada whose secret is "salary".
There is a modal box called First.
Inside First:
  Inside body:
    There is a paragraph called Salary whose wording is Ada's secret.
'''
        with self.assertRaisesRegex(EnglishError, 'public panel') as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")


if __name__ == "__main__":
    unittest.main()
