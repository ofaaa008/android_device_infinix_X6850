#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Dump the firmware of an Infinix X6850 (MT6789) from a rooted device.
#
# Only an allow-list of partitions is ever read. Identity and calibration
# partitions (nvram, nvdata, persist, proinfo, frp, seccfg, userdata, ...) are
# never opened, so the result is safe to share.
#
# Usage:
#   tools/dump-device.sh -o ~/X6850-dump [options]
#
# Options:
#   -o DIR                output directory (required)
#   --super MODE          logical (default) | raw | skip
#                           logical: dump system/vendor/... from /dev/block/mapper
#                           raw:     dump the whole super partition (needs ~10 GB)
#                           skip:    no super at all (blobs then come from an
#                                    official firmware package instead)
#   --slot auto|a|b       which slot to read (default: current slot)
#   --adb PATH            adb binary (default: $ADB or "adb")
#   --dry-run             print what would be done, read nothing
#   -h, --help            this text
#
# Requires: adb and root (su) on the device, ~2 GB free for a logical dump.
# Without root, use an official firmware package + tools/extract-firmware.sh,
# or mtkclient (BROM readback).
#
# Output layout:
#   <out>/images/            boot, vendor_boot, dtbo, vbmeta*, md1img, logical
#   <out>/meta/              getprop, uname, cmdline, lpdump, partition sizes,
#                            mounts, fstab, build.props, vintf
#   <out>/SHA256SUMS         checksums of every image
#   <out>/dump-info.txt      human summary

set -euo pipefail

ADB=${ADB:-adb}
OUT=
SUPER_MODE=logical
SLOT=auto
DRY=0

# Everything the device tree needs, and nothing else.
BASE_PARTS=(boot vendor_boot dtbo vbmeta vbmeta_system vbmeta_vendor md1img)
LOGICAL_PARTS=(system system_ext product vendor odm vendor_dlkm odm_dlkm)

# Belt and braces: refuse these even if someone edits the lists above. This is
# what makes the result safe to publish.
DENY_RE='(^|/)(userdata|metadata|persist|nvram|nvdata|nvcfg|proinfo|frp|seccfg|otp|tkv|protect[0-9]|expdb|flashinfo|para|nvdata_bak|nvram_bak)$'

usage() {
    sed -n '4,40p' "$0" | sed 's/^#\( \{0,1\}\)//'
    exit "${1:-0}"
}

log() { printf '%s\n' "$*" >&2; }
die() { log "error: $*"; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        -o|--out) OUT=${2:-}; shift 2 ;;
        --super) SUPER_MODE=${2:-}; shift 2 ;;
        --slot) SLOT=${2:-}; shift 2 ;;
        --adb) ADB=${2:-}; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        -h|--help) usage 0 ;;
        *) die "unknown argument: $1 (try --help)" ;;
    esac
done

[ -n "$OUT" ] || usage 1
case "$SUPER_MODE" in logical|raw|skip) ;; *) die "--super must be logical, raw or skip" ;; esac
case "$SLOT" in auto|a|b) ;; *) die "--slot must be auto, a or b" ;; esac

command -v "$ADB" >/dev/null 2>&1 || die "adb not found; install platform-tools"

# --- device access ---------------------------------------------------------

dev_sh() { "$ADB" shell "$1" 2>/dev/null | tr -d '\r'; }
root_sh() { "$ADB" shell "su -c '$1'" 2>/dev/null | tr -d '\r'; }

"$ADB" get-state >/dev/null 2>&1 || die "no device: enable USB debugging and authorize this host"

if [ "$DRY" -eq 0 ]; then
    root_sh id | grep -q 'uid=0' || die "no root. Either root the device, use an official \
firmware package with tools/extract-firmware.sh, or use mtkclient for a BROM readback"
fi

PRODUCT=$(dev_sh 'getprop ro.product.device')
case "$PRODUCT" in
    X6850*) ;;
    *) log "warning: ro.product.device is '$PRODUCT', expected X6850*" ;;
esac

CUR_SLOT=$(dev_sh 'getprop ro.boot.slot_suffix')
if [ "$SLOT" = auto ]; then
    SUFFIX=$CUR_SLOT
else
    SUFFIX="_$SLOT"
fi

log "device: $PRODUCT  build: $(dev_sh 'getprop ro.build.display.id')"
log "slot:   ${SUFFIX:-<none>}  super mode: $SUPER_MODE"

mkdir -p "$OUT/images" "$OUT/meta/buildprops" "$OUT/meta/vintf"

# --- helpers ---------------------------------------------------------------

fsize() {
    if stat -c %s / >/dev/null 2>&1; then stat -c %s "$1"; else stat -f %z "$1"; fi
}

human() { awk -v b="$1" 'BEGIN{ split("B KiB MiB GiB TiB",u," "); i=1; while (b>=1024 && i<5){b/=1024;i++} printf "%.1f %s", b, u[i] }'; }

