/*
 * test_ringbuf.c - unit tests for rbcsv/ringbuf.h.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "rbcsv/ringbuf.h"
#include "testlib.h"

static void init_rejects_bad_arguments(void)
{
    rb_t rb;
    uint8_t storage[4];

    CHECK(rb_init(&rb, NULL, 4) == -1);
    CHECK(rb_init(&rb, storage, 0) == -1);
    CHECK(rb_init(&rb, storage, RB_MAX_CAPACITY + 1) == -1);
    CHECK(rb_init(&rb, storage, 4) == 0);
    CHECK(rb_len(&rb) == 0);
    CHECK(rb_space(&rb) == 4);
}

static void write_then_read(void)
{
    rb_t rb;
    uint8_t storage[8];
    char out[8];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_write(&rb, "hello", 5) == 5);
    CHECK(rb_len(&rb) == 5);
    CHECK(rb_read(&rb, out, 3) == 3);
    CHECK(memcmp(out, "hel", 3) == 0);
    CHECK(rb_read(&rb, out, 8) == 2);
    CHECK(memcmp(out, "lo", 2) == 0);
    CHECK(rb_len(&rb) == 0);
}

static void write_is_limited_by_space(void)
{
    rb_t rb;
    uint8_t storage[4];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_write(&rb, "abcdef", 6) == 4);
    CHECK(rb_space(&rb) == 0);
    CHECK(rb_write(&rb, "x", 1) == 0);
    CHECK(rb_write(&rb, NULL, 0) == 0);
}

static void read_with_null_discards(void)
{
    rb_t rb;
    uint8_t storage[6];
    char out[6];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_write(&rb, "abcdef", 6) == 6);
    CHECK(rb_read(&rb, NULL, 4) == 4);
    CHECK(rb_read(&rb, out, 6) == 2);
    CHECK(memcmp(out, "ef", 2) == 0);
}

static void peek_does_not_consume(void)
{
    rb_t rb;
    uint8_t storage[8];
    char out[8];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_write(&rb, "abcdef", 6) == 6);
    CHECK(rb_peek(&rb, 2, out, 3) == 3);
    CHECK(memcmp(out, "cde", 3) == 0);
    CHECK(rb_peek(&rb, 4, out, 8) == 2);
    CHECK(memcmp(out, "ef", 2) == 0);
    CHECK(rb_peek(&rb, 6, out, 1) == 0);
    CHECK(rb_len(&rb) == 6);
}

static void data_survives_wraparound(void)
{
    rb_t rb;
    uint8_t storage[8];
    char out[8];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_write(&rb, "123456", 6) == 6);
    CHECK(rb_read(&rb, NULL, 5) == 5);
    CHECK(rb_write(&rb, "abcdefg", 7) == 7); /* wraps past the end */
    CHECK(rb_len(&rb) == 8);
    CHECK(rb_at(&rb, 0) == '6');
    CHECK(rb_at(&rb, 7) == 'g');
    CHECK(rb_peek(&rb, 1, out, 7) == 7);
    CHECK(memcmp(out, "abcdefg", 7) == 0);
    CHECK(rb_read(&rb, out, 8) == 8);
    CHECK(memcmp(out, "6abcdefg", 8) == 0);
}

static void at_out_of_range(void)
{
    rb_t rb;
    uint8_t storage[3];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_at(&rb, 0) == -1);
    CHECK(rb_write(&rb, "\xff", 1) == 1);
    CHECK(rb_at(&rb, 0) == 255);
    CHECK(rb_at(&rb, 1) == -1);
}

static void find_in_contiguous_data(void)
{
    rb_t rb;
    uint8_t *storage = malloc(64);
    size_t pos = 99;
    int ok = 1;

    CHECK(storage != NULL);
    CHECK(rb_init(&rb, storage, 64) == 0);
    CHECK(rb_write(&rb, "the quick brown fox jumps over the lazy dog", 43) == 43);
    ok &= rb_find(&rb, 0, 'q', &pos) == 1 && pos == 4;
    ok &= rb_find(&rb, 5, 'o', &pos) == 1 && pos == 12;
    ok &= rb_find(&rb, 0, 'g', &pos) == 1 && pos == 42;
    pos = 99;
    ok &= rb_find(&rb, 0, '#', &pos) == 0 && pos == 99;
    ok &= rb_find(&rb, 43, 't', &pos) == 0;
    free(storage);
    CHECK(ok);
}

static void clear_resets(void)
{
    rb_t rb;
    uint8_t storage[4];

    CHECK(rb_init(&rb, storage, sizeof storage) == 0);
    CHECK(rb_write(&rb, "abc", 3) == 3);
    rb_clear(&rb);
    CHECK(rb_len(&rb) == 0);
    CHECK(rb_space(&rb) == 4);
    CHECK(rb_at(&rb, 0) == -1);
}

const struct tl_case ringbuf_cases[] = {
    {"init_rejects_bad_arguments", init_rejects_bad_arguments},
    {"write_then_read", write_then_read},
    {"write_is_limited_by_space", write_is_limited_by_space},
    {"read_with_null_discards", read_with_null_discards},
    {"peek_does_not_consume", peek_does_not_consume},
    {"data_survives_wraparound", data_survives_wraparound},
    {"at_out_of_range", at_out_of_range},
    {"find_in_contiguous_data", find_in_contiguous_data},
    {"clear_resets", clear_resets},
};
const size_t ringbuf_ncases = sizeof ringbuf_cases / sizeof ringbuf_cases[0];
