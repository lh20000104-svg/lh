from pathlib import Path
import sys


def script_dir(file: str) -> Path:
    """Return the directory containing a script."""
    return Path(file).resolve().parent


def add_skill_paths(script: Path, *skill_names: str) -> Path:
    """Add shared and sibling skill script directories to sys.path."""
    scripts_dir = Path(script).resolve()
    skill_dir = scripts_dir.parent
    skills_dir = skill_dir.parent

    paths = [
        scripts_dir,
        skills_dir / "_shared",
    ]
    for name in skill_names:
        paths.append(skills_dir / name / "scripts")

    for path in reversed(paths):
        path_str = str(path)
        if path.exists() and path_str not in sys.path:
            sys.path.insert(0, path_str)

    return skills_dir
