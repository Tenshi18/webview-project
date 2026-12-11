# Stage 03 results: port of the Cromite series to 158 (WebView first)

Date: 2026-12-05. Series: Cromite `webview158` at `c6c71e9f` (331 patches, written for `153.0.8010.37`). Target: Chromium `158.0.8127.92` (`aa805765`). Nothing was compiled; no Chromium checkout, `gclient`, GN or Ninja was used. Disk: `workspace/` = 625 MB.

Scope (decided 2026-12-04): **WebView first**. Code that System WebView compiles (base, net, content, Blink, V8, services, media, gpu, ui, the components WebView links, `android_webview`) and every build file (`.gn`, `.gni`, json5, mojom, `DEPS`) were ported properly. Conflicts in browser-only code (`chrome/` Java, XML and C++, `components/browser_ui`) kept the 158 side, and every dropped hunk was logged for a later browser pass. **The browser (`chrome_public_apk`) is not expected to build at 158 until that pass**; System WebView is.

## Outcome

| | Patches |
|---|---|
| Applied clean | 158 |
| Auto-merged (3-way) | 32 |
| Conflicts resolved by hand | 99 |
| Every conflict browser-only, deferred automatically | 42 |
| **Total** | **331** |
| Exported to `cromite/build/patches` | **329** (279 rewritten, 50 byte-identical) |
| Removed from `cromite_patches_list.txt` (empty at 158) | 2 |

Removed because every hunk was browser-only and deferred, so the patch is empty, and the build's `git am` rejects an empty patch: `Disable-requests-for-single-word-Omnibar-searches.patch` (#83) and `Disable-Device-Attributes-API.patch` (#294). Their `.patch` files are left unchanged for the browser pass.

Deferred for the browser pass: **477 hunks** from 84 patches in 226 files, in `reports/stage-03-deferred.jsonl` (one JSON line per hunk: patch order, subject, file, reason, and the base, patch and 158 texts). All are under `chrome/`, `components/browser_ui/`, plus two that WebView does not ship: a `chrome://policy` page script and a DevTools frontend setting. No build file was deferred.

My pre-port patches at 158: #311 (preconnect crash) auto-merged; #312 (per-site noise) had one include conflict; #313 (ClientRects noise) and #314 (dangling raw_ptr log-only) applied clean.

## Verification done

- The 329 exported files, applied with plain `git am` in list order onto the 158 base (as `apply-cromite-patches.sh` does), give a tree **identical** to the ported branch.
- No conflict markers remain anywhere in the tree.
- Export format: running the same exporter on the 153 replay reproduces 330 of the 331 original patch files byte for byte. The one difference is the export of my pre-port edit to `Remove-binary-blob-integrations.patch` (same change, different hunk split; the committed file applies cleanly at 153).

**Not verified:** anything that needs the full 158 tree. Only the files the series touches (plus 2 added at Stage 03) were present, so code that 158 moved or renamed in other files shows up only at `gn gen` and compile time.

## WebView-relevant deviations from a literal port

These choices are in the exported patches. Check this list first if something misbehaves.

