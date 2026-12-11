# Stage 01 summary: repository and source audit

> **Update after the audit:** four patches were added to the series and one existing patch was corrected before porting (see `pre-port-fixes.md`). The development branch was renamed from `webview159` to `webview158` (same commit), which the audit text below still calls `webview159`. The series now has 331 entries in 337 lines, and the regenerated manifests list 3,455 paths. The counts below describe the series as audited (327 entries).

Audit date: 2026-12-03. **Stage 02 readiness: READY.** No blocker.

## Versions and pins

| Item | Version | Commit |
|---|---|---|
| Parent repository (`main`) | | `b40d2b8dd1f64ce21e65cd8b0fb1b6838483f1dd` |
| Cromite (`webview158`, recorded = actual) | `153.0.8010.37` | `3724efc6ede3d2d94611c1fe71d1b090ebbb40a7` |
| Original Chromium | `153.0.8010.37` | `b75a5a95ea1a1b55bdbfd6d9f42d47be7507fb8b` |
| **Target Chromium (pinned)** | **`158.0.8127.92`**, WebView Stable, arm64 | **`aa8057651dc34373e52d0a0cefd7904a11b3e130`** |
| Cromite v148 reference | `148.0.7778.168` | Cromite `cdf415cc86c8aa17faa26edf51e12f2fd49a274f`, Chromium `58ae0c621a34b558c60db5c6209d9dd9063084b7` |

The specification names `158.0.8127.93`. Google's VersionHistory API shows `.92` at 0.995 of the WebView Stable rollout at audit time and `.93` at 0. `.92`, `.93` and `.94` differ only in `chrome/VERSION`. The `.92` rollout entry was less than half a day old (`.46` led just before), and the arm64 APK of `.92` was not independently verified. Details: `source-versions.json`.

## Repository state

- Parent: `main`, clean at the start; `origin` = `https://github.com/Tenshi18/webview-project.git`. Stage 01 adds only the untracked `scripts/` and `reports/`.
- Submodule: URL `https://github.com/Tenshi18/cromite.git`, clean, on `webview159`, tracking `origin/webview159`; local branches `master` and `webview159` at the same commit; remote `origin` only. Remote refs for `master`, `webview159` and `next-154` on the fork match upstream `uazo/cromite`.
- The Cromite commit is 5 commits after release tag `v153.0.8010.37-11507ac1...` (tag commit `49c23e54`); they change only `.github/` and `tools/`. No fork-specific commits were observed.
- Work beyond 153: only `origin/next-154` (`154.0.8037.49`, "ai-rebased, review needed"), plus an automated `154.0.8037.21` file-control branch. No 155 to 159 port was found in remote branch `RELEASE` files or commit subjects.
- Remotes, submodule pointer, patches and `build/RELEASE` are unchanged. Nothing was committed or pushed.

## Patch series

- **333 versus 327:** 333 lines = 327 patch entries + 3 blank lines + 3 comment lines. There are 327 patch files. The expected mismatch is not corruption.
- 327 valid entries, 327 unique patches, 0 duplicates, 0 missing, 0 unreferenced, 0 special directives. The series is internally consistent.
- 4,405 file blocks; 3,452 unique affected paths: 2,378 upstream (all exist at 153) and 1,074 created by the series. 31 of the upstream paths are in four external repositories (v8 12, skia 10, devtools-frontend 8, boringssl 1); with one series-created skia file, 32 paths lie under those roots.
- Against the target: 1,606 upstream paths changed, 751 identical, 21 absent.
- Dependencies: 129 confirmed edges (textual evidence), 565 inferred. One ordering problem: #64 uses `kIPv6Probing`, which #65 defines. No file-creation conflicts.
- Text diffs carry no `index` blob lines, so Stage 02 must recreate blobs before `git am -3`.

## Specification findings

- Version target outdated (above).
- Worker `measureText` is not perturbed; a uniform client-rect scale is recoverable by a page.
- `Element`/`Range` rects are indeed not perturbed.
- Android font normalization may not activate in WebView (installer registered only in Chrome).
- Cromite reduces the User-Agent Client Hints full version to `major.0.0.0`.
- `treat_warnings_as_errors` does not make `gn gen` fail on stale GN args.
- The automotive entry is an upstream `uses-feature` with `required="false"`, not a new Cromite permission.
- #2922 was a null dereference, and its fix is in the series.
- `cromite-source/Dockerfile` fetches `uazo/cromite`, not the fork.
- Installing as `com.android.webview` over a ROM-signed provider needs a matching signature.

## Crash triage

#3085/#3109: cause confirmed at source level and **still present in 158**. #3069 and #2934: need runtime evidence. #2909: causation unproven. #2922: carried by the series. See `webview-crash-analysis.md`.

## Checks run

| Check | Result |
|---|---|
| All 4 JSON reports parsed | pass |
| CSV parsed, required columns present, 327 rows, no ragged rows | pass |
| Series, integrity report, CSV and patch map agree on count and order | pass |
| `affected-files.txt`, `affected-files.json`, `stage-02-inputs.json`, patch map list the same unique paths | pass |
| Per-file paths and added/deleted counts compared with `git apply --numstat` for all 327 patches | pass |
| `inventory-patches.py` run twice (different locale and hash seed), outputs diffed and compared with `reports/` | identical |
| Manifest blob IDs spot-checked by downloading `document.cc`, `v8/BUILD.gn`, `SkPixmap.h` at both revisions and running `git hash-object` | 6 of 6 match |

Not run: patch application, GN, any build or test (out of scope).

## Limits of this audit

- Categories, relevance and risk in the CSV are rule-based triage with a few manual corrections, not a line-by-line review.
- Dependency analysis does not follow C++/Java class or method names, GN targets or string IDs.
- `stage-02-inputs.json` combines the script's manifest with Gitiles listings taken on 2026-12-03 by a temporary helper that is not part of the repository; the inventory script itself uses no network.
- Rename candidates for the 21 absent paths are unverified.

## Disk usage

| Location | Added |
|---|---|
| Repository directory (747,684 KB now, 739,424 KB at start) | about 8.1 MiB |
| Session scratch directory (tree listings, fetched metadata, check outputs) | about 85.7 MiB |
| **Measured total** | **about 94 MiB** (target under 1 GiB) |

No Chromium checkout, dependency sync or build took place. Filesystem-wide free space fell from 55 GB to 52 GB over the session; the measured directories above do not account for that, and its cause was not investigated.

## Files created

`scripts/inventory-patches.py`; in `reports/`: `source-versions.json`, `patch-series-integrity.md`, `patch-inventory.csv`, `patch-dependencies.md`, `affected-files.txt`, `affected-files.json`, `patch-file-map.json`, `task-validation.md`, `webview-crash-analysis.md`, `stage-02-inputs.json`, `stage-02-plan.md`, `stage-01-summary.md`. All are in the parent repository; nothing in the submodule was modified.
