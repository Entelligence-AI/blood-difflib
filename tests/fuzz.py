"""Compare every public function with CPython 3.13's difflib on random input. Usage: fuzz.py SEED [SECONDS]"""
import collections
import difflib as D
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import blood_difflib as B  # noqa: E402

assert sys.version_info[:2] == (3, 13), "the port follows CPython 3.13"
seed, seconds = int(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 40
R = random.Random(seed)
done = collections.Counter()
ALPHABETS = ["ab", "abc  \t", "abcdefgh -+?^\t#", "<&> x\x00\x01\t\n\r", "é漢字😀\u2003\x85 a", "\ud800\udc80 ab", "".join(map(chr, range(33, 120)))]


def word(alpha, most=12):
    return "".join(R.choice(alpha) for _ in range(R.randint(0, most)))


def mutate(s, alpha, p):
    return "".join(x for c in s for x in ([c] if R.random() > p else R.choice([[], [R.choice(alpha)], [c, R.choice(alpha)]])))


def texts():
    alpha, end = R.choice(ALPHABETS), R.choice(["\n", "\n", "\n", "", "\r\n"])
    a = [word(alpha, R.choice([3, 12, 40])) + end for _ in range(R.choice([0, 1, 3, 8, 14]))]
    if a and R.random() < .3:
        a *= R.randint(2, 4)
    b = []
    for line in a:
        q = R.random()
        if q < .55: b.append(line)
        elif q < .8: b.append(mutate(line, alpha, .15))
        elif q < .9: b += [word(alpha) + end, line]
    if R.random() < .1: b = [word(alpha) + end for _ in range(R.randint(0, 8))]
    return a, b


def same(name, f, g):
    want, got = f(), g()
    assert got == want, f"seed {seed}: {name}\nwant {want!r}\ngot  {got!r}"
    done[name] += 1


def matcher():
    alpha = R.choice(ALPHABETS)
    a = word(alpha, R.choice([5, 40, 450]))
    b = mutate(a, alpha, R.choice([.02, .3])) if R.random() < .6 else word(alpha, R.choice([5, 250, 450]))
    kind = R.choice([str, list, tuple, "mixed"])
    if kind == "mixed":
        table = {c: R.choice([c, ord(c), float(ord(c)), (c,)]) for c in alpha}
        a, b = [table[c] for c in a], [table[c] for c in b]
    else:
        a, b = kind(a), kind(b)
        if kind is str and R.random() < .1: b = list(b)
    junk = R.choice([None, None, lambda x: x == " ", lambda x: x in ("a", "b"), lambda x: hash(x) % 3 == 0])
    auto = R.random() < .5
    d, m = D.SequenceMatcher(junk, a, b, auto), B.SequenceMatcher(junk, a, b, auto)
    for name in R.sample(["get_matching_blocks", "ratio", "quick_ratio", "real_quick_ratio", "get_opcodes"], 5):
        same(name, getattr(d, name), getattr(m, name))
    same("bjunk, bpopular, b2j", lambda: (d.bjunk, d.bpopular, d.b2j), lambda: (m.bjunk, m.bpopular, m.b2j))
    alo, blo = R.randint(0, len(a)), R.randint(0, len(b))
    span = alo, R.randint(alo, len(a)), blo, R.randint(blo, len(b))
    same("find_longest_match", lambda: d.find_longest_match(*span), lambda: m.find_longest_match(*span))
    n = R.choice([0, 1, 3, 50])
    same("get_grouped_opcodes", lambda: [*D.SequenceMatcher(junk, a, b, auto).get_grouped_opcodes(n)], lambda: [*m.get_grouped_opcodes(n)])
    if kind is str:
        c = word(alpha, 30)
        d.set_seq1(c), m.set_seq1(c)
        same("set_seq1", d.get_opcodes, m.get_opcodes)


def lines():
    a, b = texts()
    n = R.choice([0, 1, 2, 3, 9, 10**12])
    head = [R.choice(["", "f.py", "naïve 漢"]) for _ in range(4)]
    for name in ("unified_diff", "context_diff"):
        args = (a, b, *head, n, R.choice(["\n", "", "\r\n"]))
        same(name, lambda: [*getattr(D, name)(*args)], lambda: [*getattr(B, name)(*args)])
    lj = R.choice([None, None, "IS_LINE_JUNK", lambda s: "a" in s])
    cj = R.choice(["IS_CHARACTER_JUNK", "IS_CHARACTER_JUNK", None, lambda c: c in "b\t"])
    pick = lambda M: [getattr(M, x) if isinstance(x, str) else x for x in (lj, cj)]
    delta = [*D.ndiff(a, b, *pick(D))]
    same("ndiff", lambda: delta, lambda: [*B.ndiff(a, b, *pick(B))])
    same("Differ", lambda: [*D.Differ(*pick(D)).compare(a, b)], lambda: [*B.Differ(*pick(B)).compare(a, b)])
    for k in (1, 2):
        same("restore", lambda: [*D.restore(delta, k)], lambda: [*B.restore(delta, k)])
    ctx = R.choice([None, 0, 1, 3])
    same("_mdiff", lambda: [*D._mdiff(a, b, ctx, *pick(D))], lambda: [*B._mdiff(a, b, ctx, *pick(B))])
    opts = dict(tabsize=R.choice([0, 1, 4, 8]), wrapcolumn=R.choice([None, 0, 1, 7, 30]))
    call = dict(context=R.random() < .5, numlines=R.choice([0, 1, 5]))
    titles = R.choice([("", ""), ("a<b", "c\td"), ("", "漢")])
    D.HtmlDiff._default_prefix = B.HtmlDiff._default_prefix = R.randint(0, 20)
    html = lambda M: M.HtmlDiff(opts["tabsize"], opts["wrapcolumn"], *pick(M))
    same("HtmlDiff.make_table", lambda: html(D).make_table(a, b, *titles, **call), lambda: html(B).make_table(a, b, *titles, **call))
    cs = R.choice(["utf-8", "ascii", "iso-8859-1"])
    if not any(0xD800 <= ord(c) < 0xE000 for c in "".join(a + b)):
        same("HtmlDiff.make_file", lambda: html(D).make_file(a, b, *titles, **call, charset=cs), lambda: html(B).make_file(a, b, *titles, **call, charset=cs))
    raw = lambda xs: [bytes(ord(c) & 255 for c in s) for s in xs]
    fn = R.choice(["unified_diff", "context_diff"])
    same("diff_bytes", lambda: [*D.diff_bytes(getattr(D, fn), raw(a), raw(b), b"\xff", b"y")], lambda: [*B.diff_bytes(getattr(B, fn), raw(a), raw(b), b"\xff", b"y")])


def words():
    alpha = R.choice(ALPHABETS)
    w = word(alpha)
    pool = [R.choice([mutate(w, alpha, .3), word(alpha)]) for _ in range(R.randint(0, 25))]
    n, cut = R.choice([1, 3, 10, 100]), R.choice([0.0, .3, .6, .9, 1.0])
    same("get_close_matches", lambda: D.get_close_matches(w, pool, n, cut), lambda: B.get_close_matches(w, pool, n, cut))
    x = word(" \t#\n\x85a", 5)
    same("IS_LINE_JUNK", lambda: D.IS_LINE_JUNK(x), lambda: B.IS_LINE_JUNK(x))


end = time.time() + seconds
while time.time() < end:
    matcher(), lines(), words()
print(f"seed {seed}: {sum(done.values())} identical results across {len(done)} functions; fewest: {done.most_common()[-1]}")
