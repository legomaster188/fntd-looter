"""Shared by the tests."""
import sys
from pathlib import Path

import cv2
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from looter import config, reports  # noqa: E402

cv2.setNumThreads(2)            # several test files may run at the same time
# the phone app has much older versions of OpenCV and numpy than a Mac, and never runs on one. Its tests run with the versions that it has
collect_ignore_glob = ["test_phone_*.py"] * (sys.platform == "darwin")


@pytest.fixture(autouse=True)
def nobody_to_report_to(monkeypatch):
    """No test ever reaches the real receiver."""
    monkeypatch.setattr(reports, "ADDRESS", "")


@pytest.fixture(autouse=True)
def nobodys_settings(monkeypatch, tmp_path_factory):
    """Nor writes the real settings, which are next to the source."""
    monkeypatch.setattr(config, "FILE", tmp_path_factory.getbasetemp() / "nobody" / "settings.json")


@pytest.fixture
def once(monkeypatch):
    """once(module, "name"): that function really looks at each picture, but only once. The simulated games hand out
    the same picture until something in it changes, and looking again and again would take most of the time."""
    def wrap(owner, name):
        real, seen = getattr(owner, name), {}

        def look(*args):
            img = next(a for a in args if hasattr(a, "shape"))
            if id(img) not in seen:
                seen[id(img)] = img, real(*args)        # keeps the picture, so its id isn't used again
            return seen[id(img)][1]
        monkeypatch.setattr(owner, name, look)
    return wrap
