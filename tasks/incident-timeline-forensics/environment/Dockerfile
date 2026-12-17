# Stage 1 generates the log archive from a fixed seed. Only its logs/ output
# is copied into the final image; the generator and the ground truth it also
# writes stay behind in this throwaway stage.
FROM python:3.12-slim@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS gen
COPY generator/ /gen/
RUN python3 /gen/generate.py --out /out > /dev/null

FROM python:3.12-slim@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2
RUN apt-get update \
 && apt-get install -y --no-install-recommends tmux \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==8.4.1 asciinema==2.4.0
COPY --from=gen /out/logs /app/logs
RUN mkdir -p /app/answer
WORKDIR /app
