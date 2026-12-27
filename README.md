# GoFile Downloader

Downloads public and password-protected GoFile albums, from the command line or in Docker.
It can also run in **refresh mode**: download the first bytes of every file and then delete
them.

This is a fork of [Lysagxra/GoFileDownloader](https://github.com/Lysagxra/GoFileDownloader).

![Demo](https://github.com/Lysagxra/GoFileDownloader/blob/90b902ff734115dd1d955f80ac855700bcde7cc2/assets/demo.gif)

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [How it works](#how-it-works)
- [Installation](#installation)
- [Usage](#usage)
- [Where files are saved](#where-files-are-saved)
- [Partial download and refresh mode](#partial-download-and-refresh-mode)
- [Docker](#docker)
- [Slack notifications](#slack-notifications)
- [Scheduling with cron](#scheduling-with-cron)
- [Logs](#logs)
- [Protections against an IP ban](#protections-against-an-ip-ban)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Project structure](#project-structure)

## Features

- Downloads the files of an album, subfolders included, 3 at a time.
- Batch mode from a list of URLs.
- Password-protected albums.
- Partial download of every file and refresh mode.
- Generates the website token with GoFile's own script: no secret to update by hand.
- Protections against an IP ban.
- A detailed log for every run.
- Docker image, wrapper script and Slack notifications.

Compared with the original project, this fork adds everything from the fourth item on.

## Quick start

With Docker (nothing else to install):

```bash
git clone https://github.com/manprint/GoFileDownloader.git
cd GoFileDownloader
./wrapper.sh https://gofile.io/d/<id>
```

With Python:

```bash
pip install -r requirements.txt
python3 downloader.py https://gofile.io/d/<id>
```

## How it works

The application does not drive a browser: it sends the same HTTP requests as the GoFile
website.

1. **Guest account** - `POST https://api.gofile.io/accounts` returns an account token.
   A new account is created **for every URL** (not for every file) and the token is never
   saved.
2. **Website token** - `https://gofile.io/js/wt.obf.js` is downloaded and its
   `generateWT()` function runs inside an isolated V8 engine
   ([mini-racer](https://github.com/bpcreech/PyMiniRacer)), with no access to files or
   network. The script is downloaded again after 1 hour.
3. **Listing** - `GET /contents/<id>`, 100 items per page, visiting the subfolders. The
   request carries the account token and the website token (`X-Website-Token`).
4. **Download** - every file is requested with the account token as a cookie.

## Installation

Requirements: Python 3 (tested with 3.12) and the packages in `requirements.txt`:

| Package | Used for |
|---|---|
| `requests` | HTTP requests |
| `mini-racer` | running the website token generator |
| `rich` | progress display in the terminal |

```bash
git clone https://github.com/manprint/GoFileDownloader.git
cd GoFileDownloader
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

To use Docker instead, see [Docker](#docker).

## Usage

### Single album

```bash
python3 downloader.py <album_url> [password] [options]
```

### Password-protected album

```bash
python3 downloader.py https://gofile.io/d/<id> <password>
```

A password on the command line is visible to the other users of the machine (`ps`). The
`GOFILE_PASSWORD` environment variable avoids it, and wins over the argument:

```bash
read -rs GOFILE_PASSWORD && export GOFILE_PASSWORD
python3 downloader.py https://gofile.io/d/<id>
```

### Batch download

Write one URL per line in `URLs.txt`, in the current directory, then run:

```bash
python3 main.py [options]
```

> **`main.py` empties `URLs.txt` at the end**, even if some files failed. It keeps it only
> if the run is aborted or crashes. Keep your list in another file if you need it again.

In batch mode a password can only be given with `GOFILE_PASSWORD`, and it is used for all
the URLs.

### Options

| Option | Meaning |
|---|---|
| `--custom-path <folder>` | save into this folder instead of `Downloads` |
| `--download-max-size <size>` | download at most this much of each file (`500KB`, `10MB`, `1GB`) |
| `--delete-downloaded-files` | refresh mode: delete at the end what has been downloaded |
| `--version` | show the version |
| `-h`, `--help` | show the help |

## Where files are saved

- By default in `Downloads/` in the **current directory**.
- With `--custom-path <folder>`, directly in `<folder>`.
- A folder album is saved in a subfolder with the name of the GoFile folder, keeping its
  subfolders. An empty folder named after the album ID may be left next to it.
- A file that already exists is skipped, so running again only downloads what is missing.
- Names received from GoFile are sanitized: nothing is written outside the download folder.

## Partial download and refresh mode

```bash
python3 downloader.py https://gofile.io/d/<id> --download-max-size=10MB --delete-downloaded-files
```

**`--download-max-size`** stops each download at the given size (`1MB` = 1024 x 1024 bytes).
Truncated files are saved as `name.part`, so a later run does not take them for complete
files. Files smaller than the limit are saved normally. A `.part` file is not removed when
you later download the complete file.

**`--delete-downloaded-files`** downloads into a temporary `refresh-*` folder inside the
download folder, and deletes it at the end of each URL, also after an error or Ctrl+C.
Every file is downloaded, including the ones you already have, and **files downloaded
previously are not touched**. The download folder itself is removed only if this run
created it and it is empty.

The two options can be used separately. Together they give a cheap refresh of an album.

**What a refresh does and does not prove.** In tests, a 1 MB partial download increased the
download counter of each file by 1. There is no evidence that this is enough to stop GoFile
from removing or freezing inactive files. Check the Terms of Service of GoFile before
automating it.

## Docker

The image is based on [Wolfi](https://github.com/wolfi-dev)
(`cgr.dev/chainguard/wolfi-base`), with Python 3.12. Alpine is not used because
`mini-racer` needs glibc.

### With the wrapper

`wrapper.sh` takes the same arguments as the application:

```bash
./wrapper.sh <album_url> [password] [options]   # downloader.py
./wrapper.sh batch [options]                    # main.py, reads URLs.txt
```

- Requirements: Linux, Bash, Docker (usable by your user) and `curl` for Slack.
- The image `gofile-downloader:latest` is built **only if it is missing**.
  **After changing the code or updating the repository, use `REBUILD=1`**. It also pulls
  the latest base image and packages, without the build cache:

  ```bash
  REBUILD=1 ./wrapper.sh <album_url>
  ```

- `Downloads`, `logs` and `URLs.txt` are in the directory you launch the script from, owned
  by your user.
- A `--custom-path` folder is mounted into the container automatically.
- `GOFILE_PASSWORD` is passed to the container.

| Variable | Default | Meaning |
|---|---|---|
| `REBUILD` | `0` | `1` builds the image again, with the latest base image and packages |
| `IMAGE` | `gofile-downloader:latest` | image name |
| `GOFILE_PASSWORD` | empty | album password |
| `SLACK_WEBHOOK_URL` | empty | Slack incoming webhook; empty disables notifications |
| `ERROR_ONLY` | `0` | `1` notifies only failures |
| `ENV_FILE` | `.env` next to `wrapper.sh` | file with the Slack variables |

### Without the wrapper

The container reads and writes in `/data`. Its clock is in UTC: add
`-v /etc/localtime:/etc/localtime:ro` to have local time in the logs.

```bash
docker build -t gofile-downloader .
docker run --rm --init --user "$(id -u):$(id -g)" -v "$PWD:/data" \
    gofile-downloader https://gofile.io/d/<id>

# batch mode
docker run --rm --init --user "$(id -u):$(id -g)" -v "$PWD:/data" \
    --entrypoint python gofile-downloader /app/main.py
```

### Vulnerability scan

With [Trivy](https://trivy.dev), without giving it access to the Docker socket:

```bash
mkdir -p /tmp/scan && docker save -o /tmp/scan/image.tar gofile-downloader:latest
docker run --rm -v /tmp/scan:/scan:ro -v trivy-cache:/root/.cache \
    aquasec/trivy image --input /scan/image.tar
```

The base image uses the `latest` tag: run `REBUILD=1` now and then to get the fixes.
Trivy does not inspect the V8 engine bundled in `mini-racer`, so keep that package up
to date.

## Slack notifications

Available through `wrapper.sh`, with a
[Slack incoming webhook](https://api.slack.com/messaging/webhooks):

```bash
cp .env.example .env
chmod 600 .env        # then set SLACK_WEBHOOK_URL
```

```bash
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/XXX/YYY/ZZZ
ERROR_ONLY=0
```

- Only `SLACK_WEBHOOK_URL` and `ERROR_ONLY` are read from the file. Environment variables
  win over it. The file is read, not executed.
- `.env` is ignored by git and is not copied into the image. The webhook is a secret: do not
  publish it.
- **`ERROR_ONLY=0`**: a message at the end of every run. **`ERROR_ONLY=1`**: only failures.
- A run is a **success** when the result in the log is `OK` and the exit code is 0.
  Everything else is a **failure**, a bad option or a failed image build included.
- `--help` and `--version` send nothing.
- If Slack is unreachable a warning is printed and the exit code does not change.

Example:

```
❌ GoFile Downloader: FAILURE
Host: my-server
Target: https://gofile.io/d/<id>
Result: COMPLETED WITH ERRORS
Exit code: 0
Files downloaded: 1 of 3 (truncated 0, skipped 0)
Files failed: 2
Failed files:
• video.mp4
• photo.jpg
Errors:
• Download of video.mp4 failed: ConnectionError('network down')
• Invalid response for photo.jpg. Status code: 500
Log: /home/user/gofile/logs/executions-2026-01-01_04-00-00.log
```

At most 20 failed files and 20 errors are listed. The password is never sent.

## Scheduling with cron

Prepare a working folder with your list of links:

```bash
mkdir -p ~/gofile-refresh
nano ~/gofile-refresh/links.txt     # one URL per line
```

Then add to `crontab -e`, adjusting the two paths:

```cron
SHELL=/bin/sh
PATH=/usr/local/bin:/usr/bin:/bin
WRAPPER=/path/to/GoFileDownloader/wrapper.sh
WORKDIR=/home/user/gofile-refresh
# 0 = always notify Slack, 1 = failures only
ERROR_ONLY=0

# Monday and Thursday at 4:00: first 1MB of every file, then delete
0 4 * * 1,4  cd "$WORKDIR" && cp links.txt URLs.txt && flock -n .lock "$WRAPPER" batch --download-max-size=1MB --delete-downloaded-files > last-cron.log 2>&1

# Delete the logs older than 30 days
30 4 * * 0   find "$WORKDIR/logs" -name 'executions-*.log' -mtime +30 -delete
```

For a single album no list is needed:

```cron
0 4 * * 1,4  cd "$WORKDIR" && flock -n .lock "$WRAPPER" https://gofile.io/d/<id> --download-max-size=1MB --delete-downloaded-files > last-cron.log 2>&1
```

- `cp links.txt URLs.txt` is needed because batch mode empties `URLs.txt`.
- `cd "$WORKDIR"` matters: downloads and logs go into the current directory.
- `flock` avoids two runs at the same time.
- The user must be able to run `docker` without `sudo`.
- With `ERROR_ONLY=1` you will not notice if cron stops running.
- cron does not recover the runs missed while the computer was off.
- The frequency is only an example.

## Logs

Every run writes its own file, `logs/executions-<date>_<time>.log`, in the current
directory. It contains:

- every step: guest account, token generator, each request before (`->`) and after (`<-`)
  with status and duration, files found, bytes saved, pauses, deletions;
- the errors with their traceback, the ones of the download threads included;
- a final summary with counts, failed files, errors and the result.

Account tokens are shortened and passwords hidden.

| Result | Meaning |
|---|---|
| `OK` | no errors |
| `COMPLETED WITH ERRORS` | the run ended, but something failed. **Exit code is still 0** |
| `ABORTED (exit: ...)` | stopped on purpose: ban protection or a blocking error |
| `CRASHED` | unexpected error, see the traceback |
| `INTERRUPTED BY THE USER` | Ctrl+C |

```bash
grep -E "RESULT|ERROR" logs/executions-*.log     # outcomes and errors of all runs
cat "$(ls logs/executions-*_*.log | tail -1)"    # the last run
```

If a run hangs, look at the last lines: a `->` without its `<-` is the request that is
waiting.

The `EXECUTION_LOG` environment variable chooses another file (`wrapper.sh` sets it).

## Protections against an IP ban

GoFile bans the IP address for invalid website tokens and repeated rate limits.

| Situation | What happens |
|---|---|
| Website token rejected (`error-notPremium`) | immediate stop, all URLs included |
| System clock off by more than 5 minutes | warning |
| System clock off by more than 1 hour | stop before signing any request |
| A new 4-hour token window just started | waits up to 30 s (longer if the clock is ahead) |
| Rate limit (HTTP 429, `error-rateLimit`) | 65 s pause and new attempt; stop after 6 in a row |
| Download redirected to the web page of the file | counted as failed, the HTML is not saved |

The limits are in `src/config.py`, together with the other settings (parallel downloads,
page size, log folder).

## Troubleshooting

| Problem | What to do |
|---|---|
| `error-notPremium` | do not run again for at least 1 hour; check the date and time of the computer |
| `Cannot generate the website token` or `Unexpected website token` | GoFile changed its script: see `src/website_token.py` |
| Changes to the code have no effect in Docker | `REBUILD=1 ./wrapper.sh ...` |
| Slack message says `no log produced` | look at the terminal or `last-cron.log`; if the image is old, rebuild it |
| A file is incomplete and is skipped | delete it and run again |
| `Missing ID for URL` | the URL must look like `https://gofile.io/d/<id>` |
| `The URL requires a valid password` | give the password, or check it |

## Known limitations

- Interrupted downloads are not resumed.
- The integrity of the downloaded files is not checked (no checksum).
- A wrong URL ends with `CRASHED` instead of a clean error message.
- Pagination has only been tested with simulated responses, not with a real folder of more
  than 100 items.
- The application depends on the current behaviour of the GoFile website, which can change
  at any time.

## Project structure

```
.
├── downloader.py          # Download of a single URL
├── main.py                # Batch download from URLs.txt
├── wrapper.sh             # Runs the application in Docker, Slack notifications
├── Dockerfile
├── .env.example           # Slack settings
├── requirements.txt
└── src/
    ├── config.py          # Settings and command line options
    ├── gofile_api.py      # HTTP requests and ban protections
    ├── website_token.py   # Website token from GoFile's script
    ├── gofile_utils.py    # URLs, guest account, response checks
    ├── download_utils.py  # Saving files, size limit
    ├── execution_log.py   # Log of each run
    ├── file_utils.py      # File and folder names
    ├── general_utils.py   # Terminal utilities
    ├── version.py
    └── managers/          # Progress bars and live display
```

## License

GPL-3.0, see [LICENSE](LICENSE). Original project by
[Lysagxra](https://github.com/Lysagxra/GoFileDownloader).
