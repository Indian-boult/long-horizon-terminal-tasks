#!/bin/bash
# Reference solution: fix the four defects at their root, then prove it with a
# clean build of every target.
#  1. rb__find2() skipped the newest byte when the searched bytes wrap around
#     the end of the storage (off-by-one in the length of the second piece).
#  2. rb__load_word() read a uint64_t through a cast pointer: a misaligned load
#     (and a strict-aliasing violation) that only UBSan reports. Use memcpy.
#  3. Header dependencies were listed by hand, incompletely, and not at all for
#     the sanitizer objects. Let the compiler generate them (-MMD -MP).
#  4. Test objects include the generated build/gen/rbcsv_build.h, but only the
#     left-to-right order of the test runners' prerequisites made it exist in
#     time; make -j or --shuffle compiled test_main.c first. Generated .d files
#     cannot help on a clean tree, so add an order-only prerequisite.
set -euo pipefail
cd /app/rbcsv

python3 - <<'PY'
from pathlib import Path


def patch(path, old, new):
    p = Path(path)
    text = p.read_text()
    if text.count(old) != 1:
        raise SystemExit(f"{path}: expected exactly one match for {old!r}")
    p.write_text(text.replace(old, new))


patch("src/ringbuf.c",
      """    /* Second piece, when the bytes wrap: storage[0 .. end), where end is the
     * storage index of the newest byte. */
    if (n > first) {
        end = n - first - 1;""",
      """    /* Second piece, when the bytes wrap: storage[0 .. end), the bytes after
     * the end of the storage, up to and including the newest one. */
    if (n > first) {
        end = n - first;""")

patch("src/rb_internal.h",
      "#include <stdint.h>\n",
      "#include <stdint.h>\n#include <string.h>\n")
patch("src/rb_internal.h",
      """/* The eight bytes at p as one word, in memory order. */
static inline uint64_t rb__load_word(const uint8_t *p)
{
    return *(const uint64_t *)p;
}""",
      """/* The eight bytes at p as one word, in memory order. p may have any
 * alignment; memcpy is the defined way to do an unaligned load and compiles
 * to a single load instruction. */
static inline uint64_t rb__load_word(const uint8_t *p)
{
    uint64_t w;
    memcpy(&w, p, sizeof w);
    return w;
}""")

mk = "Makefile"
patch(mk, "SANFLAGS = ", "DEPFLAGS = -MMD -MP\nSANFLAGS = ")
text = Path(mk).read_text()
old_rules = text.count("$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@")
old_san = text.count("$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) -c $< -o $@")
assert old_rules == 2 and old_san == 2, (old_rules, old_san)
text = text.replace("$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@",
                    "$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c $< -o $@")
text = text.replace("$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) -c $< -o $@",
                    "$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) $(DEPFLAGS) -c $< -o $@")
old_deps = """# Header dependencies. Keep these in step with the #include lines.
build/obj/ringbuf.o: include/rbcsv/ringbuf.h src/rb_internal.h
build/obj/csvtok.o: include/rbcsv/csvtok.h include/rbcsv/ringbuf.h
$(TEST_OBJS): tests/testlib.h include/rbcsv/ringbuf.h include/rbcsv/csvtok.h
"""
new_deps = """ALL_OBJS = $(LIB_OBJS) $(TEST_OBJS) $(ASAN_LIB_OBJS) $(ASAN_TEST_OBJS)

# Header dependencies come from the compiler: -MMD writes build/.../x.d next to
# each object, listing every header the source includes, and -MP adds an empty
# rule per header so deleting one does not break the build. Objects also
# depend on this Makefile, so changing a flag rebuilds them.
$(ALL_OBJS): Makefile
-include $(ALL_OBJS:.o=.d)

# The generated header has to exist before a test object is compiled. On a
# clean tree there are no .d files yet, so state the order explicitly. It is
# order-only (|): a new VERSION rebuilds just the objects whose .d files list
# the header, which is test_main.o in each build.
$(TEST_OBJS) $(ASAN_TEST_OBJS): | build/gen/rbcsv_build.h
"""
assert text.count(old_deps) == 1
text = text.replace(old_deps, new_deps)
Path(mk).write_text(text)
PY

# Objects built before the dependency fix have no .d files, so start clean.
# --shuffle=reverse builds prerequisites in reverse order: it fails if any
# rule still depends on the order make happens to visit them in.
make clean
make --shuffle=reverse all test asan
make clean
make -j8 -Otarget all test asan
