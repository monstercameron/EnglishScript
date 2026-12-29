import os
import tempfile
import unittest

from englishscript import EnglishError, compile_source


class AChapterSaysWhereItWentWrong(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def refusal(self, chapter, source='Use the oil chapter.\n'):
        with open(os.path.join(self.folder, 'oil.english'), 'w', encoding='utf-8') as file:
            file.write(chapter)
        try:
            compile_source(source, folder=self.folder, name=os.path.join(self.folder, 'main.english')).run(
                out=lambda line: None, simulated=True)
        except EnglishError as error:
            return error.render()
        raise AssertionError('it ran')

    def test_a_spanish_grammar_mistake_names_the_chapter_and_where_it_is_used(self):
        message = self.refusal('Este capítulo está escrito en español.\n\nDecir decir "hola".\n')
        self.assertIn('(oil.english, línea 3)', message)
        self.assertIn('El capítulo oil se usa en', message)

    def test_a_property_in_a_spanish_share_list(self):
        message = self.refusal('Este capítulo está escrito en español.\nEste capítulo comparte solo faro y aceite.\n\n'
                               'Un faro tiene un aceite (número).\n')
        self.assertIn('Una propiedad se comparte junto con su tipo', message)
        self.assertNotIn('Añádelo', message)

    def test_a_missing_replacement_says_where_it_was_looked_for(self):
        message = self.refusal('To greet:\n  Say "hello".\n',
                               'Use the oil chapter.\nReplace the oil chapter with "nowhere.english".\n')
        self.assertIn(f'in the folder "{os.path.basename(os.path.realpath(self.folder))}"', message)
        self.assertIn('a file that is read has to be there', message)


class AChaptersOwnPropertyStaysItsOwn(unittest.TestCase):
    def test_the_program_may_work_out_something_of_the_same_name(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'unit.english'), 'w') as file:
                file.write('This chapter shares only check.\nA box has a total sum (number).\n'
                           'There is a box called Coral whose total sum is 5.\n'
                           'To check a bit (number):\n  Say Coral\'s total sum + the bit.\n')
            out = []
            compile_source('Use the unit chapter.\nTo work out the total sum (number) of a lump (number):\n'
                           '  The answer is the lump * 100.\nCheck 1.\nSay the total sum of 2.\n',
                           folder=folder, name=os.path.join(folder, 'main.english')).run(out=out.append)
            self.assertEqual(out, ['6', '200'])


if __name__ == '__main__':
    unittest.main()
