"""Generate the hidden suite: operation scripts for tests/hidden/driver.c and
the output the header contracts require, computed with rbcsv_model.

Generation is deterministic (fixed seeds). The csv scripts are driven by the
model: it decides when to feed more input, when to finish and which output
buffer size to try next, the way a careful caller would. The C library must
then produce exactly the model's output for the same operations.
"""

import random

from rbcsv_model import (
    CSV_EFULL,
    CSV_END,
    CSV_EQUOTE,
    CSV_ETOOLONG,
    CSV_NEED_MORE,
    CSV_OK,
    RB_MAX_CAPACITY,
    Csv,
    Ring,
)


def hx(b):
    return b.hex() if b else "-"


class Script:
    def __init__(self):
        self.ops = []
        self.expected = []
        self.ring = None
        self.csv = None

    def label(self, text):
        self.ops.append("# " + text)
        self.expected.append("# " + text)

    def emit(self, op, result):
        self.ops.append(op)
        self.expected.append(result)

    # ring buffer operations -------------------------------------------------
    def rb_init(self, cap, pad):
        ok = 1 <= cap <= RB_MAX_CAPACITY
        if ok:
            self.ring = Ring(cap)
        self.emit(f"R {cap} {pad}", f"R {0 if ok else -1}")

    def rb_write(self, data):
        n = self.ring.write(data)
        self.emit(f"W {hx(data)}", f"W {n} {len(self.ring.data)}")

    def rb_discard(self, n):
        r = len(self.ring.read(n))
        self.emit(f"D {n}", f"D {r} {len(self.ring.data)}")

    def rb_readx(self, n):
        out = self.ring.read(n)
        self.emit(f"X {n}", f"X {len(out)} {hx(out)}")

    def rb_peek(self, off, n):
        out = self.ring.peek(off, n)
        self.emit(f"P {off} {n}", f"P {len(out)} {hx(out)}")

    def rb_at(self, off):
        self.emit(f"A {off}", f"A {self.ring.at(off)}")

    def rb_find(self, start, byte):
        p = self.ring.find(start, byte)
        self.emit(f"F {start} {byte}", "F 0 -" if p is None else f"F 1 {p}")

    def rb_clear(self):
        self.ring.data.clear()
        self.emit("C", f"C 0 {self.ring.cap}")

    def rb_stat(self):
        n = len(self.ring.data)
        self.emit("S", f"S {n} {self.ring.cap - n}")

    # csv operations ---------------------------------------------------------
    def csv_init(self, cap, pad, delim):
        ok = 1 <= cap <= RB_MAX_CAPACITY and delim not in (0x22, 0x0D, 0x0A)
        self.csv = Csv(cap, delim) if ok else None
        self.emit(f"I {cap} {pad} {delim}", f"I {0 if ok else -1}")
        return ok

    def csv_feed(self, data):
        n = self.csv.feed(data)
        self.emit(f"E {hx(data)}", f"E {n}")
        return n

    def csv_finish(self):
        self.csv.finish()
        self.emit("Z", "Z")

    def csv_next(self, outcap):
        c = self.csv
        st, fld, outlen, last = c.next(outcap)
        if st == CSV_OK:
            res = f"N 0 {outlen} {last} {c.record} {c.field} nul {hx(fld)}"
        elif st == CSV_ETOOLONG:
            res = f"N -1 {outlen} {c.record} {c.field}"
        else:
            res = f"N {st} {c.record} {c.field} untouched"
        self.emit(f"N {outcap}", res)
        return st, outlen


# ---------------------------------------------------------------------------
# ring buffer scripts

RB_ALPHABET = b"ab,\n\x00\xff"


