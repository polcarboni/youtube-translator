#!/usr/bin/env bash
# Build a release image from a git tag, smoke test it, and only then mark it as stable.
#
# Usage:
#   git tag v0.1.0            # tag the commit to release first
#   scripts/release.sh v0.1.0
#
# Result:
#   youtube-translator:v0.1.0   always (if the build works)
#   youtube-translator:stable   only if the smoke test passed; otherwise the old one stays
#
# The image is built from the tagged commit (git archive), never from the working folder,
# so uncommitted changes can't end up in a release.
# Rollback: docker tag youtube-translator:<older tag> youtube-translator:stable

set -euo pipefail
cd "$(dirname "$0")/.."

TAG="${1:-}"
NAME="youtube-translator"

if ! [[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Usage: $0 vX.Y.Z   (e.g. v0.1.0)" >&2
    exit 2
fi
if ! COMMIT=$(git rev-parse --verify --quiet "$TAG^{commit}"); then
    echo "Git tag $TAG doesn't exist. Create it first: git tag $TAG" >&2
    exit 2
fi

echo "== Building $NAME:$TAG from commit ${COMMIT:0:7}"
git archive "$TAG" | docker build -f docker/Dockerfile \
    --label org.opencontainers.image.version="$TAG" \
    --label org.opencontainers.image.revision="$COMMIT" \
    -t "$NAME:$TAG" -

echo "== Smoke test"
if ! scripts/smoke-test.sh "$NAME:$TAG"; then
    echo "== $NAME:$TAG did NOT pass the smoke test; $NAME:stable is unchanged." >&2
    exit 1
fi

previous="none"
if docker image inspect "$NAME:stable" >/dev/null 2>&1; then
    previous=$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$NAME:stable")
fi
docker tag "$NAME:$TAG" "$NAME:stable"
echo "== $NAME:stable is now $TAG (was: $previous)"
