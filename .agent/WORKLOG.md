## 2026-11-23 — X6850 LineageOS 23.2 initial scaffold
- Goal: Start a local device-tree draft for X6850 using the user's matching Rama Android 15 dump as vendor baseline.
- Done: Inspected dump README, build identity, generated recovery tree, boot and vendor_boot image metadata, DTBO table, vendor_boot fstab/module lists, vendor API/VNDK level 31, VINTF target FCM 6, and an Android 16 X6882 reference. Created minimal product/board scaffolding and documented unverified areas. Corrected the existing OrangeFox repo remote to a token-free URL; advised user to rotate the previously exposed token.
- Artifacts: `/home/shelby/android_device_infinix_X6850/README.md`, `BoardConfig.mk`, `AndroidProducts.mk`, `lineage_X6850.mk`, `device.mk`, `system.prop`, `Android.bp`, `.gitignore`, `.agent/STATE.md`.
- Next: Parse exact stock image metadata and kernel/module compatibility; decide prebuilt kernel and proprietary extraction strategy before adding more config.
- Open questions: Is a complete X6850 kernel source available? What exact partition/DTB arrangement is in stock boot/vendor_boot? Which firmware extras and regional components are needed? Is the user okay with a private GitHub repo later (no push without confirmation)?

## 2026-11-23/24 — X6850 tree filled out from the dump (second pass)
- Goal: replace the thin scaffold with a dump-derived tree in the X6882
  branch-16 shape.
