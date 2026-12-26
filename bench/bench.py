"""Time the port against CPython's difflib and, when installed, cydifflib. Usage: bench.py [PYTHON_FILE]"""
import difflib as D
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import blood_difflib as B  # noqa: E402

try:
    import cydifflib as C
except ImportError:
    C = None
R = random.Random(7)
code = Path(sys.argv[1] if len(sys.argv) > 1 else D.__file__).read_text().splitlines(True)
prose = " ".join("".join(code).split())
prose = "".join(c for c in prose if c.isascii())


def edit(lines, p=.1):
    out = []
    for x in lines:
        q = R.random()
        if q >= p / 3: out.append(x if q > p * 2 / 3 else x[:-1] + " edited\n")
        if q > 1 - p / 3: out.append(f"new line {R.random()}\n")
    return out


def noisy(s):
    return "".join(c if R.random() > .05 else R.choice("abc ") for c in s)


new = edit(code)
small, small_new = code[:300], edit(code[:300])
quote, window = noisy(prose[9000:9300]), prose[7000:11000]
p1, p2 = prose[5000:8000], noisy(prose[5000:8000])
titles = [" ".join(R.sample(prose[:60000].split(), 6))[:60] for _ in range(2000)]
rep = [f"row {R.randrange(20)}\n" for _ in range(2000)]
rep2 = edit(rep)
CASES = [
    (f"unified_diff, {len(code):,} lines", lambda M: list(M.unified_diff(code, new))),
    (f"context_diff, {len(code):,} lines", lambda M: list(M.context_diff(code, new))),
    ("ndiff, 300 lines", lambda M: list(M.ndiff(small, small_new))),
    ("HtmlDiff.make_table, 300 lines", lambda M: len(M.HtmlDiff().make_table(small, small_new))),
    ("get_close_matches, 2,000 titles", lambda M: M.get_close_matches(titles[0], titles)),
    ("ratio, two titles", lambda M: M.SequenceMatcher(None, titles[0], titles[1]).ratio()),
    ("ratio, 300 in 4,000 chars, autojunk off", lambda M: M.SequenceMatcher(None, quote, window, False).ratio()),
    ("ratio, two 3,000-char texts, autojunk off", lambda M: M.SequenceMatcher(None, p1, p2, False).ratio()),
    ("opcodes, 2,000 repetitive lines, autojunk off", lambda M: M.SequenceMatcher(None, rep, rep2, False).get_opcodes()),
]


def clock(f, budget=1.2):
    times, end = [], time.perf_counter() + budget
    while len(times) < 3 or time.perf_counter() < end and len(times) < 3000:
        start = time.perf_counter()
        result = f()
        times.append(time.perf_counter() - start)
    return statistics.median(times) * 1000, result


print(f"{'median ms':48}{'difflib':>10}{'cydifflib':>11}{'blood':>9}{'speedup':>9}")
for name, f in CASES:
    (py, want), (bl, got) = clock(lambda: f(D)), clock(lambda: f(B))
    cy = clock(lambda: f(C))[0] if C else float("nan")
    assert got == want or name.startswith("Html"), name
    print(f"{name:48}{py:10.3f}{cy:11.3f}{bl:9.3f}{py / bl:8.1f}x")
