#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Fill a `X6850-kernel` prebuilt directory from a firmware dump.
#
# Produces exactly what BoardConfig.mk expects:
#   Image.gz                 kernel from boot.img
#   dtb/01_dtbdump_MT6789.dtb appended DT from vendor_boot.img
#   dtbo.img                 stock DTBO container
#   ramdisk/*.ko modules.load        vendor_boot ramdisk modules
#   vendor_dlkm/*.ko modules.load    vendor_dlkm modules
#   boot-info.json, vendor_boot-info.json
#
# Usage:
#   tools/populate-kernel-tree.sh <dump-dir> <kernel-dir>
#
# <dump-dir> is either the canonical layout (`<dump>/images/boot.img`) or a
# directory of images. Nothing is written outside <kernel-dir>.

set -euo pipefail

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DUMP=${1:-}
OUT=${2:-}

log() { printf '%s\n' "$*" >&2; }
die() { log "error: $*"; exit 1; }

[ -n "$DUMP" ] && [ -n "$OUT" ] || { sed -n '4,20p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
[ -d "$DUMP" ] || die "no such dump dir: $DUMP"

find_img() { # find_img <name>
    for cand in "$DUMP/images/$1" "$DUMP/$1"; do
        [ -f "$cand" ] && { printf '%s' "$cand"; return 0; }
    done
    return 1
}

BOOT=$(find_img boot.img) || die "boot.img not found under $DUMP"
VENDOR_BOOT=$(find_img vendor_boot.img) || die "vendor_boot.img not found under $DUMP"

WORK=$(mktemp -d "${TMPDIR:-/tmp}/x6850-kernel.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$OUT"

log "unpacking boot.img"
python3 "$SELF_DIR/unpack-boot.py" "$BOOT" "$WORK/boot" >/dev/null
cp "$WORK/boot/Image.gz" "$OUT/Image.gz"
cp "$WORK/boot/boot-info.json" "$OUT/boot-info.json"

log "unpacking vendor_boot.img"
python3 "$SELF_DIR/unpack-boot.py" "$VENDOR_BOOT" "$WORK/vendor_boot" >/dev/null
cp "$WORK/vendor_boot/boot-info.json" "$OUT/vendor_boot-info.json"

if [ -f "$WORK/vendor_boot/dtb/dtb.img" ]; then
    mkdir -p "$OUT/dtb"
    cp "$WORK/vendor_boot/dtb/dtb.img" "$OUT/dtb/01_dtbdump_MT6789.dtb"
fi

if DTBO=$(find_img dtbo.img); then
    cp "$DTBO" "$OUT/dtbo.img"
fi

# The vendor_boot ramdisk is one or more cpio fragments; the modules live in
# whichever fragment carries lib/modules.
log "unpacking vendor_boot ramdisk"
rm -rf "$WORK/rd"
for frag in "$WORK"/vendor_boot/ramdisk/*.cpio "$WORK"/vendor_boot/vendor_ramdisk.img; do
    [ -f "$frag" ] || continue
    python3 "$SELF_DIR/unpack-ramdisk.py" "$frag" "$WORK/rd" >/dev/null 2>&1 || true
    [ -d "$WORK/rd/lib/modules" ] && break
done

rm -rf "$OUT/ramdisk"
if [ -d "$WORK/rd/lib/modules" ]; then
    mkdir -p "$OUT/ramdisk"
    cp -a "$WORK/rd/lib/modules/." "$OUT/ramdisk/"
    rm -f "$OUT/ramdisk/modules.load.recovery"
    log "  ramdisk modules: $(find "$OUT/ramdisk" -name '*.ko' | wc -l)"
else
    log "  warning: no lib/modules in the vendor_boot ramdisk"
fi

rm -rf "$OUT/vendor_dlkm"
if [ -d "$DUMP/vendor_dlkm/lib/modules" ]; then
    mkdir -p "$OUT/vendor_dlkm"
    cp -a "$DUMP/vendor_dlkm/lib/modules/." "$OUT/vendor_dlkm/"
    log "  vendor_dlkm modules: $(find "$OUT/vendor_dlkm" -name '*.ko' | wc -l)"
elif VDLKM=$(find_img vendor_dlkm.img); then
    log "extracting vendor_dlkm.img"
    python3 "$SELF_DIR/extract-partition.py" "$VDLKM" "$WORK/vdlkm" >/dev/null
    mkdir -p "$OUT/vendor_dlkm"
    cp -a "$WORK/vdlkm/lib/modules/." "$OUT/vendor_dlkm/"
    log "  vendor_dlkm modules: $(find "$OUT/vendor_dlkm" -name '*.ko' | wc -l)"
else
    log "  warning: vendor_dlkm modules not found"
fi

# A modules.load entry with no matching file breaks the build, so check now.
status=0
for list in ramdisk vendor_dlkm; do
    [ -f "$OUT/$list/modules.load" ] || continue
    while read -r mod; do
        [ -n "$mod" ] || continue
        if [ ! -f "$OUT/$list/$mod" ]; then
            log "  error: $list/modules.load lists $mod but the file is missing"
            status=1
        fi
    done < "$OUT/$list/modules.load"
done

log ""
log "kernel tree: $OUT"
log "  kernel:   $(python3 "$SELF_DIR/kernel-version.py" "$OUT/Image.gz" 2>/dev/null || echo unknown)"
log "  modules:  $(python3 "$SELF_DIR/kernel-version.py" --vermagic \
    "$(find "$OUT/vendor_dlkm" -name '*.ko' -print -quit)" 2>/dev/null || echo unknown)"
exit "$status"
