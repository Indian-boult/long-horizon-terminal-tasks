"""Executable model of the rbcsv public contract (include/rbcsv/*.h).

The model works on logical byte strings only, so it knows nothing about
storage indexes or wraparound. The hidden suite drives the C library and this
model with the same operation scripts and requires identical output.
"""

CSV_OK, CSV_NEED_MORE, CSV_END = 0, 1, 2
CSV_ETOOLONG, CSV_EFULL, CSV_EQUOTE = -1, -2, -3
RB_MAX_CAPACITY = 1 << 30

ST_RECORD, ST_FIELD, ST_BROKEN = 0, 1, 2


class Ring:
    def __init__(self, cap):
        self.cap = cap
        self.data = bytearray()

    def write(self, b):
        n = min(len(b), self.cap - len(self.data))
        self.data += b[:n]
        return n

    def read(self, n):
        n = min(n, len(self.data))
        out = bytes(self.data[:n])
        del self.data[:n]
        return out

    def peek(self, off, n):
        if off >= len(self.data):
            return b""
        return bytes(self.data[off:off + n])

    def at(self, off):
        return self.data[off] if off < len(self.data) else -1

    def find(self, start, byte):
        if start >= len(self.data):
            return None
        i = self.data.find(bytes([byte]), start)
        return None if i < 0 else i

    def space(self):
        return self.cap - len(self.data)


class Csv:
    def __init__(self, cap, delim):
        self.ring = Ring(cap)
        self.delim = delim
        self.eof = False
        self.state = ST_RECORD
        self.record = 0
        self.field = 0

    def feed(self, b):
        if self.eof:
            return 0
        return self.ring.write(b)

    def finish(self):
        self.eof = True

    def _incomplete(self):
        return CSV_EFULL if self.ring.space() == 0 else CSV_NEED_MORE

    def _broken(self):
        self.state = ST_BROKEN
        return CSV_EQUOTE

    def _parse(self):
        """(status, field_bytes, consume, ends_record) for the front field."""
        d = self.ring.data
        if not d:
            if not self.eof:
                return CSV_NEED_MORE, None, 0, 0
            if self.state == ST_RECORD:
                return CSV_END, None, 0, 0
            return CSV_OK, b"", 0, 1
        if d[0] == 0x22:  # quoted
            i = 1
            out = bytearray()
            while True:
                q = d.find(b'"', i)
                if q < 0:
                    return (self._broken() if self.eof else self._incomplete()), None, 0, 0
                out += d[i:q]
                if q + 1 == len(d):
                    if not self.eof:
                        return self._incomplete(), None, 0, 0
                    return CSV_OK, bytes(out), len(d), 1
                nxt = d[q + 1]
                if nxt == 0x22:
                    out += b'"'
                    i = q + 2
                    continue
                if nxt == self.delim:
                    return CSV_OK, bytes(out), q + 2, 0
                if nxt == 0x0A:
                    return CSV_OK, bytes(out), q + 2, 1
                if nxt == 0x0D:
                    if q + 2 == len(d):
                        if not self.eof:
                            return self._incomplete(), None, 0, 0
                        return self._broken(), None, 0, 0
                    if d[q + 2] != 0x0A:
                        return self._broken(), None, 0, 0
                    return CSV_OK, bytes(out), q + 3, 1
                return self._broken(), None, 0, 0
        # unquoted
        for p, ch in enumerate(d):
            if ch == self.delim or ch == 0x0A:
                if ch == 0x0A:
                    end = p - 1 if (p > 0 and d[p - 1] == 0x0D) else p
                    return CSV_OK, bytes(d[:end]), p + 1, 1
                return CSV_OK, bytes(d[:p]), p + 1, 0
        if not self.eof:
            return self._incomplete(), None, 0, 0
        return CSV_OK, bytes(d), len(d), 1

    def next(self, outcap):
        """(status, field_or_None, outlen_or_None, last_or_None)."""
        if self.state == ST_BROKEN:
            return CSV_EQUOTE, None, None, None
        status, fld, consume, ends = self._parse()
        if status != CSV_OK:
            return status, None, None, None
        if outcap <= len(fld):
            return CSV_ETOOLONG, None, len(fld), None
        self.ring.read(consume)
        if ends:
            self.record += 1
            self.field = 0
            self.state = ST_RECORD
        else:
            self.field += 1
            self.state = ST_FIELD
        return CSV_OK, fld, len(fld), ends


def tokenize(data, cap=None, chunk=None, delim=0x2C):
    """Convenience: stream data through the model and render the result the
    way tests/test_csvtok.c renders it: fields separated by '|', records
    ended by '/', an error as '!NAME' and then stop."""
    cap = cap or max(1, len(data) + 1)
    chunk = chunk or len(data) or 1
    c = Csv(cap, delim)
    fed = 0
    out = []
    names = {CSV_EFULL: "EFULL", CSV_EQUOTE: "EQUOTE", CSV_ETOOLONG: "ETOOLONG"}
    while True:
        st, fld, _, last = c.next(256)
        if st == CSV_OK:
            out.append(fld.decode("latin-1") + ("/" if last else "|"))
            continue
        if st == CSV_NEED_MORE:
            if fed < len(data):
                fed += c.feed(data[fed:fed + chunk])
            else:
                c.finish()
            continue
        if st == CSV_END:
            break
        out.append("!" + names[st])
        break
    return "".join(out)
