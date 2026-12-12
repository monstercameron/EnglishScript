from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import compile_file
from ._project_lock import check_lock, _local_sources
from .project import ProjectError, load_project


def project_files(project):
    root = project.root
    paths = {root / "project.english"}
    if project.libraries or (root / "dependencies.lock").exists():
        paths.add(check_lock(project))
    if project.glossary:
        paths.add(project.glossary)
    for path in project.resources.values():
        if path.is_dir():
            paths.update(item for item in path.rglob("*") if item.is_file())
        else:
            paths.add(path)
    for path in paths:
        if not path.resolve().is_relative_to(root) or not path.is_file():
            raise ProjectError(f"Missing or unsafe project file {path}")
    return sorted(path.relative_to(root).as_posix() for path in paths)


def _library_files(project):
    for dependency in project.libraries.values():
        if dependency.path:
            child = load_project(dependency.path)
            for name in _local_sources(child):
                yield child.root / name
            yield from _library_files(child)


def build_project(project, output):
    root = project.root
    files = {root / name for name in project_files(project)}
    files.update(_library_files(project))
    for entry in project.programs.values():
        program = compile_file(entry)
        files.update(Path(unit.path) for unit in program.compiler.chapters.values())
    target = Path(output).resolve()
    if target.suffix.lower() != ".zip" or target in files:
        raise ProjectError("Choose a .zip output separate from the project inputs.")
    if any(not path.resolve().is_relative_to(root) for path in files):
        raise ProjectError("A bundled file is outside the project.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w") as archive:
        for path in sorted(files):
            archive.writestr(ZipInfo(path.relative_to(root).as_posix()), path.read_bytes(), ZIP_DEFLATED)
    return target
