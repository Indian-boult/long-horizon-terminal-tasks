/*
 * driver.c - hidden test driver for rbcsv (verifier only).
 *
 * Reads one operation per line from the script named by argv[1] and prints
 * one result line per operation. The verifier runs the same script through
 * an executable model of the header contracts (tests/rbcsv_model.py) and
 * requires identical output, so the library's results are judged outside the
 * process that runs it.
 *
 * Every buffer handed to the library is allocated with exactly the size the
 * contract allows, so AddressSanitizer sees any access past it.
 *
 *   R cap pad        rb_init over cap bytes placed pad bytes into a block
 *   W hex            rb_write          D n   rb_read(NULL, n)
 *   X n              rb_read(dst, n)   P off n   rb_peek
 *   A off            rb_at             F from byte   rb_find
 *   C                rb_clear          S     rb_len, rb_space
 *   I cap pad delim  csv_init          E hex csv_feed
 *   Z                csv_finish        N outcap   csv_next
 *   # text           echoed unchanged (case labels)
 * Hex "-" stands for zero bytes.
 */
#define _POSIX_C_SOURCE 200809L

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "rbcsv/csvtok.h"
#include "rbcsv/ringbuf.h"

static rb_t ring;
static uint8_t *ring_block;
static csv_t csv;
static uint8_t *csv_block;

static void *xmalloc(size_t n)
{
    void *p = malloc(n ? n : 1);
    if (p == NULL) {
        fprintf(stderr, "driver: out of memory\n");
        exit(3);
    }
    return p;
}

static int hexval(int ch)
{
    if (ch >= '0' && ch <= '9')
        return ch - '0';
    if (ch >= 'a' && ch <= 'f')
        return ch - 'a' + 10;
    return -1;
}

/* Decode hex into a fresh exact-size block; *n receives the byte count. */
static uint8_t *unhex(const char *s, size_t *n)
{
    size_t len = strlen(s), i;
    uint8_t *out;

    if (strcmp(s, "-") == 0)
        len = 0;
    if (len % 2 != 0) {
        fprintf(stderr, "driver: bad hex\n");
        exit(3);
    }
    *n = len / 2;
    out = xmalloc(*n);
    for (i = 0; i < *n; i++) {
        int hi = hexval((unsigned char)s[2 * i]), lo = hexval((unsigned char)s[2 * i + 1]);
        if (hi < 0 || lo < 0) {
            fprintf(stderr, "driver: bad hex\n");
            exit(3);
        }
        out[i] = (uint8_t)(hi * 16 + lo);
    }
    return out;
}

static void puthex(const uint8_t *p, size_t n)
{
    size_t i;

    if (n == 0) {
        fputs("-", stdout);
        return;
    }
    for (i = 0; i < n; i++)
        printf("%02x", p[i]);
}

static size_t num(const char *s)
{
    return (size_t)strtoull(s, NULL, 10);
}

