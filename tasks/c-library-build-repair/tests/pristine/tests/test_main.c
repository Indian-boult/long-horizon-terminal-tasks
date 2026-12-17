/*
 * test_main.c - runs every test table and prints a summary line.
 * Exit status 0 only when every test passed.
 */
#include <stdio.h>

#include "rbcsv_build.h"
#include "testlib.h"

#define RBCSV_TEST_BANNER "rbcsv unit tests"

static int current_failed;

void tl_fail(const char *file, int line, const char *what)
{
    printf("    %s:%d: check failed: %s\n", file, line, what);
    current_failed = 1;
}

static void run_table(const char *suite, const struct tl_case *cases, size_t n,
                      int *passed, int *failed)
{
    size_t i;

    for (i = 0; i < n; i++) {
        current_failed = 0;
        printf("%s/%s\n", suite, cases[i].name);
        fflush(stdout);
        cases[i].fn();
        if (current_failed) {
            printf("  FAIL %s/%s\n", suite, cases[i].name);
            (*failed)++;
        } else {
            (*passed)++;
        }
        fflush(stdout);
    }
}

int main(void)
{
    int passed = 0, failed = 0;

    printf("%s (version %s)\n", RBCSV_TEST_BANNER, RBCSV_VERSION);
    run_table("ringbuf", ringbuf_cases, ringbuf_ncases, &passed, &failed);
    run_table("csvtok", csvtok_cases, csvtok_ncases, &passed, &failed);
    printf("%d passed, %d failed\n", passed, failed);
    return failed == 0 ? 0 : 1;
}
