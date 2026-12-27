# Wolfi: a minimal glibc distribution, updated quickly against CVEs. Alpine is not
# used because mini-racer needs glibc.
FROM cgr.dev/chainguard/wolfi-base:latest AS build

RUN apk add --no-cache python-3.12 py3.12-pip
COPY requirements.txt .
# pip is only needed to build: removing it avoids its vulnerabilities
RUN python3.12 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt \
    && /opt/venv/bin/pip uninstall -y pip


FROM cgr.dev/chainguard/wolfi-base:latest

# libstdc++ is needed by mini-racer
RUN apk add --no-cache python-3.12 libstdc++

# TERM is needed by the `clear` command run at startup, also without a terminal
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TERM=xterm \
    PATH=/opt/venv/bin:$PATH

COPY --from=build /opt/venv /opt/venv

WORKDIR /app
COPY downloader.py main.py ./
COPY src ./src

# Downloads, logs and URLs.txt are read and written in the current directory
RUN mkdir -m 1777 /data
WORKDIR /data
USER 1000:1000

ENTRYPOINT ["python", "/app/downloader.py"]
