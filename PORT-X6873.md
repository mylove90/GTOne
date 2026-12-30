# Infinix GT 30 Pro (X6873) — clean OneOS 0.5.79 port + ROM bug fixes

This tree is **exactly** your attached working `GTOne-main (1).zip` (OneOS 0.5.79) plus:

1. **ROM bug fixes only** (the same changes as `x6873-rom-fixes.patch`):
   - **NFC** (`com.android.nfc` crash loop): guest linker namespace gets `libnativehelper.so` / `libstatssocket.so` and the XOS NFC fixes.
   - **Fingerprint / UDFPS** (Goodix optical, sensorId 5, panel 1224×2720 @ 439.93 dpi): 13.5 mm touch icon geometry and HBM / `oneos_fp_lhbm` local-HBM handling for XOS 16.
   - **XOS 16 camera binder ABI**: `a16_camera.py` host `xos16` (`host_camera_xos16.txt`, `CameraCompatibilityInfo` as `int`) and `guest_prepare.sh` selects `framework_patched_xos16.jar` for `gt30pro` **only when it is staged and listed in `guards.txt`** (it never binds a Samsung camera jar on XOS).
   - **BringApps**: preinstalls the native XOS hardware apps (IR remote / FM / Flex Button set, 4 auto-preinstalled XOS APKs) alongside manual BringApps.
2. **A new GitHub Action** (`.github/workflows/build-xos16-camera-jar.yml`) plus two helper scripts (`scripts/build-xos16-camera-jar.sh`, `scripts/update-xos16-set.py`) that build, host, and pin `framework_patched_xos16.jar` in the cloud.

## What is NOT changed

- **Zero changes** to `Profiles.kt` (`Profiles.GT30PRO`, id `gt30pro`), `ExplicitHosts` (not present in attached base; stays absent), `Gates.kt`, `CompatEvaluator.kt`, `InstalldTable.kt` (`SHA256_XOS16` accepted under SDK 37 as in your attached base), `DeviceFacts.kt`, `oneos_root.sh` gate code (`RUNTIME_CODES` text, `ONEOS_A17_ON_A16=0` / `ONEOS_AOSP_ON_A16=0` lines, `INSTALLD_*`, `AOSP_A16_PROFILES`), `docs/devices.json`, or `docs/download-images.md`.
- `oneos_root.sh` changes only in the `pixelos-a16)` `set_files` echo line (adding `framework_patched_xos16.jar` inside the existing quotes, applied by CI after the jar is built).

## Packaging-only files changed automatically by CI (not pre-modified in this zip)

`packages/pixelos-a16.sha256`, `pixelos-a16.guards.txt`, `sizes.txt`, and `remote.txt` are **left untouched in this zip on purpose**: they must contain the *real* SHA-256 and byte size of the jar CI builds, never a placeholder. The Action runs `scripts/update-xos16-set.py` on the runner, verifies `PackageSets` / `PackagesTest` / `StageAuditTest` rules, builds the APK with those pins baked in, and (optionally) commits **only those 8 files** back to the branch:
- 4 in `app-android/packages/` (`pixelos-a16.guards.txt`, `pixelos-a16.sha256`, `sizes.txt`, `remote.txt`)
- 2 classpath mirror copies in `app-android/core/model/src/test/resources/packages/` (`pixelos-a16.guards.txt`, `pixelos-a16.sha256`, copied byte-for-byte from `packages/` — `PackageSetsTest` loads these via `Bundles.text("packages/...")` on the test classpath, which otherwise still held the pre-jar hashes)
- `app-android/core/model/src/main/kotlin/com/fahadali/oneos/core/model/PackageSets.kt` (`PIXELOS_A16` only)
- `app-android/app/src/full/assets/root/oneos_root.sh` (only the `pixelos-a16)` `set_files` line)

CI refuses to commit if any other tracked file was modified. The release tag **`xos16-cam`** holds the hosted jar (`<sha256>` asset) and updated `guards.txt` (`<sha256>` asset); do not delete `xos16-cam`.

## How `framework_patched_xos16.jar` is built (and why the phone never builds it)

The phone never compiles `.jar` files: it has no `java` / `apktool` / `dexdump`, and root's `oneos_root.sh` refuses or attics any unlisted `*.jar` in `/data/local/tmp/oneos` (`check_files` / `do_finish`), while `guest_prepare.sh` hash-checks every guard jar against `guards.txt`.

