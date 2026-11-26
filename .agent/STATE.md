# STATE — X6850 LineageOS 23.2 device tree

## Goal
A complete, dump-derived device tree for Infinix X6850 (Note 40 Pro 4G,
MT6789) targeting LineageOS 23.2 (Android 16), buildable on a rented server.

## Blob source (authoritative, changed 2026-11-26)
Full MTK service firmware, already extracted:
`/mnt/d/Infinix-NOTE-40-Pro-X6850-15-31` (no zip needed).

- `version.csv` ships two variants: **Base** (`super.img`, full) and
  **Open** (`Open/super.img`, sparse with `DONT_CARE` chunks). The Open image
  only carries the `tr_*` Transsion partitions; system/system_ext/product/
  vendor are holes, i.e. identical to Base. Base is therefore the complete
  blob source for both variants.
- Build: `X6850-15.1.2.180SP05(BASE001PF001AZ)`, Android 15 / SDK 35,
  build date 2026-06-18, security patch 2026-07-01.
  Product fingerprint: `Infinix/X6850-OP/Infinix-X6850:15/AP3A.240905.015.A2/180004:user/release-keys`
  (`ro.product.name=X6850-OP` — same product family as the device).
- Kernel in `boot.img`: `5.10.237-android12-9-00014-gf82f7360927e-ab14119954`
  (built 2025-09-17). Vendor modules (vendor_boot + vendor_dlkm) carry
  `vermagic=5.10.237-android12-9-g9ffd77b13b98-dirty`. The mismatch is the
  same pattern the Oct-2025 dump showed (module set built from a dirty tree),
  so kernel and modules must always be taken from one package and never mixed.
- `init_boot_a` exists in the GPT but is never written (`file_name: NONE`,
  `is_download: false`) → no `BOARD_INIT_BOOTIMAGE_PARTITION_SIZE`.

## Real partition table (from `MT6789_Android_scatter.txt` + `lpdump`)
- super: 10,175,676,416 B, first sector 2048, metadata v10.2, 3 slots,
  virtual A/B. Groups: `main_a` / `main_b`, max 10,173,579,264 B each.
  There is **no `odm` partition** — odm files live under `/vendor/odm`.
- Logical: `system`, `system_ext`, `product`, `vendor`, `vendor_dlkm`,
  `odm_dlkm` (ext4, empty) plus Transsion `tr_product`, `tr_mi`, `tr_theme`,
  `tr_preload`, `tr_region`, `tr_carrier`, `tr_company`, `tr_overlayfs`.
- Physical: boot 64 MiB, vendor_boot 64 MiB, dtbo 8 MiB, vbmeta 8 MiB,
  metadata 32 MiB, md1img 200 MiB.
- All of system/system_ext/product/vendor/vendor_dlkm are **erofs**.

## Done
- Tree written in the X6882 branch-16 shape, with X6850 values:
  BoardConfig.mk, device.mk, lineage_X6850.mk, AndroidProducts.mk,
  Android.bp/.mk, rootdir/ (Android.bp, fstab.mt6789, 7 init rc files,
  ueventd, insmod script+cfg, recovery usb rc), configs/ (properties,
  vintf compatibility matrix, sensors hals.conf, audio_param, public libs),
  sepolicy placeholder, extract-files.py with MTK blob fixups.
- Blob manifest regenerated from the 180SP05 super image with
  `tools/manifest-from-tree.py`: 3,621 vendor / 215 vendor_dlkm / 592
  system_ext entries (4,428 total) + manual block. Symlinks: 547 real files,
  554 link paths, 174 toybox applets skipped — byte-identical to the previous
  manifest's symlink set.
- Curation policy is now explicit in the generator: OEM apps, RROs, framework
  jars, preloaded media, `product/`, `system_ext/{app,priv-app,framework,apex,
  usp,usr}` and build-generated files (`build.prop`, `fs_config_*`,
  `NOTICE.xml.gz`, `*.fsv_meta`) are dropped. `vendor/app/mcRegistry`
  (Trustonic TA binaries, 17 MB) is kept — the earlier manifest missed it,
  which would have broken keymaster.
- `vendor/odm/etc/vintf/manifest_{ss,dsds,tsts,qsqs}.xml` are kept: they are
  the per-SIM-count VINTF fragments, mounted as `/odm` → `/vendor/odm`.
- BoardConfig super geometry replaced with the measured values
  (`main` group, 10,175,676,416 / 10,173,579,264) and `odm_dlkm` switched to
  ext4 to match the stock fstab.
- Tools: gen-proprietary-files.py, manifest-from-tree.py, apply-symlinks.py,
  extract-dump.py, vendor-symlinks.py, dump-device.sh, extract-firmware.sh,
  extract-partition.py, unpack-ramdisk.py, unpack-boot.py, avb-info.py,
  make-dump-repo.py + Makefile
  (dump/fw/dump-repo/manifests/symlinks/blobs/kernel/stages).
- erofs extraction verified: erofs-utils 1.7.1 output is byte-identical to
  erofs-utils 1.8.10 (`/home/shelby/RomTools/tool/bin/extract.erofs`) for all
  five partitions, so the 1.7 truncation warning does not apply here.

