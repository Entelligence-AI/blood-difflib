"""Python's difflib with the work done in Blood. The API and results match CPython 3.13.

This file only converts between Python objects and arrays; see README.md for the few differences.
"""

import ctypes
import os
from array import array
from collections import namedtuple
from pathlib import Path
from types import GenericAlias

__all__ = ["get_close_matches", "ndiff", "restore", "SequenceMatcher", "Differ", "IS_CHARACTER_JUNK",
           "IS_LINE_JUNK", "context_diff", "unified_diff", "diff_bytes", "HtmlDiff", "Match"]

_lib = ctypes.CDLL(os.environ.get("BLOOD_DIFFLIB_LIB") or str(Path(__file__).with_name("libblood_difflib.so")))
_lib.blood_last_trap_code.restype = ctypes.c_uint32
_TAGS = ("replace", "delete", "insert", "equal")
_NUM_GAP, _NUM_WRAP, _NUM_BLANK = 0xFFFFFFFD, 0xFFFFFFFE, 0xFFFFFFFF
_ASCII = {chr(i): i for i in range(128)}

Match = namedtuple("Match", "a b size")


def _call(name, *args):
    """Call a Blood export. Arrays pass as pointer and length, ints as uint32, floats as double."""
    fn = getattr(_lib, name)
    fn.restype = ctypes.c_uint64
    flat = []
    for x in args:
        if isinstance(x, array):
            flat += (ctypes.c_void_p(x.buffer_info()[0] if x else None), ctypes.c_size_t(len(x)))
        elif isinstance(x, (int, float)):
            flat.append(ctypes.c_double(x) if isinstance(x, float) else ctypes.c_uint32(x))
        else:
            flat.append(x)
    result = fn(*flat)
    code = _lib.blood_last_trap_code()
    if code:
        raise RuntimeError(f"{name} failed in Blood (trap {code})")
    return result


def _zeros(n):
    return array("I", bytes(4 * n))


def _chars(s):
    return array("I", s.encode("utf-32-le", "surrogatepass"))


def _pack(strings):
    """A list of strings as code points and end offsets."""
    ends, n = array("I"), 0
    for s in strings:
        n += len(s)
        ends.append(n)
    return _chars("".join(strings)), ends


def _text(name, *args, chars, strings):
    """Call an export that builds text, starting from a size guess, and return its strings."""
    while True:
        out, ends, need = _zeros(chars), _zeros(strings), array("Q", [0, 0])
        _call(name, *args, out, ends, need)
        if need[0] <= chars and need[1] <= strings:
            break
        chars, strings = need
    whole = out[: need[0]].tobytes().decode("utf-32-le", "surrogatepass")
    result, start = [], 0
    for end in ends[: need[1]]:
        result.append(whole[start:end])
        start = end
    return result


def _context(n):
    if n < 0:
        raise ValueError(f"number of context lines must be >= 0: {n!r}")
    return min(n, 0x7FFFFFFF)


