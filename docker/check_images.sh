#!/usr/bin/env bash
# Build every image, check what is inside, and print the sizes. Needs Docker, but no .env.
# The images get temporary tags and are removed at the end.
set -euo pipefail
cd "$(dirname "$0")/.."

tag="check-$$"
version="test-version-$$"
built=""

cleanup() {
    for image in $built; do
        docker image rm "$image" > /dev/null || echo "Could not remove $image" >&2
    done
}
trap cleanup EXIT

# check <Dockerfile name> <Python code that imports the main libraries>
check() {
    local image="word-game-$1:$tag"
    echo "== $1"
    docker build -f "docker/$1.Dockerfile" --build-arg APP_VERSION="$version" -t "$image" .
    built="$built $image"

    docker run --rm --network none "$image" sh -euc '
        for tool in uv git; do
            if command -v "$tool"; then echo "$tool is still in the image" >&2; exit 1; fi
        done
        # Package caches carry this marker file. So does the virtual environment itself.
        caches=$(find / -xdev -name CACHEDIR.TAG -not -path "/app/.venv/*")
        if [ -n "$caches" ] || [ -e /root/.cache/uv ] || [ -e /root/.cache/pip ]; then
            echo "Package cache is still in the image: $caches" >&2; exit 1
        fi
        if [ "$(command -v python)" != /app/.venv/bin/python ]; then
            echo "python does not come from the virtual environment" >&2; exit 1
        fi
    '
    docker run --rm --network none "$image" python -c "
from importlib.util import find_spec
tools = 'pytest coverage ruff pymarkdown playwright cosmic_ray'.split()
found = [name for name in tools if find_spec(name)]
assert not found, f'Development tools are in the image: {found}'
"
    docker run --rm --network none "$image" python -c "
from src.utils.version import get_version
assert get_version() == '$version', f'The image reports version {get_version()}'
"
    docker run --rm --network none "$image" python -c "$2"
}

check embeddinggemma-cpu "
import torch, transformers, uvicorn
import src.embedding_service.main
assert torch.version.cuda is None, 'PyTorch is a CUDA build'
"
check game "
import uvicorn, websockets
import src.game.api
"
check telegram-bot "
import src.telegram_bot.__main__
"

echo "== Image sizes"
for image in $built; do
    docker image ls --format '{{.Repository}} {{.Size}}' "$image"
done
