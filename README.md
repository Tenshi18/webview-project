# webview project

[![Total Downloads](https://img.shields.io/github/downloads/Tenshi18/webview-project/total)](https://github.com/Tenshi18/webview-project/releases)
[![GitHub Repo Stars](https://img.shields.io/github/stars/Tenshi18/webview-project)](https://github.com/Tenshi18/webview-project/stargazers)

Builds an Android System WebView from [Cromite](https://github.com/uazo/cromite) on Chromium 158.0.8127.92 (arm64). Upstream Cromite ships a 153 patch series. This project ports that series to 158 and adds fixes for WebView crashes found in the field.

The WebView builds as `org.cromite.webview`. It installs next to the ROM's own WebView and is
selected on the device with the [AnyWebView](https://github.com/neoblackxt/AnyWebView) LSPosed module.

> **Status:** the System WebView builds at 158 and is in daily use with no crashes so far.
> ClientRects noise is confirmed working on-device. The Cromite **browser** (`chrome_public_apk`)
> is **not** expected to build at 158 yet. See [Scope](#scope-webview-first).

## Repository layout

There are two independent Git repositories:

- `./` (`webview-project` is for orchestration: Ansible, helper scripts, reports
- `cromite/` is a git submodule: [Tenshi18/cromite](https://github.com/Tenshi18/cromite), branch `webview158`. Holds the ported patch series and the build infrastructure

```
ansible/    VPS provisioning playbook + example inventory
scripts/    Patch inventory, source fetching, and the Stage 02/03 porting tools
reports/    Audit, port and build reports (Markdown, CSV, JSON)
cromite/    Submodule: build/patches, build/cromite_patches_list.txt, build/cromite.gn_args
```

Clone with the submodule:

```sh
git clone --recurse-submodules https://github.com/Tenshi18/webview-project.git
# or, in an existing clone:
git submodule update --init
```

## Versions

- Original series (Cromite) 153.0.8010.37 (commit `3724efc6`)
- **Target Chromium** **158.0.8127.92**, WebView Stable, arm64 (commit `aa805765` )
- Reference: Cromite 148.0.7778.168 (commit `cdf415cc`)

Full pins, including DEPS revisions: [`reports/source-versions.json`](reports/source-versions.json).

## Scope: WebView first

- **Ported properly:** everything System WebView compiles (base, net, content, Blink, V8, services, media, gpu, ui, the components WebView links, `android_webview`) and every build file (`.gn`, `.gni`, json5, mojom, `DEPS`).
- **Deferred:** conflicts in browser-only code (`chrome/` Java/XML/C++, `components/browser_ui`) kept the 158 side. Each dropped hunk is logged in
  [`reports/stage-03-deferred.jsonl`](reports/stage-03-deferred.jsonl) (477 hunks from 84 patches) for a later browser pass.

## Port summary

| | Patches |
|---|---|
| Applied clean | 158 |
| Auto-merged (3-way) | 32 |
| Resolved by hand | 99 |
| Browser-only conflicts, deferred | 42 |
| **Total** | **331** |

329 patches are exported to `cromite/build/patches`. Two became empty at 158 and are removed from the list.

Changes added on top of the series:

- **Preconnect crash fix** (uazo/cromite #3085, #3109). Apps that call `Profile#preconnect()`,
  for example through the Google Mobile Ads SDK, no longer crash the WebView.
- **ClientRects noise.** `Element` and `Range` `getClientRects()` / `getBoundingClientRect()`
  are scaled by a factor per site (runtime feature `FingerprintingClientRectsNoise`, on by default).
- **Per-site noise** for the existing fingerprinting mitigations.
- **The dangling-pointer detector only logs** in WebView instead of crashing the host app.

Details: [`reports/pre-port-fixes.md`](reports/pre-port-fixes.md). Behaviour that differs from a literal port is listed under *WebView-relevant deviations* in [`reports/stage-03-results.md`](reports/stage-03-results.md). Check that list first if something misbehaves.

## Stages and reports

| Stage | What | Report |
|---|---|---|
| 01 | Audit of the repo, sources and patch series; crash triage | [`stage-01-summary.md`](reports/stage-01-summary.md), [`webview-crash-analysis.md`](reports/webview-crash-analysis.md), [`pre-port-fixes.md`](reports/pre-port-fixes.md) |
| 02 | Replay the series at 153, trial-port it to 158 | [`stage-02-plan.md`](reports/stage-02-plan.md), [`stage-02-results.md`](reports/stage-02-results.md) |
| 03 | Full port, export, then `gn gen` / ninja fixes on the build server | [`stage-03-results.md`](reports/stage-03-results.md) |

## Building

The build runs on a remote x86_64 server with Ubuntu 22.04, at least 300 GB of disk for Docker data, and 16 GB of RAM plus 48 GB of swap (32–64 GB of RAM is more comfortable). It takes several hours. Each command below runs in the shell shown before it.

### 1. Provision the server (from your workstation)

```sh
cp ansible/inventory.ini.example ansible/inventory.ini   # set ansible_host and ansible_user
ansible-playbook -i ansible/inventory.ini ansible/cromite-webview-vps.yml -e docker_data_root=/mnt/data/docker  # a path on the big disk; omit for /var/lib/docker
```

The playbook installs Docker, git, swap and a `cromite` build user. SSH in as that user for
the next steps.

### 2. Get the fork

```sh
git clone -b webview158 https://github.com/Tenshi18/cromite.git ~/cromite
cd ~/cromite
export CHR_VERSION=$(cat build/RELEASE)    # 158.0.8127.92
export CROMITE_SHA=$(git rev-parse HEAD)   # this commit must be pushed: the image fetches it from GitHub
export CROMITE_REPO=https://github.com/Tenshi18/cromite
export DOCKER_BUILDKIT=1
```

### 3. Build the Docker images

Run these in `tmux`. The `chromium` image downloads tens of GB. If it fails partway, run it again and it resumes.

```sh
docker build -t uazo/build-deps:$CHR_VERSION --build-arg VERSION=$CHR_VERSION ~/cromite/tools/images/build-deps/
docker build -t uazo/chromium:$CHR_VERSION --build-arg VERSION=$CHR_VERSION ~/cromite/tools/images/chr-source/
docker build -t uazo/cromite:$CHR_VERSION-$CROMITE_SHA --build-arg VERSION=$CHR_VERSION --build-arg CROMITE_SHA=$CROMITE_SHA --build-arg CROMITE_REPO=$CROMITE_REPO ~/cromite/tools/images/cromite-source/    # applies the patch series
docker build -t uazo/cromite-build:$CHR_VERSION-$CROMITE_SHA --build-arg VERSION=$CHR_VERSION --build-arg CROMITE_SHA=$CROMITE_SHA ~/cromite/tools/images/cromite-build/
```

### 4. Build the WebView

```sh
docker run -it --name webview uazo/cromite-build:$CHR_VERSION-$CROMITE_SHA bash
```

Inside the container:

```sh
export HOME=/home/lg/working_dir
export PATH=$HOME/chromium/src/third_party/llvm-build/Release+Asserts/bin:$HOME/chromium/src/third_party/jdk/current/bin:$HOME/depot_tools:/usr/local/go/bin:$HOME/mtool/bin:$PATH
cd $HOME/chromium/src

# Signing key. The alias must be `cromite`
read -rsp "Keystore password: " PASS; echo
keytool -genkey -keystore $HOME/cromite.keystore -alias cromite -keyalg RSA -keysize 4096 -validity 20000 -storepass "$PASS" -keypass "$PASS" -dname "CN=webview"
export USE_KEYSTORE=true KEYSTORE_PASSWORD="$PASS"

gn gen --fail-on-unused-args --args="target_os=\"android\" target_cpu=\"arm64\" $(cat ~/cromite/build/cromite.gn_args) enable_trybot_verification=false" out/arm64_webview
python3 $HOME/depot_tools/siso.py ninja -C out/arm64_webview system_webview_apk --offline
```

If `gn gen` or the build fails while fetching an arm64 PGO profile, add `chrome_pgo_phase=0` to the args.

Copy out the APK and the keystore, from the host:

```sh
docker cp webview:/home/lg/working_dir/chromium/src/out/arm64_webview/apks/SystemWebView.apk .
docker cp webview:/home/lg/working_dir/cromite.keystore ~/cromite.keystore   # keep this safe
```

### Rebuilding after a patch change

Run `git -C ~/cromite pull` and export `CROMITE_SHA` again. Then rebuild the `cromite-source` and `cromite-build` images and repeat step 4. The `build-deps` and `chromium` images are reused as long as `build/RELEASE` is unchanged.

## Installation

1. Install LSPosed implementation (e.g. [Vector](https://github.com/JingMatrix/Vector)) and [AnyWebView](https://github.com/neoblackxt/AnyWebView). Enable AnyWebView with the *Android Framework* scope.
2. Install the APK for every user on the device: `pm install -r --user <id> SystemWebView.apk`. Run `pm list users` to get the ids.
3. Reboot, then pick it in *Developer options → WebView implementation*.

Updates install the same way, as long as they're signed with the same keystore.

### Package name

- **Default:** `org.cromite.webview`, set in `cromite.gn_args`.
- **Alternative:** Set `system_webview_package_name` in `out/arm64_webview/args.gn` before building.
- **Not used:** `com.android.webview`. On most ROMs the platform-signed WebView owns this name, so replacing it needs a matching signature.

## Helper scripts

| Script | Purpose |
|---|---|
| `inventory-patches.py` | Inventory and integrity-check the patch series; writes the `reports/` manifests |
| `fetch-stage02-sources.py` | Download only the upstream files the series touches (by blob ID) |
| `stage02-trial-port.py` | Replay at 153 and trial-port to 158 |
| `stage03-advance.sh` | Apply re-exported patches with `git am -3`, stopping at conflicts |
| `stage03-defer.py`, `stage03-logdel.py` | Defer browser-only hunks to the deferral log |
| `stage03-add-base-file.sh` | Add 158-only upstream files to the port base |
| `stage03-export.py` | Export the port in Cromite's patch format |

The porting scripts work on a sparse tree that contains only the files the series touches, not a full Chromium checkout. Scratch work goes to `workspace/`, which is git-ignored.

## Roadmap

- [ ] **Releases.** Publish signed APKs on GitHub Releases, so you don't have to build it yourself.
- [ ] **CI.** GitHub-hosted runners can't build Chromium: the disk is too small and jobs time out after 6 hours. The plan is a workflow that creates a build server with the Ansible playbook, runs the build, uploads the APK and destroys the server. Cromite's own `build-images.yaml` and `build_cromite.yaml` workflows are a starting point.
- [ ] **Following WebView Stable.** Port the series to each new stable Chromium milestone (159 next).
- [ ] **Fingerprinting gaps.** `measureText` noise is not applied in workers yet ([`reports/task-validation.md`](reports/task-validation.md)).
- [ ] **Browser pass.** Re-apply the 477 deferred browser-only hunks ([`reports/stage-03-deferred.jsonl`](reports/stage-03-deferred.jsonl)) so `chrome_public_apk` builds at 158 too.

## Contributing

Testing on more devices helps the most. If you run this WebView, feel free to [open an issue](https://github.com/Tenshi18/webview-project/issues) for crashes, broken pages or apps, or fingerprinting checks that don't behave as expected. Reports that something works are welcome too.

A useful bug report includes:
- the device, Android version and ROM
- the WebView version (*Settings → Apps → Cromite WebView*)
- the app or page where it happens, and the steps to reproduce it
- for crashes, a logcat excerpt around the crash (`adb logcat -b crash`)

Patch changes go to the Cromite fork, [Tenshi18/cromite](https://github.com/Tenshi18/cromite)
(branch `webview158`). Orchestration, scripts and reports go to this repository. See
[`AGENTS.md`](AGENTS.md) for the repository rules. In short: keep the submodule structure
intact, and never commit Chromium sources, build outputs or signing keys.

## Credits

Built on [Cromite](https://github.com/uazo/cromite) by uazo and contributors, which draws on Bromite and ungoogled-chromium.

---
## Donations

This project costs money to keep up. Each build needs a rented server for several hours, and porting to each new Chromium milestone is done with a $20/month proprietary coding LLM subscription. If the WebView is useful to you, you can support it here:

[![Keep WebView patched](https://img.shields.io/badge/Card%2FCrypto-nakopay-orange?style=for-the-badge&link=https%3A%2F%2Fwww.nakopay.com%2Fl%2Fplink_cmqjyv1dtbc)](https://www.nakopay.com/l/plink_cmqjyv1dtbc)

You can pay with BTC, LTC, cards, Apple Pay or Google Pay.

Donations go to this project's maintainer, not to the Cromite project. To support Cromite
itself, see [uazo/cromite#donate](https://github.com/uazo/cromite#donate).

---

## License

[GPL-3.0](LICENSE), the same license as Cromite. Chromium code touched by the patches keeps its upstream BSD-style license.
