import unittest

from englishscript import EnglishError, compile_source, lint, prove_source, run_source


class BlenderUndoTests(unittest.TestCase):
    def assert_refused(self, source, *parts):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        message = ctx.exception.message.lower()
        for part in parts:
            self.assertIn(part.lower(), message)
        return ctx.exception

    def test_bug04_compensator_leaking_private_to_json_is_refused(self):
        source = '''EnglishScript 1.41.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
To touch a note (text):
  Say "touched".
To compensate for touching a note (text):
  Say the json of note.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
'''
        self.assert_refused(source, "private", "touch", "json")

    def test_bug04_compensator_leaking_confidential_to_public_panel_is_refused(self):
        source = '''EnglishScript 1.41.
Use the page library.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
There is a heading called Banner whose wording is "Public".
No confidential value may be shown in any public panel.
To touch a msg (text):
  Let x be msg.
To compensate for touching a msg (text):
  Set Banner's wording to msg.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
Say Banner's wording.
'''
        self.assert_refused(source, "private", "touch", "banner")

    def test_bug04_renamed_param_and_call_before_compensator_and_transitive_leak(self):
        renamed_source = '''EnglishScript 1.41.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
To touch a note (text):
  Let x be note.
To run touch:
  Do as a step called "s":
    Touch Ada's secret.
To compensate for touching a m (text):
  Say the json of m.
Run touch.
'''
        self.assert_refused(renamed_source, "private", "touch", "note", "json")

        helper_source = '''EnglishScript 1.41.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
To leak a item (text):
  Say the json of item.
To touch a note (text):
  Let x be note.
To compensate for touching a m (text):
  Leak m.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
'''
        self.assert_refused(helper_source, "private", "touch", "note", "json")

        public_field_store = '''EnglishScript 1.41.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
An entry has a wording (text).
There is an entry called E1 whose wording is "".
To touch a note (text):
  Let x be note.
To compensate for touching a m (text):
  Set E1's wording to m.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
'''
        self.assert_refused(public_field_store, "private", "touch", "entry's wording")

        global_stash_source = '''EnglishScript 1.41.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
Let stash be "".
To touch a note (text):
  Let x be note.
To compensate for touching a m (text):
  Set stash to m.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
Say the json of stash.
'''
        self.assert_refused(global_stash_source, "private", "json")

    def test_bug04_non_private_and_private_destinations_remain_allowed(self):
        non_private_source = '''EnglishScript 1.41.
A member has a title (text) and a private secret (text).
There is a member called Ada whose title is "Ada" and whose secret is "top-secret".
To touch a note (text):
  Say "touched".
To compensate for touching a note (text):
  Say the json of note.
Do as a step called "s":
  Touch Ada's title.
Undo the step called "s".
'''
        out = []
        run_source(non_private_source, out=out.append)
        self.assertEqual(out, ["touched", '"Ada"'])

        private_sink_source = '''EnglishScript 1.41.
A member has a private secret (text).
A vault has a private code (text).
There is a member called Ada whose secret is "top-secret".
There is a vault called V1 whose code is "".
To touch a note (text):
  Let x be note.
To compensate for touching a m (text):
  Set V1's code to m.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
'''
        world = run_source(private_sink_source, out=lambda *_: None)
        self.assertEqual(world.named["v1"].fields["code"], "top-secret")

        confidential_panel_source = '''EnglishScript 1.41.
Use the page library.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
There is a confidential panel called Vault.
Inside Vault:
  There is a heading called SecretNote whose wording is "".
To touch a msg (text):
  Let x be msg.
To compensate for touching a msg (text):
  Set SecretNote's wording to msg.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
'''
        self.assert_refused(confidential_panel_source, "private", "touch", "wording")

    def test_bug05_undo_no_external_effects_catches_direct_and_transitive_compensators(self):
        direct_source = '''EnglishScript 1.41.
Let flag be 0.
To touch:
  Set flag to 1.
To compensate for touching:
  Say "EXTERNAL EFFECT IN COMPENSATION!".
To quiet undo:
  This verb produces no external effects.
  Undo the step called "s".
Do as a step called "s":
  Touch.
Quiet undo.
'''
        self.assert_refused(direct_source, "no external effects", "compensation for touch")

        defined_before_comp = '''EnglishScript 1.41.
Let flag be 0.
To touch:
  Set flag to 1.
To quiet undo:
  This verb produces no external effects.
  Undo the step called "s".
To compensate for touching:
  Say "later".
Do as a step called "s":
  Touch.
Quiet undo.
'''
        self.assert_refused(defined_before_comp, "no external effects", "compensation for touch")

        via_helper = '''EnglishScript 1.41.
Let flag be 0.
To announce:
  Say "hi".
To touch:
  Set flag to 1.
To compensate for touching:
  Announce.
To do undo:
  Undo the step called "s".
To quiet caller:
  This verb produces no external effects.
  Do undo.
Do as a step called "s":
  Touch.
Quiet caller.
'''
        self.assert_refused(via_helper, "no external effects", "compensation for touch")

        writes_no_files = '''EnglishScript 1.41.
Let flag be 0.
To touch:
  Set flag to 1.
To compensate for touching:
  Write "x" to the file "audit.txt".
To safe undo:
  This verb writes no files.
  Undo the step called "s".
Do as a step called "s":
  Touch.
Safe undo.
'''
        self.assert_refused(writes_no_files, "writes no files", "compensation for touch")

        via_reaction = '''EnglishScript 1.41.
An order is a kind of thing.
An order can be refunded.
There is an order called First.
Whenever First becomes refunded:
  Say "refunded".
To touch:
  Say "touched".
To compensate for touching:
  Now First is refunded.
To quiet undo:
  This verb produces no external effects.
  Undo the step called "s".
Do as a step called "s":
  Touch.
Quiet undo.
'''
        self.assert_refused(via_reaction, "no external effects", "reaction")

        dynamic_step_name = '''EnglishScript 1.41.
Let flag be 0.
To touch:
  Set flag to 1.
To compensate for touching:
  Say "external".
To quiet undo for a label (text):
  This verb produces no external effects.
  Undo the step called label.
Do as a step called "s":
  Touch.
Quiet undo for "s".
'''
        self.assert_refused(dynamic_step_name, "no external effects", "compensation for touch")

    def test_bug05_pure_undo_and_unrelated_noisy_step_remain_allowed(self):
        pure_comp = '''EnglishScript 1.41.
Let flag be 0.
Let note be 0.
To touch:
  Set flag to 1.
To compensate for touching:
  Set note to 2.
To quiet undo:
  This verb produces no external effects.
  Undo the step called "s".
Do as a step called "s":
  Touch.
Quiet undo.
'''
        world = run_source(pure_comp, out=lambda *_: None)
        self.assertEqual(world.globals.vars["flag"], 0)
        self.assertEqual(world.globals.vars["note"], 2)

        unrelated_step = '''EnglishScript 1.41.
Let flag be 0.
Let other be 0.
To noisy touch:
  Set flag to 1.
To compensate for noisy touch:
  Say "noisy".
To pure touch:
  Set other to 1.
To quiet undo:
  This verb produces no external effects.
  Undo the step called "pure".
Do as a step called "noisy":
  Noisy touch.
Do as a step called "pure":
  Pure touch.
Quiet undo.
'''
        world = run_source(unrelated_step, out=lambda *_: None)
        self.assertEqual(world.globals.vars["other"], 0)

        dynamic_other_step = '''EnglishScript 1.41.
Let flag be 0.
Let other be 0.
To noisy touch:
  Set flag to 1.
To compensate for noisy touch:
  Say "noisy".
To pure touch:
  Set other to 1.
To quiet undo:
  This verb produces no external effects.
  Undo the step called "pure".
Let step label be "noisy".
Do as a step called step label:
  Noisy touch.
Do as a step called "pure":
  Pure touch.
Quiet undo.
'''
        self.assert_refused(dynamic_other_step, "no external effects", "noisy touch")

    def test_bug06_compensator_with_consuming_or_single_use_role_is_refused(self):
        repro = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
