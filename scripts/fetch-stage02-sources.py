#!/usr/bin/env python3
"""Download every upstream file listed in reports/stage-02-inputs.json.

Each file is fetched at the revisions listed in its "download" field and
stored by git blob ID under <workspace>/blobs/<id[:2]>/<id>. A file is kept
only if its git blob hash matches the manifest, so the store is resumable:
existing verified blobs are skipped.

Sources, in order: the GitHub mirror of the repository (raw file by commit
and path), then Gitiles (?format=TEXT, base64). Standard library only.
"""

import argparse
import base64
import concurrent.futures
import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

GITHUB_MIRRORS = {
    "chromium/src": "chromium/chromium",
    "v8": "v8/v8",
    "third_party/skia": "google/skia",
    "third_party/boringssl/src": "google/boringssl",
    "third_party/devtools-frontend/src": "ChromeDevTools/devtools-frontend",
}
USER_AGENT = "audit-client"


def git_blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def http_get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def blob_path(store, blob):
    return os.path.join(store, blob[:2], blob)


def have(store, blob):
    p = blob_path(store, blob)
    if not os.path.exists(p):
        return False
    with open(p, "rb") as f:
        return git_blob_id(f.read()) == blob


def fetch_one(job, store, attempts=6):
    blob, repo_name, repo_url, commit, path = job
    urls = []
    mirror = GITHUB_MIRRORS.get(repo_name)
    if mirror:
        urls.append(("github", "https://raw.githubusercontent.com/%s/%s/%s" % (
            mirror, commit, urllib.request.quote(path))))
    base = repo_url[:-4] if repo_url.endswith(".git") else repo_url
    urls.append(("gitiles", "%s/+/%s/%s?format=TEXT" % (
        base, commit, urllib.request.quote(path))))
    last = None
    for attempt in range(attempts):
        for kind, url in urls:
            try:
                data = http_get(url)
                if kind == "gitiles":
                    data = base64.b64decode(data)
                if git_blob_id(data) != blob:
                    last = "%s: hash mismatch" % kind
                    continue
                p = blob_path(store, blob)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                tmp = p + ".tmp.%d" % threading.get_ident()
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, p)
                return blob, kind, None
            except (urllib.error.URLError, OSError, ValueError) as e:
                last = "%s: %s" % (kind, e)
        time.sleep(min(60, 2 ** attempt))
    return blob, None, last


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".", help="webview-project root")
    ap.add_argument("--workspace", default=None, help="default: <repo>/workspace")
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args()
    repo = os.path.abspath(args.repo)
    workspace = args.workspace or os.path.join(repo, "workspace")
    store = os.path.join(workspace, "blobs")
    with open(os.path.join(repo, "reports", "stage-02-inputs.json")) as f:
        manifest = json.load(f)
    repos = {r["name"]: r for r in manifest["repositories"]}

    jobs = {}
    for entry in manifest["files"]:
        r = repos[entry["repository"]]
        for side in entry["download"]:
            info = entry[side]
            if info.get("state") != "present":
                continue
            jobs.setdefault(info["blob"], (
                info["blob"], r["name"], r["url"], r[side]["commit"],
                entry["path_in_repository"]))
    moved_file = os.path.join(repo, "reports", "stage-02-moved-paths.json")
    if os.path.exists(moved_file):
        with open(moved_file) as f:
            for m in json.load(f):
                if m.get("target_blob"):
                    r = repos[m["repository"]]
                    jobs.setdefault(m["target_blob"], (
                        m["target_blob"], r["name"], r["url"],
                        r["target"]["commit"], m["target_path"]))
    todo = [j for b, j in sorted(jobs.items()) if not have(store, b)]
    print("blobs: %d listed, %d to fetch" % (len(jobs), len(todo)), flush=True)

    sources = {}
    failed = []
    done = 0
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for blob, kind, err in pool.map(lambda j: fetch_one(j, store), todo):
            done += 1
            if kind:
                sources[kind] = sources.get(kind, 0) + 1
            else:
                failed.append((blob, err))
            if done % 250 == 0:
                print("  %d/%d" % (done, len(todo)), flush=True)
    print("fetched by source: %s" % sources)
    missing = [b for b in jobs if not have(store, b)]
    print("verified in store: %d/%d" % (len(jobs) - len(missing), len(jobs)))
    for blob, err in failed:
        print("FAILED %s %s" % (blob, err))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