def gen_rb_exhaustive():
    """Every head position and fill level for capacities 1..10."""
    s = Script()
    rng = random.Random(4101)
    for cap in range(1, 11):
        for head in range(cap):
            for fill in range(cap + 1):
                s.label(f"rb_exhaustive cap={cap} head={head} fill={fill}")
                s.rb_init(cap, (cap + head + fill) % 8)
                if head:
                    s.rb_write(b"." * head)
                    s.rb_discard(head)
                data = bytes(rng.choice(RB_ALPHABET) for _ in range(fill))
                s.rb_write(data)
                s.rb_stat()
                for off in range(fill + 1):
                    s.rb_at(off)
                targets = sorted(set(data)) + [0x7E]
                for off in range(fill + 1):
                    for t in targets:
                        s.rb_find(off, t)
                for off in range(fill + 1):
                    for n in sorted({0, 1, max(0, fill - off), fill + 1}):
                        s.rb_peek(off, n)
                s.rb_readx(rng.randint(0, fill))
                s.rb_write(bytes(rng.choice(RB_ALPHABET) for _ in range(rng.randint(0, cap))))
                now = len(s.ring.data)
                for off in range(now + 1):
                    for t in (0x2C, 0x0A, 0x00, 0x7E):
                        s.rb_find(off, t)
                s.rb_readx(cap + 1)
    s.label("rb_exhaustive invalid init")
    s.rb_init(5, 3)
    s.rb_write(b"abc")
    s.rb_init(0, 0)
    s.rb_init(RB_MAX_CAPACITY + 1, 0)
    s.rb_stat()
    s.rb_readx(3)
    return s


def gen_rb_random():
    """Long random operation sequences on random capacities."""
    s = Script()
    rng = random.Random(4102)
    for case in range(400):
        cap = rng.randint(1, 40)
        s.label(f"rb_random case={case} cap={cap}")
        s.rb_init(cap, rng.randint(0, 7))
        for _ in range(120):
            op = rng.random()
            n = len(s.ring.data)
            if op < 0.25:
                s.rb_write(bytes(rng.choice(RB_ALPHABET) for _ in range(rng.randint(0, cap + 2))))
            elif op < 0.35:
                s.rb_discard(rng.randint(0, cap + 1))
            elif op < 0.45:
                s.rb_readx(rng.randint(0, cap + 1))
            elif op < 0.60:
                s.rb_peek(rng.randint(0, n + 1), rng.randint(0, cap + 1))
            elif op < 0.70:
                s.rb_at(rng.randint(0, n + 1))
            elif op < 0.95:
                s.rb_find(rng.randint(0, n + 1), rng.choice(RB_ALPHABET + b"~"))
            elif op < 0.98:
                s.rb_stat()
            else:
                s.rb_clear()
    return s


# ---------------------------------------------------------------------------
# csv scripts

CORPUS = [
    b"", b"\n", b"\r\n", b"a", b"a\n", b"a,b,c\n1,2,3\n", b",,\n,\n", b"a,\n", b"a,",
    b'"a"', b'""', b'""\n', b'"",""\n', b'"a""b"', b'"a""', b'""""', b'"a,b\nc"\n',
    b'"a"\r\n', b'"a"\r', b'"a"\rx\n', b'"a"x', b'"a', b'a"b"c\n', b"a\rb\n", b"a\r",
    b"\r", b"\r\r\n", b"x\r\ny\r\n\r\n", b"\n\n\n", b",", b'","', b'"\r\n"\r\n',
    b"a" * 50 + b"," + b"b" * 30 + b"\n" + b"c" * 12,
    b'"' + b'""' * 20 + b'"\n',
    b'id,name,qty,note\r\n1,bolt,40,"M6, zinc"\r\n2,nut,125,\r\n3,"washer ""flat""",80,spare\r\n',
    b"k1=v1;k2=v2,\"x;y\"\n" * 3,
    b"\x00,\xff\n\xff\xfe,\x00\x00\n",
    b'"multi\nline\nfield","",x\n"end"',
    b"trailing,comma,\nand,more,\n,",
]
CAPS = [1, 2, 3, 4, 5, 7, 8, 9, 16]
CHUNKS = [1, 2, 3, 7, 0]  # 0 means the whole input at once


