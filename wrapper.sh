#!/usr/bin/env bash
# Run GoFile Downloader in Docker, with the same arguments of the application.
#
#   ./wrapper.sh <url> [password] [options]     same as downloader.py
#   ./wrapper.sh batch [options]                same as main.py (reads URLs.txt)
#
# Downloads, logs and URLs.txt are in the current directory.
# The image is built if missing; use REBUILD=1 after changing the code, or to get
# the latest security updates.
#
# A Slack notification is sent at the end when SLACK_WEBHOOK_URL is set, in the
# env file or in the environment (which wins). See .env.example.
# The notification functions are called by the EXIT trap, unseen by shellcheck
# shellcheck disable=SC2317
set -euo pipefail

# ---- Variables --------------------------------------------------------------
project_dir="$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")"
ENV_FILE="${ENV_FILE:-$project_dir/.env}"
ERROR_ONLY="${ERROR_ONLY:-}"               # 1 = notify errors only, 0 = always
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}" # Slack incoming webhook
MAX_LISTED=20                              # Failed files and errors listed
image="${IMAGE:-gofile-downloader:latest}"
log_file="$PWD/logs/executions-$(date +%Y-%m-%d_%H-%M-%S).log"
[[ -e "$log_file" ]] && log_file="${log_file%.log}_$$.log"
# -----------------------------------------------------------------------------

# Read one variable from the env file, without executing the file
env_value() {
    local line value=""
    [[ -f "$ENV_FILE" ]] || return 0
    while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%$'\r'}"
        if [[ "$line" =~ ^[[:space:]]*(export[[:space:]]+)?$1=(.*)$ ]]; then
            value="${BASH_REMATCH[2]}"
        fi
    done < "$ENV_FILE"
    value="${value#[\"\']}"
    printf '%s' "${value%[\"\']}"
}

SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-$(env_value SLACK_WEBHOOK_URL)}"
ERROR_ONLY="${ERROR_ONLY:-$(env_value ERROR_ONLY)}"
ERROR_ONLY="${ERROR_ONLY:-0}"
if [[ "$ERROR_ONLY" != [01] ]]; then
    echo "Error: ERROR_ONLY must be 0 or 1, not '$ERROR_ONLY'." >&2
    exit 2
fi

# Escape a text for a JSON string shown by Slack
json_escape() {
    local text="$1"
    text="${text//&/"&amp;"}"
    text="${text//</"&lt;"}"
    text="${text//>/"&gt;"}"
    text="${text//\\/"\\\\"}"
    text="${text//\"/"\\\""}"
    text="${text//$'\n'/"\\n"}"
    printf '%s' "$text" | tr -d '\000-\037'
}

# Lines of the log starting with the given text, without date and thread name
log_lines() {
    sed -n "s/^[^]]*\] $1//p" "$log_file" 2>/dev/null || true
}

# Append to the message a titled list, shortened if too long
add_list() {
    local title="$1" count
    [[ -n "$2" ]] || return 0
    count="$(wc -l <<< "$2")"
    message+=$'\n'"$title:"$'\n'"$(head -n "$MAX_LISTED" <<< "$2" | cut -c1-300 | sed 's/^/• /')"
    ((count > MAX_LISTED)) && message+=$'\n'"… and $((count - MAX_LISTED)) more"
    return 0
}