class SequenceMatcher:
    """Compare two sequences of hashable elements. See difflib.SequenceMatcher."""

    def __init__(self, isjunk=None, a="", b="", autojunk=True):
        self.isjunk = isjunk
        self.a = self.b = None
        self.autojunk = autojunk
        self.set_seqs(a, b)

    def set_seqs(self, a, b):
        self.set_seq1(a)
        self.set_seq2(b)

    def set_seq1(self, a):
        if a is self.a:
            return
        self.a = a
        self._a = self.matching_blocks = self.opcodes = None

    def set_seq2(self, b):
        if b is self.b:
            return
        self.b = b
        self._a = self.matching_blocks = self.opcodes = self._b2j = self._bpopular = None
        if type(b) is str and b.isascii():
            self._ids, self._b, self._n = _ASCII, _chars(b), 129
            distinct = set(b) if self.isjunk else ()
        else:
            ids = self._ids = {}
            self._b = array("I", [ids.setdefault(x, len(ids)) for x in b])
            self._n = len(ids) + 1
            distinct = ids
        # The last id stands for every element of a that is not in b.
        self.bjunk = {x for x in distinct if self.isjunk(x)} if self.isjunk else set()
        self._junk = array("I", [self._ids[x] for x in self.bjunk])

    def _args(self):
        if self._a is None:
            a = self.a
            if self._ids is _ASCII and type(a) is str and a.isascii():
                self._a = _chars(a)
            else:
                get, other = self._ids.get, self._n - 1
                self._a = array("I", [get(x, other) for x in a])
        return self._a, self._b, self._n, self._junk, int(bool(self.autojunk))

    @property
    def bpopular(self):
        """Elements of b ignored for being too common."""
        if self._bpopular is None:
            out = _zeros(self._n)
            if self.autojunk:
                _call("bdl_popular", self._b, self._n, self._junk, out)
            self._bpopular = {x for x, i in self._ids.items() if out[i]}
        return self._bpopular

    @property
    def b2j(self):
        """Positions in b of each element that is neither junk nor popular."""
        if self._b2j is None:
            skip, found = self.bjunk | self.bpopular, {}
            for j, x in enumerate(self.b):
                if x not in skip:
                    found.setdefault(x, []).append(j)
            self._b2j = found
        return self._b2j

    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):
        ahi = len(self.a) if ahi is None else ahi
        bhi = len(self.b) if bhi is None else bhi
        if not (0 <= alo and ahi <= len(self.a) and 0 <= blo and bhi <= len(self.b)):
            raise IndexError("range is outside the sequences")
        out = _zeros(3)
        _call("bdl_find_longest_match", *self._args(), array("I", [alo, max(alo, ahi), blo, max(blo, bhi)]), out)
        return Match(*out)

    def get_matching_blocks(self):
        if self.matching_blocks is None:
            args = self._args()
            out = _zeros(3 * min(len(args[0]), len(args[1])))
            flat = out[: 3 * _call("bdl_matching_blocks", *args, out)].tolist()
            self.matching_blocks = [*map(Match, flat[::3], flat[1::3], flat[2::3]), Match(len(self.a), len(self.b), 0)]
        return self.matching_blocks

    @staticmethod
    def _ops(out, count):
        flat = out[: 5 * count].tolist()
        return [*zip([_TAGS[t] for t in flat[::5]], flat[1::5], flat[2::5], flat[3::5], flat[4::5])]

    def get_opcodes(self):
        if self.opcodes is None:
            args = self._args()
            out = _zeros(10 * min(len(args[0]), len(args[1])) + 5)
            self.opcodes = self._ops(out, _call("bdl_opcodes", *args, out))
        return self.opcodes

    def get_grouped_opcodes(self, n=3):
        n = _context(n)
        args = self._args()
        rows = 4 * min(len(args[0]), len(args[1])) + 2
        out, ends, need = _zeros(5 * rows), _zeros(rows), array("Q", [0])
        ops = self._ops(out, _call("bdl_grouped_opcodes", *args, n, out, ends, need))
        start = 0
        for end in ends[: need[0]]:
            yield ops[start:end]
            start = end

    def _ratio(self, matches):
        length = len(self.a) + len(self.b)
        return 2.0 * matches / length if length else 1.0

    def ratio(self):
        if self.matching_blocks is not None:
            return self._ratio(sum(m.size for m in self.matching_blocks))
        return self._ratio(_call("bdl_matched", *self._args(), 0))

    def quick_ratio(self):
        return self._ratio(_call("bdl_matched", *self._args(), 1))

    def real_quick_ratio(self):
        return self._ratio(min(len(self.a), len(self.b)))

    __class_getitem__ = classmethod(GenericAlias)