- #15 Remove-binary-blob-integrations: 158 merged autorolled/BUILD.gn into third_party/android_deps/BUILD.gn and moved the hand-written groups to the new overrides.gni (added to the base as target-base). Removed the same 46 GMS/Firebase/ML Kit/Play prebuilts plus two new at 158 (com_google_android_play_app_update_java, com_google_mlkit_genai_schema_java). playcore_java, playcore_app_update_java and mlkit_java kept as empty groups so references in untouched BUILD files still resolve. Other untouched BUILD files may still reference removed prebuilts: check `gn gen` output.
- #94 Revert-removal-of-execution-context-address-space: reduced to ExecutionContext::AddressSpace()/SetAddressSpace() backed by PolicyContainer (null-safe) plus PolicyContainer Get/SetIPAddressSpace. The worker/worklet re-plumbing was dropped: 158 rewrote it, and the browser delivers ip_address_space in every worker's PolicyContainer. Needed by #95 Block-gateway-attacks-via-websockets. Runtime check: a public page must not open ws:// to a private/local address in WebView.
- #103 disable-WebView-variations-support: 158 moved WebView startup into android_webview/java/.../StartupTasks.java (added to target-base). Removed VariationsSeedLoader.startInit() from WebViewChromiumFactoryProvider and VariationsSeedLoader.finishInit() from StartupTasks (finishInit would otherwise call startInit itself). Unused imports removed.
- #104 Enable-network-isolation-features: 158 already returns std::optional from HttpCache::GenerateCacheKey, so the GenerateCacheKey2 rename was dropped; cross-site main-frame navigations return std::nullopt (not cached), as Cromite intends. kPartitionConnectionsByNetworkIsolationKey forcing (cromite_flags) unchanged; the preconnect fix (#311) depends on it.
- #112 User-agent-customization: 158 added its own ua_override_option parameter to NavigationControllerAndroid::LoadUrl and sets params.override_user_agent from it, so Cromite's duplicate user_agent_override_option parameter (C++ and Java) was dropped; the rest of the patch is kept.
- #118 Logcat-crash-reports-UI: 158 folded static_library("ui") into //chrome/browser:browser; the //third_party/zlib/google:zip dep was added to source_set("browser") instead.
- #121 Client-hints-overrides: also hid the new 158 support-library feature USER_AGENT_METADATA_FORM_FACTORS (extension of USER_AGENT_METADATA, which Cromite hides).
- #122 Allow-building-without-enable_reporting: 158 moved report sending into DeclarativePerformanceObserver::QueueAndSendReport(); its body is guarded by ENABLE_REPORTING (QueueReport is [EnableIf=enable_reporting]); added net/net_buildflags.h include. services/network/public/mojom/BUILD.gn: 158 hoisted the enable_reporting feature to the target level; kept as 158 (no effect with enable_reporting=false).
- #128 Disable-conversion-measurement-api: 158 removed fenced-frame reporting from RenderFrameHostImpl, so the 'IsFencedFrameReportingFromRendererAllowed returns false' hunk was dropped (WebView disables kFencedFrames in AwFieldTrials). AdInterestGroupAPI has no status at 158 (off by default).
- #137 Disable-all-predictors-code: WebNN/on-device-model services not launched in content/utility/services.cc (RunOnDeviceModel definition was removed by the patch; 158 made its registration unconditional, so the registration was removed too); GpuServiceImpl::CreateWebNNContextProviderIfNeeded() empty; autofill ML field classification sources (incl. new encoder_dictionary) and tflite deps stay commented out; checked that all ML symbol uses in autofill_manager.cc are inside #if false.
- #140 Disable-UA-full-version: 158 refactored NavigatorUAData (AppendBrandVersions helper); GetReducedVersionNumber added to the anonymous namespace, SetFullVersionList builds reduced entries itself, SetUAFullVersion stores the reduced version.
- #148 Move-navigation-bar-to-bottom: 158 moved offset-tag computation into BrowserControlsOffsetManager::GetOffsetTagValues(); its call in LayerTreeHostImpl is disabled on Android (#if ... && false) as the patch did for the inline code. No effect in WebView (no browser controls).
- #160 Partition-blobs-by-top-frame-URL: 158 moved blob URL generation to the browser (Register(blob, security_origin_serializes_as_null) => (url)). Ported as Register(blob, security_origin_serializes_as_null, unsafe_agent_cluster_id, unsafe_top_level_site) => (url) across mojom, BlobURLStoreImpl and PublicURLManager. The #2922 null check in GetInsecureTopLevelSite() is intact. Verify after porting: blob URLs must not resolve across top-level sites.
- #178 Partitioning-all-cookies-by-top-frame-domain: 158 moved the CORS origin-header decision into CorsURLLoader::ShouldIncludeOriginHeader(); the storage-access branch is disabled there ((false) &&). Insecure-partitioned-cookie failure removed (158 variable names). Top-level storage access grant already gone from CookieSettingsBase at 158.
- #182 Add-setting-to-clear-data-on-exit: restored clear_browsing_data_tab_javagen (158 removed it; the Cromite header and its srcjar dep still need it); added the new 158 BrowsingDataType::SKILLS to the AT_START switch (no default, -Wswitch).
- #188 Partition-HSTS-cache-by-NAK: HSTS (STS) state stays partitioned by NAK. 158 moved public-key pinning into KeyPinningState (static list; dynamic pins only in Cronet), which holds no per-site state in WebView, so PKP partitioning was dropped: CheckPublicKeyPins keeps the patch's NAK parameter (callers in quic/ssl/spdy/network_context pass it) and ignores it; HasPublicKeyPins/GetPKPState keep 158 signatures.
- #195 Remove-detection-of-captive-portals: an extra commented-out `//chrome/browser/captive_portal` dep in `core_unit_tests` from the port was restored.
- #198 Multi-Screen-Window-Placement-API-fix: 158 removed RenderFrameHostImpl::GetCachedPermissionStatuses (initial map built elsewhere, outside the series' files), so WINDOW_MANAGEMENT is not in the initial map; Screen starts with the permission not granted (isExtended false) and is updated by the permission observer. Privacy-safe default; check that granting the permission still makes isExtended true.
- #222 Cromite-Branding: fenced-frames CHECK dropped (158 now forces the runtime feature off when kFencedFrames is disabled); the kConversionMeasurement CHECK kept.
- #232 Partition-MediaDeviceId-by-default: kMediaDeviceIdPartitioning removed upstream at 158 (partitioning unconditional), forcing line dropped.
- #238 Disable-Service-and-Shared-workers-on-3P-iframe: 158 switched to CookieSettingsBase::IsAnyStorageAccessAllowed(), which allows partitioned third-party storage by default. To keep Cromite's behavior: AllowWorkerStorageAccess uses IsFullCookieAccessAllowed; AllowServiceWorker/AllowSharedWorker refuse third-party (non same-origin top frame) contexts without full cookie access.
- #247 Enables-deactivation-of-the-js-debugger-statement: V8 158 removed kTemplatesWithMismatchedArguments and FATALs on argument-count mismatch in release builds. The suppressed-debugger message is now created with the_hole_value() (no argument) instead of null_value(), otherwise the renderer would crash. DevTools sdk-meta.ts deleted upstream; setting logged for the browser pass.
- #262 Enable-Global-Privacy-Control: 158 ships GPC upstream (renderer_preferences.is_global_privacy_control_setting_enabled + IsGlobalPrivacyControlFeatureAndSettingEnabled). Cromite's enable_gpc pref plumbing kept; Sec-GPC is sent if enable_gpc OR the upstream feature+setting is on. The duplicate GlobalPrivacyControl json5 entry was merged into 158's (public: true, needed by WebRuntimeFeatures::EnableGlobalPrivacyControl in web_view_impl.cc). Browser pass: consider mapping Cromite's pref to the upstream setting instead.
- #291 Android-Pixel-Perfect-Mode: ported onto 158's changed signatures (VisualViewport::SetSize(size, suppress), ViewAndroid ScopedChildrenIter, EventForwarder skip_dip_scale, SelectionPopupController call reformatted). WebView-relevant; verify page layout and selection menus with the flag on and off.
- #295 Add-setting-to-enable-Credman-for-passkeys: 158 introduced AuthenticatorImpl.hasCredentialBackend() (with a WebView-specific Credential Manager path). Its body is now CredManSupportProvider.getCredManSupport() != DISABLED, so passkeys need Cromite's WebAuthenticationAndroidPasskey setting for every embedder, as at 153; UVPAA capability reported as true as the patch did.
- #299 Supporting-Dangling-Ptr-Detection-via-BackupRefPtr: 158 removed the Android kNonRenderer exception (BRP now in all processes on Android); kept 158 (stronger). Cromite's IS_DESKTOP_ANDROID_CROMITE redirect of that exception is no longer needed. Dangling-ptr detection then also runs in WebView renderers, where #314 makes it log-only.
- #305 Disable-AppRating: app_rating/BUILD.gn gets assert(false), so ANY BUILD file referencing //chrome/browser/ui/android/app_rating fails gn gen. Only the two chrome/android/BUILD.gn references are in the port tree (commented out). gn gen on the VDS must confirm no other 158 BUILD file references it.
- #325 eyeo chrome_integration: 158 dropped group("browser_public_dependencies") and static_library("ui"); //components/adblock/content:browser added to source_set("browser"), the adblock android java_bindings/jni_headers to source_set("core") android deps.
- #330 extensions: components/ntp_tiles/pref_names.h hunk (IS_DESKTOP_ANDROID -> _FALSE around the NTP tile prefs) dropped: 158 moved those prefs to a file outside the sparse tree (crbug.com/525465032). Browser pass: find the moved block and apply the _FALSE rename.
- #330 extensions: the patch renames is_desktop_android / IS_DESKTOP_ANDROID / enable_desktop_android_extensions / ENABLE_DESKTOP_ANDROID_EXTENSIONS / BuildConfig.IS_DESKTOP_ANDROID to *_cromite (on for Cromite Android) and *_false. 158 added many new users outside the sparse tree, so the upstream names are kept defined as constant false (chrome_build.gni, extensions/buildflags.gni, build/BUILD.gn android_buildflags, extensions/buildflags/BUILD.gn, BuildConfig.template): unported upstream code behaves as stock phone Chromium instead of breaking gn gen. Browser pass: review the 158 users and switch extension-related ones to _cromite. Patch hunks with a 158 counterpart were applied (discards, dev_ui, windowing, extensions deps, management webui, chrome_paks discards). WebView-compiled renames applied: DeviceInfo.java, user_agent_utils.cc (2), runtime_features.cc, audio_manager_android.cc, service_worker_context_core.h, skia/features.gni; gpu_finch_features.cc hunk dropped (158 removed the desktop check); signin kEnableActivitylessSigninAllEntryPoint kept SET_CROMITE_FEATURE_DISABLED.
- #123 Experimental-user-scripts-support: DynamicParams.allow_userscript added after allowed_domains_for_apps (158 appended request_integrity_headers); first deferred, then ported (fixup) because components/user_scripts uses it.
- #330 PartitionAlloc: its buildflags also keep `IS_DESKTOP_ANDROID=false` next to the `_CROMITE`/`_FALSE` variants.

