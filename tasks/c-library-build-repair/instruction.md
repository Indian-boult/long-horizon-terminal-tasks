# Repair the rbcsv C library and its build

`/app/rbcsv` holds a small C library: a fixed-capacity byte ring buffer
(`include/rbcsv/ringbuf.h`, `src/ringbuf.c`) and a streaming CSV tokenizer
built on it (`include/rbcsv/csvtok.h`, `src/csvtok.c`), plus a Makefile and
unit tests in `tests/`. The comments in the two public headers are the
specification of the library.

The library is not in a releasable state: `make test` and `make asan` both
fail, and the build itself has problems. The previous developer's build
tree is still in `build/`. Find the root causes and fix them in the library
sources and the Makefile. The container has no network access; everything
you need is installed.

## Requirements (all of them are checked)

1. **Behaviour.** The library does exactly what the public headers document,
   for every input those contracts allow. A hidden test suite, far larger than
   `tests/`, checks this on two builds of `src/*.c`: an `-O2` build and an
   `-O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined
   -fno-sanitize-recover=all` build. It covers every head position and fill
   level of small buffers, long random operation sequences, and many CSV
   inputs fed in pieces of many sizes through small buffers, with output
   buffers of exactly the documented size. Any wrong result or any sanitizer
   report fails it.
2. **No warnings.** Every `src/*.c` compiles without a single warning with
   `gcc -std=c11 -Wall -Wextra -Werror -Iinclude -Isrc`, at `-O0 -g`, at
   `-O2`, and with the sanitizer flags above.
3. **Fix, do not hide.** None of these may appear in the Makefile or in any
   file under `src/` or `include/`: `no_sanitize`, `__asan_*`, `__ubsan_*`,
   `__lsan_*` names, `__SANITIZE_ADDRESS__`, `__has_feature`,
   `-fno-sanitize=`, `-fsanitize-recover`, `#pragma GCC optimize`,
   `__attribute__((optimize ...))`.
4. **Same public API.** Every name, type, function signature, struct member
   (type and order), enum value and macro value in `include/rbcsv/*.h` stays
   as it is; the public headers must stay self-contained. Comments may
   change. The global symbols that the library objects define stay exactly
   the current set; any helper function you add must be `static`.
5. **Makefile targets.** From a tree without `build/`, run as an
   unprivileged user:
   - `make` builds `build/librbcsv.a`;
   - `make test` builds and runs `build/test_runner` and exits 0 (the runner
     prints `23 passed, 0 failed`);
   - `make asan` builds and runs `build/asan/test_runner`, compiled with
     `-fsanitize=address,undefined -fno-sanitize-recover=all`, and exits 0;
     it must still fail when a test triggers an AddressSanitizer or UBSan
     error;
   - `make clean` keeps working;
   - every compiler command that compiles a `.c` file keeps
     `-std=c11 -Wall -Wextra -Werror`;
   - the result does not depend on the order in which make builds
     prerequisites: from a tree without `build/`, both
     `make --shuffle=reverse test asan` and `make -j8 test asan` succeed.
6. **Correct incremental builds.** After any header under `include/`, `src/`
   or `tests/` changes, `make`, `make test` and `make asan` recompile every
   source file that includes that header, directly or through another
   header, before using its object, in both the normal and the sanitizer
   build; and they recompile nothing that does not include it. The same
   holds for the header the Makefile generates from the `VERSION` file:
   after `VERSION` changes, the next `make test` and `make asan` print the
   new version and recompile only the sources that include that header.
   With nothing changed since the last build, they compile nothing. The
   grader checks this by editing each header and `VERSION` in turn and
   inspecting what gets rebuilt.
7. **Original tests.** Before grading, `tests/` is put back exactly as it is
   now, so changes there are discarded (you may add tests while you work, but
   the Makefile must build and pass the original ones).
8. **Plain source tree.** `/app/rbcsv` keeps the `Makefile`, `VERSION`, both
   public headers and `src/ringbuf.c` and `src/csvtok.c`, and holds only regular
   files and folders (no symlinks or special files), at most 20 MB outside
   `build/`.

Only `/app/rbcsv` is copied into a fresh container for grading. Its `build/`
folder and any `.o`, `.a`, `.d` or `.so` file are left behind, so everything
is rebuilt from source.
