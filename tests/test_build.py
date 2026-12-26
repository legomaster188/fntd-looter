"""What the build script decides before it builds anything, and what has to be right in the code itself. Nothing is built here."""
import ast
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build", ROOT / "tools" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


@pytest.mark.parametrize("version, numbers", [("2.0.9", "(2, 0, 9, 0)"), ("2.1", "(2, 1, 0, 0)"), ("3", "(3, 0, 0, 0)")])
def test_windows_gets_four_numbers_for_every_version(version, numbers):
    """It takes no fewer for the exe, and a version like 2.1 has only two."""
    text = build.about(version)
    assert f"filevers={numbers}" in text and f"prodvers={numbers}" in text and f'"FileVersion", "{version}"' in text


@pytest.mark.parametrize("path", sorted((ROOT / "looter").glob("*.py")), ids=lambda path: path.stem)
def test_no_name_means_two_things(path):
    """Two versions of the app were put together, and each had a GONE_S and a HIDDEN_S of its own. The later ones counted for both."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for where in [tree] + [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]:
        seen = set()
        for node in where.body:
            named = lambda kind: {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, kind)}
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                new = {node.name}
            else:                                       # one that is made of the one before it is the same thing
                new = named(ast.Store) - named(ast.Load) - {"_"} if isinstance(node, (ast.Assign, ast.AnnAssign)) else set()
            assert not new & seen, (path.name, node.lineno, new & seen)
            seen |= new
