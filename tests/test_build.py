"""What the build script decides before it builds anything. Nothing is built here."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("build", Path(__file__).resolve().parent.parent / "tools" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


@pytest.mark.parametrize("version, numbers", [("2.0.9", "(2, 0, 9, 0)"), ("2.1", "(2, 1, 0, 0)"), ("3", "(3, 0, 0, 0)")])
def test_windows_gets_four_numbers_for_every_version(version, numbers):
    """It takes no fewer for the exe, and a version like 2.1 has only two."""
    text = build.about(version)
    assert f"filevers={numbers}" in text and f"prodvers={numbers}" in text and f'"FileVersion", "{version}"' in text
