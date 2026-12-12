import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from englishscript._project_permissions import ProjectPermissions
from englishscript.lexer import EnglishError


class ProjectPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = ProjectPermissions.from_project(SimpleNamespace(
            root=self.root,
            permissions={"reading:data": True, "writing:saves": True, "network": False},
        ))

    def test_folder_grants_are_independent_and_relative_to_project(self):
        self.assertEqual(Path(self.policy.resolve_read("data/story.txt")), self.root / "data" / "story.txt")
        self.assertEqual(Path(self.policy.resolve_write("saves/game.txt")), self.root / "saves" / "game.txt")
        for method, path in ((self.policy.resolve_read, "saves/game.txt"),
                             (self.policy.resolve_write, "data/story.txt"),
                             (self.policy.resolve_read, "database/story.txt")):
            with self.subTest(path=path), self.assertRaises(EnglishError):
                method(path)

    def test_rejects_escape_and_absolute_paths(self):
        for path in ("../data/story.txt", "data/../story.txt", str(self.root / "data" / "story.txt"),
                     "C:\\data\\story.txt", "data\\..\\story.txt"):
            with self.subTest(path=path), self.assertRaises(EnglishError):
                self.policy.resolve_read(path)

    def test_rejects_linked_components(self):
        (self.root / "data").mkdir()
        try:
            (self.root / "data" / "linked").symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Creating symlinks is unavailable")
        with self.assertRaises(EnglishError):
            self.policy.resolve_read("data/linked/story.txt")

    def test_network_denied_only_when_declared(self):
        with self.assertRaises(EnglishError):
            self.policy.check_network()
        ProjectPermissions(self.root).check_network()

    def test_rejects_junction_components(self):
        with patch("os.path.isjunction", create=True, side_effect=lambda path: Path(path).name == "linked"):
            with self.assertRaises(EnglishError):
                self.policy.resolve_write("saves/linked/game.txt")

    def test_no_folder_grants_deny_file_access(self):
        policy = ProjectPermissions.from_project(SimpleNamespace(root=self.root, permissions={}))
        with self.assertRaises(EnglishError):
            policy.resolve_read("data/story.txt")
        with self.assertRaises(EnglishError):
            policy.resolve_write("saves/game.txt")


if __name__ == "__main__":
    unittest.main()
