#!/usr/bin/env bash
# Build the API image. In sandboxes with an HTTPS proxy + custom CA, pass them through.
set -euo pipefail
TAG="${1:-gatekube-api:dev}"
args=(--network host -t "$TAG")
[ -n "${HTTPS_PROXY:-}" ] && args+=(--build-arg "HTTPS_PROXY=$HTTPS_PROXY" --build-arg "https_proxy=$HTTPS_PROXY")
[ -n "${PYTHON_IMAGE:-}" ] && args+=(--build-arg "PYTHON_IMAGE=$PYTHON_IMAGE")
[ -n "${SSL_CERT_FILE:-}" ] && [ -f "$SSL_CERT_FILE" ] && args+=(--secret "id=ca,src=$SSL_CERT_FILE")
DOCKER_BUILDKIT=1 docker build "${args[@]}" .
