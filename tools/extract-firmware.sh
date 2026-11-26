#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Turn an official X6850 firmware package into a dump directory that
# tools/gen-proprietary-files.py and tools/extract-dump.py can read.
#
# Usage:
#   tools/extract-firmware.sh <package-or-directory> <outdir>
#
# Accepts:
#   *.zip            Transsion/Infinix firmware zip (payload.bin or raw images)
#   payload.bin      OTA payload
#   super.img        super partition (sparse or raw)
#   *.img            raw partition images
#   a directory      copies/expands whatever it contains
#
# Output: <outdir>/images/<partition>.img plus <outdir>/meta/ if present.
#
# Tools: unzip, python3 + payload_dumper (pip install payload_dumper),
#        simg2img and lpunpack (AOSP system/extras/partition_tools).

set -euo pipefail

SRC=${1:-}
DST=${2:-}

log() { printf '%s\n' "$*" >&2; }
die() { log "error: $*"; exit 1; }

[ -n "$SRC" ] && [ -n "$DST" ] || { sed -n '4,19p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
[ -e "$SRC" ] || die "no such file or directory: $SRC"

mkdir -p "$DST/images"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/x6850-fw.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

found=0

is_sparse() { [ "$(od -An -tx1 -N4 "$1" | tr -d ' \n')" = "3aff26ed" ]; }

dump_payload() {
    local payload=$1
    local outdir=$2
    if command -v payload_dumper >/dev/null 2>&1; then
        payload_dumper --out "$outdir" "$payload"
    elif python3 -c 'import payload_dumper' >/dev/null 2>&1; then
        python3 -m payload_dumper --out "$outdir" "$payload"
    elif command -v payload-dumper-go >/dev/null 2>&1; then
        payload-dumper-go -o "$outdir" "$payload"
    else
        die "payload_dumper missing: pip install payload_dumper"
    fi
}

unpack_super() {
    local super=$1
    local outdir=$2
    local raw=$super
    if is_sparse "$super"; then
        command -v simg2img >/dev/null 2>&1 || die "sparse super.img needs simg2img (android-sdk-libsparse-utils)"
        raw="$WORK/super.raw.img"
        log "unsparsing super.img"
        simg2img "$super" "$raw"
    fi
    if command -v lpunpack >/dev/null 2>&1; then
        log "unpacking super.img"
        lpunpack --slot=0 "$raw" "$outdir"
    else
        die "lpunpack missing: build it from AOSP system/extras/partition_tools, or extract a payload.bin instead"
    fi
}

handle_dir() {
    local dir=$1
    local f
    for f in "$dir"/*; do
        [ -e "$f" ] || continue
        handle_file "$f"
    done
}

handle_file() {
    local f=$1
    case "$f" in
        *.zip)
            log "opening $(basename "$f")"
            unzip -q -o "$f" -d "$WORK/zip"
            handle_dir "$WORK/zip"
            ;;
        *.ozip|*.ofp)
            die "$(basename "$f") is an encrypted Oppo/Transsion package; use the plain .zip firmware or dump the device"
            ;;
        payload.bin|*/payload.bin)
            log "extracting payload.bin"
            dump_payload "$f" "$WORK/payload"
            handle_dir "$WORK/payload"
            ;;
        super.img|*/super.img)
            unpack_super "$f" "$DST/images"
            found=1
            ;;
        *.img)
            cp -f "$f" "$DST/images/"
            found=1
            ;;
        *.txt|*.md|*.json)
            mkdir -p "$DST/meta"
            cp -f "$f" "$DST/meta/"
            ;;
        *)
            log "ignoring $(basename "$f")"
            ;;
    esac
}

if [ -d "$SRC" ]; then
    handle_dir "$SRC"
else
    handle_file "$SRC"
fi

[ "$found" -eq 1 ] || die "no images found in $SRC"

# A payload dump names files after partitions; a raw super gives the same.
if [ -f "$DST/images/vbmeta.img" ] && [ -f "$DST/images/boot.img" ]; then
    log "boot/vbmeta present"
else
    log "warning: boot.img or vbmeta.img missing; the dump may be OTA-only"
fi

log ""
log "images in $DST/images:"
ls -lh "$DST/images" | sed 's/^/  /' >&2

log ""
log "next: make manifests DUMP=$DST"
