# WebView crash analysis (preliminary triage)

Scope: static triage only. Nothing was compiled, run or reproduced. No source fix was made; fixes belong to Stage 04.

Compared sources: Cromite `3724efc6` (patch series), Chromium `153.0.8010.37` and the pinned target `158.0.8127.92` (individual files read from Gitiles). Issue text and comments were read from the GitHub API on 2026-12-03.

## Summary

| Issue | State (2026-12-03) | Subject | Preliminary verdict | Expected to disappear with the version bump? |
|---|---|---|---|---|
| [#3085](https://github.com/uazo/cromite/issues/3085) | open | `Profile.preconnect()` SIGTRAP | Cause confirmed statically (source level) | **No** |
| [#3109](https://github.com/uazo/cromite/issues/3109) | open | Same crash, different app | Consistent with #3085; stack not symbolized | **No** |
| [#3069](https://github.com/uazo/cromite/issues/3069) | open | DanglingPtr on RenderThread | Cause unknown; detector is forced on by Cromite | Unknown |
| [#2909](https://github.com/uazo/cromite/issues/2909) | open | `android.hardware.type.automotive` | Declaration is upstream and `required="false"`; link to crashes unproven | **No** (still in target) |
| [#2934](https://github.com/uazo/cromite/issues/2934) | open | DanglingPtr in `AudioManagerAndroid` | Reported on 148; upstream AAudio teardown differs in 153 and 158; not shown fixed | Possibly already changed in 153 |
| [#2922](https://github.com/uazo/cromite/issues/2922) | closed 2026-09-15 | 148 random crashes | Maintainer fix present in the current series | Only if the patch is rebased intact |

## #3085 / #3109: preconnect CHECK failure

Evidence chain:

1. `android_webview/browser/aw_preconnector.cc`, `AwPreconnector::Preconnect`, builds an empty `net::NetworkAnonymizationKey` ("Network anonymization isn't implemented for WebView"). Present at 153.0.8010.37 (line 106) and at 158.0.8127.92 (line 120).
2. `content/browser/preloading/preconnect/preconnect_manager_impl.cc` has `CHECK(!key.IsEmpty() || !NetworkAnonymizationKey::IsPartitioningEnabled())`. At 153 it is at line 86; at 158 it is at line 86 **and** line 281.
3. `NetworkAnonymizationKey::IsPartitioningEnabled()` (158) returns true if `PartitionByDefault()` was called or `kPartitionConnectionsByNetworkIsolationKey` is enabled.
4. Upstream `net/base/features.cc` declares that feature `FEATURE_DISABLED_BY_DEFAULT` at both versions.
5. Cromite #104 `Enable-network-isolation-features.patch` adds `SET_CROMITE_FEATURE_ENABLED(kPartitionConnectionsByNetworkIsolationKey)` in `cromite_flags/net/base/features_cc/`. The macro (added by #3 `Add-cromite-flags-support.patch`) overrides the compiled-in default, so it applies in every process that links `net`, including WebView.
6. No patch in the series modifies `aw_preconnector.cc` or `preconnect_manager_impl.cc`.
7. The `origin/next-154` branch still contains the same `SET_CROMITE_FEATURE_ENABLED` line.

Conclusion: the reporter's root-cause analysis in #3085 agrees with the source. The bump to 158 does not fix it; a rebased series will keep the crash unless Stage 04 changes it. #3109 shows the same JNI entry (`Java_J_N_ZJO` -> `preconnect`) but its frames inside `libwebviewchromium.so` are not symbolized, so identity is inferred. A second user confirms #3085 on a Pixel 7 with X/Twitter (comment of 2026-11-14). No maintainer has commented on either issue.

Stage 04 directions (not implemented here): either supply a valid non-empty key on the WebView preconnect path, or scope the forced partitioning so WebView's empty-key paths are consistent with it. The second weakens connection isolation inside WebView; the first needs a decision on which top-level site a profile-level preconnect belongs to (a transient key would make preconnected sockets unusable). Other WebView callers that pass an empty key while partitioning is forced on have **not** been enumerated; do that on the target tree.

Needs runtime test: call `androidx.webkit.Profile#preconnect()` in a host app against the built provider.

## #3069: DanglingPtr SIGTRAP on RenderThread

- Reporter: 153.0.8010.37, Pixel 8 Pro, Android 16, LineageOS for microG. `.36 -> works` is the reporter's own comparison; it was not verified here. The backtrace goes through `libhwui` `WebViewFunctor` destruction and `libwebviewchromium_plat_support.so` into unsymbolized `libwebviewchromium.so` offsets.
- A commenter reports a `partition_alloc_support.cc` dangling-`raw_ptr` abort on **stock** WebView in an Android 16 x86_64 emulator (`userdebug` image), thread `Chrome_IOThread`. Thread and stack differ from the reporter's, so it is not established that this is the same bug.
- Cromite #299 `Supporting-Dangling-Ptr-Detection-via-BackupRefPtr.patch` sets `enable_dangling_raw_ptr_checks_default = true` after the upstream default that excludes Android, sets `enable_backup_ref_ptr_slow_checks_default = true`, enables `kPartitionAllocBackupRefPtr` and `kPartitionAllocWithAdvancedChecks`, and makes advanced checks apply to all processes. A latent dangling pointer that upstream release builds tolerate can therefore be fatal in this build.
- History: `c1ab4094` (2026-09-09, "fix upstream bug (#3038)") and `0287d873` (2026-04-15, "fix the memory release order in Android") show earlier fixes of this class in the same patch.

Verdict: the technical specification's "likely an upstream regression, expect the bump to resolve" is **unconfirmed**. Required: symbolize the stack with the matching build's symbols, or reproduce on the target build. Do not disable the detector as a default remedy.

## #2909: automotive hardware feature

- `android_webview/nonembedded/java/AndroidManifest.xml` declares `<uses-feature android:name="android.hardware.type.automotive" android:required="false">` (line 25) at both 153 and 158. It is a feature declaration, not a permission.
- No patch in the series mentions that manifest entry. The only series change to that manifest is #73 `Use-64-bit-WebView-processes.patch`, which removes `use32bitAbi`.
- The reporter (148.0.7778.168, Android 10) says the behaviour reproduces with matching Chromium; the same form also answers that the problem is caused by the adblocker, so the form answers are not reliable. No log or stack is attached.

Verdict: an upstream declaration that survives the bump. That it causes the SimpleX crash is unproven. Stage 04 needs a logcat from a reproducing app before removing anything.

## #2934: AudioManagerAndroid dangling pointer

- Reported on 148.0.7778.168 (browser, Android 11). The maintainer symbolized it to `media::AudioManagerAndroid::ReleaseOutputStream`, called it exposed by Cromite's production dangling-pointer detection, cited issues 40751934 / 506482772 and Gerrit 7829142 (a revert on the M149 branch), and said the fix would be in the next Cromite version.
- `ReleaseOutputStream` itself is textually the same at 153 and 158.
- `media/audio/android/aaudio_stream_wrapper.cc` changed after 148: 153 and 158 add `AAudioDestructionHelper::CloseDeferredStream()` and clear `wrapper_` in `DeferStreamClosure()`, matching upstream commit `79ae7859fd` ("aaudio: Keep callback helper alive past AAudioStream_close()", bug 501331457). Whether this resolves the reported stack was not established, and no commit citing 506482772 was identified.
- No patch in the series other than #326 (extensions) mentions the AAudio/audio-manager identifiers; there is no dedicated Cromite fix for this issue.

Verdict: dependent on runtime testing on the target.

## #2922: 148 crashes under heavy background script load

- The maintainer's comment of 2026-06-03 attributes it to a null dereference in Cromite's blob partitioning (`public_url_manager.cc`).
- Fix commit `c266f670` (2026-06-03) is in history, and #160 `Partition-blobs-by-top-frame-URL.patch` carries the `GetInsecureTopLevelSite()` helper. `4751fc6a` (2026-07-10) is a second fix referencing #2922, in the dangling-pointer patch.
- Both are therefore in the current series. Many users in the thread worked around crashes by disabling the detector, which is a workaround, not a fix.

Verdict: carried by the series; must survive the Stage 03 rebase. Verify both hunks after porting.

## Other reports noted, not triaged

#3060 (geolocation crash) and #3064 (several 153 browser complaints) concern the browser UI and are outside the System WebView deliverable unless a shared code path is later shown.

## Priorities for Stage 04

1. #3085 / #3109: fix on the rebased tree (certain to persist).
2. #3069: reproduce or symbolize on the target before patching.
3. #2909: collect a stack trace first.
4. #2934: runtime check of audio teardown.
5. #2922: regression check of the ported hunks.
