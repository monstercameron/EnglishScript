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


if __name__ == '__main__':
    unittest.main()
