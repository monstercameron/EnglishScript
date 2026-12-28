import unittest

from englishscript import compile_source, run_source
from englishscript._history import expand
from englishscript.lexer import EnglishError


DECLARATIONS = 'A cancellation event is called cancelled with customer (text) and subscription (text).'


def lower(source, declarations=DECLARATIONS):
    return expand(source, declarations)


class HistoryTests(unittest.TestCase):
    def test_history_sentences_need_no_header_inside_a_verb(self):
        source = DECLARATIONS + '''
The cancellation history is complete.
To note a label (text):
  Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-02-01T10:00:00Z", and sequence 2.
  If cancellation ever occurred with customer "Alice":
    Say the label.
Note "seen".
Say how many cancellation occurrences match customer "Alice".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['seen', '1'])
        with self.assertRaisesRegex(EnglishError, 'not source-level names') as caught:
            compile_source(source + 'Say the number of items in the cancellation history.\n')
        self.assertIn('the cancellation history.', caught.exception.line.text)

    def test_identity_deduplication_and_typed_queries(self):
        source = '''The cancellation history is complete.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-02-01T10:00:00Z", and sequence 2.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-02-01T10:00:00Z", and sequence 2.
Record a cancellation with identity "c2", customer "Alice", subscription "Monthly", event time "2026-02-01T10:00:00Z", and sequence 1.
Record a cancellation with identity "c5", customer "Alice", subscription "Monthly", event time "2026-01-01T10:00:00Z", and sequence 5.
Record a cancellation with identity "c3", customer "Bob", subscription "Monthly", event time "2026-02-01T10:00:00Z", and sequence 3.
Record a cancellation with identity "c4", customer "Alice", subscription "Annual", event time "2026-02-01T10:00:00Z", and sequence 4.
Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
Say when cancellation last occurred with customer "Alice" and subscription "Monthly".
Say whether cancellation ever occurred with customer "Bob" and subscription "Monthly".
Say whether cancellation ever occurred with customer "Alice" and subscription "Annual".
Say whether cancellation ever occurred with customer "Alice" and subscription "Weekly".
'''
        generated = lower(source)
        self.assertIn('2026-02-01T10:00:00.000000Z#00000000000000000001', generated)
        self.assertIn('2026-02-01T10:00:00.000000Z#00000000000000000002', generated)
        compile_source(generated)
        output = []
        run_source(generated, out=output.append)
        self.assertEqual(output, ['3', '2026-02-01', 'yes', 'yes', 'no'])

    def test_incomplete_history_never_proves_absence_or_exact_count(self):
        source = '''Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
Say when cancellation last occurred with customer "Alice" and subscription "Monthly".
'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['unknown', 'unknown', 'unknown'])

        complete = '''The cancellation history is complete.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
Say when cancellation last occurred with customer "Alice" and subscription "Monthly".
'''
        output = []
        run_source(lower(complete), out=output.append)
        self.assertEqual(output, ['no', '0', 'no recorded event'])

    def test_incomplete_ever_condition_is_rejected_as_unprovable(self):
        source = '''If cancellation ever occurred with customer "Alice" and subscription "Monthly":
  Say "yes".
'''
        with self.assertRaises(EnglishError) as caught:
            lower(source)
        self.assertIn('incomplete history', caught.exception.message)

    def test_ever_reads_only_the_history_committed_at_that_point(self):
        source = '''The cancellation history is complete.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['no', 'yes'])

    def test_completeness_must_be_unique_top_level_and_exact(self):
        invalid_sources = (
            '''The cancellation history is complete.
The cancellation history is complete.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
''',
            '''If 1 is 1:
  The cancellation history is complete.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
''',
            '''The cancellation history is compleat.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
''',
        )
        for source in invalid_sources:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                lower(source)

    def test_public_history_can_be_queried_by_a_subset_of_public_roles(self):
        source = '''The cancellation history is complete.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
