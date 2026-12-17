FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# tmux (and asciinema, in requirements.txt) are needed by terminal agents: the container runs
# without network, so nothing can be installed at run time.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tmux=3.5a-3 \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --no-deps -r /tmp/requirements.txt && rm /tmp/requirements.txt

WORKDIR /app
COPY legacy/ /app/legacy/
COPY docs/ /app/docs/
COPY schema/ /app/schema/
RUN mkdir -p /app/migrated