def get_close_matches(word, possibilities, n=3, cutoff=0.6):
    """The best n of possibilities scoring at least cutoff against word, best first."""
    if not n > 0:
        raise ValueError(f"n must be > 0: {n!r}")
    if not 0.0 <= cutoff <= 1.0:
        raise ValueError(f"cutoff must be in [0.0, 1.0]: {cutoff!r}")
    items = list(possibilities)
    if not isinstance(word, str) or not all(isinstance(x, str) for x in items):
        matcher, scored = SequenceMatcher(), []
        matcher.set_seq2(word)
        for x in items:
            matcher.set_seq1(x)
            if matcher.real_quick_ratio() >= cutoff and matcher.quick_ratio() >= cutoff and matcher.ratio() >= cutoff:
                scored.append((matcher.ratio(), x))
        return [x for _, x in sorted(scored, reverse=True)[:n]]
    out = _zeros(len(items))
    count = _call("bdl_close_matches", _chars(word), *_pack(items), ctypes.c_uint64(min(n, len(items))), float(cutoff), out)
    return [items[i] for i in out[:count]]


def IS_LINE_JUNK(line, pat=None):
    """True for a line that is blank or holds a single '#'."""
    return pat(line) is not None if pat else bool(_call("bdl_is_line_junk", _chars(line)))


def IS_CHARACTER_JUNK(ch, ws=" \t"):
    """True for a space or tab."""
    return ch in ws


def _format_range(start, stop, style):
    return _text("bdl_format_range", start, stop, style, chars=32, strings=1)[0]


def _format_range_unified(start, stop):
    return _format_range(start, stop, 0)


def _format_range_context(start, stop):
    return _format_range(start, stop, 1)


def _check_types(a, b, *args):
    for lines in (a, b):
        if lines and not isinstance(lines[0], str):
            raise TypeError(f"lines to compare must be str, not {type(lines[0]).__name__} ({lines[0]!r})")
    for arg in args:
        if not isinstance(arg, str):
            raise TypeError(f"all arguments must be str, not: {arg!r}")


def _file_diff(style, a, b, head, n):
    _check_types(a, b, *head)
    (ac, ae), (bc, be) = _pack(a), _pack(b)
    hc, he = _pack(head)
    lines = len(ae) + len(be)
    yield from _text("bdl_diff", ac, ae, bc, be, hc, he, _context(n), style,
                     chars=len(ac) + len(bc) + 2 * lines + 1024, strings=lines + 64)


def unified_diff(a, b, fromfile="", tofile="", fromfiledate="", tofiledate="", n=3, lineterm="\n"):
    """Lines of a unified diff between two lists of lines."""
    yield from _file_diff(0, a, b, (fromfile, tofile, fromfiledate, tofiledate, lineterm), n)


def context_diff(a, b, fromfile="", tofile="", fromfiledate="", tofiledate="", n=3, lineterm="\n"):
    """Lines of a context diff between two lists of lines."""
    yield from _file_diff(1, a, b, (fromfile, tofile, fromfiledate, tofiledate, lineterm), n)


def diff_bytes(dfunc, a, b, fromfile=b"", tofile=b"", fromfiledate=b"", tofiledate=b"", n=3, lineterm=b"\n"):
    """Run unified_diff or context_diff on lines of bytes."""
    def decode(s):
        try:
            return s.decode("ascii", "surrogateescape")
        except AttributeError as err:
            raise TypeError(f"all arguments must be bytes, not {type(s).__name__} ({s!r})") from err

    lines = dfunc([*map(decode, a)], [*map(decode, b)], decode(fromfile), decode(tofile), decode(fromfiledate),
                  decode(tofiledate), n, decode(lineterm))
    for line in lines:
        yield line.encode("ascii", "surrogateescape")


def _junk(b, linejunk, charjunk):
    """Positions of junk lines in b, and junk code points."""
    lines = array("I")
    if linejunk:
        verdict = {line: bool(linejunk(line)) for line in dict.fromkeys(b)}
        lines = array("I", [j for j, line in enumerate(b) if verdict[line]])
    chars = {" ", "\t"} if charjunk is IS_CHARACTER_JUNK else {c for c in set("".join(b)) if charjunk(c)} if charjunk else ()
    return lines, array("I", map(ord, chars))


