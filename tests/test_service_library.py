import unittest

from englishscript import EnglishError, compile_source
from englishscript.libraries import service


SOURCE = """Use the service library.
A parcel is a record with a label (text), a price (money), and a weight (number).
From the request:
  Name as label (text).
  Price (money).
  Weight (number) or 1.
From the context:
  Sender (text).
From the records:
  Parcels as existing (list of parcels).
Let shipment be a parcel whose label is label, price is price, and weight is weight.
Save shipment in parcels.
Submit shipment to dispatch for collection.
Reply with shipment.
"""


class ServiceLibrary(unittest.TestCase):
    def setUp(self):
        self.program = compile_source(SOURCE)
        self.sources = dict(request={"name":"A", "price":"$15.25"}, context={"sender":"B"}, records={"parcels":[]})

    def test_grouped_inputs_need_no_interactive_callback(self):
        with service.exchange(**self.sources) as outputs:
            self.program.run(self.fail, self.fail)
        item = dict(label="A", price=15.25, weight=1)
        self.assertEqual(outputs, [("save","parcels",None,item), ("submit","dispatch","collection",item),
                                   ("reply",None,None,item)])

    def test_missing_or_invalid_values_do_not_fall_back(self):
        for request in [{}, {"price":False}, {"price":1, "weight":"broken"}, {"price":1, "weight":None}]:
            with self.subTest(request=request), service.exchange(**self.sources) as outputs:
                self.sources["request"].clear()
                self.sources["request"].update(name="B", **request)
                with self.assertRaises(EnglishError):
                    self.program.run()
                self.assertEqual(outputs, [])

    def test_empty_and_invalid_lists_are_distinct(self):
        self.sources["records"]["parcels"] = [{"weight":1}]
        with service.exchange(**self.sources), self.assertRaises(EnglishError):
            self.program.run()

    def test_no_ambient_source_after_exchange(self):
        with service.exchange(**self.sources):
            self.program.run()
        with self.assertRaisesRegex(EnglishError, "service host"):
            self.program.run()

    def test_reject_duplicate_fields_bad_defaults_and_private_data(self):
        for snippet in ['From the request:\n  Rate (money) or 3.',
                        'From the request:\n  Width (number).\n  Width (number).',
                        'To work out the result (number):\n  Reply with 5.\n  The answer is 5.',
                        'A parcel is a record with a private code (text).\nFrom the request:\n  Box (parcel).\nReply with box\'s code.']:
            with self.subTest(snippet=snippet), self.assertRaises(EnglishError):
                compile_source('Use the service library.\n'+snippet)

class ServiceTransitions(unittest.TestCase):
    def test_record_copy_checks_lifecycle_before_outputs_escape(self):
        source = """EnglishScript 1.41.
Use the service library.
A phase is one of planned, begun or finished.
A phase begins as planned.
A phase may move from planned to begun.
A phase may move from begun to finished.
A task is a record with a stage (phase).
From the request:
  Stage as destination (phase).
Let original be a task whose stage is planned.
Reply with original.
Let updated be a copy of original whose stage is destination.
Save updated in tasks.
"""
        program = compile_source(source)
        with self.assertRaisesRegex(EnglishError, "only from begun"):
            with service.exchange(request={"stage":"finished"}) as outputs:
                program.run()
        self.assertEqual(outputs, [])
        with service.exchange(request={"stage":"begun"}) as outputs:
            program.run()
        self.assertEqual(outputs[-1][-1], {"stage":"begun"})

    def test_service_choice_is_exhaustive_including_wrapped_lists(self):
        source = """Use structured English.
Use the service library.
A route is one of north, south,
  east or west.
From the request:
  Direction as heading (route).
Depending on heading, covering every case:
  For north,
    south or east:
    Reply with 1.
  For west:
    Reply with 2.
"""
        with service.exchange(request={"direction":"west"}) as outputs:
            compile_source(source).run()
        self.assertEqual(outputs[-1][-1],2)
        with self.assertRaisesRegex(EnglishError, "missing"):
            compile_source(source.replace("south or east:", "south:"))

    def test_only_records_can_be_saved(self):
        with self.assertRaisesRegex(EnglishError, "need a record"):
            compile_source('Use the service library.\nSave 2 in orders.')