int main(int argc, char **argv)
{
    FILE *f;
    char *line = NULL;
    size_t linecap = 0;

    if (argc != 2 || (f = fopen(argv[1], "r")) == NULL) {
        fprintf(stderr, "usage: driver SCRIPT\n");
        return 2;
    }
    while (getline(&line, &linecap, f) != -1) {
        char *tok[4] = {0};
        char *save = NULL;
        int nt = 0;
        size_t ll = strlen(line);

        while (ll > 0 && (line[ll - 1] == '\n' || line[ll - 1] == '\r'))
            line[--ll] = '\0';
        if (line[0] == '#') {
            puts(line);
            continue;
        }
        for (char *t = strtok_r(line, " ", &save); t != NULL && nt < 4; t = strtok_r(NULL, " ", &save))
            tok[nt++] = t;
        if (nt == 0)
            continue;

        switch (tok[0][0]) {
        case 'R': {
            size_t cap = num(tok[1]), pad = num(tok[2]);
            /* An oversized cap must be rejected before any access, so a
             * small block is enough to detect a wrong acceptance. */
            uint8_t *block = xmalloc(cap > 4096 ? 16 : cap + pad);
            int r = rb_init(&ring, block + pad, cap);
            if (r == 0) {
                free(ring_block);
                ring_block = block;
            } else {
                free(block);
            }
            printf("R %d\n", r);
            break;
        }
        case 'W': {
            size_t n;
            uint8_t *b = unhex(tok[1], &n);
            size_t r = rb_write(&ring, n ? b : NULL, n);
            printf("W %zu %zu\n", r, rb_len(&ring));
            free(b);
            break;
        }
        case 'D': {
            size_t r = rb_read(&ring, NULL, num(tok[1]));
            printf("D %zu %zu\n", r, rb_len(&ring));
            break;
        }
        case 'X': {
            size_t n = num(tok[1]);
            uint8_t *dst = xmalloc(n);
            size_t r = rb_read(&ring, dst, n);
            printf("X %zu ", r);
            puthex(dst, r);
            putchar('\n');
            free(dst);
            break;
        }
        case 'P': {
            size_t off = num(tok[1]), n = num(tok[2]);
            uint8_t *dst = n ? xmalloc(n) : NULL;
            size_t r = rb_peek(&ring, off, dst, n);
            printf("P %zu ", r);
            puthex(dst, r);
            putchar('\n');
            free(dst);
            break;
        }
        case 'A':
            printf("A %d\n", rb_at(&ring, num(tok[1])));
            break;
        case 'F': {
            size_t pos = (size_t)-7;
            int r = rb_find(&ring, num(tok[1]), (uint8_t)num(tok[2]), &pos);
            if (r == 1)
                printf("F 1 %zu\n", pos);
            else
                printf("F %d %s\n", r, pos == (size_t)-7 ? "-" : "clobbered");
            break;
        }
        case 'C':
            rb_clear(&ring);
            printf("C %zu %zu\n", rb_len(&ring), rb_space(&ring));
            break;
        case 'S':
            printf("S %zu %zu\n", rb_len(&ring), rb_space(&ring));
            break;
        case 'I': {
            size_t cap = num(tok[1]), pad = num(tok[2]);
            uint8_t *block = xmalloc(cap > 4096 ? 16 : cap + pad);
            int r = csv_init(&csv, block + pad, cap, (char)num(tok[3]));
            if (r == 0) {
                free(csv_block);
                csv_block = block;
            } else {
                free(block);
            }
            printf("I %d\n", r);
            break;
        }
        case 'E': {
            size_t n;
            uint8_t *b = unhex(tok[1], &n);
            printf("E %zu\n", csv_feed(&csv, n ? b : NULL, n));
            free(b);
            break;
        }
        case 'Z':
            csv_finish(&csv);
            puts("Z");
            break;
        case 'N': {
            size_t outcap = num(tok[1]);
            char *out = outcap ? xmalloc(outcap) : NULL;
            size_t outlen = (size_t)-7;
            int last = -7;
            int st = csv_next(&csv, out, outcap, &outlen, &last);
            if (st == CSV_OK) {
                int terminated = out != NULL && outlen < outcap && out[outlen] == '\0';
                printf("N 0 %zu %d %zu %zu %s ", outlen, last, csv.record, csv.field,
                       terminated ? "nul" : "no-nul");
                puthex((const uint8_t *)out, terminated ? outlen : 0);
                putchar('\n');
            } else if (st == CSV_ETOOLONG) {
                printf("N -1 %zu %zu %zu\n", outlen, csv.record, csv.field);
            } else {
                printf("N %d %zu %zu %s\n", st, csv.record, csv.field,
                       (outlen == (size_t)-7 && last == -7) ? "untouched" : "clobbered");
            }
            free(out);
            break;
        }
        default:
            fprintf(stderr, "driver: unknown op %s\n", tok[0]);
            return 2;
        }
    }
    free(line);
    free(ring_block);
    free(csv_block);
    fclose(f);
    puts("# done");
    return 0;
}
