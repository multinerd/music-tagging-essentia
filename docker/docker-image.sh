#!/usr/bin/env bash
# Build locally. Publishing is always explicit.
set -euo pipefail
cd "$(dirname "$0")/.."
action=${1:-build}
flavor=${2:-cpu}
image=${3:-essentia-to-metadata}
version=${4:-local}
if [[ "$action" != build && "$action" != push ]] || [[ ! "$flavor" =~ ^(cpu|gpu|both)$ ]] || [[ ! "$version" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]]; then
    echo "Usage: $0 build|push cpu|gpu|both [dockerhub-user/repo] [version]" >&2
    exit 2
fi
if [[ "$action" == push && ( "$image" != */* || "$version" == local ) ]]; then
    echo "Supply a Docker Hub namespace/repository and explicit version to publish." >&2
    exit 2
fi
for target in cpu gpu; do
    [[ "$flavor" == both || "$target" == "$flavor" ]] || continue
    recipe=docker/Dockerfile
    [[ "$target" == cpu ]] || recipe=docker/Dockerfile.gpu
    ref="$image:$version-$target"
    if [[ "$action" == build ]]; then
        docker build --platform linux/amd64 --file "$recipe" --tag "$ref" \
            --label "org.opencontainers.image.version=$version" .
    else
        docker image inspect "$ref" >/dev/null
        docker push "$ref"
        if [[ "${SIGN_IMAGES:-0}" == 1 ]]; then
            resolved=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$ref" | awk -F@ -v repo="$image" '$1==repo {print; exit}')
            [[ -n "$resolved" ]] || { echo "Could not resolve pushed digest for $ref" >&2; exit 1; }
            cosign sign "$resolved"
        fi
        if [[ "${PUSH_LATEST:-0}" == 1 ]]; then
            docker tag "$ref" "$image:latest-$target"
            docker push "$image:latest-$target"
        fi
    fi
done