Say whether cancellation ever occurred with subscription "Monthly".
Say how many cancellation occurrences match subscription "Monthly".
Say how many cancellation occurrences match.
'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['yes', '1', '1'])

    def test_partial_queries_cannot_disclose_private_event_existence(self):
        declarations = 'A cancellation event is called cancelled with a private customer (text) and subscription (text).'
        source = '''The cancellation history is complete.
Say whether cancellation ever occurred with subscription "Monthly".
'''
        with self.assertRaises(EnglishError) as caught:
            lower(source, declarations)
        self.assertEqual(caught.exception.key, 'privacy')

    def test_reused_identity_with_changed_event_data_fails(self):
        source = '''The cancellation history is complete.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
Record a cancellation with identity "c1", customer "Bob", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
'''
        with self.assertRaises(EnglishError) as caught:
            run_source(lower(source), out=lambda _: None)
        self.assertIn('identity was reused', caught.exception.message)

    def test_distinct_events_at_same_instant_need_distinct_sequences(self):
        source = '''Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
Record a cancellation with identity "c2", customer "Bob", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
'''
        with self.assertRaises(EnglishError) as caught:
            run_source(lower(source), out=lambda _: None)
        self.assertIn('same time and sequence', caught.exception.message)

    def test_last_event_date_uses_utc_calendar_date(self):
        source = '''The cancellation history is complete.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-02T00:30:00+14:00", and sequence 1.
Record a cancellation with identity "c2", customer "Alice", subscription "Monthly", event time "2026-01-01T20:00:00-05:00", and sequence 1.
Say when cancellation last occurred with customer "Alice" and subscription "Monthly".
'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['2026-01-02'])

    def test_equivalent_offsets_are_one_canonical_event_time(self):
        source = '''The cancellation history is complete.
Record a cancellation with identity "same", customer "Alice", subscription "Monthly", event time "2026-01-02T00:30:00+14:00", and sequence 1.
Record a cancellation with identity "same", customer "Alice", subscription "Monthly", event time "2026-01-01T10:30:00Z", and sequence 1.
Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['1'])

    def test_failed_attempt_and_suppose_do_not_commit_events(self):
        source = '''The cancellation history is complete.
Try:
  Record a cancellation with identity "failed", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
  Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
  Fail because "test rollback".
If that fails:
  Say "rolled back".
Suppose:
  Record a cancellation with identity "hypothetical", customer "Alice", subscription "Monthly", event time "2026-01-02T00:00:00Z", and sequence 2.
Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
'''
        generated = lower(source)
        compile_source(generated)
        output = []
        run_source(generated, out=output.append)
        self.assertEqual(output, ['yes', 'rolled back', '0'])

    def test_role_privacy_is_carried_by_lowered_record(self):
        declarations = 'A cancellation event is called cancelled with a private customer (text) and subscription (text).'
        source = '''The cancellation history is complete.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(lower(source, declarations))
        self.assertEqual(caught.exception.key, 'privacy')

    def test_private_role_blocks_positive_negative_and_count_answers(self):
        declarations = 'A cancellation event is called cancelled with a private customer (text) and subscription (text).'
        cases = (
            '''Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.
Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
''',
            '''Say whether cancellation ever occurred with customer "Alice" and subscription "Monthly".
''',
            '''Say how many cancellation occurrences match customer "Alice" and subscription "Monthly".
''',
            '''Say when cancellation last occurred with customer "Alice" and subscription "Monthly".
''',
        )
        for source in cases:
            with self.subTest(source=source), self.assertRaises(EnglishError) as caught:
                compile_source(lower(source, declarations))
            self.assertEqual(caught.exception.key, 'privacy')

    def test_structured_front_end_preserves_typed_entity_identity_and_optional_dates(self):
        source = '''Use structured English.
A customer has a label (text).
A vendor has a label (text).
There is a customer called CustomerOne whose label is "Alex".
There is a customer called CustomerTwo whose label is "Alex".
There is a customer called CustomerThree whose label is "Alex".
There is a vendor called VendorOne whose label is "Alex".
A transfer event is called transferred with customer (customer) and vendor (vendor).
The transfer history is complete.
Record a transfer with identity "t1", event time "2026-01-01T10:00:00Z", sequence 1, customer CustomerOne, and vendor VendorOne.
Record a transfer with identity "t2", event time "2026-01-01T10:00:00Z", sequence 2, customer CustomerTwo, and vendor VendorOne.
Say how many transfer occurrences match customer CustomerOne and vendor VendorOne.
Say how many transfer occurrences match customer CustomerTwo and vendor VendorOne.
Say how many transfer occurrences match customer CustomerThree and vendor VendorOne.
Let the last transfer date with customer CustomerOne and vendor VendorOne be latest.
Say whether latest is nothing.
If latest is not nothing:
  Say latest.
