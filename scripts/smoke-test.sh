#!/usr/bin/env bash
# Smoke test: translate a short clip end to end with a given image and check the result.
#
# Usage:
#   scripts/smoke-test.sh [--live] [IMAGE] [URL]
#   scripts/smoke-test.sh youtube-translator:v0.1.0         # test a release image as built
#   scripts/smoke-test.sh --live                            # dev: current ./app code, :dev image
#
# Without --live it tests the image exactly as built (the code inside it).
# With --live it mounts ./app over it, like docker-compose.dev.yml.
# Models are reused from ./data/models; the job runs in a temporary folder that is
# deleted afterwards. Exit code 0 = passed, 1 = failed.

set -uo pipefail
cd "$(dirname "$0")/.."

LIVE=()
if [ "${1:-}" = "--live" ]; then
    LIVE=(-v "$PWD/app:/app/app:ro")
    shift
fi
IMAGE="${1:-youtube-translator:dev}"
URL="${2:-https://www.youtube.com/watch?v=jNQXAC9IVRw}"  # "Me at the zoo", 19 s, English
SECONDS_WANTED=10

mkdir -p data/models
WORK="$(mktemp -d)"

# Same settings as docker-compose.yml, but /data/videos is the temporary folder
run() {
    docker run --rm --runtime nvidia --network host \
        -v "$PWD/data/models:/data/models" \
        -v "$WORK:/data/videos" \
        -v "$PWD/config:/config" \
        -v /etc/localtime:/etc/localtime:ro \
        --env-file config/default.env \
        "${LIVE[@]}" \
        "$@"
}

cleanup() {
    # Files were written by the container as root: delete them from a container too
    run --entrypoint bash "$IMAGE" -c 'rm -rf /data/videos/*' >/dev/null 2>&1
    rmdir "$WORK" 2>/dev/null
}
trap cleanup EXIT

echo "Smoke test: $IMAGE${LIVE:+ (with live ./app code)}"
echo "Video:      $URL (first ${SECONDS_WANTED} s, de, mp4)"

if ! run "$IMAGE" --url "$URL" --targets de --end "$SECONDS_WANTED" \
        --fast-cut --single-audio --format mp4 --output-name smoke > "$WORK.log" 2>&1; then
    echo "FAIL: the translator exited with an error. Last lines of its output:"
    tail -20 "$WORK.log"
    rm -f "$WORK.log"
    exit 1
fi
rm -f "$WORK.log"

# Checks run inside the image, so only Docker is needed on the host (-i: pass the script in)
run -i --entrypoint bash "$IMAGE" -s -- "$SECONDS_WANTED" <<'CHECKS'
want=$1
cd /data/videos/*/ || { echo "FAIL: no output folder"; exit 1; }
fail=0
check() {  # check "<description>" <command...>
    if "${@:2}"; then echo "  ok    $1"; else echo "  FAIL  $1"; fail=1; fi
}
probe() { ffprobe -v error "$@" smoke.mp4; }

outputs=$(python -c 'import json; print(" ".join(json.load(open("job.json"))["outputs"]))' 2>/dev/null)
check "job.json lists smoke.mp4, smoke.en.vtt, smoke.de.vtt" \
    test "$outputs" = "smoke.mp4 smoke.en.vtt smoke.de.vtt"
for f in smoke.mp4 smoke.en.vtt smoke.de.vtt; do
    check "$f exists and is not empty" test -s "$f"
done
check "subtitles are WebVTT" grep -q '^WEBVTT' smoke.de.vtt
check "video is H.264" \
    test "$(probe -select_streams v -show_entries stream=codec_name -of csv=p=0)" = "h264"
check "exactly one audio track, AAC, German" \
    test "$(probe -select_streams a -show_entries stream=codec_name:stream_tags=language -of csv=p=0)" = "aac,deu"
duration=$(probe -show_entries format=duration -of csv=p=0)
check "length is about $want s (got $duration)" \
    python -c "import sys; sys.exit(abs($duration - $want) > 1.5)"
exit $fail
CHECKS
status=$?

if [ "$status" -eq 0 ]; then echo "PASSED"; else echo "FAILED"; fi
exit "$status"