Instead, GitHub's runner builds it on GitHub's bandwidth:
- Base: `pixelos-a16`'s published `framework_patched.jar` (`08939e10…`, cross-checked against `pixelos-a16.sha256`).
- Camera classes: pulled from the **PixelOS 17 (`pixelos17-onyx`) image's `system/framework/framework.jar`** by streaming only the needed ext4 blocks (`scripts/image-pull.py`). It never downloads OxygenOS, and it never downloads/unpacks the full 2.56 GB image on your phone or PC.
- Patch chain: `a16_camera.py` with `ONEOS_A16_CAMERA_HOST=xos16` (plus `a16-dex-move.py` if the Proxy dex exceeds 65,500 method ids), repacked STORED through `scripts/patch-built-jar.sh` + `dex-container-fix.py` (no missing classes).
- Hosting: uploaded to release tag `xos16-cam` (prerelease) as an asset named literally `<sha256>`, referenced in `remote.txt` as `gh:<owner>/<repo>:xos16-cam`. The updated `pixelos-a16.guards.txt` is also uploaded to that same release as an asset named by **its own new SHA-256** (because `pixelos-a16.sha256` lists `guards.txt` by hash, and `OneOsFilesTask` requires every entry in that list — including `guards.txt` — to have a size and download source). CI downloads both assets anonymously with `curl` and checks their SHA-256 before building the APK. **The release repo must be public for anonymous downloads.** Never use `ci-latest` for these assets (`build.yml` deletes and recreates `ci-latest` on every build).

## Running it

### Verified state of `https://github.com/mylove90/GTOne` (checked 2026-12-30)

- Repo is now **public**, default branch `main` (not protected).
- `main` is **already clean** and already contains all 10 ROM-fix files applied on top of the attached `GTOne-main (1).zip` — zero profile/gate/installd edits and none of the rejected `ExplicitHosts.kt` / `X6873PortTest.kt` / `host_installd_x6873.txt` files.
- The only difference in test code (`BringAppsTest.kt` `systemSourcesAndSearchFilters`) was checked against `BringApps.kt`: **both versions pass** `:core:model:test`.
- `ci-latest` currently has `OneOS-release-*.apk` from `Build OneOS` run `26c04d5`, which proves the repo's `ANDROID_*` release signing secrets are configured. Therefore `variant: auto` builds **signed release APKs** that install **over** the existing OneOS app without uninstalling (no signature conflict, no wiping cached `files/oneos-files`).

So on `mylove90/GTOne` you only need to add the **4 new files** (from `GTOne-X6873-4-new-files.zip`):
- `.github/workflows/build-xos16-camera-jar.yml`
- `scripts/build-xos16-camera-jar.sh`
- `scripts/update-xos16-set.py`
- `PORT-X6873.md`

GitHub's browser uploader does **not** unzip `.zip` files. Extract the 4-file zip first, then either:
- On the repo root page click **Add file → Upload files** and drag in the extracted **`.github`** folder, **`scripts`** folder, and **`PORT-X6873.md`** together (GitHub merges `scripts/` and preserves `.github/workflows/` — it does not overwrite any other files in `scripts/`); commit directly to `main`.
- Or upload each into its folder (`scripts/` for the 2 script files, `.github/workflows/` for the `.yml`, root for `PORT-X6873.md`). Commit each to `main`.

Note: because two files live under `scripts/**`, uploading them to `main` automatically triggers a normal **Build OneOS** push run. That's harmless — it just builds an APK *without* the new jar yet and refreshes `ci-latest`. You can either cancel that `push` run in the Actions tab to skip waiting for it, or let it finish — **Build XOS 16 camera jar + APK** shares its concurrency group and queues safely behind it, then updates `ci-latest` last. Install the APK from **Build XOS 16 camera jar + APK** (title `CI build <sha> (release, XOS16 cam jar)`), not an earlier `Build OneOS` APK.

---

### For any other repo (not `mylove90/GTOne` in its current state)

1. Upload the **contents** of `GTOne-X6873-clean.zip` to your repository root.
   - Do **NOT** upload the folders `OneOS-X6873` or `OneOS-X6873-v2` from `Documents\Default Project`: both were checked and **both contain the rejected profile/gate patch** (`Profiles.kt`, `Gates.kt`, `InstalldTable.kt`, `CompatEvaluator.kt`, `DeviceFacts.kt`, `ExplicitHosts.kt`, `oneos_root.sh` gate lines, `docs/devices.json` all modified). Uploading on top of those folders without deleting stale files would also leave `ExplicitHosts.kt` behind.
   - If you instead use the small `GTOne-X6873-web-upload-14-files.zip` (14 files, ~390 KB, uploaded via GitHub web "Upload files" with "Replace existing files"), that is **only safe if the repository already contains your exact attached `GTOne-main (1).zip` tree with none of those `ExplicitHosts.kt` files**. Otherwise use the full `GTOne-X6873-clean.zip` (and delete `ExplicitHosts.kt`, `X6873PortTest.kt`, and `host_installd_x6873.txt` in the repo web UI if they are there).
