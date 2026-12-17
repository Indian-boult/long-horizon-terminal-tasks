/*
 * test_csvtok.c - unit tests for rbcsv/csvtok.h.
 *
 * Most tests stream an input through the tokenizer and compare a rendering
 * of the result: fields are separated by '|', each record ends with '/', and
 * an error status appears as "!NAME" and stops the run.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "rbcsv/csvtok.h"
#include "testlib.h"

static char rendered[4096];

static void append(const char *s, size_t n)
{
    size_t used = strlen(rendered);

    if (used + n >= sizeof rendered)
        n = sizeof rendered - used - 1;
    memcpy(rendered + used, s, n);
    rendered[used + n] = '\0';
}

/*
 * Feed input (len bytes) in pieces of at most chunk bytes through a
 * tokenizer whose buffer holds cap bytes; render every field.
 */
static const char *tokenize(const char *input, size_t len, size_t cap,
                            size_t chunk, char delim)
{
    csv_t c;
    uint8_t *storage = malloc(cap);
    char field[256];
    size_t fed = 0, flen;
    int last, status;

    rendered[0] = '\0';
    if (storage == NULL || csv_init(&c, storage, cap, delim) != 0) {
        free(storage);
        append("!INIT", 5);
        return rendered;
    }
    for (;;) {
        status = csv_next(&c, field, sizeof field, &flen, &last);
        if (status == CSV_OK) {
            append(field, flen);
            append(last ? "/" : "|", 1);
        } else if (status == CSV_NEED_MORE) {
            if (fed < len) {
                size_t want = len - fed < chunk ? len - fed : chunk;
                fed += csv_feed(&c, input + fed, want);
            } else {
                csv_finish(&c);
            }
        } else if (status == CSV_END) {
            break;
        } else {
            append(status == CSV_EFULL    ? "!EFULL"
                   : status == CSV_EQUOTE ? "!EQUOTE"
                                          : "!OTHER",
                   status == CSV_EQUOTE ? 7 : 6);
            break;
        }
    }
    free(storage);
    return rendered;
}

#define TOKENIZE(lit, cap, chunk) tokenize((lit), sizeof(lit) - 1, (cap), (chunk), ',')

static void simple_records(void)
{
    CHECK_STR(TOKENIZE("a,b\nc,d\n", 64, 64), "a|b/c|d/");
}

static void crlf_line_endings(void)
{
    CHECK_STR(TOKENIZE("x,y\r\nz,w\r\n", 64, 64), "x|y/z|w/");
}

static void lone_cr_is_data(void)
{
    CHECK_STR(TOKENIZE("a\rb,c\r\n", 64, 64), "a\rb|c/");
}

static void quoted_fields(void)
{
    CHECK_STR(TOKENIZE("\"a,b\",\"say \"\"hi\"\"\",\"two\nlines\"\nend\n", 64, 64),
              "a,b|say \"hi\"|two\nlines/end/");
}

static void quote_inside_unquoted_field(void)
{
    CHECK_STR(TOKENIZE("ab\"c,d\n", 64, 64), "ab\"c|d/");
}

static void empty_fields_and_lines(void)
{
    CHECK_STR(TOKENIZE("a,,b\n\n,\n", 64, 64), "a||b//|/");
}

static void last_record_without_newline(void)
{
    CHECK_STR(TOKENIZE("a,b\nc", 64, 64), "a|b/c/");
    CHECK_STR(TOKENIZE("a,", 64, 64), "a|/");
}

static void byte_by_byte_feeding(void)
{
    CHECK_STR(TOKENIZE("\"a,b\",\"say \"\"hi\"\"\"\r\nx,\r\n", 64, 1),
              "a,b|say \"hi\"/x|/");
}

static void other_delimiters(void)
{
    CHECK_STR(tokenize("a;b,c;\"d;e\"\n", 12, 64, 64, ';'), "a|b,c|d;e/");
    CHECK_STR(tokenize("a\tb\n", 4, 64, 64, '\t'), "a|b/");
}

