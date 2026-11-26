#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Push the device tree, the kernel tree and the blob sources to the rented
# build machine, then build the images there.
#
#   tools/server-build.sh user@server [target]
#
# `target` defaults to the images needed for a first boot:
#   bootimage vendor_bootimage dtboimage systemimage vendorimage
#   productimage system_extimage vendor_dlkmimage odm_dlkmimage
#
# Only the partitions that proprietary-files.txt actually references are sent
# (vendor, system_ext, vendor_dlkm = about 2.0 GiB), not the whole 11 GB dump.
# Set SEND_ALL=1 to rsync the complete dump instead.

set -euo pipefail

SERVER="${1:?usage: tools/server-build.sh user@host [make-target]}"
TARGET="${2:-bootimage vendor_bootimage dtboimage systemimage vendorimage productimage system_extimage vendor_dlkmimage odm_dlkmimage}"

HERE="$(cd "$(dirname "$0")" && pwd)"
TREE="$(dirname "$HERE")"
KERNEL="${KERNEL:-$TREE-kernel}"
DUMP="${DUMP:-$HOME/firmware/x6850}"
REMOTE_ROOT="${REMOTE_ROOT:-android}"

log() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }

ssh "$SERVER" 'mkdir -p ~/android/device/infinix ~/dump'

log "Sending device tree"
rsync -a --delete --exclude '.work' --exclude '.git' \
    "$TREE/" "$SERVER:~/android/device/infinix/X6850/"

log "Sending kernel tree"
rsync -a --delete --exclude '.git' \
    "$KERNEL/" "$SERVER:~/android/device/infinix/X6850-kernel/"

log "Sending blob sources"
if [ "${SEND_ALL:-0}" = 1 ]; then
    rsync -a --info=progress2 --exclude 'super.raw.img' --exclude 'images' \
        "$DUMP/" "$SERVER:~/dump/"
else
    for part in vendor system_ext vendor_dlkm; do
        [ -d "$DUMP/$part" ] || { log "missing $DUMP/$part"; exit 1; }
        rsync -a --delete "$DUMP/$part/" "$SERVER:~/dump/$part/"
    done
fi

log "Building $TARGET"
ssh "$SERVER" "cd ~/android && set -e
    . build/envsetup.sh
    lunch lineage_X6850-userdebug
    if [ ! -d vendor/infinix/X6850 ]; then
        cd device/infinix/X6850 && ./extract-files.py ~/dump && cd ~/android
    fi
    make -j\$(nproc) $TARGET"

log "Images are in ~/android/out/target/product/X6850/"