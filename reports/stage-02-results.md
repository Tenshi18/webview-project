# Stage 02 results: source fetch, replay and trial port to 158

Date: 2026-12-04. Series: Cromite `webview158` at `c6c71e9f` (331 patches). Original: Chromium `153.0.8010.37` (`b75a5a95`). Target: `158.0.8127.92` (`aa805765`). Nothing was compiled; no Chromium checkout, `gclient`, GN or Ninja was used.

## Outcome

| Exit criterion (`stage-02-plan.md`) | Result |
|---|---|
| All listed blobs downloaded and verified | **4,001 / 4,001**, each checked with its git blob hash (3,990 from the manifest + 11 moved-path targets) |
| Original-base replay of all patches | **331 / 331 applied** with plain `git am`, as `apply-cromite-patches.sh` does |
| Every missing path resolved or recorded as deleted | **21 / 21**: 11 moved, 10 deleted (`stage-02-moved-paths.json`) |
| Per-patch trial-port result for the target | `stage-02-trial-port.csv`, `stage-02-worklist.csv`, `stage-02-conflicts.json` |
| Measured disk usage within budget | `workspace/` = 539 MB (< 1 GiB stage target) |

The replay succeeding confirms that the manifest and the downloaded original files are complete and correct for the series.

## Porting size

Two measurements, because they answer different questions.

**Whole-series merge** (`git merge-tree --merge-base=<original base> target replayed`): the actual porting work, without cascades.

| | Count |
|---|---|
| Conflicted files | **424** (of 2,381 upstream files the series touches; 1,609 of them changed upstream) |
| content conflicts | 410 |
| modify/delete (series edits a file the target deleted or rewrote) | 12 |
| file location (series adds a file in a directory the target moved) | 2 |
| Conflict hunks | **692** |
| Moved files followed automatically by rename detection | 9 of 11 (the two settings `.html` files became Lit `.html.ts`; too different to match) |

**Sequential `git am -3`** of the re-exported patches on the target, skipping a patch that conflicts: 148 clean, 31 auto-merged, 152 conflicted. 119 of the 152 touch files of an earlier skipped patch, so part of that count is cascade. Use it for order, not size.

**Per patch** (`stage-02-worklist.csv`, from the whole-series merge):

| Class | Patches |
|---|---|
| No conflicted file (port is mechanical) | 129 |
| Content conflicts only | 189 |
| Touches a file deleted or rewritten upstream | 12 |
| Adds files in a directory moved upstream | 1 |

By WebView relevance (Stage 01 classification): `direct` 20 patches (16 with conflicts), `high` 163 (101), `possible` 59 (35), `build` 7 (0), `low` 82 (50).

Where the conflicts are: 442 of the 692 hunks are in `chrome/` paths. 70 patches touch only browser paths (`chrome/`, `ios/`, histogram metadata), but they account for only 25 conflicted files (28 hunks); most `chrome/` conflicts come from patches that also change shared code. Dropping browser-only patches from a WebView build would therefore save little.

Largest patches by conflict hunks in the files they touch (a file shared by several patches counts for each): #330 Experimental-support-for-extensions-on-Android (81 files, 179), #148 Move-navigation-bar-to-bottom (33, 80), #55 Add-an-always-incognito-mode (23, 74), #304 Disable-integration-with-Gemini (23, 74), #331 Enable-extension-in-incognito (17, 70), #137 Disable-all-predictors-code (31, 64).

## Files deleted upstream (manual porting)

| Patches | File | Upstream change |
|---|---|---|
| #222 | `FullscreenToast.java` | Legacy toast removed with `EnableExclusiveAccessManager` |
| #60 | `first_party_sets_policy_service.cc` | Related Website Sets internals removed |
| #137 | `preloading_model_keyed_service{,_factory}.cc` | Speculative ML predictors removed |
| #39 | `promo_service.cc` | NTP middle-slot promo removed |
| #69, #137, #143, #325, #329 | `chrome/browser/ui/tab_helpers.cc` | `tab_helpers.{h,cc}` deleted |
| #330 | `chrome/common/chrome_switches.cc` | Switches made `inline constexpr` in the header |
| #15 | `CafExpandedControllerActivity.java` | `//third_party/android_media` removed |
| #15 | `third_party/android_deps/autorolled/BUILD.gn` | `autorolled/` merged into `android_deps/` |
| #247 | devtools `front_end/core/sdk/sdk-meta.ts` | Setting migrated to `SettingDescriptor` |

Plus the two settings pages rewritten as Lit templates: `autofill_page.html` (#39) and `clear_browsing_data_dialog.html` (#182). Where a feature was removed upstream (predictors, promo, Related Website Sets), the Cromite hunk that disabled it may simply be dropped; that needs checking per hunk. Each entry in `stage-02-moved-paths.json` lists the upstream commit and the other files it changed.

## Pre-port patches at 158

| Patch | Sequential | Whole merge |
|---|---|---|
| #311 Fix-WebView-preconnect-crash | auto-merged (the 3-way merge resolved the include change) | no conflict |
| #312 Per-site-fingerprinting-noise-factors | conflict (3 files, 4 hunks) | conflicts in shared files |
| #313 Add-client-rects-fingerprinting-noise | conflict (2 files, 2 hunks) | conflicts in shared files |
| #314 WebView-log-dangling-raw_ptr | clean | 1 hunk in `aw_field_trials.cc`, shared with #106 |

## Method and reproducibility

- `scripts/fetch-stage02-sources.py`: downloads by commit and path from the GitHub mirrors (Gitiles as fallback), keeps a file only if its git blob hash matches, stores by blob ID in `workspace/blobs`; resumable. Fetching blobs by ID from `chromium.googlesource.com` was tried and rejected (300 IDs did not finish in 5 minutes).
- `scripts/stage02-trial-port.py`: builds the sparse original and target trees in `workspace/port`, replays the series, re-exports with `--full-index --binary` to `workspace/reexport`, runs the sequential trial, writes `stage-02-trial-port.csv` and `stage-02-replay.json`. Deterministic: fixed author/committer identity and dates.
- Branches in `workspace/port`: `replayed` (153 + series), `target` (158 files), `trial-result`. The whole-series merge result is tree `merge_tree` in `stage-02-conflicts.json` (regenerate with the `merge-tree` command above if pruned).
- Limits: only files the series references were fetched. Conflicts caused by upstream changes in files the series does not touch (moved code, renamed symbols, changed APIs) do not appear here; they show up when compiling. A clean or auto-merged result is textual, not a guarantee that the code compiles.

## Next (Stage 03)

Resolve the 424 conflicted files in the whole-series merge tree, patch by patch in series order, starting with WebView-relevant patches, and re-export each patch from the resolved series. Decide each deleted-upstream case. Then compile on the VDS.
