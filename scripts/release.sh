#!/usr/bin/env bash
# Publish the commit of this workflow run as a GitHub Release, if it was tested and is new.
# Called by .github/workflows/release.yml after a checkout with full history and all tags.
set -euo pipefail

stop() {
    echo "::error::$1 Nothing was released."
    exit 1
}

commit=$GITHUB_SHA

if [ "$GITHUB_REF" != refs/heads/master ]; then
    stop "Releases are made from master, not from $GITHUB_REF."
fi

# --contains also finds later releases, so re-running an old workflow run cannot publish old code
released=$(git tag --list 'v*' --contains "$commit" | tail -n 1)
if [ -n "$released" ]; then
    stop "Commit $commit is already part of release $released."
fi

for workflow in ci.yml test-extended.yml; do
    conclusion=$(gh run list --workflow "$workflow" --commit "$commit" --event push --limit 1 \
        --json conclusion --jq '.[0].conclusion')
    if [ "$conclusion" != success ]; then
        stop "$workflow has not succeeded for commit $commit (result: ${conclusion:-none yet})."
    fi
done

# The first release of a day has no number and counts as 1, so the next one is .2
day="v$(date -u +%Y.%m.%d)"
last=$(git tag --list "$day" "$day.*" \
    | sed -n -E "s/^$day\$/1/p; s/^$day\.([0-9]+)\$/\1/p" | sort -n | tail -n 1)
version=$day
if [ -n "$last" ]; then
    version="$day.$((10#$last + 1))"
fi

# Named explicitly, because GitHub may not sort these versions correctly. Empty for the first release.
previous=$(git describe --tags --match 'v*' --abbrev=0 "$commit" 2> /dev/null || true)

gh release create "$version" --target "$commit" --title "$version" --latest --generate-notes \
    ${previous:+--notes-start-tag "$previous"}
echo "Released $version. Nothing was deployed."
