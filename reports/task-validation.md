# Task validation

Reviewed on 2026-12-03 against Cromite `3724efc6`, selected Chromium files at `153.0.8010.37` and `158.0.8127.92`, and external sources. Nothing was compiled or run.

Status codes:

| Code | Meaning |
|---|---|
| **SRC** | Confirmed by current Cromite source |
| **EXT** | Supported by external upstream evidence |
| **PLAUS** | Plausible but unconfirmed |
| **CONTRA** | Contradicted by the source or by primary evidence |
| **TARGET** | Depends on target-version source inspection |
| **RUN** | Depends on compilation or runtime testing |

## Findings that change later stages

1. **The version target in the specification is outdated.** The pin is `158.0.8127.92`, not `158.0.8127.93` (see `source-versions.json`).
2. **`measureText` noise is not applied in workers.** The patch only scales `TextMetrics` for an `OffscreenCanvas` when the execution context is a `LocalDOMWindow`.
3. **A uniform per-document scale of client rects can be recovered by a page** that measures an element of known size.
4. **Android font normalization may not be active in WebView.** The font pack installer is registered only in `chrome/browser/component_updater/registration.cc`.
5. **Cromite reduces the high-entropy UA version** to `major.0.0.0` in User-Agent Client Hints.
6. **The preconnect crash persists on the target.**
7. **Exported patches carry no blob hashes for text diffs**, which limits three-way merging (see `stage-02-plan.md`).

## Task 1: base bump

