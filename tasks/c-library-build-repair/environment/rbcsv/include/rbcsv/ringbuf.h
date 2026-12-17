/*
 * rbcsv/ringbuf.h - fixed-capacity byte FIFO over caller-provided storage.
 *
 * The buffer never allocates and never fails for valid arguments: every
 * function reports how many bytes it moved. Offsets are logical: offset 0 is
 * the oldest stored byte, offset rb_len() - 1 the newest. Where the bytes sit
 * in the storage array (and whether they wrap around its end) is invisible to
 * callers.
 */
#ifndef RBCSV_RINGBUF_H
#define RBCSV_RINGBUF_H

#include <stddef.h>
#include <stdint.h>

/* Largest capacity rb_init() accepts. */
#define RB_MAX_CAPACITY ((size_t)1 << 30)

typedef struct rb {
    uint8_t *buf; /* storage, cap bytes, owned by the caller */
    size_t cap;   /* capacity in bytes, 1 <= cap <= RB_MAX_CAPACITY */
    size_t head;  /* storage index of the oldest byte, head < cap */
    size_t len;   /* number of bytes stored, len <= cap */
} rb_t;

/*
 * Set up rb over storage[0 .. cap). Returns 0 on success, or -1 (leaving rb
 * untouched) if storage is NULL, cap is 0 or cap > RB_MAX_CAPACITY. The
 * storage may have any alignment.
 */
int rb_init(rb_t *rb, void *storage, size_t cap);

/* Drop every stored byte. */
void rb_clear(rb_t *rb);

/* Number of bytes stored. */
size_t rb_len(const rb_t *rb);

/* Number of bytes that can still be written: cap - len. */
size_t rb_space(const rb_t *rb);

/*
 * Append up to n bytes from src after the newest byte. Returns the number
 * appended, min(n, rb_space(rb)). src may be NULL only when n is 0.
 */
size_t rb_write(rb_t *rb, const void *src, size_t n);

/*
 * Remove up to n of the oldest bytes, copying them to dst first unless dst
 * is NULL (then they are discarded). Returns the number removed,
 * min(n, rb_len(rb)).
 */
size_t rb_read(rb_t *rb, void *dst, size_t n);

/*
 * Copy up to n bytes, starting at logical offset off, to dst without
 * removing them. Returns the number copied, min(n, rb_len(rb) - off), or 0
 * when off >= rb_len(rb). dst may be NULL only when n is 0.
 */
size_t rb_peek(const rb_t *rb, size_t off, void *dst, size_t n);

/* The byte at logical offset off (0..255), or -1 when off >= rb_len(rb). */
int rb_at(const rb_t *rb, size_t off);

/*
 * Find the first byte equal to `byte` at a logical offset >= from. On
 * success store its offset in *pos and return 1. Return 0 (leaving *pos
 * untouched) when there is none, including when from >= rb_len(rb).
 */
int rb_find(const rb_t *rb, size_t from, uint8_t byte, size_t *pos);

#endif /* RBCSV_RINGBUF_H */