- Dump repo published: `ofaaa008/X6850-Dumps` (private), 226 MB, 235 files,
  Git LFS for the 7 `.img` payloads. Ships `images/` (boot, vendor_boot, dtbo,
  vbmeta x3, md1img) plus the `vendor_dlkm` and `odm_dlkm` trees. The
  system/system_ext/product/vendor trees (~11 GB) are deliberately not
  published; the README says how to recreate them.
- Kernel wired as a prebuilt: `../android_device_infinix_X6850-kernel` now holds
  `Image.gz` (19,659,735 B), `dtb/01_dtbdump_MT6789.dtb` (208,711 B),
  `dtbo.img`, `ramdisk/` (220 modules + modules.load) and `vendor_dlkm/`
  (211 modules + modules.load), all from the same package.
  `BoardConfig.mk` uses `TARGET_PREBUILT_KERNEL` plus
  `BOARD_VENDOR_{RAMDISK_,}KERNEL_MODULES{,_LOAD}`; every entry in both
  modules.load files resolves to a real file.
- The kernel/module vermagic mismatch was verified to be *inside* the stock
  package: the kernel's own embedded `VERMAGIC_STRING` equals its banner
  (`...-00014-gf82f7360927e-ab14119954`) while all modules say
  `...-g9ffd77b13b98-dirty`, and IKCONFIG shows `CONFIG_MODVERSIONS=y` with
  `CONFIG_MODULE_FORCE_LOAD` unset. The tree reproduces stock exactly rather
  than trying to reconcile it.
- VNDK 31 shims generated from this device's own system image into
  `vndk/v31/{arm,arm64}/lib{binder,hidlbase,utils}-v31.so`, with `DT_SONAME`
  rewritten via `patchelf` (`tools/make-vndk-shims.py`). They are the targets of
  the `replace_needed` fixups already present in `extract-files.py`, so the
  Android.bp reference that was previously dangling now resolves.
- VINTF reconciled: `configs/vintf/manifest.xml` is the stock merged manifest,
  installed through `DEVICE_MANIFEST_FILE`; the blob entries for
  `vendor/etc/vintf/manifest.xml` and `vendor/etc/vintf/compatibility_matrix.xml`
  were removed from `proprietary-files.txt` so the two do not collide on
  install. The device matrix drops `<vendor-ndk>31` and `<system-sdk>31`, which
  would demand an Android 12 baseline from an Android 16 system.
- New tools: `kernel-version.py`, `unpack-boot.py` (boot v0-v2 and v3/v4,
  vendor_boot v3/v4 with the fragment table decoded), `populate-kernel-tree.sh`,
  `make-vndk-shims.py`. `make kernel` now runs `populate-kernel-tree.sh`.

## Next
1. On the build server: `repo init -b lineage-23.2`, copy this tree and
   `../android_device_infinix_X6850-kernel`, run `make tree`, `make manifests`,
   `make blobs`, then `lunch lineage_X6850-userdebug`.
2. After the first vendorimage build, confirm `/vendor/lib/modules` exists in
   `out/target/product/X6850/vendor/lib/` as a symlink to
   `/vendor_dlkm/lib/modules`. The platform creates it for
   `BOARD_USES_VENDOR_DLKMIMAGE` builds (the X6882 tree relies on the same
   behaviour); if it is missing, add an `init` `symlink` command to a rootdir rc.
3. Build `boot`, `vendor_boot`, `dtbo`, `system`, `system_ext`, `product`,
   `vendor`, `vendor_dlkm`, `odm_dlkm`; flash nothing until the images are
   inspected.
4. Real SELinux policy and RRO overlays after the first boot.

## Risks / not done
- No build, boot or hardware test. The dump repo is pushed (private, DumprX
  layout); the device tree itself is not in git yet.
- `vendor/data/camera` (199 MB: bemakup, lut, model, morpho) is deliberately
  not extracted; it belongs to the Transsion camera app, which LineageOS does
  not ship. Revisit only if camera tuning needs it.
- Kernel/module vermagic differs inside the stock package itself; the pairing
  must be preserved as shipped.
- No RRO overlays; sepolicy is a placeholder.
- `configs/vintf/manifest.xml` is the stock merged manifest (49 HALs) copied
  verbatim. If a HAL is dropped from the blob set, the manifest entry has to go
  with it.
- `vendor/lib/modules` symlink is assumed to come from the platform; unverified
  until a vendorimage is built.

## Device tree (in git since the pre-flight pass)

`https://github.com/ofaaa008/android_device_infinix_X6850` — private, branch
`main`, 63 files. `https://github.com/ofaaa008/android_device_infinix_X6850-kernel`
— private, 446 files, 93 MB.

`make preflight` runs 15 static checks and passes. It exists because the tree
cannot be compiled locally; it verifies proprietary-files resolution
(4427 entries + 554 symlink targets), PRODUCT_COPY_FILES sources, the sepolicy
directories BoardConfig points at, the prebuilt kernel and every module in both
`modules.load` lists (181 + 187), fstab against AB_OTA_PARTITIONS, and the VINTF
XML.

