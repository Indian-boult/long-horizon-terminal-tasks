# Stage 1: generate the cadence repository. The generator and its checks run
# here only; the final image receives nothing but the finished repository.
FROM python:3.12-slim@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS gen
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==8.4.1
COPY generator/ /gen/
# --verify asserts the task's invariants (unique first bad commit, bisect behaviour,
# test-suite status of every commit) on this exact Python and git.
RUN python3 /gen/build_repo.py --out /out/repo --verify

# Stage 2: the task image.
FROM python:3.12-slim@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2
RUN apt-get update \
 && apt-get install -y --no-install-recommends git tmux \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==8.4.1 asciinema==2.4.0
RUN git config --global user.name "cadence maintainer" \
 && git config --global user.email "maintainer@cadence.example" \
 && git config --global init.defaultBranch main \
 && git config --global advice.detachedHead false
COPY --from=gen /out/repo /app/repo
RUN mkdir -p /app/answer
WORKDIR /app/repo
