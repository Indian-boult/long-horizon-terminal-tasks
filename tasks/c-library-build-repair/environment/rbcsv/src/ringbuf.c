/*
 * ringbuf.c - fixed-capacity byte FIFO. See include/rbcsv/ringbuf.h.
 *
 * The stored bytes occupy storage indexes head, head + 1, ... modulo cap, so
 * any run of them is at most two contiguous pieces: from a start index up to
 * the end of the storage, then from index 0.
 */
#include <string.h>

#include "rbcsv/ringbuf.h"
#include "rb_internal.h"

int rb_init(rb_t *rb, void *storage, size_t cap)
{
    if (storage == NULL || cap == 0 || cap > RB_MAX_CAPACITY)
        return -1;
    rb->buf = storage;
    rb->cap = cap;
    rb->head = 0;
    rb->len = 0;
    return 0;
}

void rb_clear(rb_t *rb)
{
    rb->head = 0;
    rb->len = 0;
}

size_t rb_len(const rb_t *rb)
{
    return rb->len;
}

size_t rb_space(const rb_t *rb)
{
    return rb->cap - rb->len;
}

size_t rb_write(rb_t *rb, const void *src, size_t n)
{
    const uint8_t *s = src;
    size_t space = rb->cap - rb->len;
    size_t tail, first;

    if (n > space)
        n = space;
    if (n == 0)
        return 0;

    tail = rb__index(rb, rb->len);
    first = rb->cap - tail; /* room before the end of the storage */
    if (first > n)
        first = n;
    memcpy(rb->buf + tail, s, first);
    memcpy(rb->buf, s + first, n - first);
    rb->len += n;
    return n;
}

size_t rb_peek(const rb_t *rb, size_t off, void *dst, size_t n)
{
    uint8_t *d = dst;
    size_t start, first;

    if (off >= rb->len)
        return 0;
    if (n > rb->len - off)
        n = rb->len - off;
    if (n == 0)
        return 0;

    start = rb__index(rb, off);
    first = rb->cap - start;
    if (first > n)
        first = n;
    memcpy(d, rb->buf + start, first);
    memcpy(d + first, rb->buf, n - first);
    return n;
}

size_t rb_read(rb_t *rb, void *dst, size_t n)
{
    if (n > rb->len)
        n = rb->len;
    if (n == 0)
        return 0;

    if (dst != NULL)
        rb_peek(rb, 0, dst, n);
    rb->head = rb__index(rb, n);
    rb->len -= n;
    return n;
}

int rb_at(const rb_t *rb, size_t off)
{
    if (off >= rb->len)
        return -1;
    return rb->buf[rb__index(rb, off)];
}

int rb__find2(const rb_t *rb, size_t from, uint8_t a, uint8_t b, size_t *pos)
{
    size_t n, start, first, end, i;

    if (from >= rb->len)
        return 0;

    n = rb->len - from; /* bytes left to search */
    start = rb__index(rb, from);
    first = rb->cap - start;
    if (first > n)
        first = n;

    /* First piece: storage[start .. start + first). */
    i = rb__scan2(rb->buf + start, first, a, b);
    if (i < first) {
        *pos = from + i;
        return 1;
    }

    /* Second piece, when the bytes wrap: storage[0 .. end), where end is the
     * storage index of the newest byte. */
    if (n > first) {
        end = n - first - 1;
        i = rb__scan2(rb->buf, end, a, b);
        if (i < end) {
            *pos = from + first + i;
            return 1;
        }
    }
    return 0;
}

int rb_find(const rb_t *rb, size_t from, uint8_t byte, size_t *pos)
{
    return rb__find2(rb, from, byte, byte, pos);
}
