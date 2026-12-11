# Pre-port fixes (before Stage 02)

Date: 2026-12-04. Base: Cromite `3724efc6` (Chromium `153.0.8010.37`). These changes were made at the user's request before porting, so they can be built and tested on a base that already builds, then ported to 158 with the rest of the series.

Nothing here was compiled or run. Each patch was checked statically (see "Verification"). Runtime checks are listed under "Testing".

## Series changes (Cromite submodule)

Four new patches, inserted after `Allows-v8-to-be-build-in-non-debug-mode-while-Chromium-is-in-debug-mode.patch`, at the end of the main block, before the temporary, adblock and extension sections. No later patch touches the files they change.

| Order | Patch | Addresses |
|---|---|---|
| 311 | `Fix-WebView-preconnect-crash-with-partitioned-connections.patch` | Crash #3085 / #3109 |
| 312 | `Per-site-fingerprinting-noise-factors.patch` | Worker `measureText` gap; noise averaging across frames and workers; null-frame dereference |
| 313 | `Add-client-rects-fingerprinting-noise.patch` | `Element` / `Range` client rects were exact |
| 314 | `WebView-log-dangling-raw_ptr-instead-of-crashing.patch` | WebView host-app crashes from the dangling-pointer detector (#3069, possibly others) |

One existing patch corrected: `Remove-binary-blob-integrations.patch` removed the opening `<activity>` tag of `GoogleApiActivity` from `android_webview/expectations/system_webview_bundle.AndroidManifest.expected` but left its closing tag. The hunk now removes both (hunk headers and diffstat updated). The file is only a manifest expectation; with the project's GN arguments a mismatch is reported, not fatal.

Build infrastructure: `tools/images/cromite-source/Dockerfile` takes `--build-arg CROMITE_REPO=...` (default `https://github.com/uazo/cromite`, so upstream workflows are unchanged). The runbook passes the fork.

## 1. Preconnect crash

- Cause (from `webview-crash-analysis.md`): `AwPreconnector::Preconnect()` passed an empty `NetworkAnonymizationKey`; Cromite force-enables `kPartitionConnectionsByNetworkIsolationKey`; `PreconnectManager` CHECKs `!key.IsEmpty() || !IsPartitioningEnabled()`.
- Fix: use `NetworkAnonymizationKey::CreateSameSite(SchemefulSite(origin))`, the key a main-frame navigation to that URL gets. Partitioning stays enabled; the preconnected socket is usable only by a later top-level load of the same site.
- Other WebView empty-key call sites at 158 (`aw_pac_processor.cc` PAC resolution, `aw_browser_context.cc` `AddQuicHints`) have no such CHECK (`NetworkContext::AddQuicHints` read at 158). They do not crash. Under partitioning, QUIC hints registered with an empty key may not apply to partitioned requests; that is a performance question, not a crash.
- Both APIs used exist at 153 and 158. At 158 the patch needs a small manual port (include block changed).

## 2. Per-site noise factors, including workers

- Before: each `Document` drew independent random factors, and an `OffscreenCanvas` got noise only in a `LocalDOMWindow`. A page could average measurements over many same-origin frames, and workers returned exact `measureText` values. The window path also dereferenced `window->GetFrame()`, which is null for a detached window.
- Now: `ExecutionContext::GetNoiseFactorX/Y()` derive the factors from a random per-process seed and the context's site (scheme plus registrable domain, or host; precursor origin for opaque origins). Every window and worker of one site in a renderer process gets the same factors, so repeated measurements do not average out. Range unchanged: 1 +/- 0.00015. `Document::GetNoiseFactorX/Y()` forward to the document's execution context, so SVG text noise follows.
- Detectability of the noise is accepted: a script can still tell that noise is applied, as with other anti-fingerprinting implementations.

## 3. Client rects noise

- New runtime feature `FingerprintingClientRectsNoise`, `status: "stable"` (enabled by default; `--disable-blink-features=FingerprintingClientRectsNoise` turns it off).
- Scaled: `Element.getClientRects()`, `Element.getBoundingClientRect()`, `Range.getClientRects()`, `Range.getBoundingClientRect()`. Internal callers of the geometry are unchanged.
- Limits, stated plainly: the scale is uniform per site, so a page that measures an element of known size can compute and divide out the factor. Not covered: `getComputedStyle()` used sizes, `offset*` / `client*` / `scroll*`, `ResizeObserver`, `IntersectionObserver`, `getBoxQuads()`, CSS layout side channels. This raises the cost of measuring text through client rects; it does not prevent it.

## 4. Dangling-pointer detector in WebView

- Cromite enables dangling `raw_ptr` detection in release builds, in crash mode (`kPartitionAllocDanglingPtr` is enabled by default with `enable_dangling_raw_ptr_checks`; the mode param defaults to `crash`). Upstream release builds do not run this detector. In WebView it runs inside every app that embeds a WebView.
- #3069 cannot be fixed at the pointer level now: its stack is unsymbolized, and the Cromite 153 release's `arm64_symbols.zip` contains only `libchrome.so` (listed via HTTP range request), not `libwebviewchromium.so`.
- Fix: new feature `kPartitionAllocDanglingPtrForceLogOnly` (disabled by default) makes `InstallDanglingRawPtrChecks()` use `DanglingPtrMode::kLogOnly`. `AwFieldTrials::RegisterFeatureOverrides()` enables it. The browser process builds its feature list (including these overrides) before `ReconfigureAfterFeatureListInit()` installs the checks (`content_main_runner_impl.cc` at 153).
- Kept: BackupRefPtr, its slow checks, advanced checks and the unretained-dangling-pointer check (upstream also runs the latter). On Android, `CheckDanglingRawPtrBufferEmpty()` only clears its buffer, so log-only mode does not crash at exit.
- Follow-up: each logged `[DanglingSignature]` with stack traces from our own build is the input for a pointer-level fix.

## 5. `gn gen`

`docs/CROMITE_WEBVIEW_RUNBOOK.md`: the WebView `gn gen` uses `--fail-on-unused-args`, so an argument no longer declared at the target fails `gn gen` instead of being ignored with a warning. GN reports one unused argument per run. Unverified: whether any argument in `cromite.gn_args` is unused in a WebView-only configuration even at 153; if so, the first run shows it.

## Not changed, with reasons

| Item | Reason |
|---|---|
| Android fonts mitigation inactive in WebView | Font pack is registered only by Chrome's component updater; without it the renderer logs "Unable to activate custom fonts" and uses system fonts (no crash). On LineageOS 24 the system font set is the same for every device on that ROM version; it reveals the ROM family/version, a small amount of information. Enabling it would add a font download path and periodic contact with cromite.org from WebView. Accepted as a known limitation |
| #2909 (automotive `uses-feature`) | Upstream, `required="false"`; no stack or log. Needs a logcat from an affected app |
| #2934 (`AudioManagerAndroid`) | Reported in the browser on 148; upstream teardown changed since. In WebView, log-only mode (4) prevents a crash of this class |
| UA-CH full version reduced to `158.0.0.0` | Deliberate Cromite privacy behaviour, not a flaw; kept |
| #64 uses `kIPv6Probing` before #65 defines it | Applies textually and the full series compiles; reordering existing patches is out of scope |
| `com.android.webview` over a ROM-signed provider | Deployment step (signature / ROM allowlist), not code |

## Verification (static)

| Check | Result |
|---|---|
| Each new patch applies with `git am` to the 153 files in post-series state, and the result equals the edited files | pass (4/4) |
| Full replay, in list order, of every series patch touching the 14 affected files (36 patches) on the 153 originals | pass, result identical to the edited files |
| Corrected `Remove-binary-blob-integrations.patch`: manifest hunk applies; `git apply --numstat` totals equal the diffstat (+133 / -2704) | pass |
| APIs used exist at 153 and 158: `NetworkAnonymizationKey::CreateSameSite`, `SchemefulSite(const url::Origin&)`, `SecurityOrigin::GetOriginOrPrecursorOriginIfOpaque/RegistrableDomain/Host/Protocol`, `base::HashInts64`, `base::FastHash(std::string_view)`, `gfx::RectF::Scale(float, float)`, `WTF::Vector::reserve` | pass (read from Gitiles) |
| Inventory regenerated twice, outputs identical; `stage-02-inputs.json` regenerated; blob IDs of the three new paths match the downloaded 153 files (and 158 for `aw_preconnector.cc`) | pass |
| Compilation, tests, runtime | **not run** |

## Testing (on the VDS build, by the user)

1. Preconnect: in a host app call `androidx.webkit.Profile#preconnect("https://example.com")`, then load the page. Expected: no SIGTRAP.
2. Worker noise: in a page, run
   `new Worker(URL.createObjectURL(new Blob(["const c=new OffscreenCanvas(8,8).getContext('2d');c.font='16px sans-serif';postMessage(c.measureText('fingerprint').width)"]))).onmessage=e=>console.log(e.data)`
   and compare with `document.createElement('canvas').getContext('2d')` after setting the same font: the two values should be equal (same site, same factor), non-round, stable while the app runs, and different after an app restart.
3. Client rects: `document.body.getBoundingClientRect().width` should differ slightly from `document.body.clientWidth` (an integer) by a non-integer amount; stable while the app runs.
4. Dangling pointers: no `DanglingPtr` SIGTRAP crashes from WebView; logcat may contain `[DanglingPtr]` reports. Send those for pointer-level fixes.
5. `gn gen` with `--fail-on-unused-args` ends with `Done. Made N targets`.
