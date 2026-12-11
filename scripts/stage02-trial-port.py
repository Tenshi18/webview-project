#!/usr/bin/env python3
"""Stage 02: replay the Cromite series on the original files, then trial-port.

Steps (reports/stage-02-plan.md, steps 3-7):
  1. Build a sparse repository holding only the upstream files the series
     references, at the original revision ("original" branch).
  2. Apply every patch in cromite_patches_list.txt with plain `git am`, as
     tools/images/cromite-source/apply-cromite-patches.sh does.
  3. Re-export the replayed commits with full blob IDs (--full-index --binary)
     so three-way merges have a base.
  4. Build the same file set at the target revision ("target" branch); files
     the target moved are placed at their new path, deleted files are absent.
  5. Apply each re-exported patch with `git am -3` on the target branch and
     classify the result. A conflicted patch is skipped, so later patches
     that touch the same files may fail as a consequence ("after_failure").

Inputs: reports/stage-02-inputs.json, reports/stage-02-moved-paths.json,
the verified blob store from scripts/fetch-stage02-sources.py, and the
Cromite submodule. Outputs: <workspace>/port (repository),
<workspace>/reexport, <workspace>/trial-logs, and in --out:
stage-02-trial-port.csv and stage-02-replay.json.
Standard library and git only. No network.
"""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys

GIT_ENV = {
    "GIT_AUTHOR_NAME": "stage02", "GIT_AUTHOR_EMAIL": "stage02@localhost",
    "GIT_COMMITTER_NAME": "stage02", "GIT_COMMITTER_EMAIL": "stage02@localhost",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
    "LC_ALL": "C",
}


def git(repo, *args, stdin=None, check=True):
    env = dict(os.environ, **GIT_ENV)
    p = subprocess.run(["git", "-C", repo] + list(args), input=stdin,
                       capture_output=True, env=env)
    if check and p.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args[:3]),
                                                   p.stderr.decode(errors="replace")))
    return p


def series(cromite):
    with open(os.path.join(cromite, "build", "cromite_patches_list.txt")) as f:
        words = f.read().split()
    return [w for w in words if w.endswith(".patch")]


def build_tree(repo, store, entries, message):
    """entries: list of (mode, blob, path). Returns commit id (root commit)."""
    paths = sorted({os.path.join(store, b[:2], b) for _, b, _ in entries})
    git(repo, "hash-object", "-w", "--stdin-paths",
        stdin=("\n".join(paths) + "\n").encode())
    index = os.path.join(repo, ".git", "stage02-index")
    if os.path.exists(index):
        os.remove(index)
    env_index = dict(os.environ, GIT_INDEX_FILE=index, **GIT_ENV)
    info = "".join("%s %s\t%s\n" % (m, b, p) for m, b, p in entries)
    subprocess.run(["git", "-C", repo, "update-index", "--index-info"],
                   input=info.encode(), env=env_index, check=True)
    tree = subprocess.run(["git", "-C", repo, "write-tree"], env=env_index,
                          capture_output=True, check=True).stdout.decode().strip()
    os.remove(index)
    return git(repo, "commit-tree", tree, "-m", message).stdout.decode().strip()


def files_in_patch(text):
    out = set()
    for m in re.finditer(r"^diff --git a/(\S+) b/(\S+)$", text, re.M):
        out.update(m.groups())
    return out


def checkout(repo, branch, commit):
    git(repo, "checkout", "-q", "-f", "-B", branch, commit)
    git(repo, "clean", "-q", "-f", "-d")