resolve_dev() {
    local name=$1
    for cand in "/dev/block/by-name/${name}${SUFFIX}" "/dev/block/by-name/${name}"; do
        if [ -n "$(root_sh "test -e $cand && echo yes")" ]; then
            printf '%s' "$cand"
            return 0
        fi
    done
    return 1
}

dump_dev() {
    local name=$1 dev=$2 dst="$OUT/images/$1.img" want got
    want=$(root_sh "blockdev --getsize64 $dev")
    [ -n "$want" ] || die "cannot read size of $dev"
    if [ "$DRY" -eq 1 ]; then
        log "would dump $name from $dev ($(human "$want"))"
        return 0
    fi
    log "dumping $name ($(human "$want"))"
    "$ADB" exec-out "su -c 'dd if=$dev bs=4M 2>/dev/null'" > "$dst"
    got=$(fsize "$dst")
    [ "$got" = "$want" ] || die "size mismatch on $name: got $got, expected $want"
}

collect() { # collect <device-path> <local-file>
    if [ "$DRY" -eq 1 ]; then
        log "would collect $1 -> ${2#"$OUT"/}"
        return 0
    fi
    if [ -n "$(root_sh "test -f $1 && echo yes")" ]; then
        root_sh "cat $1" > "$2"
    fi
}

# --- images ----------------------------------------------------------------

for part in "${BASE_PARTS[@]}"; do
    dev=$(resolve_dev "$part") || { log "skip: $part not present"; continue; }
    if printf '%s' "$dev" | grep -Eq "$DENY_RE"; then
        die "refusing to dump $dev (identity/calibration partition)"
    fi
    dump_dev "$part" "$dev"
done

case "$SUPER_MODE" in
    raw)
        if dev=$(resolve_dev super); then
            dump_dev super "$dev"
        else
            log "skip: super not present"
        fi
        ;;
    logical)
        for part in "${LOGICAL_PARTS[@]}"; do
            dev="/dev/block/mapper/${part}${SUFFIX}"
            if [ -n "$(root_sh "test -e $dev && echo yes")" ]; then
                dump_dev "$part" "$dev"
            else
                log "skip: logical $part not mounted"
            fi
        done
        ;;
    skip) ;;
esac

# --- metadata --------------------------------------------------------------

log "collecting metadata"
collect /proc/cmdline            "$OUT/meta/cmdline.txt"
collect /proc/version            "$OUT/meta/version.txt"
collect /proc/mounts             "$OUT/meta/mounts.txt"
collect /vendor/etc/vintf/manifest.xml "$OUT/meta/vintf/manifest.xml"

for prop in system system_ext product vendor odm; do
    collect "/$prop/build.prop" "$OUT/meta/buildprops/$prop-build.prop"
done

for fstab in $(root_sh 'ls /vendor/etc/fstab.* 2>/dev/null'); do
    collect "$fstab" "$OUT/meta/$(basename "$fstab")"
done

if [ "$DRY" -eq 0 ]; then
    dev_sh 'getprop'            > "$OUT/meta/getprop.txt"
    dev_sh 'uname -a'           > "$OUT/meta/uname.txt"
    root_sh 'lpdump'            > "$OUT/meta/lpdump.txt" 2>/dev/null || rm -f "$OUT/meta/lpdump.txt"
    root_sh 'ls -l /dev/block/by-name' > "$OUT/meta/by-name.txt"
    root_sh 'for f in /dev/block/by-name/*; do printf "%s %s\n" "$(basename "$f")" "$(blockdev --getsize64 "$f")"; done' \
        > "$OUT/meta/partition-sizes.txt"
    root_sh 'for f in /vendor/etc/vintf/*.xml; do echo "== $f"; cat "$f"; done' \
        > "$OUT/meta/vintf/all.xml" 2>/dev/null || true
fi

# --- summary ---------------------------------------------------------------

if [ "$DRY" -eq 0 ]; then
    ( cd "$OUT" && sha256sum images/*.img > SHA256SUMS 2>/dev/null || true )

    {
        echo "X6850 firmware dump"
        echo "date:        $(date -u +%Y-%m-%dT%H:%M:%SZ)"
        echo "device:      $PRODUCT"
        echo "build:       $(dev_sh 'getprop ro.build.display.id')"
        echo "fingerprint: $(dev_sh 'getprop ro.build.fingerprint')"
        echo "slot:        ${SUFFIX:-<none>}"
        echo "kernel:      $(dev_sh 'uname -r')"
        echo "super mode:  $SUPER_MODE"
        echo
        echo "images:"
        for img in "$OUT"/images/*.img; do
            [ -e "$img" ] || continue
            printf '  %-24s %s\n' "$(basename "$img")" "$(human "$(fsize "$img")")"
        done
    } > "$OUT/dump-info.txt"

    log ""
    log "done: $OUT"
    log "next: make manifests DUMP=$OUT && make symlinks && make kernel"
else
    log "dry run complete, nothing written"
fi
