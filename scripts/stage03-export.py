#!/usr/bin/env python3
"""Export the Stage 03 port (branch port-158 of workspace/port) as Cromite patches.

Every commit in target-base..port-158 is written to cromite/build/patches/<FILE>
(FILE taken from the commit's "FILE:" line), in the same format as Cromite's
tools/export-single-patch.sh:

  git format-patch -1 --keep-subject --stdout --full-index --zero-commit --no-signature

then drop the "From 0000..." line, "FILE:" lines, mode lines, and the "index"
lines of text diffs (kept before "GIT binary patch"), and end with "--".

The order of the exported commits must match the .patch entries of
cromite_patches_list.txt (matched by FILE name).
A commit with no changes (every hunk deferred for the browser pass) is not
exported, because the build applies each listed patch with a plain `git am`,
which rejects an empty patch; its list entry is removed and its patch file is
left as it is.

  scripts/stage03-export.py [--dry-run]
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(ROOT, "workspace", "port")
CROMITE = os.path.join(ROOT, "cromite", "build")
LIST = os.path.join(CROMITE, "cromite_patches_list.txt")


def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], check=True,
                          capture_output=True).stdout


def clean(raw):
    lines = raw.split(b"\n")
    out = []
    in_header = False
    for i, line in enumerate(lines):
        if line.startswith(b"diff --git "):
            in_header = True
        elif line.startswith((b"@@ ", b"--- ", b"GIT binary patch", b"Binary files ")):
            in_header = False
        if i == 0 and line.startswith(b"From 0000000000000000000000000000000000000000"):
            continue
        if line.startswith(b"FILE:"):
            continue
        if line.startswith((b" mode change", b"old mode ", b"new mode ")):
            continue
        if in_header and line.startswith(b"index "):
            nxt = lines[i + 1] if i + 1 < len(lines) else b""
            if nxt != b"GIT binary patch":
                continue
        out.append(line)
    text = b"\n".join(out)
    if not text.endswith(b"\n"):
        text += b"\n"
    return text + b"--\n"


def sections(text):
    """Split a patch into the text before the first diff and per-file diffs."""
    parts = text.split(b"\ndiff --git ")
    return parts[0], [b"diff --git " + p for p in parts[1:]]


def keep_binary_encoding(new, old):
    """Reuse the original text of a binary diff whose blob hashes are unchanged.

    Git's zlib output differs between versions, so a re-export would otherwise
    rewrite identical binary content.
    """
    trailer = b"\n--\n"
    if not (new.endswith(trailer) and old.endswith(trailer)):
        return new
    head, secs = sections(new[:-3])
    _, old_secs = sections(old[:-3])
    by_index = {}
    for s in old_secs:
        lines = s.split(b"\n")
        idx = next((l for l in lines[:6] if l.startswith(b"index ")), None)
        if idx and b"\nGIT binary patch\n" in s:
            by_index[(lines[0], idx)] = s
    out = []
    for s in secs:
        lines = s.split(b"\n")
        idx = next((l for l in lines[:6] if l.startswith(b"index ")), None)
        orig = by_index.get((lines[0], idx))
        out.append(s if orig is None else orig)
    return b"\n".join([head] + out) + b"--\n"


def main():
    dry = "--dry-run" in sys.argv[1:]
    with open(LIST, encoding="utf-8") as f:
        list_lines = f.read().split("\n")
    listed = [l for l in list_lines if l.endswith(".patch") and not l.startswith("#")]
    commits = git("rev-list", "--reverse", "target-base..port-158").decode().split()
    entries = []  # (commit, list entry) for the commits that are exported
    empty, written, unchanged = [], 0, 0
    by_base = {os.path.basename(l): l for l in listed}
    for n, c in enumerate(commits, 1):
        msg = git("show", "-s", "--format=%B", c).decode()
        files = [l[5:].strip() for l in msg.split("\n") if l.startswith("FILE:")]
        if len(files) != 1:
            sys.exit("#%d %s: expected one FILE line, got %r" % (n, c[:9], files))
        if not git("diff-tree", "--no-commit-id", "--name-only", "-r", c).strip():
            empty.append(by_base.get(files[0], files[0]))
            continue
        if files[0] not in by_base:
            sys.exit("#%d %s: %s is not in the patch list" % (n, c[:9], files[0]))
        entries.append((c, by_base[files[0]]))
    kept = [l for l in listed if l not in set(empty)]
    if [e for _, e in entries] != kept:
        sys.exit("exported commits do not match the order of the patch list")
    for c, name in entries:
        text = clean(git("format-patch", "-1", "--keep-subject", "--stdout", "--full-index",
                         "--zero-commit", "--no-signature", c))
        path = os.path.join(CROMITE, "patches", name)
        with open(path, "rb") as f:
            old = f.read()
        text = keep_binary_encoding(text, old)
        if old == text:
            unchanged += 1
            continue
        written += 1
        if not dry:
            with open(path, "wb") as f:
                f.write(text)
    drop = set(empty)
    if any(l in drop for l in list_lines) and not dry:
        with open(LIST, "w", encoding="utf-8") as f:
            f.write("\n".join(l for l in list_lines if l not in drop))
    print("written %d, unchanged %d, empty (removed from list) %d%s"
          % (written, unchanged, len(empty), " [dry run]" if dry else ""))
    for name in empty:
        print("  empty: " + name)


if __name__ == "__main__":
    main()