Let the last transfer date with customer CustomerThree and vendor VendorOne be missing result.
Say whether missing result is nothing.
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['1', '1', '0', 'no', '2026-01-01', 'yes'])

    def test_structured_date_binding_alone_uses_history_expander(self):
        source = '''Use structured English.
A customer has a label (text).
There is a customer called Alice whose label is "Alice".
A visit event is called visited with customer (customer).
The visit history is complete.
Let the last visit date with customer Alice be latest.
Say whether latest is nothing.
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['yes'])

    def test_invalid_occurrence_identity_and_time_are_rejected(self):
        source = 'Record a cancellation with identity "", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence 1.\n'
        with self.assertRaises(EnglishError):
            lower(source)
        source = 'Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00", and sequence 1.\n'
        with self.assertRaises(EnglishError):
            lower(source)


    def test_event_time_precision_and_canonical_utc_are_explicit(self):
        source = '''The cancellation history is complete.
Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-02T00:30:00.123456+14:00", and sequence 1.
'''
        generated = lower(source)
        self.assertIn('2026-01-01T10:30:00.123456Z', generated)
        self.assertIn('2026-01-01T10:30:00.123456Z#00000000000000000001', generated)

    def test_event_time_rejects_precision_loss_noncanonical_forms_and_utc_overflow(self):
        invalid_times = (
            "2026-01-01T00:00:00.1234567Z",
            "2026-01-01 00:00:00Z",
            "2026-01-01T00:00:00-00:00",
            "2026-01-01T00:00:00+24:00",
            "2026-01-01T00:00:00+00:61",
            "0001-01-01T00:00:00+23:00",
            "9999-12-31T23:59:59-23:00",
        )
        for event_time in invalid_times:
            source = f'''Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "{event_time}", and sequence 1.\n'''
            with self.subTest(event_time=event_time), self.assertRaises(EnglishError):
                lower(source)

    def test_sequence_is_canonical_and_exactly_representable(self):
        source = '''Record a cancellation with identity "max", customer "Alice", subscription "Monthly", event time "0001-01-01T00:00:00Z", and sequence 99999999999999999999.
'''
        generated = lower(source)
        self.assertIn('0001-01-01T00:00:00.000000Z', generated)
        self.assertIn('#99999999999999999999', generated)
        for sequence in ('-1', '+1', '01', '1.0', '100000000000000000000'):
            invalid = f'''Record a cancellation with identity "c1", customer "Alice", subscription "Monthly", event time "2026-01-01T00:00:00Z", and sequence {sequence}.\n'''
            with self.subTest(sequence=sequence), self.assertRaises(EnglishError):
                lower(invalid)

    def test_generated_history_slot_cannot_be_named_by_author_source(self):
        sources = (
            '''Say the number of items in cancellation history.\n''',
            '''Set cancellation history to an empty list of cancellation occurrences.\n''',
            '''Say occurrence2.\n''',
            '''Say the first of matching occurrences one.\n''',
            '''Say "The count is {the number of items in cancellation history}".\n''',
        )
        for source in sources:
            with self.subTest(source=source), self.assertRaises(EnglishError) as caught:
                lower(source)
            self.assertIn("not source-level names", caught.exception.message)

    def test_public_structured_source_cannot_read_generated_history_slot(self):
        source = '''Use structured English.\nA cancellation event is called cancelled with customer (text) and subscription (text).\nThe cancellation history is complete.\nRecord a cancellation with identity \"c1\", customer \"Alice\", subscription \"Monthly\", event time \"2026-01-01T00:00:00Z\", and sequence 1.\nSay the number of items in cancellation history.\n'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("not source-level names", caught.exception.message)

    def test_history_name_in_literal_or_comment_is_not_a_slot_access(self):
        source = '''Say "cancellation history". # cancellation history is only a comment\n'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['cancellation history'])



class HistorySlotTests(unittest.TestCase):
    SOURCE = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
An arrival event is called arrived with a guest (text).
Record an arrival with identity "a", event time "2026-01-01T00:00:00Z", sequence 1, guest "Jo".
Let ordinary history be "not a ledger".
'''

    def check_slots(self, program, world):
        bindings = program.compiler.globals.names.values()
        expected = frozenset(binding.slot for binding in bindings
                             if binding.name in ('salary records', 'arrival history'))
        self.assertEqual(len(expected), 2)
        self.assertEqual(world.history_slots, expected)
        self.assertIsInstance(world.history_slots, frozenset)
        self.assertNotIn('ordinary history', world.history_slots)
        self.assertTrue(any(slot.startswith('arrival history\0') for slot in expected))

    def test_structured_history_slots_are_bound_during_run(self):
        program = compile_source(self.SOURCE)
        self.check_slots(program, program.run(out=lambda _: None))

    def test_structured_history_slots_are_bound_during_async_run(self):
        import asyncio
        program = compile_source(self.SOURCE)
        world = asyncio.run(program.run_async(out=lambda _: None))
        self.check_slots(program, world)

    def test_ordinary_program_has_no_history_slots(self):
        program = compile_source('Let history be "ordinary".\n')
        self.assertEqual(program.run(out=lambda _: None).history_slots, frozenset())


if __name__ == '__main__':
    unittest.main()