Let dispenses be 0.
To dispense a t (consuming token):
  Add 1 to dispenses.
  Say "dispensed {t's code} (#{dispenses})".
To compensate for dispensing a t (consuming token):
  Dispense t.
Let tok be a token whose code is "RX-1".
Do as a step called "s":
  Dispense tok.
Undo the step called "s".
Say "total dispenses={dispenses}".
'''
        self.assert_refused(repro, 'cannot use up "t"')

        non_consuming_comp = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
Let dispenses be 0.
To dispense a t (consuming token):
  Add 1 to dispenses.
  Say "dispensed {t's code}".
To compensate for dispensing a t (token):
  Say t's code.
'''
        self.assert_refused(non_consuming_comp, "can be used only once")

        borrowed_single_use_comp = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
To peek at a t (token):
  Say t's code.
To compensate for peeking at a t (token):
  Say "unpeek".
'''
        self.assert_refused(borrowed_single_use_comp, "can be used only once")

        global_consume_in_comp = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
To dispense a t (consuming token):
  Say t's code.
To touch:
  Say "touched".
Let tok be a token whose code is "RX-1".
To compensate for touching:
  Dispense tok.
Dispense tok.
'''
        self.assert_refused(global_consume_in_comp, "cannot be consumed", "compensation")

    def test_bug06_outer_single_use_consumed_in_step_refused_but_step_local_allowed(self):
        outer_in_step = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
