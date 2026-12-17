/*
 * rbcsv/csvtok.h - streaming CSV tokenizer.
 *
 * Input arrives in chunks of any size through csv_feed() and waits in a ring
 * buffer over caller-provided storage; csv_next() hands out one field at a
 * time. Nothing is allocated. Splitting the same input into different chunks
 * never changes the sequence of results apart from CSV_NEED_MORE (and
 * CSV_EFULL, which depends on how much input is buffered).
 *
 * Format accepted (RFC 4180 with these precise rules):
 *
 *  - A record ends at LF. If the byte just before that LF is CR (and is not
 *    inside quotes), the CR is dropped together with the LF. A CR anywhere
 *    else is an ordinary data byte.
 *  - Fields are separated by the delimiter given to csv_init().
 *  - A field whose first byte is '"' is quoted. It ends at the next '"' that
 *    is not immediately followed by another '"'; inside it, "" stands for a
 *    single '"', and the delimiter, CR and LF are data. The closing quote must
 *    be followed by the delimiter, LF, CR LF or the end of the input; anything
 *    else is CSV_EQUOTE, and so is a quoted field still open at the end of the
 *    input. A '"' that is not the first byte of a field is an ordinary byte.
 *  - Every line is a record with at least one field, so an empty line is a
 *    record holding one empty field, and a delimiter just before the end of a
 *    line or of the input is followed by one more, empty, field. An LF that is
 *    the last byte of the input does not start another record, and empty
 *    input holds no records.
 *  - After csv_finish(), a last record without a final LF is still returned.
 */
#ifndef RBCSV_CSVTOK_H
#define RBCSV_CSVTOK_H

#include <stddef.h>
#include <stdint.h>

#include "rbcsv/ringbuf.h"

enum csv_status {
    CSV_OK = 0,        /* a field was returned */
    CSV_NEED_MORE = 1, /* no complete field yet: feed more input or finish */
    CSV_END = 2,       /* finished and every field has been returned */
    CSV_ETOOLONG = -1, /* field longer than outcap - 1; nothing consumed */
    CSV_EFULL = -2,    /* the buffer is full and holds no complete field */
    CSV_EQUOTE = -3    /* malformed quoted field; returned from then on */
};

typedef struct csv {
    rb_t in;        /* buffered input that has not been returned yet */
    uint8_t delim;  /* field delimiter */
    uint8_t eof;    /* nonzero once csv_finish() was called */
    uint8_t state;  /* internal parser state */
    uint8_t spare;  /* reserved, zero */
    size_t record;  /* 0-based record index of the next field */
    size_t field;   /* 0-based index of the next field within its record */
} csv_t;

/*
 * Set up c with storage[0 .. cap) as its input buffer. Returns 0, or -1 if
 * the storage is unusable (see rb_init) or delim is '"', CR or LF.
 */
int csv_init(csv_t *c, void *storage, size_t cap, char delim);

/*
 * Buffer up to n bytes of input. Returns the number accepted, which is
 * min(n, free buffer space), and 0 after csv_finish(). data may be NULL only
 * when n is 0.
 */
size_t csv_feed(csv_t *c, const void *data, size_t n);

/* Declare the end of the input. Further csv_feed() calls accept nothing. */
void csv_finish(csv_t *c);

/*
 * Return the next field.
 *
 * CSV_OK: out holds the field bytes followed by a NUL, *outlen is the field
 * length without the NUL, *last is 1 if this field ends its record and 0
 * otherwise, and c->record / c->field have advanced to the next field.
 *
 * CSV_ETOOLONG: the field needs outcap >= *outlen + 1; *outlen holds its
 * length, nothing is consumed and the same field is returned by the next
 * call with a large enough buffer. out may be NULL when outcap is 0, which
 * makes this a way to ask for the length of the next field.
 *
 * Any other status leaves out, *outlen and *last untouched. outlen and last
 * must not be NULL.
 */
int csv_next(csv_t *c, char *out, size_t outcap, size_t *outlen, int *last);

/* A short constant description of a status value ("unknown status" if none). */
const char *csv_strerror(int status);

#endif /* RBCSV_CSVTOK_H */
