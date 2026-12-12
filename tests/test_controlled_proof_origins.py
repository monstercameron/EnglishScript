import unittest

from englishscript._controlled_diagnostics import remap_proof_lines
from englishscript._controlled_language import prove_controlled
from englishscript.compiler import prove_source


GLOSSARY = {
    "double": {"es": "doble"},
    "result": {"es": "resultado"},
    "value": {"es": "valor"},
}


class ControlledProofOriginTests(unittest.TestCase):
    def test_multiline_spanish_calculation_proof_lines_return_to_authored_source(self):
        source = """Sea base (número) igual a 2.
Para calcular el doble (número) de un valor (número): La respuesta es valor por 2.
Sea resultado (número) igual al doble de 2.
En todos los casos,
  1 es 1.
"""
        proved = prove_controlled(source, "es", GLOSSARY)
        original_result_lines = [(result.line.number, result.line.text) for result in proved[0] if result.line]
        remapped = remap_proof_lines(proved, source, "es", GLOSSARY)
        self.assertEqual([result.status for result in proved[0]], [result.status for result in remapped[0]])
        self.assertEqual([result.message for result in proved[0]], [result.message for result in remapped[0]])
        self.assertTrue(any(result.status == "holds" for result in remapped[0]))
        self.assertTrue(all(1 <= result.line.number <= 4 for result in remapped[0] if result.line))
        self.assertTrue(any(result.line.number == 4 and result.line.text == "En todos los casos, 1 es 1." for result in remapped[0] if result.line))
        self.assertTrue(any(text == "In every case, 1 is 1." for _number, text in original_result_lines))

    def test_real_spanish_failed_proof_keeps_failure_and_maps_line(self):
        source = """Sea base (número) igual a 2.
Para calcular el doble (número) de un valor (número): La respuesta es valor por 2.
Sea resultado (número) igual al doble de 2.
En todos los casos,
  resultado es 3.
"""
        proved = prove_controlled(source, "es", GLOSSARY)
        remapped = remap_proof_lines(proved, source, "es", GLOSSARY)
        self.assertEqual([result.status for result in proved[0]], ["fails"])
        self.assertEqual([result.status for result in remapped[0]], ["fails"])
        self.assertEqual(remapped[0][0].line.number, 4)
        self.assertEqual(remapped[0][0].line.text, "En todos los casos, resultado es 3.")
        self.assertIn("doesn't hold", remapped[0][0].message)

    def test_non_controlled_program_tuple_is_returned_unchanged(self):
        native = prove_source("Let total (number) be 2.\nIn every case, total is 2.")
        self.assertIs(remap_proof_lines(native, "Let total (number) be 2.\nIn every case, total is 2.", "es"), native)


if __name__ == "__main__":
    unittest.main()