Fixed by that pass: missing `BOARD_SUPER_PARTITION_main_GROUP_SIZE`
(10173579264, from `lpdump`), missing `sepolicy/{private,public}` directories,
a bogus `BOARD_VENDOR := Infinix`, and a `PRODUCT_MODEL` that did not match
stock.

## Dump repo (published)

`https://github.com/ofaaa008/X6850-Dumps` — private, commit `2cecdcb`,
**10.277 tracked files, 3.494 GiB of content, 9 commits**, git repo 907 MB.
Layout matches DumprX / AndroidDumps and the completeness of the reference dump
`irtyzzx/LI7-Dumps`.

What the reference dump actually contains (measured, not assumed): `system`
882 MB / 4300 files, `vendor` 343 MB / 4466, `vendor_boot` 80 MB / 679,
`vendor_dlkm` 36 MB / 221, `boot` 22 MB / 6, `tr_mi` 1.3 MB / 7, `odm` 8 files,
`bootRE` 2 files, plus flat images and `tee.img`/`tkv.img`. It has **no
`system_ext/` and no `product/`**. Its 3.736 `.so` files are all 133-byte LFS
pointers, which is why 720 MB of content fits.

Ours, matching that shape:

- flat physical images at the root: `boot`, `vendor_boot`, `dtbo`, `vbmeta*`,
  `md1img`, `lk`, `gz`, `scp`, `spmfw`, `sspm`, `mcupm`, `pi_img`, `dpm`,
  `logo.bin`, `preloader*`, `tr_*`
- `boot/` and `vendor_boot/`: `img_info`, `avb.txt`, `kernel`, `dtb.img`,
  `ramdisk.packed`, unpacked `ramdisk/` (220 modules verified)
- `system/` (4.332 entries = 4.018 files + 314 symlinks, 1.137 MB in git after
  LFS) and `vendor/` (5.000 entries = 4.271 files + 729 symlinks) — both match
  the dump exactly
- `vendor_dlkm` (219), `odm_dlkm` (4), `tr_*` (8 partitions) whole **and**
  extracted; the `odm` files the reference dump keeps in a separate `odm/` live
  in `vendor/odm/` here, which is where this device actually mounts them (8
  files, same count)
- `all_files.txt` (10.275), `all_files.sha1`, `full-file-list.txt`,
  `board-info.txt`, DumprX-style `README.md`

No `bootRE/`: this device has no recovery partition (not in the scatter file,
`is_download: false` style A/B with vendor_boot recovery).

Left out: `system_ext` (~4.0 GB) and `product` (~3.8 GB). With them the repo
would be ~11 GB. `--trees system_ext,product` adds them if room appears.

Never copied, unlike the reference dump: `tkv`, `tee`, `efuse`, `persist`,
`nvram`, `nvdata`, `nvcfg`, `proinfo`, `frp`, `seccfg`, `userdata`. This is the
one deliberate difference from `irtyzzx/LI7-Dumps`, which publishes `tee.img`
and `tkv.img`; adding them is a one-line change to `DENY` if wanted.

### Constraints found while pushing

- GitHub rejects a push above 2 GB, and even a single 1.9 GB tree fails with
  `HTTP 408` mid-transfer. The history is therefore split by partition and each
  large tree is further cut into chunks of at most `--chunk-mb` (default 400
  MiB), pushed one commit at a time; the final run took 11 steps. A chunk
  boundary never splits a file.
- A blanket `*.img`/`*.bin` LFS rule (what the reference repo uses) captured
  hundreds of small vendor blobs and pushed LFS to 682 MiB. Replaced by an
  explicit per-path list for files >= 50 MiB: 7 files, 435 MiB, inside the free
  1 GB quota. Largest blob left in git is 48.4 MB, under GitHub's 100 MB limit.
- Trees are hard-linked from the dump instead of copied, so building a 3.5 GB
  repo takes minutes and does not double disk usage.
- `dump/system/` has the real root one level down (`system/system/`); the tool
  flattens it to `system/` like the reference dump does.
- `tr_*` partitions exist only as `super_parts/*_a.img`, never as extracted
  directories, so tree discovery has to consult both sources. Matching only the
  dump directories silently dropped all eight of them.

### Verification done on the extraction

- erofs inode count in the superblock equals the tree entry count for every
  partition (`system` 4624/4623, `system_ext` 1532/1531, `product` 1483/1482,
  `vendor_dlkm` 223/222, `vendor` 5352 listing lines vs 5351 entries); the
  difference is always the root inode.
- `TranssionCamera.apk` (590,004,324 B) re-extracted fresh from
  `system_ext_a.img` is byte-identical (sha1 `3518ec17…`).
- The images are erofs with `dataLayout=COMPRESSED_COMPACT` clusters (937
  entries in `system_ext`), which is why the uncompressed trees are ~1.4-1.6x
  the image size. Earlier note "erofs uncompressed" was wrong.

`tools/make-dump-repo.py` replaces the deleted `tools/make-dump-repo.sh`.
`tools/avb-info.py` reproduces `avbtool info_image` byte-for-byte (verified on
every image; AVB is big-endian and header offsets are block-relative).
