# rbcsv: a streaming CSV tokenizer over a fixed-capacity ring buffer.
#
#   make         build build/librbcsv.a
#   make test    build and run the unit tests (build/test_runner)
#   make asan    build and run the unit tests with AddressSanitizer and
#                UndefinedBehaviorSanitizer (build/asan/test_runner)
#   make clean   remove build/
#
# build/gen/rbcsv_build.h is generated from VERSION; the test runner prints it.

CC       = cc
AR       = ar
CPPFLAGS = -Iinclude -Isrc -Ibuild/gen
CFLAGS   = -std=c11 -Wall -Wextra -Werror -O2 -g
SANFLAGS = -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all

LIB_SRCS  = src/ringbuf.c src/csvtok.c
TEST_SRCS = tests/test_main.c tests/test_ringbuf.c tests/test_csvtok.c

LIB_OBJS       = $(LIB_SRCS:src/%.c=build/obj/%.o)
TEST_OBJS      = $(TEST_SRCS:tests/%.c=build/obj/tests/%.o)
ASAN_LIB_OBJS  = $(LIB_SRCS:src/%.c=build/asan/obj/%.o)
ASAN_TEST_OBJS = $(TEST_SRCS:tests/%.c=build/asan/obj/tests/%.o)

.PHONY: all test asan clean

all: build/librbcsv.a

build/librbcsv.a: $(LIB_OBJS)
	rm -f $@
	$(AR) rcs $@ $^

build/gen/rbcsv_build.h: VERSION
	@mkdir -p $(@D)
	printf '#define RBCSV_VERSION "%s"\n' "$$(cat VERSION)" > $@

build/test_runner: build/gen/rbcsv_build.h $(TEST_OBJS) build/librbcsv.a
	$(CC) $(CFLAGS) -o $@ $(TEST_OBJS) build/librbcsv.a

build/asan/test_runner: build/gen/rbcsv_build.h $(ASAN_TEST_OBJS) $(ASAN_LIB_OBJS)
	$(CC) $(CFLAGS) $(SANFLAGS) -o $@ $(ASAN_TEST_OBJS) $(ASAN_LIB_OBJS)

test: build/test_runner
	./build/test_runner

asan: build/asan/test_runner
	ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=print_stacktrace=1 ./build/asan/test_runner

build/obj/%.o: src/%.c
	@mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

build/obj/tests/%.o: tests/%.c
	@mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

build/asan/obj/%.o: src/%.c
	@mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) -c $< -o $@

build/asan/obj/tests/%.o: tests/%.c
	@mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SANFLAGS) -c $< -o $@

# Header dependencies. Keep these in step with the #include lines.
build/obj/ringbuf.o: include/rbcsv/ringbuf.h src/rb_internal.h
build/obj/csvtok.o: include/rbcsv/csvtok.h include/rbcsv/ringbuf.h
$(TEST_OBJS): tests/testlib.h include/rbcsv/ringbuf.h include/rbcsv/csvtok.h

clean:
	rm -rf build