def am_abort(repo):
    git(repo, "am", "--abort", check=False)
    git(repo, "reset", "-q", "--hard", "HEAD")
    git(repo, "clean", "-q", "-f", "-d")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--workspace", default=None)
    ap.add_argument("--out", default=None, help="default: <repo>/reports")
    args = ap.parse_args()
    root = os.path.abspath(args.repo)
    ws = args.workspace or os.path.join(root, "workspace")
    out = args.out or os.path.join(root, "reports")
    store = os.path.join(ws, "blobs")
    cromite = os.path.join(root, "cromite")
    with open(os.path.join(root, "reports", "stage-02-inputs.json")) as f:
        manifest = json.load(f)
    with open(os.path.join(root, "reports", "stage-02-moved-paths.json")) as f:
        moved = json.load(f)

    repo = os.path.join(ws, "port")
    if os.path.exists(repo):
        shutil.rmtree(repo)
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "original")
    for k, v in (("core.autocrlf", "false"), ("gc.auto", "0"),
                 ("core.quotePath", "false"), ("merge.renameLimit", "0"),
                 ("diff.renameLimit", "0"), ("am.threeWay", "false")):
        git(repo, "config", k, v)

    orig_entries, target_entries = [], []
    for e in manifest["files"]:
        if e["status"] == "introduced_by_series":
            continue
        o, t = e["original"], e["target"]
        if o.get("state") == "present":
            orig_entries.append((o["mode"], o["blob"], e["path"]))
        if t.get("state") == "present":
            target_entries.append((t["mode"], t["blob"], e["path"]))
    for m in moved:
        if m.get("target_path") and m.get("target_blob"):
            target_entries.append((m.get("target_mode", "100644"),
                                   m["target_blob"], m["target_path"]))

    base = build_tree(repo, store, orig_entries,
                      "original %s" % manifest["repositories"][0]["original"]["tag"])
    target = build_tree(repo, store, target_entries,
                        "target %s" % manifest["repositories"][0]["target"]["tag"])
    git(repo, "branch", "-f", "target", target)

    # 1-2. Replay on the original files.
    checkout(repo, "original", base)
    patches = series(cromite)
    replay = []
    for n, name in enumerate(patches, 1):
        with open(os.path.join(cromite, "build", "patches", name), "rb") as f:
            data = f.read()
        data = data.replace(b"\n---\n", b"\nFILE:" + name.encode() + b"\n---\n", 1)
        p = git(repo, "am", stdin=data, check=False)
        ok = p.returncode == 0
        if not ok:
            am_abort(repo)
        replay.append({"order": n, "patch": name, "applied": ok,
                       "commit": git(repo, "rev-parse", "HEAD").stdout.decode().strip() if ok else None,
                       "error": None if ok else (p.stdout + p.stderr).decode(errors="replace")[-2000:]})
    git(repo, "branch", "-f", "replayed", "HEAD")

    # 3. Re-export with full blob IDs.
    rexdir = os.path.join(ws, "reexport")
    shutil.rmtree(rexdir, ignore_errors=True)
    os.makedirs(rexdir)
    for r in replay:
        if r["applied"]:
            text = git(repo, "format-patch", "-1", "--full-index", "--binary",
                       "--stdout", r["commit"]).stdout
            r["reexport"] = os.path.join(rexdir, "%04d-%s" % (r["order"], r["patch"]))
            with open(r["reexport"], "wb") as f:
                f.write(text)

    # 5. Trial port.
    logdir = os.path.join(ws, "trial-logs")
    shutil.rmtree(logdir, ignore_errors=True)
    os.makedirs(logdir)
    checkout(repo, "trial", target)
    failed_files = set()
    rows = []
    for r in replay:
        row = {"order": r["order"], "patch": r["patch"]}
        if not r["applied"]:
            row.update(result="not_replayed", files="", conflict_files="",
                       conflict_hunks=0, after_failure="")
            rows.append(row)
            continue
        with open(r["reexport"], "rb") as f:
            data = f.read()
        touched = files_in_patch(data.decode(errors="replace"))
        p = git(repo, "am", "-3", stdin=data, check=False)
        log = (p.stdout + p.stderr).decode(errors="replace")
        with open(os.path.join(logdir, "%04d.log" % r["order"]), "w") as f:
            f.write(log)
        overlap = sorted(touched & failed_files)
        if p.returncode == 0:
            result = "merged" if "Falling back to patching base" in log else "clean"
            conflict_files, hunks = [], 0
        else:
            unmerged = git(repo, "diff", "--name-only", "--diff-filter=U").stdout.decode().split()
            hunks = 0
            for path in unmerged:
                try:
                    with open(os.path.join(repo, path), "rb") as f:
                        hunks += f.read().count(b"\n<<<<<<< ")
                except OSError:
                    pass
            conflict_files = unmerged
            if unmerged:
                result = "conflict"
            elif "could not build fake ancestor" in log or "sha1 information is lacking" in log:
                result = "no_base"
            else:
                result = "failed"
            am_abort(repo)
            failed_files |= touched
        row.update(result=result, files=len(touched),
                   conflict_files=";".join(conflict_files), conflict_hunks=hunks,
                   after_failure=";".join(overlap) if p.returncode != 0 else "")
        rows.append(row)
    git(repo, "branch", "-f", "trial-result", "HEAD")

    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "stage-02-trial-port.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["order", "patch", "result", "files",
                                          "conflict_files", "conflict_hunks",
                                          "after_failure"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary = {}
    for row in rows:
        summary[row["result"]] = summary.get(row["result"], 0) + 1
    with open(os.path.join(out, "stage-02-replay.json"), "w") as f:
        json.dump({"original_base_commit": base, "target_base_commit": target,
                   "original_files": len(orig_entries),
                   "target_files": len(target_entries),
                   "replay_applied": sum(r["applied"] for r in replay),
                   "replay_total": len(replay),
                   "replay_failures": [{"order": r["order"], "patch": r["patch"],
                                        "error": r["error"]}
                                       for r in replay if not r["applied"]],
                   "trial_summary": summary}, f, indent=1)
        f.write("\n")
    print("replay: %d/%d applied" % (sum(r["applied"] for r in replay), len(replay)))
    print("trial:", summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