notify_slack() {
    local status="$1" result="" counts="" failed=1 message target="URLs.txt" arg
    [[ -n "$SLACK_WEBHOOK_URL" ]] || return 0

    if [[ -f "$log_file" ]]; then
        result="$(log_lines '==== RESULT: ')"
        result="${result% ====}"
        counts="$(log_lines 'Files found: ')"
    elif ((status == 0 && info_only)); then
        return 0 # --help and --version do not download anything
    fi
    [[ "$status" == 0 && "$result" == OK ]] && failed=0
    ((ERROR_ONLY == 1 && failed == 0)) && return 0

    # Only the URL: the other arguments may contain the password
    for arg in "${arguments[@]}"; do
        [[ "$arg" == http*://* ]] && target="$arg"
    done

    message="✅ GoFile Downloader: success"
    ((failed)) && message="❌ GoFile Downloader: FAILURE"
    message+=$'\n'"Host: $(hostname)"$'\n'"Target: $target"
    message+=$'\n'"Result: ${result:-no log produced, see the terminal (old image? use REBUILD=1)}"
    message+=$'\n'"Exit code: $status"

    local pattern='^([0-9]+) \| downloaded: ([0-9]+) \(truncated: ([0-9]+)\) \| skipped: ([0-9]+) \| failed: ([0-9]+)'
    if [[ "$counts" =~ $pattern ]]; then
        message+=$'\n'"Files downloaded: ${BASH_REMATCH[2]} of ${BASH_REMATCH[1]}"
        message+=" (truncated ${BASH_REMATCH[3]}, skipped ${BASH_REMATCH[4]})"
        message+=$'\n'"Files failed: ${BASH_REMATCH[5]}"
    else
        message+=$'\n'"Files downloaded: unknown"
    fi

    add_list "Failed files" "$(log_lines 'Failed file: ')"
    add_list "Errors" "$(log_lines 'Error [0-9]*: ')"
    [[ -f "$log_file" ]] && message+=$'\n'"Log: $log_file"

    # The webhook is a secret: passed on stdin, not visible in the process list
    printf 'url = "%s"\n' "$SLACK_WEBHOOK_URL" |
        curl --config - --silent --show-error --fail --max-time 15 --retry 2 \
            --header 'Content-Type: application/json' \
            --data-raw "{\"text\": \"$(json_escape "$message")\"}" >/dev/null ||
        echo "Warning: the Slack notification could not be sent." >&2
}

arguments=("$@")
info_only=0
for arg in "$@"; do
    case "$arg" in -h | --h* | --v*) info_only=1 ;; esac
done

# Notify on every way out, build errors included. Ctrl+C must not skip it
trap 'status=$?; set +e; notify_slack "$status"' EXIT
trap : INT TERM

command -v docker >/dev/null || { echo "Error: docker is not installed." >&2; exit 127; }

if [[ "${REBUILD:-0}" == 1 ]] || ! docker image inspect "$image" >/dev/null 2>&1; then
    echo "Building the image $image..." >&2
    build_options=(--tag "$image")
    # Without these, the cached base image and packages would be used again
    [[ "${REBUILD:-0}" == 1 ]] && build_options+=(--pull --no-cache)
    docker build "${build_options[@]}" "$project_dir" >&2
fi

script=downloader.py
if [[ "${1:-}" == batch ]]; then
    script=main.py
    shift
fi

# Run as the current user, so the downloaded files are not owned by root
options=(--rm --init --user "$(id -u):$(id -g)" --volume "$PWD:$PWD" --workdir "$PWD")
options+=(--env "EXECUTION_LOG=$log_file")
[[ -t 0 && -t 1 ]] && options+=(--interactive --tty)
[[ -e /etc/localtime ]] && options+=(--volume /etc/localtime:/etc/localtime:ro)
# Passed by name, so the password does not show up in the process list
[[ -n "${GOFILE_PASSWORD:-}" ]] && options+=(--env GOFILE_PASSWORD)

# A custom path is a folder of this computer: mount it at the same path
mount_folder() {
    folder="$(realpath -m -- "$1")"
    mkdir -p -- "$folder"
    options+=(--volume "$folder:$folder")
}

args=()
path_expected=0
for arg in "$@"; do
    if ((path_expected)); then
        mount_folder "$arg"
        arg="$folder"
        path_expected=0
    else
        # argparse also accepts abbreviations, such as --custom
        case "$arg" in
            --c*=*)
                mount_folder "${arg#*=}"
                arg="--custom-path=$folder"
                ;;
            --c*) path_expected=1 ;;
        esac
    fi
    args+=("$arg")
done

# Not exec: the script must go on to send the notification
status=0
docker run "${options[@]}" --entrypoint python "$image" "/app/$script" "${args[@]}" ||
    status=$?
exit "$status"