static void malformed_quotes(void)
{
    CHECK_STR(TOKENIZE("\"ab\"x,c\n", 64, 64), "!EQUOTE");
    CHECK_STR(TOKENIZE("a,\"bc\n", 64, 64), "a|!EQUOTE");
}

static void field_longer_than_buffer(void)
{
    CHECK_STR(TOKENIZE("abcdefghijkl,m\n", 8, 4), "!EFULL");
}

static void too_long_then_retry(void)
{
    csv_t c;
    uint8_t storage[32];
    char small[4], big[16];
    size_t flen = 0;
    int last = -1;

    CHECK(csv_init(&c, storage, sizeof storage, ',') == 0);
    CHECK(csv_feed(&c, "abcdef,g\n", 9) == 9);
    CHECK(csv_next(&c, NULL, 0, &flen, &last) == CSV_ETOOLONG);
    CHECK(flen == 6);
    CHECK(csv_next(&c, small, sizeof small, &flen, &last) == CSV_ETOOLONG);
    CHECK(csv_next(&c, big, sizeof big, &flen, &last) == CSV_OK);
    CHECK(flen == 6 && last == 0 && strcmp(big, "abcdef") == 0);
    CHECK(c.record == 0 && c.field == 1);
    CHECK(csv_next(&c, big, sizeof big, &flen, &last) == CSV_OK);
    CHECK(flen == 1 && last == 1 && strcmp(big, "g") == 0);
    CHECK(c.record == 1 && c.field == 0);
    CHECK(csv_next(&c, big, sizeof big, &flen, &last) == CSV_NEED_MORE);
    csv_finish(&c);
    CHECK(csv_next(&c, big, sizeof big, &flen, &last) == CSV_END);
    CHECK(csv_feed(&c, "x", 1) == 0);
}

/*
 * The same log must tokenize identically whatever the buffer size and the
 * size of the pieces it arrives in, as long as the buffer can hold the
 * longest field and its line ending.
 */
static void small_buffers_and_chunks(void)
{
    static const char log[] =
        "id,name,qty,note\r\n"
        "1,bolt,40,\"M6, zinc\"\r\n"
        "2,nut,125,\r\n"
        "3,\"washer \"\"flat\"\"\",80,spare\r\n"
        "4,spring,7,\"two\nlines\"\r\n"
        "5,clip,0,\r\n";
    static const char want[] =
        "id|name|qty|note/1|bolt|40|M6, zinc/2|nut|125|/"
        "3|washer \"flat\"|80|spare/4|spring|7|two\nlines/5|clip|0|/";
    size_t cap, chunk;

    for (cap = 20; cap <= 40; cap++) {
        for (chunk = 1; chunk <= 9; chunk++) {
            const char *got = tokenize(log, sizeof log - 1, cap, chunk, ',');
            if (strcmp(got, want) != 0)
                printf("    cap=%zu chunk=%zu\n", cap, chunk);
            CHECK_STR(got, want);
        }
    }
}

static void strerror_names(void)
{
    CHECK(strcmp(csv_strerror(CSV_EQUOTE), "malformed quoted field") == 0);
    CHECK(strcmp(csv_strerror(12345), "unknown status") == 0);
}

const struct tl_case csvtok_cases[] = {
    {"simple_records", simple_records},
    {"crlf_line_endings", crlf_line_endings},
    {"lone_cr_is_data", lone_cr_is_data},
    {"quoted_fields", quoted_fields},
    {"quote_inside_unquoted_field", quote_inside_unquoted_field},
    {"empty_fields_and_lines", empty_fields_and_lines},
    {"last_record_without_newline", last_record_without_newline},
    {"byte_by_byte_feeding", byte_by_byte_feeding},
    {"other_delimiters", other_delimiters},
    {"malformed_quotes", malformed_quotes},
    {"field_longer_than_buffer", field_longer_than_buffer},
    {"too_long_then_retry", too_long_then_retry},
    {"small_buffers_and_chunks", small_buffers_and_chunks},
    {"strerror_names", strerror_names},
};
const size_t csvtok_ncases = sizeof csvtok_cases / sizeof csvtok_cases[0];