def stream(s, rng, data, cap, pad, delim, chunk, policy):
    """Drive one tokenizer over data like a careful caller; returns nothing.

    policy: "big" (always a roomy buffer), "exact" (ask the length with a
    zero-size buffer, then pass exactly length + 1), "tight" (first offer one
    byte too few, then exactly enough), "mixed" (random per field).
    """
    s.csv_init(cap, pad, delim)
    fed = 0
    finished = False
    for _ in range(20000):
        mode = policy if policy != "mixed" else rng.choice(["big", "exact", "tight"])
        if mode == "big":
            st, outlen = s.csv_next(len(data) + 2)
        elif mode == "exact":
            st, outlen = s.csv_next(0)
            if st == CSV_ETOOLONG:
                st, outlen = s.csv_next(outlen + 1)
        else:
            st, outlen = s.csv_next(1)
            if st == CSV_ETOOLONG:
                if outlen > 0:
                    st, outlen = s.csv_next(outlen)  # still one byte short
                st, outlen = s.csv_next(outlen + 1)
        if st == CSV_OK:
            continue
        if st == CSV_NEED_MORE:
            if fed < len(data):
                k = chunk or len(data)
                if chunk < 0:
                    k = rng.randint(1, 12)
                fed += s.csv_feed(data[fed:fed + k])
            elif not finished:
                s.csv_finish()
                finished = True
            continue
        # CSV_END, CSV_EFULL or CSV_EQUOTE: they must repeat.
        s.csv_next(len(data) + 2)
        if st == CSV_END:
            s.csv_feed(b"zz")  # accepted nothing after finish
            s.csv_next(len(data) + 2)
        return
    raise RuntimeError("stream did not terminate")


def gen_csv_corpus():
    s = Script()
    rng = random.Random(4103)
    policies = ["big", "exact", "tight", "mixed"]
    k = 0
    for i, data in enumerate(CORPUS):
        caps = sorted(set(CAPS + [len(data) + 1, len(data) + 8]))
        for cap in caps:
            for chunk in CHUNKS:
                policy = policies[k % len(policies)]
                k += 1
                delim = 0x3B if data.startswith(b"k1=") else 0x2C
                s.label(f"csv_corpus input={i} cap={cap} chunk={chunk} policy={policy}")
                stream(s, rng, data, cap, (cap + i) % 8, delim, chunk, policy)
    s.label("csv_corpus invalid init")
    s.csv_init(4, 0, 0x22)
    s.csv_init(4, 0, 0x0D)
    s.csv_init(4, 0, 0x0A)
    s.csv_init(0, 0, 0x2C)
    s.csv_init(RB_MAX_CAPACITY + 1, 0, 0x2C)
    return s


CSV_ALPHABET = [b"a", b"b", b"c", b",", b";", b"|", b"\t", b'"', b'"', b"\r", b"\n", b"\n", b" ", b"\xff", b"\x00"]


def gen_csv_random():
    s = Script()
    rng = random.Random(4104)
    for case in range(1500):
        n = rng.randint(0, 100)
        data = b"".join(rng.choice(CSV_ALPHABET) for _ in range(n))
        cap = rng.randint(1, n + 10)
        delim = rng.choice([0x2C, 0x2C, 0x2C, 0x3B, 0x09, 0x7C, 0x61])
        chunk = rng.choice([1, 2, 5, 0, -1, -1])
        policy = rng.choice(["big", "exact", "tight", "mixed"])
        s.label(f"csv_random case={case} cap={cap} delim={delim} chunk={chunk} policy={policy}")
        stream(s, rng, data, cap, rng.randint(0, 7), delim, chunk, policy)
    return s


GENERATORS = {
    "rb_exhaustive": gen_rb_exhaustive,
    "rb_random": gen_rb_random,
    "csv_corpus": gen_csv_corpus,
    "csv_random": gen_csv_random,
}


def build_all():
    return {name: gen() for name, gen in GENERATORS.items()}


if __name__ == "__main__":
    for name, script in build_all().items():
        print(name, len(script.ops), "operations")
