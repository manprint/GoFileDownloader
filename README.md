# GoFile Downloader

> This script is a utility for downloading files from GoFile, supporting both
public and password-protected albums.

![Demo](https://github.com/Lysagxra/GoFileDownloader/blob/90b902ff734115dd1d955f80ac855700bcde7cc2/assets/demo.gif)

## Features

- Downloads multiple files from an album concurrently.
- Supports [batch downloading](https://github.com/Lysagxra/GoFileDownloader?tab=readme-ov-file#batch-download) via a list of URLs.
- Supports [downloading password-protected albums](https://github.com/Lysagxra/GoFileDownloader?tab=readme-ov-file#password-protected-album-download) by providing a password.
- Supports [custom download location](https://github.com/Lysagxra/GoFileDownloader?tab=readme-ov-file#file-download-location).
- Progress indication during downloads.
- Automatically creates a directory structure for organized storage.
- Logs URLs that encounter errors for troubleshooting.

## Dependencies

- Python 3
- `requests` - for HTTP requests
- `mini-racer` - to run the GoFile website token generator
- `rich` - for progress display in the terminal.

<details>

<summary>Show directory structure</summary>

```
project-root/
├── helpers/
│ ├── managers/
│ │ ├── live_manager.py      # Manages a real-time live display
│ │ ├── log_manager.py       # Manages real-time log updates
│ │ └── progress_manager.py  # Manages progress bars
│ ├── config.py              # Manages constants and settings used across the project
│ ├── download_utils.py      # Utilities for managing the download process
│ ├── file_utils.py          # Utilities for managing file operations
│ ├── general_utils.py       # Miscellaneous utility functions
│ └── gofile_utils.py        # Utilities for checking GoFile status and URL validation
├── downloader.py            # Module for initiating downloads from specified GoFile URLs
├── main.py                  # Main script to run the downloader
├── URLs.txt                 # Text file listing album URLs to be downloaded
└── session_log.txt          # Log file for recording session details
```

</details>

## Installation

1. Clone the repository:

```bash
git clone https://github.com/Lysagxra/GoFileDownloader.git
```

2. Navigate to the project directory:

```bash
cd GoFileDownloader
```

3. Install the required dependencies:

```bash
pip install -r requirements.txt
```

## Single Album Download

To download a single album, you can use `downloader.py`, running the script with a valid album URL.

### Usage

```bash
python3 downloader.py <gofile_url>
```

### Example

```
python3 downloader.py https://gofile.io/d/clgeTz
```

## Password-Protected Album Download

To download a password-protected album, you can use `downloader.py`, running the script with the album password.

### Usage

```bash
python3 downloader.py <gofile_url> <password>
```

### Example

```
python3 downloader.py https://gofile.io/d/hXHGR1 TestPassword
```

## Batch Download

To batch download from multiple URLs, you can use the `main.py` script. This script reads URLs from a file named `URLs.txt` and downloads each one using the media downloader.

### Usage

1. Create a file named `URLs.txt` in the root of your project, listing each URL on a new line.

- Example of `URLs.txt`:

```
https://gofile.io/d/clgeTz
https://gofile.io/d/FrYeIy
https://gofile.io/d/jLWdTZ
```

- Ensure that each URL is on its own line without any extra spaces.
- You can add as many URLs as you need, following the same format.

2. Run the batch download script:

```
python3 main.py
```

## File Download Location

If the `--custom-path <custom_path>` argument is used, the downloaded files will be saved in `<custom_path>/Downloads`. Otherwise, the files will be saved in a `Downloads` folder created within the script's directory

### Usage

```bash
python3 main.py --custom-path <custom_path>
```

### Example

```bash
python3 main.py --custom-path /path/to/external/drive
```

## Partial Download and Refresh Mode

- `--download-max-size <size>` downloads at most `<size>` of each file (`500KB`, `10MB`, `1GB`). Truncated files are saved with the `.part` extension.
- `--delete-downloaded-files` downloads into a temporary folder and deletes it at the end. Files downloaded previously are not touched.

Both options work with `downloader.py` and `main.py`:

```bash
python3 main.py --download-max-size=10MB --delete-downloaded-files
```

## Docker

`wrapper.sh` takes the same arguments as the application and builds the image if it is missing:

```bash
./wrapper.sh <album_url> [password] [options]   # downloader.py
./wrapper.sh batch [options]                    # main.py, reads URLs.txt
REBUILD=1 ./wrapper.sh <album_url>              # rebuild after changing the code
```

Downloads, logs and `URLs.txt` are in the current directory.

### Slack notifications

`wrapper.sh` sends the result, the number of downloaded files and the failed ones to a Slack incoming webhook:

```bash
cp .env.example .env && chmod 600 .env   # then set SLACK_WEBHOOK_URL
ERROR_ONLY=1 ./wrapper.sh <album_url>    # notify errors only
```

Environment variables win over `.env`; `ENV_FILE=<path>` reads another file.

## Logging

Every run is recorded step by step in `logs/executions-<date>_<time>.log` (one file per run), ending with a summary and the result (`OK`, `COMPLETED WITH ERRORS`, `ABORTED`, `CRASHED`, `INTERRUPTED BY THE USER`). Tokens and passwords are not written.

The application logs any issues encountered during the download process in a file named `session_log.txt`. Check this file for any URLs that may have been blocked or had errors.
