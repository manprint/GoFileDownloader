FROM python:3.12-slim

# TERM is needed by the `clear` command run at startup, also without a terminal
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TERM=xterm

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY downloader.py main.py ./
COPY src ./src

# Downloads, logs and URLs.txt are read and written in the current directory
RUN mkdir -m 1777 /data
WORKDIR /data
USER 1000:1000

ENTRYPOINT ["python", "/app/downloader.py"]
