# Stage 02 plan: fetch referenced sources and prepare the 158 rebase

Input: `reports/stage-02-inputs.json` (with `patch-file-map.json`, `patch-inventory.csv`, `affected-files.json`). Target pin: Chromium `158.0.8127.92` = `aa8057651dc34373e52d0a0cefd7904a11b3e130`. Original: `153.0.8010.37` = `b75a5a95ea1a1b55bdbfd6d9f42d47be7507fb8b`.

## What Stage 01 already established

Counts below include the four pre-port patches added after the audit (`pre-port-fixes.md`); the series has 331 entries.

Existence and blob IDs were read from Gitiles tree listings (metadata only; no source blobs downloaded for this purpose).

| Status of the 3,455 referenced paths | Count |
|---|---|
| Upstream, changed between original and target | 1,609 |
| Upstream, identical at both | 751 |
| Upstream, absent at target (renamed, moved or deleted) | 21 |
| Created by the series | 1,074 |

- All 2,381 upstream paths exist at the original revision, so no referenced upstream path is generated or created outside the series.
- No series-created path collides with an upstream file at the target (`cromite_flags/` paths were not looked up; that directory is Cromite's).
- 38 of the 331 patches touch no changed or missing upstream path. That does not prove the other 293 conflict.

## Where each file comes from

| Source | Revisions | Files |
|---|---|---|
| `chromium/src` | original and target | all upstream paths outside the four roots below |
| `v8` | `f343157c...` -> `b601a234...` (DEPS) | 12, all changed |
| `third_party/skia` | `4f574af2...` -> `3279352f...` | 10 upstream (8 unchanged, 2 changed) plus 1 series-created |
| `third_party/devtools-frontend/src` | `511172b7...` -> `047c90ec...` | 8 upstream (7 changed, 1 missing) |
| `third_party/boringssl/src` | `defe5810...` -> `ea9f3a34...` | 1, changed |

Full SHAs are in the manifest. Download the original and the target version of every upstream path; take series-created files from the patches.

## Storage estimate

| Item | Size |
|---|---|
| Original revision files (2,381) | 69.4 MB |
| Target revision files (2,360) | 70.9 MB |
| Distinct blobs across both (3,990) | 134.8 MB |
| of which external repositories | 8.9 MB |
| Patch directory | 11.1 MB |

These are uncompressed Gitiles blob sizes. With a working tree for each revision, git objects, rejects and logs, expect well under 1 GiB (an estimate, not measured). New paths found while resolving the 21 missing files add little. Abort if `workspace/` passes 1 GiB.

## Procedure

1. Check free space and record the baseline. Work only under `workspace/` (ignored by git). Keep `cromite/` read-only.
2. **Fetch by blob.** For each entry in `files`, for each revision listed in `download`, use `fetch_template`. Verify every file with `git hash-object` against `blob`; apply `mode`. Gitiles returned HTTP 429 and 503 during Stage 01: use low concurrency, backoff and resumable downloads, and cache by blob ID.
   - Alternative if throttling is prohibitive: `git fetch --depth=1 --filter=blob:none` of the two tags into a repository under `workspace/`, then request only the listed blobs. It downloads all tree objects (size not measured), so confirm it stays within budget. Never run `fetch android` or `gclient`.
3. **Build the original base.** In one repository, commit the original files at their `chromium/src`-relative paths, external repositories flattened in place (as `apply-cromite-patches.sh` does).
4. **Validate the base.** On copies of the patches, run `git am` in series order. All 331 should apply; any failure means the manifest or base is wrong and must be resolved before porting.
5. **Recover blob IDs.** Text diffs in the series have no `index` lines. Re-export the replayed commits with `git format-patch --full-index --binary` into `workspace/`.
6. **Build the target base** in the same object store (a second branch). For moved files, place the target content at its new path so rename detection can work.
7. **Trial port** with `git am -3` using the re-exported patches. Record per patch: clean, auto-merged, conflicted (files and hunks), obsolete. This gives Stage 03 its work list. Do not edit `cromite/build/patches/`.

## Paths absent at the target

Candidates are same-basename files found in the listed target directories. They are **unverified leads**, and "none" does not prove deletion, since only directories containing referenced paths (and their recursive parents) were listed.

| Path at 153 | Patches | Candidate at 158 |
|---|---|---|
| `chrome/android/features/tab_ui/.../pinned_tabs_strip/PinnedTabStripCoordinator.java` | #242 | `.../tab_management/pinned_tabs/PinnedTabStripCoordinator.java` |
| `chrome/android/java/.../fullscreen/FullscreenToast.java` | #222 | none |
| `chrome/android/java/.../ntp/RecentTabsManager.java` | #55 | `.../browser/recent_tabs/RecentTabsManager.java` |
| `chrome/android/java/.../ntp/RecentTabsPage.java` | #148 | `.../browser/recent_tabs/RecentTabsPage.java` |
| `chrome/android/java/.../omaha/OmahaBase.java` | #80, #192 | `chrome/browser/omaha/android/java/.../omaha/OmahaBase.java` |
| `chrome/android/java/.../omaha/UpdateMenuItemHelper.java` | #80 | `chrome/browser/omaha/android/java/.../omaha/UpdateMenuItemHelper.java` |
| `chrome/browser/actor/android/java/.../actor/OffscreenRenderingManager.java` | #291 | `.../actor/background_tabs/OffscreenRenderingManager.java` |
| `chrome/browser/extensions/api/cookies/cookies_helpers.cc` | #178 | `extensions/browser/api/cookies/cookies_helpers.cc` |
| `chrome/browser/first_party_sets/first_party_sets_policy_service.cc` | #60 | none |
| `chrome/browser/navigation_predictor/preloading_model_keyed_service.cc` | #137 | none |
| `chrome/browser/navigation_predictor/preloading_model_keyed_service_factory.cc` | #137 | none |
| `chrome/browser/new_tab_page/promos/promo_service.cc` | #39 | none |
| `chrome/browser/resources/settings/autofill_page/autofill_page.html` | #39 | none |
| `chrome/browser/resources/settings/clear_browsing_data_dialog/clear_browsing_data_dialog.html` | #182 | none |
| `chrome/browser/ui/tab_helpers.cc` | #69, #137, #143, #321, #325 | none |
| `chrome/browser/ui/webui/omnibox/aim_eligibility_extension/aim_eligibility_extension_binder_provider.cc` | #304 | `.../webui/omnibox_internals/aim_eligibility_extension/...` |
| `chrome/browser/ui/webui/omnibox/omnibox_page_handler.cc` | #137 | none |
| `chrome/common/chrome_switches.cc` | #326 | none |
| `components/media_router/browser/android/java/.../caf/remoting/CafExpandedControllerActivity.java` | #15 | none |
| `third_party/android_deps/autorolled/BUILD.gn` | #15 | basename matches only; not meaningful |
| `third_party/devtools-frontend/src/front_end/core/sdk/sdk-meta.ts` | #247 | none |

Resolve each with Gitiles history for the old path, and add newly needed files to the manifest.

## Likely problems

| Area | Assessment |
|---|---|
| Files introduced by earlier Cromite patches | 1,074 paths; later patches modify some. Replay in series order (see `patch-dependencies.md`) |
| Renames inside the series | One, in the eyeo patches; its source is itself series-created |
| Upstream renames and deletions | The 21 paths above |
| Binary modifications | 65 binary blocks. The 28 that modify upstream files all have identical blobs at original and target, so their preimages match |
| File modes | Export strips mode-change lines. Take modes from the manifest. 100 series-created files are `100755` |
| Git submodules | The four external roots are submodules upstream. No patch records a gitlink change |
| Git LFS | No `filter=lfs` in either revision's root `.gitattributes`; nested attribute files were not checked |
| Generated files | None among referenced upstream paths (all exist as blobs at 153) |
| External DEPS | Only the four roots. Other `third_party/` paths in the series are in the main repository |
| Line endings | Root `.gitattributes` forces LF for source files |
| Three-way blobs | Not available from the exported text patches; steps 3 to 6 recreate them |
| New upstream files | Context may have moved into files the series never referenced; expect manifest additions |
| Tooling side effects | `apply-single-patch.sh` runs `dos2unix` on the input patch in place and uses `wiggle`; `create-from-patch.sh` runs `git reset --hard` and `git clean -f -d`; `apply-all-patch.sh` `eval`s comment lines. Use copies in `workspace/` |
| Series ordering | #64 uses `kIPv6Probing`, first defined by #65 (confirmed by reading both). Applies textually; would not compile between the two |
| Pre-port patches | `Fix-WebView-preconnect-crash-with-partitioned-connections.patch` is known not to apply at 158: the include block of `aw_preconnector.cc` changed. The changed lines are the same; expect a small manual port |
| Reference port | `origin/next-154` (Chromium `154.0.8037.49`) may resolve part of the 153 -> 158 drift; it is marked "review needed" |

## Exit criteria for Stage 02

All listed blobs downloaded and verified; original-base replay of all 331 patches succeeds; every missing path resolved or recorded as deleted; per-patch trial-port result for the target; measured disk usage within budget.
