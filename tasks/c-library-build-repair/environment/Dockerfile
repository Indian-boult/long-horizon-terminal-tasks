FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# C toolchain (Debian 13: GCC 14.2, GNU Make 4.4, binutils 2.44). gcc-14 pulls
# in the AddressSanitizer and UBSan runtimes. tmux and asciinema are for
# terminal agents: the container has no network, so they must be in the image.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        gcc=4:14.2.0-1 gcc-14=14.2.0-19 make=4.4.1-2 binutils=2.44-3 libc6-dev tmux=3.5a-3 \
 && rm -rf /var/lib/apt/lists/*

# pytest is used by the verifier, which runs in a fresh copy of this image.
RUN pip install --no-cache-dir --no-deps \
        pytest==8.4.1 iniconfig==2.1.0 packaging==25.0 pluggy==1.6.0 pygments==2.19.2 \
        asciinema==2.4.0

WORKDIR /app/rbcsv
COPY rbcsv/ /app/rbcsv/
# The previous developer's build tree is left in place, as it was on their
# machine: objects and test runners built from the current sources.
RUN make all build/test_runner build/asan/test_runner
