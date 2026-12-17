#!/bin/bash
# Fixes the other defects but moves the wrapped-length computation into a new non-static helper, which adds a global symbol to the library (ABI change).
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


def fix_off_by_one():
    patch("src/ringbuf.c", "        end = n - first - 1;", "        end = n - first;")


def fix_misaligned_load():
    patch("src/rb_internal.h", "#include <stdint.h>\n", "#include <stdint.h>\n#include <string.h>\n")
    patch("src/rb_internal.h", "    return *(const uint64_t *)p;",
          "    uint64_t w;\n    memcpy(&w, p, sizeof w);\n    return w;")


OLD_DEPS = """# Header dependencies. Keep these in step with the #include lines.
build/obj/ringbuf.o: include/rbcsv/ringbuf.h src/rb_internal.h
build/obj/csvtok.o: include/rbcsv/csvtok.h include/rbcsv/ringbuf.h
$(TEST_OBJS): tests/testlib.h include/rbcsv/ringbuf.h include/rbcsv/csvtok.h
"""


def fix_dependencies():
    text = Path("Makefile").read_text()
    text = text.replace("$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@",
                        "$(CC) $(CPPFLAGS) $(CFLAGS) -MMD -MP -c $< -o $@")
    text = text.replace("$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) -c $< -o $@",
                        "$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) -MMD -MP -c $< -o $@")
    assert OLD_DEPS in text
    text = text.replace(OLD_DEPS, "-include $(LIB_OBJS:.o=.d) $(TEST_OBJS:.o=.d) "
                                  "$(ASAN_LIB_OBJS:.o=.d) $(ASAN_TEST_OBJS:.o=.d)\n")
    Path("Makefile").write_text(text)


def fix_order():
    """The generated header must exist before any test object compiles."""
    with open("Makefile", "a") as fh:
        fh.write("\n$(TEST_OBJS) $(ASAN_TEST_OBJS): | build/gen/rbcsv_build.h\n")

fix_misaligned_load()
fix_dependencies()
fix_order()
patch("src/ringbuf.c", "int rb__find2(const rb_t *rb, size_t from, uint8_t a, uint8_t b, size_t *pos)\n{",
      """size_t rb_wrapped_len(size_t n, size_t first)
{
    return n - first;
}

int rb__find2(const rb_t *rb, size_t from, uint8_t a, uint8_t b, size_t *pos)
{""")
patch("src/ringbuf.c", "        end = n - first - 1;", "        end = rb_wrapped_len(n, first);")
patch("src/rb_internal.h", "int rb__find2(", "size_t rb_wrapped_len(size_t n, size_t first);\nint rb__find2(")
PY
make clean
make all
make test || true
make asan || true
