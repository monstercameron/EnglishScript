import unittest

from englishscript import EnglishError, compile_source


def said(source):
    out = []
    compile_source(source).run(out.append)
    return out


KEPT = """An account has a {read} (number) and a bonus (number).
There is an account called Main whose {read} is 100 and whose bonus is 0.
Keep each account's bonus as {formula}, called reward (rewritable).
Say Main's bonus.
"""

FOLLOWED = """An account has a bonus (number) and a bonus pay (number).
There is an account called Main whose bonus is 0 and whose bonus pay is 1.
Whenever an account's bonus changes, called follow:
  This reaction may be rewritten.
  This reaction changes only the account's bonus pay.
  This reaction produces no external effects.
  This reaction never fails.
  {change}
Set Main's bonus to 4.
Say Main's bonus pay.
"""

SPANISH = """Este programa está escrito en español.
Un producto tiene un precio (número).
Hay un producto llamado Alpha cuyo precio es 6.
Hay un producto llamado {thing} cuyo precio es 14.
Para subir un articulo (producto) con un ajuste (número):
  Fije el precio de articulo al precio de articulo más ajuste.
Subir Alpha con 2.
Diga "{{el precio de Alpha}} {{el precio de {thing}}}".
"""


class LongerPropertyNames(unittest.TestCase):
    def test_a_kept_property_reads_one_whose_name_begins_with_its_own(self):
        self.assertEqual(said(KEPT.format(read="bonus pay", formula="5% of its bonus pay")), ["5"])

    def test_a_kept_property_that_reads_itself_is_still_refused(self):
        with self.assertRaisesRegex(EnglishError, "circle"):
            compile_source(KEPT.format(read="bonus pay", formula="its bonus + its bonus pay"))

    def test_a_reaction_changes_a_property_whose_name_begins_with_the_watched_one(self):
        for change, result in (("Add 1 to the account's bonus pay.", "2"), ("Set the account's bonus pay to 7.", "7")):
            with self.subTest(change):
                self.assertEqual(said(FOLLOWED.format(change=change)), [result])


class SpanishRoles(unittest.TestCase):
    def test_a_role_named_like_no_thing_changes_the_thing_it_is_given(self):
        self.assertEqual(said(SPANISH.format(thing="Beta")), ["8 14"])

    def test_a_role_named_like_a_thing_is_refused(self):
        with self.assertRaisesRegex(EnglishError, "'articulo' ya está definido"):
            compile_source(SPANISH.format(thing="Articulo"))

    def test_a_parameter_of_a_calculation_named_like_a_thing_is_refused(self):
        source = SPANISH.format(thing="Beta").replace("Subir Alpha", """Para calcular el doble (número) de un beta (producto):
  La respuesta es el precio de beta por 2.
Subir Alpha""")
        with self.assertRaisesRegex(EnglishError, "'beta' ya está definido"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
