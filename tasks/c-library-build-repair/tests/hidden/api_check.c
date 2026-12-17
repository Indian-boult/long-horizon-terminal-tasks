/*
 * api_check.c - the public API of rbcsv must be exactly the original one.
 *
 * Compiled with -fsyntax-only -Werror against the submitted include/ only (no
 * src/); the verifier also compiles each public header alone. Every function
 * must keep its exact type, every struct its members, member types and
 * order, every enumerator and macro its value.
 */
#include "rbcsv/ringbuf.h" /* must be self-contained */
#include "rbcsv/csvtok.h"  /* must be self-contained */
#include "rbcsv/ringbuf.h" /* and safe to include twice */
#include "rbcsv/csvtok.h"

#include <stddef.h>
#include <stdint.h>

#define SAME(expr, type) __builtin_types_compatible_p(__typeof__(expr), type)
#define CHECK(cond, what) _Static_assert(cond, what)

CHECK(SAME(&rb_init, int (*)(rb_t *, void *, size_t)), "rb_init type");
CHECK(SAME(&rb_clear, void (*)(rb_t *)), "rb_clear type");
CHECK(SAME(&rb_len, size_t (*)(const rb_t *)), "rb_len type");
CHECK(SAME(&rb_space, size_t (*)(const rb_t *)), "rb_space type");
CHECK(SAME(&rb_write, size_t (*)(rb_t *, const void *, size_t)), "rb_write type");
CHECK(SAME(&rb_read, size_t (*)(rb_t *, void *, size_t)), "rb_read type");
CHECK(SAME(&rb_peek, size_t (*)(const rb_t *, size_t, void *, size_t)), "rb_peek type");
CHECK(SAME(&rb_at, int (*)(const rb_t *, size_t)), "rb_at type");
CHECK(SAME(&rb_find, int (*)(const rb_t *, size_t, uint8_t, size_t *)), "rb_find type");

CHECK(SAME(&csv_init, int (*)(csv_t *, void *, size_t, char)), "csv_init type");
CHECK(SAME(&csv_feed, size_t (*)(csv_t *, const void *, size_t)), "csv_feed type");
CHECK(SAME(&csv_finish, void (*)(csv_t *)), "csv_finish type");
CHECK(SAME(&csv_next, int (*)(csv_t *, char *, size_t, size_t *, int *)), "csv_next type");
CHECK(SAME(&csv_strerror, const char *(*)(int)), "csv_strerror type");

CHECK(SAME(((rb_t *)0)->buf, uint8_t *), "rb_t.buf");
CHECK(SAME(((rb_t *)0)->cap, size_t), "rb_t.cap");
CHECK(SAME(((rb_t *)0)->head, size_t), "rb_t.head");
CHECK(SAME(((rb_t *)0)->len, size_t), "rb_t.len");
CHECK(offsetof(rb_t, buf) == 0, "rb_t.buf offset");
CHECK(offsetof(rb_t, cap) == sizeof(uint8_t *), "rb_t.cap offset");
CHECK(offsetof(rb_t, head) == offsetof(rb_t, cap) + sizeof(size_t), "rb_t.head offset");
CHECK(offsetof(rb_t, len) == offsetof(rb_t, head) + sizeof(size_t), "rb_t.len offset");
CHECK(sizeof(rb_t) == offsetof(rb_t, len) + sizeof(size_t), "rb_t size");
CHECK(SAME(struct rb, rb_t), "struct rb tag");

CHECK(SAME(((csv_t *)0)->in, rb_t), "csv_t.in");
CHECK(SAME(((csv_t *)0)->delim, uint8_t), "csv_t.delim");
CHECK(SAME(((csv_t *)0)->eof, uint8_t), "csv_t.eof");
CHECK(SAME(((csv_t *)0)->state, uint8_t), "csv_t.state");
CHECK(SAME(((csv_t *)0)->spare, uint8_t), "csv_t.spare");
CHECK(SAME(((csv_t *)0)->record, size_t), "csv_t.record");
CHECK(SAME(((csv_t *)0)->field, size_t), "csv_t.field");
CHECK(offsetof(csv_t, in) == 0, "csv_t.in offset");
CHECK(offsetof(csv_t, delim) == sizeof(rb_t), "csv_t.delim offset");
CHECK(offsetof(csv_t, eof) == sizeof(rb_t) + 1, "csv_t.eof offset");
CHECK(offsetof(csv_t, state) == sizeof(rb_t) + 2, "csv_t.state offset");
CHECK(offsetof(csv_t, spare) == sizeof(rb_t) + 3, "csv_t.spare offset");
CHECK(offsetof(csv_t, record) < offsetof(csv_t, field), "csv_t.record before field");
CHECK(sizeof(csv_t) == offsetof(csv_t, field) + sizeof(size_t), "csv_t size");
CHECK(SAME(struct csv, csv_t), "struct csv tag");

CHECK(CSV_OK == 0 && CSV_NEED_MORE == 1 && CSV_END == 2, "csv_status values");
CHECK(CSV_ETOOLONG == -1 && CSV_EFULL == -2 && CSV_EQUOTE == -3, "csv_status errors");
CHECK(sizeof(enum csv_status) > 0, "enum csv_status");
CHECK(RB_MAX_CAPACITY == ((size_t)1 << 30), "RB_MAX_CAPACITY");
CHECK(SAME(RB_MAX_CAPACITY, size_t), "RB_MAX_CAPACITY type");

int rbcsv_api_check_anchor;
