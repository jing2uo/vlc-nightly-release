#!/usr/bin/env bash
# Publish the prepared directory as GitHub release <tag>. Run by the release job only.
set -euo pipefail
dir=${1:?artifact directory} tag=${2:?tag}
cd "$dir"
read -r series version sha qt runtime < <(python3 -c 'import json; d = json.load(open("release.json")); print(d["series"], d["version"], d["upstream_sha"], d["qt_identity"][:16], d["runtime"])')
cat > notes.md <<NOTES
Unofficial VLC $series nightly build, not a VideoLAN release.

- VLC: \`$version\` ([$sha](https://code.videolan.org/videolan/vlc/-/commit/$sha))
- Runtime: \`$runtime\`, Qt identity \`$qt\`
- Build: $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID

Verify: \`sha256sum -c SHA256SUMS\` and \`gh attestation verify <file> --repo $GITHUB_REPOSITORY\`.
NOTES
# No --target: the tag goes on the default branch HEAD. GITHUB_TOKEN gets HTTP 403
# creating a tag on any commit whose .github/workflows/ differs from HEAD (that
# would need the workflows permission), which happens whenever main moved during
# the build. release.json still records the recipe commit that was built.
# gh uploads every asset to a draft and only then publishes it, so a release
# never appears with missing files.
gh release create "$tag" --repo "$GITHUB_REPOSITORY" --latest \
  --title "VLC nightly $tag" --notes-file notes.md \
  ./*.tar.zst SHA256SUMS release.json inputs.json verification-x86_64.json verification-aarch64.json
# Keep the newest two releases: the current one, and the previous one so the
# FlatPark pin stays downloadable until its next update picks up the new tag.
gh release list --repo "$GITHUB_REPOSITORY" --limit 100 --exclude-drafts --json tagName,publishedAt \
  --jq 'sort_by(.publishedAt) | reverse | .[2:][] | .tagName' |
while read -r old; do
  gh release delete "$old" --repo "$GITHUB_REPOSITORY" --yes --cleanup-tag
done
