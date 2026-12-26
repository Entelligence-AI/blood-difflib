"""Run CPython 3.13's own test_difflib.py, unmodified, and difflib's docstring examples against the Blood port."""
import difflib as original
import doctest
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "python"), str(HERE)]
import blood_difflib  # noqa: E402

# Collected before the swap below, which hides them from doctest.
# These two private methods are not separate Python functions in the port; ndiff covers what they do.
PRIVATE = {"difflib.Differ._fancy_replace", "difflib.Differ._qformat"}
DOCTESTS = [t for t in doctest.DocTestFinder().find(original) if t.examples and t.name not in PRIVATE]
assert DOCTESTS

support = types.ModuleType("test.support")
support.findfile = lambda name: str(HERE / name)
sys.modules["test"], sys.modules["test.support"] = types.ModuleType("test"), support
# test_difflib's load_tests() runs the module's doctests; ours are collected below instead.
blood_difflib.__test__ = {}
sys.modules["difflib"] = blood_difflib
import test_difflib  # noqa: E402

assert test_difflib.difflib is blood_difflib
suite = unittest.TestSuite()
for case in vars(test_difflib).values():
    if isinstance(case, type) and issubclass(case, unittest.TestCase):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
for test in DOCTESTS:
    test.globs = {**vars(blood_difflib), "__name__": "difflib"}
    suite.addTest(doctest.DocTestCase(test))
result = unittest.TextTestRunner(verbosity=1).run(suite)
print(f"{sum(len(t.examples) for t in DOCTESTS)} docstring examples included; skipped: {', '.join(sorted(PRIVATE))}")
sys.exit(not result.wasSuccessful())
