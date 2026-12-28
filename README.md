# blood-difflib

Python's [`difflib`](https://docs.python.org/3/library/difflib.html), ported to
[Blood](https://github.com/anomalyco/blood). Use it from Blood, or from Python as a faster `difflib`.

It covers the whole module: `SequenceMatcher`, `get_close_matches`, `unified_diff`, `context_diff`,
`diff_bytes`, `ndiff`, `Differ`, `restore`, `HtmlDiff` and the junk helpers. Results match CPython 3.13.

**Experimental.** Blood is pre-alpha. This was built and tested with Blood 0.0.25 and Python 3.13 on
Linux x86-64 only.

## Use it from Python

You need [Blood](https://github.com/anomalyco/blood) and Clang 16 or newer. `package.blood` pins Blood
0.0.25, and the first command installs that version.

```sh
blood toolchain install 0.0.25
./build.sh    # writes python/libblood_difflib.so
```

```python
import sys
sys.path.insert(0, "python")
import blood_difflib as difflib

print("".join(difflib.unified_diff(["one\n", "two\n"], ["one\n", "2\n"], "a", "b")))
```

Set `BLOOD_DIFFLIB_LIB` to load the library from somewhere else.

## Use it from Blood

```blood
let a = Text.from_strs(["one\n", "two\n"])
let b = Text.from_strs(["one\n", "2\n"])
let lines = unified_diff(a, b, header(FileNames { from: "a", to: "b" }), 3).to_strs()
```

These names live in the `blood_difflib` namespace; from another package, write `blood_difflib.Text` and so on.

If you copy this package into a Blood workspace, delete the `toolchain` line from its `package.blood`.
Blood allows that line only in `workspace.blood` there.

## Differences from CPython

- `n` and `numlines` below 0, a negative `wrapcolumn`, and `find_longest_match` ranges outside the
  sequences raise an error.
- `get_grouped_opcodes` does not change the list `get_opcodes` returned. CPython trims its first and last entries.
- Diffs are computed in full when you ask for the first line, not one line at a time.
- `isjunk`, `linejunk` and `charjunk` are called once per distinct element, so they must always give
  the same answer for the same input.
- Overriding `HtmlDiff`'s private templates (`_styles`, `_file_template` and so on) or `Differ`'s
  private methods has no effect.

## Speed

Median milliseconds from `bench/bench.py` on a 2,335-line Python file (4-core x86-64 VM, Python 3.13,
Blood 0.0.23). Blood 0.0.25 runs these tasks at about the same speed.
[`cydifflib`](https://pypi.org/project/cydifflib/) is an existing C-based version.

| Task | difflib | cydifflib | blood | Against difflib |
|---|---:|---:|---:|---:|
| `unified_diff`, 2,335 lines | 4.99 | 1.59 | 1.34 | 3.7x |
| `context_diff`, 2,335 lines | 5.21 | 1.72 | 1.54 | 3.4x |
| `ndiff`, 300 lines | 0.91 | 0.28 | 0.19 | 4.9x |
| `HtmlDiff.make_table`, 300 lines | 2.61 | 1.96 | 0.87 | 3.0x |
| `get_close_matches`, 2,000 titles | 65.1 | 15.3 | 4.80 | 13.6x |
| `ratio`, two short titles | 0.050 | 0.010 | 0.007 | 7.4x |
| `ratio`, 300 in 4,000 characters, `autojunk=False` | 7.80 | 0.55 | 0.17 | 45x |
| `ratio`, two 3,000-character texts, `autojunk=False` | 107 | 5.86 | 2.29 | 47x |
| `get_opcodes`, 2,000 repetitive lines, `autojunk=False` | 50.1 | 2.82 | 1.43 | 35x |

Part of the gain comes from using flat arrays instead of dictionaries, not from the language alone.

## Tests

```sh
blood test                              # Blood's own tests
python3.13 tests/run_cpython_tests.py   # CPython 3.13's test_difflib.py and docstring examples
python3.13 tests/fuzz.py 1 40           # random comparison with difflib: seed, seconds
```

`run_cpython_tests.py` skips the docstring examples of two private `Differ` methods, which the port
does not have as separate functions.

## License

[MIT](LICENSE) for the work original to this port. It is derived from CPython's `Lib/difflib.py`,
Copyright Python Software Foundation, so the [PSF License](LICENSE-PYTHON) applies to what comes from
there. Changes from CPython: rewritten in Blood with id-based indexing and explicit stacks, plus a
ctypes wrapper. `tests/test_difflib.py` and `tests/test_difflib_expect.html` are unmodified copies
from CPython 3.13.18.
