from pathlib import Path, PureWindowsPath
import os

from .lexer import EnglishError


class ProjectPermissions:
    def __init__(self, root, read_folders=(), write_folders=(), deny_network=False):
        self.root = Path(root).resolve()
        self.read_folders = tuple(self._relative(folder) for folder in read_folders)
        self.write_folders = tuple(self._relative(folder) for folder in write_folders)
        self.deny_network = deny_network

    @classmethod
    def from_project(cls, project):
        permissions = project.permissions
        reads = [key[8:] for key, allowed in permissions.items()
                 if key.startswith("reading:") and allowed]
        writes = [key[8:] for key, allowed in permissions.items()
                  if key.startswith("writing:") and allowed]
        return cls(project.root, reads, writes, permissions.get("network") is False)

    def _relative(self, value):
        text = str(value)
        path = Path(text)
        windows = PureWindowsPath(text)
        if (not text or path.is_absolute() or windows.is_absolute() or windows.drive
                or '..' in path.parts or '..' in windows.parts):
            raise EnglishError(f'The project path "{text}" must stay inside the project folder.',
                               stage="run", recoverable=True, teach="file")
        return path

    def _resolve(self, value, folders, action):
        relative = self._relative(value)
        if not any(relative == folder or folder in relative.parents for folder in folders):
            raise EnglishError(f'The project does not allow {action} "{value}".',
                               stage="run", recoverable=True, teach="file")
        current = self.root
        for part in relative.parts:
            current = current / part
            if current.is_symlink() or getattr(os.path, "isjunction", lambda _: False)(current):
                raise EnglishError(f'The project path "{value}" contains a link.',
                                   stage="run", recoverable=True, teach="file")
        return str(current)

    def resolve_read(self, path):
        return self._resolve(path, self.read_folders, "reading")

    def resolve_write(self, path):
        return self._resolve(path, self.write_folders, "writing")

    def resolve_look(self, path):
        return self._resolve(path, (*self.read_folders, *self.write_folders), "reading")

    def check_network(self):
        if self.deny_network:
            raise EnglishError("The project does not allow network access.",
                               stage="run", recoverable=True, problem="no web", teach="no_web")
