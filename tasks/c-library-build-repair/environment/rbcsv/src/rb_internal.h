/*
 * rb_internal.h - helpers shared by ringbuf.c and csvtok.c. Not installed.
 */
#ifndef RBCSV_RB_INTERNAL_H
#define RBCSV_RB_INTERNAL_H

#include <stddef.h>
#include <stdint.h>

#include "rbcsv/ringbuf.h"

/* Storage index of logical offset off, for off <= rb->cap. */
static inline size_t rb__index(const rb_t *rb, size_t off)
{
    size_t i = rb->head + off;
    return i >= rb->cap ? i - rb->cap : i;
}

#define RB__ONES UINT64_C(0x0101010101010101)
#define RB__HIGHS UINT64_C(0x8080808080808080)

/* Nonzero when at least one of the eight bytes of w is zero. */
static inline uint64_t rb__has_zero_byte(uint64_t w)
{
    return (w - RB__ONES) & ~w & RB__HIGHS;
}

/* The eight bytes at p as one word, in memory order. */
static inline uint64_t rb__load_word(const uint8_t *p)
{
    return *(const uint64_t *)p;
}

/*
 * Index of the first byte of p[0 .. n) equal to a or to b, or n if there is
 * none. Long runs are skipped a word at a time.
 */
static inline size_t rb__scan2(const uint8_t *p, size_t n, uint8_t a, uint8_t b)
{
    const uint64_t pa = RB__ONES * a;
    const uint64_t pb = RB__ONES * b;
    size_t i = 0;

    while (i + 8 <= n) {
        uint64_t w = rb__load_word(p + i);
        if (rb__has_zero_byte(w ^ pa) | rb__has_zero_byte(w ^ pb))
            break;
        i += 8;
    }
    for (; i < n; i++) {
        if (p[i] == a || p[i] == b)
            return i;
    }
    return n;
}

/*
 * Like rb_find(), but stops at the first byte equal to a or to b. Defined in
 * ringbuf.c; csvtok.c uses it to find the end of an unquoted field.
 */
int rb__find2(const rb_t *rb, size_t from, uint8_t a, uint8_t b, size_t *pos);

#endif /* RBCSV_RB_INTERNAL_H */