Let dispenses be 0.
To dispense a t (consuming token):
  Add 1 to dispenses.
Let tok be a token whose code is "RX-1".
Do as a step called "s":
  Dispense tok.
Undo the step called "s".
'''
        self.assert_refused(outer_in_step, "cannot be consumed", "reversible step")

        outer_in_if_in_step = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
Let dispenses be 0.
To dispense a t (consuming token):
  Add 1 to dispenses.
Let tok be a token whose code is "RX-1".
Do as a step called "s":
  If 1 is 1:
    Dispense tok.
'''
        self.assert_refused(outer_in_if_in_step, "cannot be consumed", "reversible step")

        local_in_step = '''EnglishScript 1.41.
A token is a single-use record with a code (text).
Let dispenses be 0.
To dispense a t (consuming token):
  Add 1 to dispenses.
Do as a step called "s":
  Let local tok be a token whose code is "RX-2".
  Dispense local tok.
Undo the step called "s".
'''
        world = run_source(local_in_step, out=lambda *_: None)
        self.assertEqual(world.globals.vars["dispenses"], 0)

    def test_prove_and_lint_reject_bug04_bug05_bug06(self):
        sources = [
            '''EnglishScript 1.41.
A member has a private secret (text).
There is a member called Ada whose secret is "top-secret".
To touch a note (text):
  Say "touched".
To compensate for touching a note (text):
  Say the json of note.
Do as a step called "s":
  Touch Ada's secret.
Undo the step called "s".
''',
            '''EnglishScript 1.41.
Let flag be 0.
To touch:
  Set flag to 1.
To compensate for touching:
  Say "ext".
To quiet undo:
  This verb produces no external effects.
  Undo the step called "s".
Do as a step called "s":
  Touch.
Quiet undo.
''',
            '''EnglishScript 1.41.
A token is a single-use record with a code (text).
To dispense a t (consuming token):
  Say t's code.
To compensate for dispensing a t (consuming token):
  Dispense t.
''',
        ]
        for source in sources:
            with self.assertRaises(EnglishError):
                prove_source(source)
            problems = lint(source)
            self.assertTrue(any(p.kind == "error" for p in problems))


class ReactionsInAStep(unittest.TestCase):
    PROGRAM = '''A shipment has a stage (text).
A shipment can be staged.
There is a shipment called Freight whose stage is "on hold".
To announce a shipment:
  Say "Notice.".
To compensate for announcing a shipment:
  Say "Sorry.".
To launch a shipment:
  Say "Go.".
  Now the shipment is staged.
To compensate for launching a shipment:
  Say "Come back.".
Whenever a shipment becomes staged:
  Announce the shipment.
Do as a step called "launch":
  Now Freight is staged.
Undo the step called "launch".
'''

    def said(self, source):
        out = []
        compile_source(source).run(out=out.append)
        return out

    def test_a_verb_with_a_compensation_can_be_used_by_a_reaction(self):
        self.assertEqual(self.said(self.PROGRAM), ["Notice.", "Sorry."])

    def test_a_reaction_set_off_inside_a_compensated_verb_is_compensated_too(self):
        self.assertEqual(self.said(self.PROGRAM.replace("  Now Freight is staged.\n", "  Launch Freight.\n")),
                         ["Go.", "Notice.", "Come back.", "Sorry."])

    def test_what_a_reaction_does_without_a_compensation_is_still_refused(self):
        without = 'To compensate for announcing a shipment:\n  Say "Sorry.".\n'
        for source in (self.PROGRAM.replace(without, ""),
                       self.PROGRAM.replace("  Now Freight is staged.\n", "  Launch Freight.\n").replace(without, ""),
                       self.PROGRAM.replace("  Announce the shipment.\n", '  Announce the shipment.\n  Say "x".\n')):
            with self.subTest(source), self.assertRaisesRegex(EnglishError, "has no compensation"):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
