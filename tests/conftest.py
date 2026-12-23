"""Shared by the tests."""
import cv2
import pytest

cv2.setNumThreads(2)            # several test files may run at the same time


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
