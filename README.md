# Infinix Note 40 Pro 4G (X6850) — LineageOS 23.2 device tree

Device tree draft for the Infinix Note 40 Pro 4G, device code `X6850`,
MediaTek `MT6789` (Helio G99 Ultimate), targeting **LineageOS 23.2 (Android 16)**.

Built from the user's own Android 15 service firmware for this device,
`X6850-15.1.2.180SP05(BASE001PF001AZ)` (build date 2026-06-18). Every value
marked "from the dump" below was read out of that firmware; everything still
unknown is marked `TODO` in the file that needs it.

**Builds.** The tree produces a complete, signed LineageOS 23.2 A/B OTA
(`lineage-23.2-*-UNOFFICIAL-X6850.zip`, ~1.4 GB) with all ten stock firmware
images in `RADIO/`. It has **not been flashed or booted yet** — see
[Building](#building) for the exact commands and
[Still open](#still-open) for what to expect on the first boot.

## Building

The build needs a full LineageOS 23.2 tree; the three X6850 repositories are
cloned into it by `tools/local_manifest.xml`.

```sh
mkdir -p ~/lineage && cd ~/lineage
repo init -u https://github.com/LineageOS/android.git -b lineage-23.2 --git-lfs
mkdir -p .repo/local_manifests
cp device/infinix/X6850/tools/local_manifest.xml .repo/local_manifests/  # after first sync
repo sync -j"$(nproc)"
```

On a fresh tree, do the sync once, copy the local manifest from the checkout
that arrived with it, and sync again. Then:

```sh
device/infinix/X6850/tools/setup-build.sh            # wpa sources + signing keys
bash build.sh 2>&1 | tee build.log
```

`setup-build.sh` re-installs the two pieces that live outside the three
repositories:

* `hardware/mediatek/wpa_supplicant_8_lib` — the `lib_driver_cmd_mt66xx`
  sources, kept in `tools/hardware-mediatek/` because LineageOS' own
  `hardware/mediatek` does not ship them;
* `vendor/lineage-priv/keys` — the signing keys. Pass a backup tarball as the
  first argument to reuse the keys from an earlier build:
  `tools/setup-build.sh ~/x6850-signing-keys.tar.gz`. Without the same keys a
  new build cannot be installed over the old one.

The release **must** be `bp4a`. `frameworks/hardware/interfaces/automotive/power/aidl`
declares `min_sdk_version: "36"`, which the `ap3a` release (SDK 35) cannot
satisfy, so `lunch lineage_X6850-bp4a-userdebug` is the only valid lunch target
(`brunch lineage_X6850-userdebug` does not exist on 23.2).

Roughly 15 minutes on 192 cores from cold, 8 with a warm `out/`.

Regenerating the vendor tree — only needed when `proprietary-files.txt` or
`extract-files.py` changes — is `tools/regenerate-vendor.sh [DUMP_DIR]`. It runs
`extract-files.py`, flattens the output back into the vendor repository and
re-applies the radio registration, which `extract_utils` always overwrites. Run
it twice and the vendor repository is unchanged; that is how it was verified.


## What is in here

```
AndroidProducts.mk          lunch target: lineage_X6850-userdebug
lineage_X6850.mk            product identity + stock build fingerprint
device.mk                   packages, HALs, A/B, init modules, VINTF, props
BoardConfig.mk              arch, boot image, partitions, AVB, VINTF, Wi-Fi
extract-files.py            extract_utils driver + blob fixups
proprietary-files.txt       generated blob manifest (vendor, vendor_dlkm,
                            system_ext, odm_dlkm) + a manual override block
configs/
  properties/system.prop    system-side props (density, gatekeeper, FBE mode)
  properties/vendor.prop    vendor-side props (mtkpower, boostfwk, sensor rc)
  vintf/manifest.xml        device HAL manifest (stock merged, 49 HALs)
  vintf/compatibility_matrix.xml   device compatibility matrix (FCM 6)
  sensors/hals.conf         elliptic sensor hub subhal
  audio_param/SpeechVol_AudioParam.xml
  public.libraries.txt
rootdir/
  Android.bp                installs the init/fstab prebuilts
  etc/fstab.mt6789          first-stage fstab (from stock vendor fstab)
  etc/init/hw/init.*.rc     init.mt6789, mtkgki, project, modem, connectivity,
                            sensor_2_0
  etc/init.insmod.mt6789.cfg, etc/ueventd.mt6789.rc, etc/init.recovery.usb.rc
  bin/init.insmod.sh
sepolicy/vendor/file_contexts   placeholder, see file header
vendor/symlinks.json        dump symlinks, real file -> link paths
tools/
  local_manifest.xml        clones the three X6850 repositories into a tree
  setup-build.sh            re-installs the wpa sources and the signing keys
  regenerate-vendor.sh      dump -> vendor repo, incl. the radio registration
  hardware-mediatek/
    wpa_supplicant_8_lib/   lib_driver_cmd_mt66xx, missing from LineageOS'
                            hardware/mediatek but needed by the stock
                            wpa_supplicant blob
  dump-device.sh            pulls the firmware from a rooted X6850
  make-dump-repo.py         builds a DumprX-style dump repo from a package
  extract-partition.py      super/ext4/erofs image -> directory tree
  extract-firmware.sh       unpacks an official firmware zip / payload / super
  gen-proprietary-files.py  rebuilds proprietary-files.txt from the dump
  apply-symlinks.py         folds symlinks into SYMLINK= args
  extract-dump.py           copies blobs + DTB/DTBO + modules into a ROM tree
  vendor-symlinks.py        one-off helper that produced vendor/symlinks.json
  manifest-from-tree.py     rebuilds proprietary-files.txt from extracted trees
  unpack-boot.py            boot/vendor_boot header decode -> kernel, DT, fragments
  unpack-ramdisk.py         cpio -> directory tree
  kernel-version.py         kernel release / module vermagic from a boot image
  populate-kernel-tree.sh   fills the companion kernel tree from a dump
  make-vndk-shims.py        regenerates vndk/v31/ from the stock system image
Makefile                    make dump|fw|dump-repo|manifests|symlinks|blobs|kernel|stages
```

Companion: `../android_device_infinix_X6850-kernel/` — prebuilt `Image.gz`,
`dtb/`, `dtbo.img` and the two module sets from the same package. Regenerate it
with `make kernel`.

## Getting the firmware

Three routes. All of them produce the same layout (`<dump>/vendor/...`,
`<dump>/system_ext/...`) that `make manifests` expects.

### 1. Official firmware package (no root)

The folder the user already has, `D:\Infinix-NOTE-40-Pro-X6850-15-31`, is a
full MTK service package and needs no zip step. Point the extractor at the
directory (or at the zip, both work):

```sh
tools/extract-firmware.sh /mnt/d/Infinix-NOTE-40-Pro-X6850-15-31 ~/X6850-dump
```

It handles `payload.bin` (needs `pip install payload_dumper`) and `super.img`
(needs `simg2img` + `lpunpack` from AOSP `system/extras/partition_tools`), and
stops on encrypted `.ozip` packages.

That package ships two variants, described by its `version.csv`:

| Variant | Image | Content |
| --- | --- | --- |
| Base | `super.img` | every logical partition (system, system_ext, product, vendor, vendor_dlkm, odm_dlkm) |
| Open | `Open/super.img` | only the Transsion `tr_*` partitions; every other partition is a sparse `DONT_CARE` hole |

So Base is the complete blob source for both variants, and that is what the
manifest in this tree was generated from.

### 2. Dump the phone (needs root)

```sh
tools/dump-device.sh -o ~/X6850-dump              # logical super, ~2 GB
tools/dump-device.sh -o ~/X6850-dump --super raw  # whole super, ~10 GB
```

It reads an allow-list only — `boot`, `vendor_boot`, `dtbo`, `vbmeta*`,
`md1img` and the logical partitions — and never opens `userdata`, `metadata`,
`nvram`, `nvdata`, `persist`, `proinfo`, `frp` or `seccfg`, so the result is
safe to share. It also collects `getprop`, `uname`, `/proc/cmdline`,
`lpdump`, partition sizes, fstab, build.props and VINTF, which settles the two
open items below (kernel vermagic and super layout).

### 3. mtkclient (no root, BROM readback)

```sh
python mtk r boot_a boot.img
python mtk r vendor_boot_a vendor_boot.img
python mtk r dtbo_a dtbo.img
python mtk r vbmeta_a vbmeta.img
python mtk r super super.img
```

Read-only readback is relatively safe; it needs the MTK VCOM driver and the
phone in BROM mode. Writing is what bricks devices, not reading.

### 4. Publish the dump as a repository (optional)

```sh
tools/make-dump-repo.py /home/shelby/firmware/x6850 ~/X6850-Dumps \
    --name X6850 --lfs --push ofaaa008/X6850-Dumps
```

Produces the same layout DumprX and the AndroidDumps repositories use:

* every physical image flat at the repository root (`boot.img`, `vendor_boot.img`,
  `dtbo.img`, `vbmeta*.img`, `md1img.img`, `lk.img`, `gz.img`, `scp.img`,
  `spmfw.img`, `sspm.img`, `mcupm.img`, `pi_img.img`, `dpm.img`, `logo.bin`,
  `preloader*.img`, `tr_*.img`);
* `boot/` and `vendor_boot/` with `img_info`, `avb.txt`, the kernel payload,
  `dtb.img`, `ramdisk.packed` and the unpacked ramdisk;
* the full `system` and `vendor` trees, plus the small logical partitions
  shipped whole *and* extracted (`vendor_dlkm`, `odm_dlkm`, `tr_*`). The latter
  come from `super_parts/<part>_a.img` so the AVB footer is valid and the image
  is flashable — the package's own trimmed copies are not;
* `all_files.txt`, `all_files.sha1`, `full-file-list.txt`, `board-info.txt`
  and a DumprX-style `README.md`.

`system_ext` and `product` are the only trees left out: together they add
~8.3 GB (a single Transsion app reaches 562 MB, and `product` carries GMS).
`--trees system_ext,product` adds them if the repository has room.
`full-file-list.txt` always lists every file of the source dump.

`tkv`, `tee`, `efuse`, `persist`, `nvram`, `nvdata`, `nvcfg`, `proinfo`, `frp`,
`seccfg` and `userdata` are never copied, even though the reference dump
publishes `tee` and `tkv`.

Because one commit of ~3 GB would exceed GitHub's 2 GB per-push limit — and even
a 1.9 GB push dies with `HTTP 408` — the history is split per partition, and each
large tree is cut into chunks of at most `--chunk-mb` (default 400 MiB) that are
pushed one commit at a time. Files of 50 MiB or more are listed individually in
`.gitattributes` and sent to Git LFS, which keeps the LFS footprint at ~435 MiB —
inside the free 1 GB quota. No blanket `*.img` or `*.so` rule is used: it would
capture thousands of small vendor blobs and burn the quota.

Nothing is pushed unless `--push owner/repo` is passed.

Then, either way:

```sh
make manifests DUMP=~/X6850-dump
make symlinks
```

Keep the dump as a real directory tree, not a `blob:none` partial clone:
`make blobs` reads file contents, and a partial clone turns every read into a
network fetch.

## Verified dump facts

| Item | Value |
| --- | --- |
| Build | `X6850-15.1.2.180SP05(BASE001PF001AZ)`, `ro.build.version.incremental=180004` |
| Fingerprint | `Infinix/X6850-OP/Infinix-X6850:15/AP3A.240905.015.A2/180004:user/release-keys` |
| Framework | Android 15 / SDK 35 (`AP3A.240905.015.A2`), build date 2026-06-18 |
| Kernel (boot) | `5.10.237-android12-9-00014-gf82f7360927e-ab14119954` |
| Kernel (modules) | `5.10.237-android12-9-g9ffd77b13b98-dirty` |
| Vendor API / VNDK | 31 / 31, first API level 31 |
| VINTF target FCM level | 6 |
| Security patch | framework `2026-07-01` |
| Platform | `mt6789`, A/B + Virtual A/B (`ro.virtual_ab.enabled=true`) |
| Density | `ro.sf.lcd_density=480` (vendor build.prop also carries 440) |
| Panel | 1080x2436 (recovery tree fix, `OF_SCREEN_H=2436`) |
| super.img | 10,175,676,416 B, metadata v10.2, groups `main_a`/`main_b` (10,173,579,264 B), no `odm` partition |
| boot.img | 64 MiB, header v4, kernel 19,659,735 B, ramdisk 1,380,093 B |
| vendor_boot.img | 64 MiB, header v4, 4 KiB pages, ramdisk 28,135,984 B, DTB 208,711 B, no bootconfig |
| dtbo.img | 8 MiB container, DT table v0, 1 overlay entry |
| init_boot | GPT entry exists but is never written (`file_name: NONE`) |
| Modules | 220 in vendor_boot ramdisk, 211 in vendor_dlkm, 0 in odm_dlkm (empty ext4) |
| NFC | STMicroelectronics `st21nfc` (`libstnfc-nci.so`, `libstnfc_nci_jni.so` in `system_ext/lib`) |
| Fingerprint | Silead (`vendor.silead.hardware.fingerprintext@1.0`) |
| Gatekeeper/keymaster | Trustonic TEE (`vendor/app/mcRegistry`, 17 MB of TA binaries) |
| Sensor hub | Elliptic (`sensors.elliptic.so`) |

**Kernel mismatch, as shipped:** the boot kernel and the vendor modules report
different build strings (`...-00014-gf82f7360927e-ab14119954` vs
`...-g9ffd77b13b98-dirty`). The Oct-2025 dump showed the same pattern, so this
is how Transsion ships the package, not a broken download. Verified from the
kernel's own embedded `VERMAGIC_STRING` and its `IKCONFIG`
(`CONFIG_MODVERSIONS=y`, `CONFIG_MODULE_FORCE_LOAD` unset), so the pairing is
strict. The tree therefore uses the package's own `Image.gz` and its module sets
unchanged (`TARGET_PREBUILT_KERNEL`, `BOARD_VENDOR_*_KERNEL_MODULES`), populated
by `make kernel` from `../android_device_infinix_X6850-kernel/`. Never mix two
firmwares.

## Blob manifests

Generated from the extracted super image by `tools/manifest-from-tree.py` into
a single `proprietary-files.txt` (3,621 vendor / 215 vendor_dlkm / 592
system_ext entries, 4,428 total). `odm_dlkm` contributes no blobs — the stock
image holds only generated `etc/` files. Symlinks are folded into `SYMLINK=`
arguments on the real files: 547 real files get 554 link paths (for example
`vendor/bin/hw/mt6789/camerahalserver;SYMLINK=vendor/bin/hw/camerahalserver`
and `vendor/lib64/hw/audio.primary.mediatek.so;SYMLINK=vendor/lib64/hw/audio.primary.mt6789.so`).
The 174 toybox applet links are skipped, because `hardware/mediatek` ships the
`toybox_vendor` package and its applets.

The generator is curated, not a raw listing. It drops OEM apps, RROs, framework
jars, preloaded media, the whole `product` partition and everything the build
regenerates (`build.prop`, `fs_config_*`, `NOTICE.xml.gz`, `*.fsv_meta`).
`vendor/app/mcRegistry` is kept on purpose: those are the Trustonic TA binaries
keymaster loads, and an earlier revision of the manifest missed them.

Deliberately excluded:

- private/identity partitions and calibration data (`nvram`, `nvdata`,
  `nvcfg`, `persist`, `proinfo`, `frp`, `seccfg`, `tkv`, `userdata`);
- OEM factory/diagnostic tools (`factory`, `meta_tst`, `STFlashTool`,
  `AgentTest`, `st_factorytests-vendor`, …);
- `vendor/etc/proinfo`, `vendor/ro.prop`, `vendor/rw.prop`,
  `vendor/etc/partition_permission.sh`;
- the whole `product` partition and the OEM app trees
  (`vendor/app`, `system_ext/app`, `system_ext/priv-app`, `system_ext/framework`,
  `*/overlay`, `*/media`, `system_ext/usr`) — LineageOS builds its own;
- `vendor/data/camera` (199 MB of Transsion camera beauty/LUT/model assets):
  they belong to the Transsion camera app, which this ROM does not ship;
- `vendor/firmware/*` is kept (it is device firmware the HALs need, not
  per-unit data) but should be reviewed before any redistribution.

Kept on purpose, because it looks like an app but is not:
`vendor/app/mcRegistry` (Trustonic TA binaries, keymaster needs them) and
`vendor/odm/etc/vintf/manifest_{ss,dsds,tsts,qsqs}.xml` (the per-SIM-count VINTF
fragments; `/odm` is `/vendor/odm` on this device).

## Fstab

`rootdir/etc/fstab.mt6789` is the stock vendor fstab with the C-preprocessor
noise stripped. The Transsion-only logical partitions (`tr_mi`, `tr_theme`,
`tr_region`, `tr_company`, `tr_carrier`, `tr_product`, `tr_preload`,
`tr_overlayfs`) are kept because stock marks them `nofail` — first-stage mount
skips them when the Lineage super image does not contain them.

`vendor`/`system_ext` keep the stock `avb_keys=/avb/q-gsi.avbpubkey:...`
entries. They only matter if GSI keys are moved to vendor_boot, which
`BOARD_MOVE_GSI_AVB_KEYS_TO_VENDOR_BOOT := true` does.

## Still open

1. ~~Kernel strategy.~~ Settled: prebuilt `Image.gz` plus the stock module sets
   from the same package, wired in `BoardConfig.mk`. The vermagic mismatch is
   inside the package and is reproduced, not "fixed". See
   `../android_device_infinix_X6850-kernel/README.md`.
2. ~~Super layout.~~ Measured: `BOARD_SUPER_PARTITION_SIZE` 10,175,676,416,
   group `main` at 10,173,579,264, no `odm` partition. See `.agent/STATE.md`.
3. ~~VINTF device manifest.~~ The stock merged manifest is copied to
   `configs/vintf/manifest.xml` and installed through `DEVICE_MANIFEST_FILE`;
   the blob entry was removed so the paths do not collide. The `manifest/`
   fragments still ship as blobs (harmless, the runtime only reads
   `manifest.xml`). The stock matrix lost its `<vendor-ndk>31` and
   `<system-sdk>31` entries, which cannot be satisfied by an Android 16 system.
4. **`vendor/lib/modules` symlink.** Stock's vendor image carries
   `vendor/lib/modules -> /vendor_dlkm/lib/modules`, and `init.insmod.sh` falls
   back to `/vendor/lib/modules/modules.load`. extract_utils cannot emit a
   cross-partition link; the platform is expected to create it for
   `BOARD_USES_VENDOR_DLKMIMAGE` builds. Verify on the first vendorimage.
5. **VNDK 31 shims.** `vndk/v31/{arm,arm64}/lib{binder,hidlbase,utils}-v31.so`
   are generated from this device's own system image by
   `tools/make-vndk-shims.py` (needs `patchelf`). Do not substitute another
   device's copies: the ABI has to match these vendor blobs.
6. **SELinux.** Only a placeholder `file_contexts` exists. Collect `avc`
   denials after the first boot.
7. **Overlays.** No RRO overlays yet (X6882 has FrameworksRes/SettingsRes/
   SystemUIRes etc.). Optional for bring-up, needed for polish.
8. **AVB.** Signed with Lineage's test key. The device is unlocked with
   verification disabled; the stock rollback index is 2.