## What to watch on the VDS

`gn gen` (run with `--fail-on-unused-args`):
1. **References to removed targets.** #15 removed 48 GMS/ML Kit/Play prebuilts; #305 makes `//chrome/browser/ui/android/app_rating` `assert(false)`. A 158 BUILD file outside the sparse tree that still references one fails `gn gen` with its path. Fix: comment out that dep (as the patch does) in the patch that owns the target.
2. **Unused args** in `cromite.gn_args`: GN names one per run.
3. Desktop-Android flags: the upstream names are kept as constant `false` (see #330), so they should not break `gn gen`.

Compile:
4. **Moved or renamed upstream code** outside the series' files (the usual cause at this point). Paste the error and the file; it goes into the patch that touches that code.

Runtime, on the phone (the ones the port changed):
5. Preconnect crash fixed (app with Google Mobile Ads); dangling-pointer reports logged, not crashing (#314, now also in renderers per #299).
6. Fingerprinting: canvas, `measureText` (also in workers), ClientRects, audio randomized per site, stable within a site.
7. #94/#95: a public page must not open `ws://` to a private or local address.
8. #160: blob URLs must not resolve across top-level sites.
9. #238: third-party iframes cannot register service or shared workers.
10. #198: granting window management makes `screen.isExtended` true.
11. #291 Pixel Perfect Mode: layout and selection menus with the flag on and off.
12. #295: passkeys need Cromite's Credential Manager setting.

## Files

Parent repository (new, untracked):
- `scripts/stage03-advance.sh`, `stage03-defer.py`, `stage03-logdel.py`, `stage03-add-base-file.sh`: the porting loop and the deferral log.
- `scripts/stage03-export.py`: exports the port in Cromite's `tools/export-single-patch.sh` format (keeps the original binary encoding when the blob is unchanged).
- `reports/stage-03-results.md` (this file), `reports/stage-03-deferred.jsonl`.

Cromite submodule (`webview158`, uncommitted):
- `build/patches/*.patch`: 279 rewritten for 158.
- `build/cromite_patches_list.txt`: two entries removed.
- `build/RELEASE`: `158.0.8127.92`.

The parent's recorded submodule commit is unchanged.

## Deferred hunks per patch

| # | Patch | Hunks | Files |
|---|---|---|---|
| 7 | Restore chrome password store | 6 | 4 |
| 17 | Remove voice recognition integration | 11 | 10 |
| 18 | Do not compile QR code sharing | 4 | 3 |
| 19 | Add support for ISupportHelpAndFeedback | 1 | 1 |
| 24 | Always use new tab page for default home page | 1 | 1 |
| 31 | Disable references to fonts.googleapis.com | 1 | 1 |
| 36 | ungoogled-chromium: Disable translate integration | 3 | 3 |
| 39 | ungoogled-chromium: no special hosts/domains | 14 | 11 |
| 46 | Add exit menu item | 1 | 1 |
| 47 | Remove help menu item | 4 | 4 |
| 53 | Add bookmark import/export actions | 4 | 4 |
| 55 | Add an always-incognito mode | 34 | 17 |
| 58 | Add a proxy configuration page | 1 | 1 |
| 59 | Add custom tab intents privacy option | 5 | 5 |
| 60 | Disable privacy sandbox | 3 | 3 |
| 61 | History number of days privacy setting | 5 | 2 |
| 69 | Enable native Android autofill | 4 | 4 |
| 71 | Disable various metrics | 2 | 1 |
| 77 | Restore Search Ready Omnibox flag | 2 | 2 |
| 79 | Bromite subresource adblocker | 2 | 2 |
| 80 | Bromite auto updater | 5 | 4 |
| 83 | Disable requests for single-word Omnibar searches | 2 | 1 |
| 85 | DoH improvements | 1 | 1 |
| 93 | Add menu item to view source | 1 | 1 |
| 97 | Remove blocklisted URLs upon bookmark creation | 1 | 1 |
| 100 | Restore Simplified NTP launch | 5 | 4 |
| 101 | Add option to use home page as NTP | 4 | 3 |
| 108 | Add menu item to bookmark all tabs | 1 | 1 |
| 109 | Re-introduce modal dialog flag to close all tabs | 1 | 1 |
| 110 | Add option to force tablet UI | 5 | 5 |
| 112 | User agent customization | 5 | 4 |
| 113 | Add AllowUserCertificates flag | 1 | 1 |
| 123 | Experimental user scripts support | 7 | 5 |
| 136 | Disable safety check | 6 | 4 |
| 137 | Disable all predictors code | 24 | 16 |
| 141 | Dictionary suggestions for the Omnibox | 3 | 2 |
| 143 | Restore LastTabStandingTracker | 1 | 1 |
| 144 | Add lifetime options for permissions | 2 | 2 |
| 148 | Move navigation bar to bottom | 32 | 21 |
| 149 | Welcome screen | 3 | 2 |
| 162 | Remove HTTP referrals in cross origin navigation | 4 | 3 |
| 164 | Restore adaptive-button-in-top-toolbar-customization | 1 | 1 |
| 176 | Add browser policy | 4 | 3 |
| 177 | Always open browser controls in new tab | 1 | 1 |
| 178 | Partitioning all cookies by top frame domain | 1 | 1 |
| 182 | Add setting to clear data on exit | 18 | 8 |
| 191 | Add setting to invert tap and long tap | 7 | 2 |
| 192 | Remove ChromiumNetworkAdapter | 1 | 1 |
| 194 | Disable devtools remote and custom protocols | 1 | 1 |
| 195 | Remove detection of captive portals | 1 | 1 |
| 202 | Disable GSA by default | 3 | 2 |
| 206 | Content settings infrastructure | 7 | 5 |
| 212 | Show site settings for cookies, javascript and ads | 2 | 1 |
| 222 | Cromite Branding | 4 | 3 |
| 226 | Allow DocumentPiP if PopupsAndRedirects are active | 1 | 1 |
| 228 | Add option to disable snapshots | 3 | 3 |
| 239 | Disable Real Box | 2 | 2 |
| 240 | Always allow inspect fallback | 1 | 1 |
| 242 | Use list mode for tab switcher | 10 | 8 |
| 243 | Chrome web store protection | 1 | 1 |
| 244 | Enables keyword-based site search on Android devices | 1 | 1 |
| 246 | Customize selection popup | 5 | 4 |
| 247 | Enables deactivation of the js debugger statement | 1 | 1 |
| 252 | Show NTP at startup | 3 | 3 |
| 262 | Enable Global Privacy Control | 5 | 5 |
| 273 | Use browser navigation handler | 2 | 2 |
| 274 | Cromite Branding: improve settings ui | 1 | 1 |
| 282 | Disable Android Tab Declutter | 2 | 2 |
| 290 | Add cromite test support | 2 | 2 |
| 291 | Android Pixel Perfect Mode | 1 | 1 |
| 293 | Set the screen frame rate to 60 Hz | 1 | 1 |
| 294 | Disable Device Attributes API | 2 | 1 |
| 299 | Supporting Dangling Ptr Detection via BackupRefPtr | 1 | 1 |
| 300 | Disable device bound session | 2 | 1 |
| 304 | Disable integration with Gemini | 13 | 8 |
| 305 | Disable AppRating | 1 | 1 |
| 306 | Enable Android DevTools Frontend | 5 | 4 |
| 309 | Protect keyboard geometry on Android | 2 | 2 |
| 317 | Temp guard FileSystemAccessPersistentPermissions | 1 | 1 |
| 325 | eyeo Browser Ad filtering Solution: Chrome Integration Module | 2 | 2 |
| 327 | eyeo Browser Ad filtering Solution: Android Settings UI Module | 1 | 1 |
| 329 | Eyeo Adblock for Cromite | 3 | 2 |
| 330 | Experimental support for extensions on Android | 60 | 32 |
| 331 | Enable extensions in incognito | 69 | 15 |

## Fixes found by `gn gen` on the VDS (2026-12-06)

Folded into the owning patches after the first `gn gen` runs on the real 158 tree:

| Patch | Fix |
|---|---|
| Content-settings-infrastructure, Site-setting-for-images, JIT-site-settings, Add-autoplay-site-setting | 158 removed `allow_missing_resources` (the unlisted-file check is now unconditional): option dropped, the 15 added drawables listed in `sources` |
| Experimental-support-for-extensions-on-Android | `chrome/test` desktop-only browser_tests block back on upstream `is_desktop_android` (pulls `ai_overlay_dialog`, which asserts it) |
| Experimental-support-for-extensions-on-Android | new 158 `cr_components/cr_lottie` assert renamed to `is_desktop_android_cromite`, like the other cr_components |
| Experimental-support-for-extensions-on-Android | `chrome/browser/resources`: new TTC webui split out of the cromite-desktop block, kept on upstream `is_desktop_android` (asserts `enable_ttc_webui`) |
| Experimental-user-scripts-support | 158 removed mojom `disable_variants`: dropped |
| Remove-binary-blob-integrations | new 158 `components/fcm/android`: Firebase / Play Services task deps removed (`google_play_services_package` is empty in Cromite) |
| ungoogled-chromium-no-special-hosts-domains | `domain_reliability:unit_tests` no longer depends on the disabled `bake_in_configs`; `//chrome/browser/google` (disabled target) commented out of the merged `chrome/browser` deps |
| Experimental-support-for-extensions-on-Android | `chrome/test` extensions android_browsertests block back on upstream `enable_desktop_android_extensions`; `customize_chrome_base` depends on `customize_chrome_ui` only with `enable_webui_ntp` |
| Remove-binary-blob-integrations | `chrome/android/junit`: Play Services tasks dep removed |
| Restore-chrome-password-store | restored `password_entry_edit/android` no longer depends on `//chrome/browser/ui` (folded into `//chrome/browser` in 158) |

`tools/images/cromite-build/pre-start.sh`: clang re-fetched without the removed `--no-clear` option (the chr-source objdump step wipes `llvm-build`, which dropped the Android compiler-rt runtimes).

Browser pass: `components/fcm/android` Java still imports Firebase; `chrome_public_apk` needs a stub or removal of `fcm_java` users (`chrome/android/BUILD.gn`, `chrome/android/junit/BUILD.gn`, `components/BUILD.gn`). Not compiled by System WebView.

## Fixes found by the ninja build on the VDS (2026-12-06 to 12-08)

`system_webview_apk` and `system_webview_shell_apk` built (arm64, signed with the release keystore), both as
`org.cromite.webview` and, by editing `args.gn` in the container, as `com.google.android.webview`. Folded into
the owning patches:

| Patch | Fix |
|---|---|
| Disable-GSA-by-default, Disable-all-predictors-code, Disable-conversion-measurement-api, Partitioning-all-cookies-by-top-frame-domain, Restore-adaptive-button-in-top-toolbar-customization | `cromite_flags` overrides of features removed in 158 commented out: `kExperimentsForAgsa`, `kPreloadingHeuristicsMLModel`, `kFledge`, `kShowRelatedWebsiteSetsPermissionGrants`, `kThirdPartyPartitionedStorageAllowedByDefault`, `kAdaptiveButtonInTopToolbarCustomizationV2` (all 243 `.inc` files scanned) |
| Disable-all-predictors-code | `kOptimizationGuideOnDeviceModel` override in `optimization_guide_features.cc` commented out (removed upstream; the 69 in-source overrides scanned) |
| Experimental-support-for-extensions-on-Android | new 158 callers of the renamed `device_info::is_desktop()` (41 C++ files) and `DeviceInfo.isDesktop()` (61 Java files) point at `is_desktop_false()` / `isDesktopFalse()`, the 153 convention |
| ungoogled-chromium-no-special-hosts-domains | `monitor.cc` no longer includes the generated `baked_in_configs.h` (the generator is excluded; 158 turned its output from `.cc` into `.h`) |
| add-browser-policy | `kSafeBrowsingExtendedReportingEnabled` (removed M145) and Windows-only `kExtensionManifestV2Availability` (expired after M138) commented out; all 27 used policy keys checked against 158 `policies.yaml` |
| Restore-chrome-password-store | new Android+iOS `UserActionableError::kDeviceManagementError` handled on Android like on iOS (not actionable) |
| Remove-ChromiumNetworkAdapter | `usePqOnly` declaration restored in `VariationsSeedFetcher.downloadContent` (used by new 158 code; the fetch itself stays disabled) |

Behaviour change: with `kThirdPartyPartitionedStorageAllowedByDefault` gone, partitioned third-party storage
follows upstream storage partitioning (keyed by top-level site) instead of being blocked with third-party
cookies as in 153.
