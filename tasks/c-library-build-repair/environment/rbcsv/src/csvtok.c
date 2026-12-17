/*
 * csvtok.c - streaming CSV tokenizer. See include/rbcsv/csvtok.h.
 *
 * csv_next() looks for one complete field at the front of the buffered input
 * and only consumes it once it knows the field and its terminator in full, so
 * a call that returns anything but CSV_OK leaves the input as it was.
 */
#include <string.h>

#include "rbcsv/csvtok.h"
#include "rb_internal.h"

enum {
    ST_RECORD = 0, /* the next field, if any, starts a record */
    ST_FIELD = 1,  /* a delimiter was consumed, so another field follows */
    ST_BROKEN = 2  /* a quoted field was malformed */
};

int csv_init(csv_t *c, void *storage, size_t cap, char delim)
{
    uint8_t d = (uint8_t)delim;

    if (d == '"' || d == '\r' || d == '\n')
        return -1;
    if (rb_init(&c->in, storage, cap) != 0)
        return -1;
    c->delim = d;
    c->eof = 0;
    c->state = ST_RECORD;
    c->spare = 0;
    c->record = 0;
    c->field = 0;
    return 0;
}

size_t csv_feed(csv_t *c, const void *data, size_t n)
{
    if (c->eof)
        return 0;
    return rb_write(&c->in, data, n);
}

void csv_finish(csv_t *c)
{
    c->eof = 1;
}

/* Status for "no complete field buffered yet" while more input may come. */
static int csv__incomplete(const csv_t *c)
{
    return rb_space(&c->in) == 0 ? CSV_EFULL : CSV_NEED_MORE;
}

static int csv__broken(csv_t *c)
{
    c->state = ST_BROKEN;
    return CSV_EQUOTE;
}

/* Copy the inside of a quoted field, offsets [from, to), turning "" into ". */
static void csv__copy_quoted(const rb_t *in, size_t from, size_t to, char *out)
{
    size_t i = from, k = 0;

    while (i < to) {
        int ch = rb_at(in, i);
        out[k++] = (char)ch;
        i += (ch == '"') ? 2 : 1;
    }
}

int csv_next(csv_t *c, char *out, size_t outcap, size_t *outlen, int *last)
{
    const rb_t *in = &c->in;
    size_t len = rb_len(in);
    size_t flen;        /* length of the field as returned */
    size_t consume;     /* input bytes used by the field and its terminator */
    size_t close_q = 0; /* quoted field: offset of the closing quote */
    int quoted = 0;
    int ends_record;

    if (c->state == ST_BROKEN)
        return CSV_EQUOTE;

    if (len == 0) {
        if (!c->eof)
            return CSV_NEED_MORE;
        if (c->state == ST_RECORD)
            return CSV_END;
        /* The input ended right after a delimiter: one empty field is left. */
        flen = 0;
        consume = 0;
        ends_record = 1;
    } else if (rb_at(in, 0) == '"') {
        size_t from = 1, q;
        int next;

        quoted = 1;
        flen = 0;
        for (;;) {
            if (!rb_find(in, from, '"', &q)) {
                if (c->eof)
                    return csv__broken(c); /* still open at end of input */
                return csv__incomplete(c);
            }
            flen += q - from;
            if (q + 1 == len) {
                /* The newest byte is a quote: it could be half of "". */
                if (!c->eof)
                    return csv__incomplete(c);
                close_q = q;
                consume = len;
                ends_record = 1;
                break;
            }
            next = rb_at(in, q + 1);
            if (next == '"') {
                flen += 1;
                from = q + 2;
                continue;
            }
            close_q = q;
            if (next == c->delim) {
                consume = q + 2;
                ends_record = 0;
            } else if (next == '\n') {
                consume = q + 2;
                ends_record = 1;
            } else if (next == '\r') {
                if (q + 2 == len) {
                    if (!c->eof)
                        return csv__incomplete(c);
                    return csv__broken(c);
                }
                if (rb_at(in, q + 2) != '\n')
                    return csv__broken(c);
                consume = q + 3;
                ends_record = 1;
            } else {
                return csv__broken(c);
            }
            break;
        }
    } else {
        size_t p;

        if (rb__find2(in, 0, c->delim, '\n', &p)) {
            ends_record = rb_at(in, p) == '\n';
            flen = p;
            if (ends_record && p > 0 && rb_at(in, p - 1) == '\r')
                flen = p - 1;
            consume = p + 1;
        } else {
            if (!c->eof)
                return csv__incomplete(c);
            flen = len; /* the last field of the input */
            consume = len;
            ends_record = 1;
        }
    }

    if (outcap <= flen) {
        *outlen = flen;
        return CSV_ETOOLONG;
    }
    if (quoted)
        csv__copy_quoted(in, 1, close_q, out);
    else
        rb_peek(in, 0, out, flen);
    out[flen] = '\0';
    rb_read(&c->in, NULL, consume);

    *outlen = flen;
    *last = ends_record;
    if (ends_record) {
        c->record++;
        c->field = 0;
        c->state = ST_RECORD;
    } else {
        c->field++;
        c->state = ST_FIELD;
    }
    return CSV_OK;
}

const char *csv_strerror(int status)
{
    switch (status) {
    case CSV_OK:
        return "field returned";
    case CSV_NEED_MORE:
        return "need more input";
    case CSV_END:
        return "end of input";
    case CSV_ETOOLONG:
        return "field does not fit in the output buffer";
    case CSV_EFULL:
        return "input buffer full without a complete field";
    case CSV_EQUOTE:
        return "malformed quoted field";
    default:
        return "unknown status";
    }
}
