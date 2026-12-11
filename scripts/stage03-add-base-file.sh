#!/bin/bash
# Stage 03: add upstream files that exist only at the target (not referenced by
# the 153 series) to the port base, then rebase the ported patches onto it.
#
#   scripts/stage03-add-base-file.sh PATH...
#
# Each PATH is downloaded at the target commit (GitHub mirror, Gitiles
# fallback), verified, stored in workspace/blobs, appended to
# workspace/stage03-extra-files.txt, and committed into branch target-base
# (one commit on top of branch target). Branch port-158 is then rebased onto
# the new target-base. Must not be run during a stopped `git am`.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
REPO=$ROOT/workspace/port
EXTRA=$ROOT/workspace/stage03-extra-files.txt
T=aa8057651dc34373e52d0a0cefd7904a11b3e130
export GIT_AUTHOR_NAME=stage03 GIT_AUTHOR_EMAIL=stage03@localhost
export GIT_COMMITTER_NAME=stage03 GIT_COMMITTER_EMAIL=stage03@localhost
cd "$REPO"
[ -d .git/rebase-apply ] && { echo "git am in progress; finish it first"; exit 1; }
touch "$EXTRA"
for p in "$@"; do
  grep -q " $p\$" "$EXTRA" && { echo "already in base: $p"; continue; }
  tmp=$(mktemp)
  if ! curl -sf -m 120 -A audit-client "https://raw.githubusercontent.com/chromium/chromium/$T/$p" -o "$tmp"; then
    curl -sf -m 120 -A audit-client "https://chromium.googlesource.com/chromium/src/+/$T/$p?format=TEXT" | base64 -d > "$tmp"
  fi
  [ -s "$tmp" ] || { echo "could not fetch $p"; exit 1; }
  b=$(git hash-object "$tmp")
  # Verify against the target tree listing from Gitiles.
  want=$(curl -sf -m 120 -A audit-client "https://chromium.googlesource.com/chromium/src/+/$T/$(dirname "$p")?format=JSON" | tail -c +6 |
         python3 -I -c "import json,sys; d=json.load(sys.stdin); print(next(e['id'] for e in d['entries'] if e['name']=='$(basename "$p")'))")
  [ "$b" = "$want" ] || { echo "hash mismatch for $p: $b != $want"; exit 1; }
  mkdir -p "$ROOT/workspace/blobs/${b:0:2}"; mv "$tmp" "$ROOT/workspace/blobs/${b:0:2}/$b"
  git hash-object -w "$ROOT/workspace/blobs/${b:0:2}/$b" >/dev/null
  echo "100644 $b $p" >> "$EXTRA"
  echo "added $p ($b)"
done
old=$(git rev-parse target-base)
idx=$REPO/.git/tb-index; rm -f "$idx"
GIT_INDEX_FILE=$idx git read-tree target
awk '{print $1" "$2"\t"$3}' "$EXTRA" | GIT_INDEX_FILE=$idx git update-index --add --index-info
tree=$(GIT_INDEX_FILE=$idx git write-tree); rm -f "$idx"
new=$(git commit-tree "$tree" -p target -m "target 158.0.8127.92: extra upstream files needed by the port")
git branch -f target-base "$new"
git rebase -q --onto target-base "$old" port-158
echo "target-base $old -> $new; port-158 rebased ($(git rev-list --count target-base..port-158) commits)"