2. **Important:** `mylove90/GTOne` returned **404** to anonymous checks on 2026-12-30. Either:
   - confirm the exact repo owner/name and make the repo **public**, **or**
   - keep your repo private and create an empty **public** repo (e.g. `mylove90/GTOne-files`) to hold the jar release, then:
     - pass `files_repo: mylove90/GTOne-files` in the workflow input, and
     - add a repository secret `FILES_REPO_TOKEN` (PAT with `Contents: Read and write` on `mylove90/GTOne-files`).
     (If your main repo stays private, download `ci-latest` APKs in a browser logged in to GitHub.)
3. GitHub → **Actions** → enable workflows if prompted → **Build XOS 16 camera jar + APK** → **Run workflow** (leave `variant: auto`, `push_pins: true`, `publish_apk: true`).
4. When it finishes green, install the new `OneOS-debug-*.apk` / `OneOS-release-*.apk` from `ci-latest` (or the `OneOS-apks-*` workflow artifact).
   - Without `ANDROID_*` signing secrets this is a **debug** build signed with a throwaway runner key. If Android refuses to install it over the existing OneOS app ("App not installed" / signature conflict), **uninstall the old OneOS app first** and install the new APK.
   - **Metered-data warning on uninstall:** uninstalling wipes app-private cached set files (`files/oneos-files`), so those set files download once more on first Prepare. The big 5 GB guest image `system.raw` in `/data/local/tmp/oneos` is **not** app-private and **survives uninstall** (reused via `keep-raw` without re-downloading the image, and OxygenOS is never downloaded at all). Still, do the post-uninstall Prepare on **Wi-Fi**, not mobile data. To avoid signature conflicts on future builds, run `make-keystore.yml` once and set the `ANDROID_*` secrets.
5. In the app, run **Prepare / Stage again for PixelOS 17** (`gt30pro` profile, image `pixelos17-onyx` → set `pixelos-a16`). Do not hand-copy jars into `/data/local/tmp/oneos` — root attics unlisted files and refuses unlisted entries in `guards.txt`.
   - Keep the already-cached set files; the phone only downloads what changed (the ~45 MB `framework_patched_xos16.jar` plus updated small text lists) and re-verifies `system.raw` (`keep-raw`).
6. Verify in `/data/local/tmp/oneos/session.env` that `ONEOS_PROFILE=gt30pro` (you already fixed this on the phone; re-check after re-preparing).

## What to check on the phone after switching

- `session.env`: `ONEOS_PROFILE=gt30pro`; `.oneos_stage` lists `"set":"pixelos-a16"` and `"versionCode"` of the new build.
- `framework_patched_xos16.jar` is present in `/data/local/tmp/oneos` and its line is in `guards.txt` and `files.sha256`.
- Guest log (`guest_prepare.sh` output): `Android 17 on Android 16 (SDK 36): camera on, XOS 16 camera codes (framework_patched_xos16.jar)` and `Bound framework_patched_xos16.jar -> .../framework.jar`, and `$STAGE/a16_camera_on` exists.
- **NFC:** no `com.android.nfc` crash loop in logcat (`libnativehelper.so` / `libstatssocket.so` errors gone); NFC toggles/stays up.
- **Fingerprint / UDFPS:** optical unlock works, icon position centred on the sensor, HBM on touch.
- **Camera:** Aperture / XOS camera opens without binder transaction / `CameraCompatibilityInfo` mismatch crashes.
- **BringApps:** native XOS IR remote / FM / Flex Button apps are auto-installed alongside manual BringApps.
- **Return:** clean return to XOS 16 without leftover bind mounts or broken host props.

## WARNING — read before switching or testing return

Switching between host XOS and a guest system, and testing in-place return on an experimental port, can cause **data loss, boot loops, or fingerprint/biometric lockouts** (and can leave screen lock / keyguard credentials out of sync between host and guest).

- **Remove screen lock (PIN/pattern/password) and fingerprint enrolment risk before testing** (remove screen lock completely; re-enrol after testing), or keep biometric unlock disabled until a build is proven on your unit.
- Take a **full backup** of photos, chats, 2FA/authenticator seeds, and important files off the phone first.
- Prefer a spare device or make sure you know how to recover (reboot to recovery / safe mode / KernelSU rescue) before running real switch and return tests.
