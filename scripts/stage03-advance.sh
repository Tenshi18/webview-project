#!/bin/bash
# Stage 03: apply the re-exported patches (workspace/reexport) in series order
# on branch port-158 of workspace/port with `git am -3`, stopping at the first
# conflict. After resolving a conflict by hand (git add ...), run this script
# again: it continues the stopped `git am` and moves on.
#
#   scripts/stage03-advance.sh [--init] [--max N]
#
#   --init   (re)create branch port-158 at the target base and start over
#   --max N  stop after N newly applied patches
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
REPO=$ROOT/workspace/port
REX=$ROOT/workspace/reexport
STATE=$ROOT/workspace/stage03-applied.txt   # "<order> <result> <commit>" per line
export GIT_COMMITTER_NAME=stage03 GIT_COMMITTER_EMAIL=stage03@localhost LC_ALL=C
max=100000
init=0
while [ $# -gt 0 ]; do
  case $1 in --init) init=1;; --max) max=$2; shift;; *) echo "unknown $1"; exit 2;; esac
  shift
done
cd "$REPO" || exit 1

# The current am patch resolved to no change (all hunks deferred): commit it
# empty with its own author and message, then let am move past it.
record_empty() {
  ( . .git/rebase-apply/author-script
    export GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_AUTHOR_DATE
    git commit -q --allow-empty -F .git/rebase-apply/final-commit ) || return 1
  git am --skip >/dev/null 2>&1
  [ ! -d .git/rebase-apply ]
}
if [ $init = 1 ]; then
  git am --abort >/dev/null 2>&1
  git checkout -q -f -B port-158 target-base && git clean -q -fd
  : > "$STATE"
fi
[ "$(git branch --show-current)" = port-158 ] || { echo "not on port-158 (use --init)"; exit 1; }

# A stopped git am: continue it after manual resolution.
if [ -d .git/rebase-apply ]; then
  cur=$(cat .git/stage03-current 2>/dev/null)
  if git diff --name-only --diff-filter=U | grep -q .; then
    echo "unresolved files remain:"; git diff --name-only --diff-filter=U; exit 1
  fi
  if git diff --cached --quiet; then record_empty || exit 1
  else git am --continue >/dev/null || exit 1; fi
  echo "$cur resolved $(git rev-parse --short HEAD)" >> "$STATE"
  echo "#$cur resolved"
fi

last=$(tail -1 "$STATE" 2>/dev/null | cut -d' ' -f1)
last=${last:-0}
n=0
for p in $(ls "$REX" | sort); do
  ord=$((10#${p%%-*}))
  [ $ord -le $last ] && continue
  [ $n -ge $max ] && { echo "stopped after $n patches (at #$last)"; exit 0; }
  echo $ord > .git/stage03-current
  out=$(git am -3 "$REX/$p" 2>&1)
  rc=$?
  if [ $rc -ne 0 ] && [ -n "${AUTO_DEFER:-}" ]; then
    # WebView-first: defer when every conflict is browser-only (chrome/, not a
    # build file) and is a content conflict (UU); anything else stops.
    # Browser-only files deleted upstream (DU): log the hunk and drop them.
    for f in $(git status --porcelain | awk '$1=="DU"{print $2}' | grep -E '^(chrome|components/browser_ui)/'); do
      python3 "$ROOT/scripts/stage03-logdel.py" "$ord" "${p#*-}" "auto: deleted upstream (browser-only)" "$f" >/dev/null || exit 1
    done
    unmerged=$(git diff --name-only --diff-filter=U)
    other=$(git status --porcelain | grep -E '^(DU|UD|AU|UA|DD|AA) ' )
    nonbrowser=$(printf '%s\n' "$unmerged" | grep -v -E '^(chrome|components/browser_ui)/' ; printf '%s\n' "$unmerged" | grep -E '\.(gn|gni)$')
    if [ -z "$other" ] && [ -z "$(printf '%s' "$nonbrowser" | tr -d '\n')" ]; then
      if [ -n "$unmerged" ]; then
        python3 "$ROOT/scripts/stage03-defer.py" "auto: browser-only conflict" $unmerged >/dev/null || exit 1
      fi
      # Keep an (empty) commit even when every hunk was deferred, so the
      # exported series keeps one entry per patch.
      if git diff --cached --quiet; then record_empty || exit 1
      else git am --continue >/dev/null || exit 1; fi
      echo "$ord deferred $(git rev-parse --short HEAD)" >> "$STATE"
      echo "#$ord deferred ($(printf '%s\n' "$unmerged" | wc -l) browser file(s))"
      last=$ord; n=$((n+1))
      continue
    fi
  fi
  if [ $rc -ne 0 ]; then
    echo "#$ord $p: CONFLICT"
    git diff --name-only --diff-filter=U | sed 's/^/  U /'
    git status --short | grep -v '^??' | grep -v '^UU\|^AA\|^DU\|^UD' | sed 's/^/  /' | head -20
    exit 3
  fi
  case "$out" in *"Falling back"*) r=merged;; *) r=clean;; esac
  echo "$ord $r $(git rev-parse --short HEAD)" >> "$STATE"
  last=$ord; n=$((n+1))
done
echo "all patches applied (last #$last)"
