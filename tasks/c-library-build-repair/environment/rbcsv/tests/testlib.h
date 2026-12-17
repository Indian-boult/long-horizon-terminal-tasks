/*
 * testlib.h - a very small unit-test helper for the rbcsv tests.
 *
 * A test is a void function; CHECK() reports the first failed condition and
 * returns from the test. Each test file exports a table of its tests.
 */
#ifndef RBCSV_TESTLIB_H
#define RBCSV_TESTLIB_H

#include <stddef.h>
#include <stdio.h>
#include <string.h>

struct tl_case {
    const char *name;
    void (*fn)(void);
};

void tl_fail(const char *file, int line, const char *what);

#define CHECK(cond)                                    \
    do {                                               \
        if (!(cond)) {                                 \
            tl_fail(__FILE__, __LINE__, #cond);        \
            return;                                    \
        }                                              \
    } while (0)

#define CHECK_STR(got, want)                                              \
    do {                                                                  \
        if (strcmp((got), (want)) != 0) {                                 \
            printf("    got:  \"%s\"\n    want: \"%s\"\n", (got), (want)); \
            tl_fail(__FILE__, __LINE__, "CHECK_STR(" #got ", " #want ")"); \
            return;                                                       \
        }                                                                 \
    } while (0)

extern const struct tl_case ringbuf_cases[];
extern const size_t ringbuf_ncases;
extern const struct tl_case csvtok_cases[];
extern const size_t csvtok_ncases;

#endif /* RBCSV_TESTLIB_H */