| Claim | Status | Evidence |
|---|---|---|
| Checkout is at `153.0.8010.37` | SRC | `cromite/build/RELEASE` |
| 153 is old and crash-prone | EXT | Open issues #3085, #3109, #3069, #3064; reports only, no crash-rate data |
| Stable arm64 WebView on 2026-11-30 was `158.0.8127.93` | CONTRA | Google VersionHistory: from 2026-11-24 18:04Z to 12-01 18:42Z the largest stable fraction was `157.0.8103.50` (about 0.78); `.93` was at 0.0025, then 0 from 12-02 |
| `159.0.8154.x` is Beta, not Stable | Partly CONTRA | 159 appears in the WebView **stable** channel as early stable at fraction 0.0025 (`159.0.8154.58` since 12-02). It is still not the majority build |
| Building on the exact tag puts its full version in the UA strings | CONTRA in part | `Disable-UA-full-version.patch` rewrites `userAgentData` brand full versions and `uaFullVersion` to `major.0.0.0`; `Guard-for-user-agent-reduction.patch` empties the model info. The `navigator.userAgent` and `getDefaultUserAgent` strings: TARGET + RUN |
| `build/RELEASE` is the tag the patches rebase onto and the Docker version | SRC | `tools/export-all-patch.sh`, `.github/workflows/build_cromite.yaml`, Dockerfiles |
| Upstream images for the target almost certainly do not exist | EXT (for the exact pin) | On Docker Hub, `uazo/build-deps`, `uazo/chromium` and `uazo/cromite-build` have no `158.0.8127.92` tag. `uazo/chromium` does have nearby tags (`158.0.8127.42`, `159.0.8154.59`), and no `uazo/cromite-build` tag matched `154.` or `158.` |
| Upstream inactive for 2+ months | EXT | `master` last commit 2026-09-19, `next-154` 2026-09-21, last release 2026-09-15; automated activity (images, issue #3142) continues |
| Image chain `build-deps` -> `chromium` -> `cromite-source` -> `cromite-build` | SRC | `tools/images/{build-deps,chr-source,cromite-source,cromite-build}` |
| `apply-cromite-patches.sh` applies each entry with `git am` and fails hard | SRC | Script; it first flattens the v8, devtools-frontend, skia, perfetto and boringssl repositories into the main tree |
| (not in the spec) `cromite-source/Dockerfile` fetches `https://github.com/uazo/cromite` | SRC | Building the user's fork unmodified is impossible with this Dockerfile; Stage 03 must point it at the fork. The runbook does this with `sed` |
| Rebase helpers `apply-single-patch.sh`, `export-single-patch.sh`, `create-from-patch.sh` | SRC | Present. `create-from-patch.sh` runs `git reset --hard` and `git clean -f -d` in the Chromium tree |
| Many conflicts are expected across five milestones | PLAUS | See upstream-path drift in `stage-02-inputs.json`; real conflicts: RUN |
| `treat_warnings_as_errors=true` makes `gn gen` fail on removed GN args | CONTRA | It is a compiler-warning setting. GN fails on unused args only with the separate `--fail-on-unused-args` option (GN reference), which the build workflow does not pass. Stale args still need reconciling; confirm with `gn gen` (RUN) |
| `runtime_enabled_features.json5` entries need re-checking | TARGET | |
| A full build needs about 200 GB disk, 32 GB RAM; free hosted runners cannot do it | PLAUS | Not measured |

Existing work beyond 153 (not mentioned in the spec): `origin/next-154` at `a44e28b8`, 5 commits ahead of the development branch (then `webview159`, now `webview158`), `build/RELEASE` = `154.0.8037.49`, commits titled "Patches for v154 (ai-rebased, review needed)", 225 files changed. It is a possible reference for Stage 03, unverified. The branch name `webview159` does not indicate any 159 work: it points at the same commit as `master`.

## Task 2: ClientRects mitigation

| Claim | Status | Evidence |
|---|---|---|
| Canvas image data is randomized by default | SRC, RUN | `content/child/runtime_features.cc` hunk enables `FingerprintingCanvasImageDataNoise` unless the disable switch is present |
| Canvas `measureText` is randomized by default | SRC, with a gap | Same mechanism. In `base_rendering_context_2d.cc`, an `OffscreenCanvas` whose context is not a `LocalDOMWindow` (a worker) is **not** scaled |
| SVG text geometry is randomized | SRC | `svg_text_content_element.cc` hunks |
| Audio is randomized by default | SRC, RUN | `kAudioContextShuffleEnabled` is `FEATURE_ENABLED_BY_DEFAULT` |
| Android fonts are normalized | PLAUS only for WebView | `kAndroidFontsFingerprintingMitigation` is enabled by default, but `RegisterFontsPackComponent` is called only from Chrome's component registration. TARGET + RUN |
| `Element` and `Range` client rects are not perturbed | SRC | `GetNoiseFactorX/Y` are used only in the SVG and canvas text paths; no patch scales rects in `element.cc` or `range.cc` |
| Per-document factor `1.0 + (RandDouble()-0.5)*0.0003`, hunk `@@ -1057,6 +1058,16 @@ Document::Document`, with the ClientRect comment | SRC | `Multiple-fingerprinting-mitigations.patch`. The commit message says "+/-3/1000000th", which does not match the code's +/-0.00015 |
| This is the only in-scope surface that still leaks | PLAUS at most | Not demonstrated; gaps 2 and 4 above argue against it. The README itself says the mitigations are not comprehensive |
| Change belongs in `Element` / `Range` rect methods | TARGET | Inspect `element.cc` and `range.cc` at the pin, including other callers of the same geometry |
| Gate with the existing canvas feature or a sibling feature | SRC (design note) | The factors are computed only when a canvas noise feature is on, otherwise they are 1. A sibling feature must be added to that constructor condition |
| Per-document scope keeps layout consistent and nothing breaks | RUN | |
| +/-0.015% defeats exact-match fingerprints | PLAUS | It changes raw values, but a page can recover the factor from a known-size box and divide it out; a new factor per document does not prevent that |
| `IntersectionObserver` and caret APIs are optional extra surfaces | PLAUS, TARGET | |

## Task 3: package name

| Claim | Status | Evidence |
|---|---|---|
| `build/cromite.gn_args:99` sets `system_webview_package_name="org.cromite.webview"` | SRC | Line 99 |
| The upstream workflow overrides it to `com.android.webview` for the WebView build | SRC | `build_cromite.yaml` line 445; that step builds `system_webview_apk` and `system_webview_shell` |
| Package name is fixed at `gn gen` time | SRC | GN argument |
| `com.android.webview` is on LineageOS's provider allowlist and is the active provider | PLAUS | Depends on the ROM; not verified. RUN on the device |
| It can be installed as a replacement | RUN | Android requires a matching signing certificate to update an installed package. The runbook's `pm install -r` over a ROM-signed `com.android.webview` is expected to fail unless the ROM is built with the user's key or the system app is replaced |
| Signing through `USE_KEYSTORE` / `KEYSTORE_PASSWORD` | SRC | `cromite.gn_args`; keystore path `/home/lg/working_dir/cromite.keystore`, alias `cromite` |
| Do not use `com.google.android.webview` | Endorsed | Avoids colliding with another publisher's package identity |
| Provider eligibility (version, targetSdk) | RUN | |

## Task 4: crashes

Detail in `webview-crash-analysis.md`.

| Claim | Status | Evidence |
|---|---|---|
| Dominant native crash mechanism is the dangling-pointer detector | PLAUS | Several reports show it; #3085/#3109 are a different CHECK. No survey of all open issues was repeated |
| #3085/#3109 are caused by forced NIK partitioning with an empty key | SRC | Confirmed at 153 and 158; patch is #104 `Enable-network-isolation-features.patch` |
| It is Cromite-specific | SRC + EXT | Upstream feature default is disabled |
| #3069 is likely an upstream regression the bump fixes | PLAUS | One stock-WebView emulator comment with a different thread; Cromite force-enables the detector on Android |
| #2909: a spurious new permission/feature crashes apps | CONTRA in part | It is a `uses-feature` with `required="false"`, present in upstream 153 and 158 manifests, not added by Cromite. Crash causation: RUN |
| #2934 is labelled `upstream`, `crash` and is in `AudioManagerAndroid::ReleaseOutputStream` | EXT | Issue labels and maintainer stack. Resolution on target: RUN |
| #2922 is closed and the maintainer fixed the 148 root cause | EXT + SRC | Fix is in #160. It was a **null pointer dereference**, so it does not belong to the DanglingPtr class under which the spec lists it |
| Disabling the detector (`enable_dangling_raw_ptr_checks=false`) is a band-aid | SRC | #299 sets `enable_dangling_raw_ptr_checks_default = true`. Keep it enabled by default and record any exception |
| Other crashes ride on the bump | RUN | |
| #3060, #3064, #3141, #2640 are browser-only | PLAUS | #3060 and #3064 read as browser UI reports; #3141 and #2640 were not reviewed |

## Cross-cutting items

| Topic | Status | Finding |
|---|---|---|
| Existing ClientRects functionality | SRC | Only the noise factors and their SVG/canvas text uses |
| Document-level privacy infrastructure | SRC, TARGET | Per-`Document` noise factors; renderer content-setting rules from #206 `Content-settings-infrastructure.patch`. That patch changes nothing under `android_webview/`, so per-site controls (timezone, WebGL, WebRTC, autoplay and others) should not be assumed to be controllable in WebView |
| WebView privacy feature activation | SRC, TARGET, RUN | Compile-time `SET_CROMITE_FEATURE_*` and `CROMITE_FEATURE` defaults reach WebView. Features that rely on Chrome preferences, Chrome settings UI or Chrome component registration need separate proof. Some flags are exposed via `ProductionSupportedFlagList.java` |
| Preconnect crashes, network isolation and speculative loading | SRC | #137 `Disable-all-predictors-code.patch` and #176 `add-browser-policy.patch` disable Chrome-layer predictors/preconnects; neither touches the WebView `Profile.preconnect` path, which still reaches `PreconnectManagerImpl` |
| Dangling-pointer regressions | SRC | Series history shows repeated fixes for crashes exposed by the detector |
| WebView manifest changes | SRC | #73 removes `use32bitAbi` from the nonembedded manifest. #15 `Remove-binary-blob-integrations.patch` edits the bundle manifest expectation file; its hunk removes an `<activity>` opening tag but leaves the closing one, so check that file when rebasing |
| Build infrastructure | SRC | Docker image chain, `build_cromite.yaml`, `build-images.yaml`; parent repository has an Ansible playbook that provisions Docker only |
| Engine-level farbling coverage | Gaps | Worker `measureText` gap; recoverable scale factors |