- Done: audited stock fstab/init/VINTF/insmod; wrote BoardConfig.mk (boot v4
  offsets, partition sizes, super group, AVB, Wi-Fi, VNDK, VINTF), device.mk
  (audio/camera/NFC-ST/fingerprint-silead/sensors-elliptic/power/media/RIL/
  VNDK shims), lineage_X6850.mk, Android.bp/.mk, rootdir/* (7 init rc files,
  fstab, ueventd, insmod, recovery usb), configs/* (props, VINTF matrix,
  sensor hals.conf, audio param, public libs), extract-files.py with MTK blob
  fixups, sepolicy placeholder, 4 blob manifests (5,137 entries) + 725
  resolved symlinks, tools/ and Makefile.
- Validation: make parses BoardConfig; XML/Python checks pass; every
  $(LOCAL_PATH)/$(CONFIGS_PATH) reference exists; manifest paths are from
  git ls-tree.
- Interrupted: materializing dump blobs into /tmp for an end-to-end
  extract-dump.py run — host restarted twice and /tmp/opencode was wiped.
  The tree itself is unaffected.
- Next: kernel strategy (prebuilt + matching modules), confirm super layout on
  device, then first server build.

## 2026-11-24 — manifest/symlink correction pass
- extract_utils has no blob-removal syntax (`-` marks an APK), so the four
  source-built HALs moved from the manifest into SKIP_EXACT in
  tools/gen-proprietary-files.py; the manifest is now a single
  proprietary-files.txt (4,405 entries) instead of four partition files.
- Symlink orientation fixed: vendor/symlinks.json is real file -> link paths,
  tools/apply-symlinks.py folds them into `SYMLINK=` args (547 files, 554
  paths), 174 toybox applets skipped, and symlink blobs are no longer listed
  as copyable files.
- libalsautils: stock blob is renamed to libalsautils-v31.so;FIX_SONAME so it
  does not collide with the ROM-built libalsautils.
- BoardConfig: armv8-2a-dotprod / Cortex-A76 (MT6789), dropped the
  contradictory 64-bit-only zygote flags, boot AVB rollback index 2 @ loc 0,
  TARGET_KERNEL_SOURCE left commented (path does not exist yet), density note.
- Validation: make -n for all targets, BoardConfig parse, XML parse, Python
  compile, no CRLF/missing EOL, no duplicate manifest sources, no SYMLINK
  destination collisions.

## 2026-11-26 — firmware acquisition tooling
- tools/dump-device.sh: adb+su dump of an allow-list (boot, vendor_boot, dtbo,
  vbmeta*, md1img, logical partitions) plus metadata (getprop, uname, cmdline,
  lpdump, partition sizes, fstab, build.props, VINTF). Identity/calibration
  partitions are refused by name and by regex, so the output is publishable.
  Modes: --super logical|raw|skip, --slot, --dry-run. Verifies every image
  size against blockdev and writes SHA256SUMS + dump-info.txt.
- tools/extract-firmware.sh: official package path. Handles zip -> payload.bin
  (payload_dumper / payload-dumper-go) and super.img (sparse detect + simg2img
  + lpunpack), rejects encrypted .ozip.
- Makefile: `make dump` and `make fw`; README section "Getting the firmware".
- Still open items 1 and 2 rewritten: a fresh dump from one device gives a
  matching boot/vendor_boot kernel pair and the real super layout.

## 2026-11-26 — dump publishing tooling
- tools/extract-partition.py: sparse -> simg2img, super -> lpunpack, then
  debugfs rdump for ext4 or fsck.erofs --extract for erofs; refuses f2fs with a
  clear message; warns when erofs-utils < 1.8 (silent truncation risk).
  Tested against a generated ext4 image and a generated erofs image: contents,
  sizes and symlinks survive.
- tools/make-dump-repo.sh: package/image-dir -> images/ (boot group only, LFS
  optional) + extracted trees + all_files.txt + board-info.txt + README, then a
  local commit. Deny-list removes tkv/tee/persist/nvram/nvdata/nvcfg/proinfo/
  frp/seccfg/userdata at image level and again in the tree. Filesystem images
  are deleted once extracted so the repo stays ~hundreds of MB instead of GB.
  --push owner/repo is the only way anything leaves the machine.
- git-lfs 3.8.1 installed to ~/.local/bin (no sudo available).
- Note: erofs-utils on this host is 1.7.1; extraction warns but works for
  non-chunked files. Build 1.8+ before trusting a full vendor/ extraction.

## 2026-11-26 — firmware 180SP05 ingested, manifest regenerated
- Source: /mnt/d/Infinix-NOTE-40-Pro-X6850-15-31 (already extracted; the zip is
  not needed). Base/Open split decoded: Open/super.img is sparse with
  DONT_CARE over every non-tr_* partition, so Base is the complete blob source.
- Read the real geometry instead of guessing: super 10,175,676,416 B,
  groups main_a/main_b (10,173,579,264 B), no odm partition, init_boot unused.
- New tool tools/manifest-from-tree.py walks an extracted super tree (the old
  generator needed a git dump). Fixed three bugs found on the way: os.walk
  following directory symlinks and duplicating paths, absolute symlink targets
  not rebased onto their partition, and build-generated files leaking into the
  manifest.
- Manifest: 4,428 entries (3,621 vendor / 215 vendor_dlkm / 592 system_ext),
  547 SYMLINK lines / 554 targets. Old manifest kept at
  .agent/backup/proprietary-files.from-rama-128SP02.txt for diffing.
- Diff vs the Oct-2025 manifest: 17 entries dropped (15 build-generated files,
  1 directory artefact `vendor/lib/modules`, 1 relocated NFC JNI), 42 added
  (32 mcRegistry TA binaries, 4 odm VINTF fragments, 1 NFC JNI at its new
  path, 5 misc configs).
- erofs-utils 1.7.1 vs 1.8.10 cross-checked: extraction is identical, so the
  earlier "silent truncation" risk is closed for this dump.

## 2026-11-26 — dump repo published, kernel wired, VNDK + VINTF closed
- Dump repo: `ofaaa008/X6850-Dumps`, private, 226 MB / 235 files, LFS on the
  seven `.img` payloads (198 MB). First attempt copied the whole ~11 GB tree
  set twice and was killed: GitHub cannot host it (repo cap ~1 GB, LFS free
  tier 1 GB). Default `--tree-parts` is now `dlkm` (vendor_dlkm + odm_dlkm),
  reuse copies straight from the source tree instead of staging in $WORK, and
  the metadata reader points at the source tree so board-info/README stay
  correct even when `system/` is not published.
- Three bugs in make-dump-repo.sh found while rebuilding: `find -maxdepth 2`
  would have pulled the 10 GB `super_parts/*.img` into `images/`; `sed | head -1`
  plus `pipefail` gave SIGPIPE-141 aborts in `prop()`; `[ -n "$X" ] && echo`
  as the last command of a `{ } > file` block returned 1 and killed the script
  under `set -e`. Fixed with `find -print -quit`, an awk `prop()`, and real
  `if` blocks.
- `boot.img` is header v4, not v0-v2: kernel_size at 8, ramdisk_size at 12,
  os_version 16, header_size 20, header_version 40, cmdline at 44. The first
  version of unpack-boot.py used v0-v2 offsets and produced a zero page size.
  Rewritten to branch on the header version; vendor_boot v4 fragment table now
  decodes (one fragment, empty name, type 1 = platform).
- Kernel payload is lz4-legacy (`02 21 4c 18`), so `strings boot.img` finds
  nothing. Added tools/kernel-version.py which walks the header, decompresses
  (gzip/lz4/zstd/xz/bzip2) and greps the banner.
- Vermagic question settled with evidence: the kernel's own VERMAGIC_STRING
  matches its banner (`...-00014-gf82f7360927e-ab14119954`), modules say
  `...-g9ffd77b13b98-dirty`, and IKCONFIG from the kernel reports
  `CONFIG_MODVERSIONS=y` / `CONFIG_MODULE_FORCE_LOAD` unset. So the mismatch
  ships that way; the tree reproduces stock and refuses to mix packages.
- `../android_device_infinix_X6850-kernel` populated via the new
  tools/populate-kernel-tree.sh and diffed byte-for-byte against a manual
  build. `make kernel` now drives it. Both modules.load files were checked
  entry by entry (187 vendor_dlkm + 181 ramdisk entries, zero missing).
- VNDK: the vendor partition ships no libbinder/libhidlbase/libutils, and
  `ro.vndk.version=31`, so the blobs need the stock ABI. Generated
  `vndk/v31/{arm,arm64}/lib*-v31.so` from this device's own system image with
  DT_SONAME rewritten by patchelf (installed into a throwaway prefix, since
  pip is PEP-668 blocked here). tools/make-vndk-shims.py documents why they
  must not come from another device.
- VINTF: `vendor/etc/vintf/manifest.xml` (49 HALs, target-level 6) is now
  `configs/vintf/manifest.xml` behind DEVICE_MANIFEST_FILE, and both vintf
  files were dropped from proprietary-files.txt to avoid a duplicate install.
  The stock device matrix demanded `<vendor-ndk>31` and `<system-sdk>31`; those
  entries are removed because the ROM ships an Android 16 system that no longer
  publishes versioned VNDK directories.
- Checked against the reference tree (gutssnv/android_device_infinix_X6882,
  branch `sixteen-qpr2`, cloned to /tmp/x6882ref16): same VNDK suffix scheme,
  same replace_needed fixups, same VINTF split, same prebuilt-kernel module
  wiring. That is why the earlier skeleton had those references.

## Dump repo rebuilt in DumprX layout

Asked whether the dump method itself was wrong, compared against
https://github.com/topics/firmware-dump and the DumprX dumper. Conclusion: the
pipeline is the same family of tools (simg2img / lpunpack / extract.erofs /
boot header decode) and the earlier repo already emitted DumprX's
`all_files.txt` and `board-info.txt`, but it lacked the layout extras.

Verified the extraction instead of assuming it: erofs superblock inode counts
match the tree entry counts on all six partitions, and a 590 MB APK
re-extracted with `extract.erofs -X` is byte-identical. So the trees are
correct; they are just huge because the images use compressed clusters
(`COMPRESSED_COMPACT`), which also corrects the earlier claim that the erofs
was uncompressed.

Two real gaps found and fixed:

- `images/vendor_dlkm.img` (13,971,556 B) and `images/odm_dlkm.img` (73,864 B)
  are the firmware package's trimmed copies; their AVB footer points past the
  end of the file, so they are not flashable. `super_parts/*_a.img`
  (14,082,048 B and 348,160 B) are the full logical partitions. The repo now
  ships the full ones.
- `build.prop` needs last-assignment-wins (`ro.board.platform` is `common`
  then `mt6789`; `ro.sf.lcd_density` is 480 then 440) and the identity keys
  are partition-scoped (`ro.product.product.manufacturer`, etc.), so the
  README now reports INFINIX / mt6789 / X6850 instead of "unknown".

New `tools/make-dump-repo.py` (replaces the bash script) writes the flat image
layout, `boot/`, `vendor_boot/`, `all_files.txt`, `all_files.sha1`,
`full-file-list.txt`, a DumprX-style README and the LFS attributes, then
commits. `tools/avb-info.py` is a dependency-free `avbtool info_image` clone;
AVB structs are big-endian and the header's offsets are relative to their own
auth/aux block, which cost two rounds to get right.

Pushed as a fresh history (force) to the private repo: 29 new LFS objects,
224 MB.

## Matched the reference dump's completeness

The user asked for a dump like the one they had seen (irtyzzx/LI7-Dumps).
Measured that repository instead of guessing: `system` 882 MB / 4300 files,
`vendor` 343 MB / 4466, `vendor_boot` 80 MB, `vendor_dlkm` 36 MB, `boot` 22 MB,
`tr_mi` 1.3 MB, `odm` 8 files — and **no `system_ext/`, no `product/`**. All
3736 of its `.so` files are 133-byte LFS pointers, which is the real reason
720 MB of content fits in git.

So the gap was not "we dumped less"; it was that we published no filesystem
trees at all. Our `system` (1.2 GB) and `vendor` (1.9 GB) do fit. Added both,
which puts the repo at 3.5 GB of content, 10.248 entries.

Three constraints had to be solved, each found by hitting it:

- GitHub rejects a push above 2 GB, so the history is split per partition and
  pushed incrementally. The tool now force-pushes only the first step (a
  rebuilt dump is a new history) and fast-forwards the rest.
- The reference repo's `.gitattributes` uses `*.so`, `*.bin`, `*.img`. Copying
  that pushed LFS to 682 MiB of the free 1 GB, because our vendor tree has
  hundreds of small `.bin` blobs. Replaced with an explicit path list for files
  >= 50 MiB: 7 files, 435 MiB.
- Copying 3 GB per run was slow, so trees are now hard-linked from the dump.

Also flattened `dump/system/system/` to `system/`, since our extraction keeps
the system-as-root mount points one level up while the reference dump does not.

A server restart interrupted the push after the first of three commits; the
remote was left at `785d4d8`, so the remaining two were committed and pushed
from that point rather than rebuilding from scratch.

## Dump repo now matches the reference dump's shape

Final state: `https://github.com/ofaaa008/X6850-Dumps`, private, commit
`2cecdcb`, 9 commits, 10.277 tracked files, 3.494 GiB of content, 907 MB git
repo, 7 LFS objects totalling 435 MiB.

Compared entry by entry against `irtyzzx/LI7-Dumps`: system 4332 vs 4300,
vendor 5000 vs 4466, vendor_boot 664 vs 679, vendor_dlkm 219 vs 221, boot 6 vs
6, tr_mi 7 vs 7, odm 8 vs 8. Both of our trees were checked against the dump
itself and match exactly (system 4018 files + 314 symlinks, vendor 4271 + 729).
The reference's separate `odm/` is `vendor/odm/` here, which is where this
device mounts it. No `bootRE/`: this device has no recovery partition at all.

Three failures were hit and fixed while pushing, in order:

1. `HTTP 408` on a 1.9 GB push of the vendor tree. Splitting per partition was
   not enough; each tree is now cut into <= 400 MiB chunks by a size-aware
   planner that recurses into directories until they fit and never splits a
   file. The successful run took 11 push steps.
2. A stale ref made one push fail with "cannot lock ref"; the remote had
   actually accepted the previous commit, so a fetch and retry was enough. The
   tool now force-pushes only the first step.
3. `tr_*` were missing entirely: `expand_trees` only looked at directories
   already extracted in the dump, but the tr_* partitions exist only as
   `super_parts/*_a.img`. Fixed by building the candidate set from both sources.

Verified on the remote afterwards: HEAD matches local, every top-level entry
present, LFS object resolvable through the batch API (`has download action:
True`), `git lfs fsck --pointers` clean, largest non-LFS blob 48.4 MB.

Deliberate difference from the reference repo: `tee.img` and `tkv.img` are not
published, per the earlier instruction not to publish them. Flipping that is a
one-line change to DENY, left for the user to decide.

## Pre-flight before renting a build machine

The tree had never been compiled and the only machine available (Ryzen 5 5500GT,
8 GB) cannot build Android 16. Rather than discover breakage on a paid server,
added `tools/preflight.py` (15 checks) and fixed what it found:

- `BOARD_SUPER_PARTITION_main_GROUP_SIZE` was missing. `lpdump` reports the
  stock group limit as 10173579264 bytes for both main_a and main_b; without it
  lpmake has no budget and the build aborts before compiling anything.
- `sepolicy/private` and `sepolicy/public` were referenced by BoardConfig but
  did not exist. Both are now present with a README explaining why they are
  empty (the build fails on a missing directory).
- `BOARD_VENDOR := Infinix` in lineage_X6850.mk was wrong on two counts: the
  reference X6882 tree does not set it at all, and a capitalised value would
  produce `vendor/Infinix/...` if anything ever used it as a path. Removed.
- `PRODUCT_MODEL` said "Infinix Note 40 Pro" while stock
  `ro.product.vendor.model` is "Infinix X6850". Aligned to the stock value.

Two bugs in preflight itself were found by running it: an unterminated loop on
`PRODUCT_COPY_FILES += \` (searching for the newline from the newline itself),
and SYMLINK targets being device-absolute (`/vendor/bin/x`) rather than
partition-relative.

Also measured what a build actually needs from the 11 GB dump: only `vendor`
(3620 entries, 1696 MiB), `system_ext` (592, 343 MiB) and `vendor_dlkm`
(215, 36 MiB) are referenced by proprietary-files.txt — 2.0 GiB total, not
11 GB. `tools/server-build.sh` rsyncs exactly those three.

Both trees are now in git and pushed private:
`ofaaa008/android_device_infinix_X6850` (63 files) and
`ofaaa008/android_device_infinix_X6850-kernel` (446 files, 93 MB).