class Differ:
    """Line-by-line deltas with hints about changes inside lines. See difflib.Differ."""

    def __init__(self, linejunk=None, charjunk=None):
        self.linejunk = linejunk
        self.charjunk = charjunk

    def compare(self, a, b):
        (ac, ae), (bc, be) = _pack(a), _pack(b)
        lines = len(ae) + len(be)
        yield from _text("bdl_ndiff", ac, ae, bc, be, *_junk(b, self.linejunk, self.charjunk),
                         chars=2 * (len(ac) + len(bc)) + 8 * lines, strings=2 * lines)


def ndiff(a, b, linejunk=None, charjunk=IS_CHARACTER_JUNK):
    """A Differ-style delta between two lists of lines."""
    return Differ(linejunk, charjunk).compare(a, b)


def restore(delta, which):
    """Text 1 or 2 of the pair an ndiff delta was made from."""
    if int(which) not in (1, 2):
        raise ValueError(f"unknown delta choice (must be 1 or 2): {which!r}")
    chars, ends = _pack(list(delta))
    yield from _text("bdl_restore", chars, ends, int(which) - 1, chars=len(chars), strings=len(ends))


def _mdiff(fromlines, tolines, context=None, linejunk=None, charjunk=IS_CHARACTER_JUNK):
    """Side-by-side rows ((number, text), (number, text), changed), as in difflib._mdiff."""
    (ac, ae), (bc, be) = _pack(fromlines), _pack(tolines)
    rows = 2 * (len(ae) + len(be)) + 2
    nums, changed = _zeros(2 * rows), _zeros(rows)
    text = _text("bdl_side_by_side", ac, ae, bc, be, *_junk(tolines, linejunk, charjunk),
                 ctypes.c_int64(-1 if context is None else _context(context)), nums, changed,
                 chars=4 * (len(ac) + len(bc)) + 8 * rows, strings=2 * rows)
    for k in range(len(text) // 2):
        if nums[2 * k] == _NUM_GAP:
            yield None, None, None
        else:
            left, right = ("" if x == _NUM_BLANK else x for x in nums[2 * k:2 * k + 2])
            yield (left, text[2 * k]), (right, text[2 * k + 1]), bool(changed[k])


class HtmlDiff:
    """Side-by-side HTML comparison with changes highlighted. See difflib.HtmlDiff."""

    _default_prefix = 0

    def __init__(self, tabsize=8, wrapcolumn=None, linejunk=None, charjunk=IS_CHARACTER_JUNK):
        if wrapcolumn is not None and wrapcolumn < 0:
            raise ValueError(f"wrapcolumn must be >= 0: {wrapcolumn!r}")
        self._tabsize = tabsize
        self._wrapcolumn = wrapcolumn
        self._linejunk = linejunk
        self._charjunk = charjunk

    def make_file(self, fromlines, tolines, fromdesc="", todesc="", context=False, numlines=5, *, charset="utf-8"):
        table = _chars(self.make_table(fromlines, tolines, fromdesc, todesc, context=context, numlines=numlines))
        page = _text("bdl_html_page", table, _chars(charset), chars=len(table) + 4096, strings=1)[0]
        return page.encode(charset, "xmlcharrefreplace").decode(charset)

    def _expand(self, lines):
        chars, ends = _pack(lines)
        return _text("bdl_expand_tabs", chars, ends, max(0, self._tabsize), chars=2 * len(chars) + 64, strings=len(ends))

    def make_table(self, fromlines, tolines, fromdesc="", todesc="", context=False, numlines=5):
        serial = HtmlDiff._default_prefix
        HtmlDiff._default_prefix += 1
        a, b = self._expand(fromlines), self._expand(tolines)
        (ac, ae), (bc, be) = _pack(a), _pack(b)
        options = array("I", [_context(numlines), not context, self._wrapcolumn or 0, serial])
        return _text("bdl_html_table", ac, ae, bc, be, *_junk(b, self._linejunk, self._charjunk),
                     *_pack([fromdesc, todesc]), options,
                     chars=4 * (len(ac) + len(bc)) + 300 * (len(ae) + len(be)) + 4096, strings=1)[0]
