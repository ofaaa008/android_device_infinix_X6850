#!/bin/bash
#
# Regenerate the vendor blob tree for the X6850 from a local dump, then
# re-apply the parts that extract_utils always overwrites.
#
# The vendor tree is committed to ofaaa008/proprietary_vendor_infinix, so this
# only has to run when proprietary-files.txt or extract-files.py changes.
#
# Usage:
#   tools/regenerate-vendor.sh [DUMP_DIR]
#
# DUMP_DIR defaults to ~/dump and must contain vendor/, system_ext/ and the
# other partition trees (the layout tools/extract-firmware.sh produces).
#
set -euo pipefail

DT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ROOT=$(cd "$DT/../../.." && pwd)
DUMP=${1:-$HOME/dump}

EXTRACT_UTILS=${EXTRACT_UTILS:-$ROOT/tools/extract-utils}
if [ ! -d "$EXTRACT_UTILS/extract_utils" ]; then
    echo "extract-utils not found at $EXTRACT_UTILS" >&2
    echo "clone https://github.com/LineageOS/android_tools_extract-utils into tools/extract-utils" >&2
    exit 1
fi
if [ ! -d "$DUMP/vendor" ]; then
    echo "$DUMP does not look like a dump (no vendor/)" >&2
    exit 1
fi

# extract_utils writes to <root>/vendor/infinix/X6850. Depending on the checkout
# that is either the vendor repository itself (a full LineageOS tree) or a
# directory next to it (a DumprX-style working copy).
GEN=$ROOT/vendor/infinix/X6850
if [ -d "$ROOT/vendor/infinix/X6850/.git" ]; then
    VENDOR=$GEN
elif [ -d "$ROOT/vendor/infinix/.git" ]; then
    VENDOR=$ROOT/vendor/infinix
else
    echo "no vendor repository under $ROOT/vendor/infinix" >&2
    exit 1
fi

echo "=== extracting from $DUMP"
(cd "$DT" && PYTHONPATH=$EXTRACT_UTILS python3 extract-files.py "$DUMP")

if [ "$GEN" != "$VENDOR" ]; then
    echo "=== flattening into $VENDOR"
    mkdir -p "$VENDOR/proprietary"
    rsync -a "$GEN/proprietary/" "$VENDOR/proprietary/"
    cp "$GEN/Android.bp" "$GEN/Android.mk" "$GEN/BoardConfigVendor.mk" "$GEN/X6850-vendor.mk" "$VENDOR/"
    rm -rf "$GEN"
fi

echo "=== re-applying the radio registration"

# The OTA needs the partitions listed, and the images registered so they end up
# in RADIO/ of the target files package. add-radio-file is only defined after
# definitions.mk is loaded, so the calls have to live in Android.mk and not in
# the board config.
cat > "$VENDOR/BoardConfigVendor.mk" << 'EOF'
#
# Automatically generated file. DO NOT MODIFY
#

# Radio/firmware images shipped in radio/ (from the X6850 15.1.2.180SP05
# package). Registered as A/B partitions so the OTA engine updates them.
# tee/tkv are deliberately absent (device-unique, never published).
# The images themselves are registered in Android.mk, where the add-radio-file
# helper is available (it is not defined during the board config phase).
AB_OTA_PARTITIONS += \
    dpm \
    gz \
    lk \
    logo \
    mcupm \
    md1img \
    pi_img \
    scp \
    spmfw \
    sspm
EOF

if ! grep -q 'add-radio-file,radio/dpm.img' "$VENDOR/Android.mk"; then
    cat >> "$VENDOR/Android.mk" << 'EOF'

# Radio/firmware images shipped in radio/ (from the X6850 15.1.2.180SP05
# package). They are copied to RADIO/ in the target files package and used as
# the A/B payloads for the matching partitions.
LOCAL_PATH := $(call my-dir)

$(call add-radio-file,radio/dpm.img)
$(call add-radio-file,radio/gz.img)
$(call add-radio-file,radio/lk.img)
$(call add-radio-file,radio/logo.img)
$(call add-radio-file,radio/mcupm.img)
$(call add-radio-file,radio/md1img.img)
$(call add-radio-file,radio/pi_img.img)
$(call add-radio-file,radio/scp.img)
$(call add-radio-file,radio/spmfw.img)
$(call add-radio-file,radio/sspm.img)
EOF
fi

echo "=== result"
echo "    radio images: $(ls "$VENDOR/radio" | wc -l)"
echo "    radio rules:  $(grep -c 'add-radio-file,' "$VENDOR/Android.mk")"
echo "    blobs:        $(find "$VENDOR/proprietary" -type f | wc -l)"
echo "    dup modules:  $(grep -oP '^    name: "\K[^"]+' "$VENDOR/Android.bp" | sort | uniq -d | wc -l)"
echo
echo "Review with 'git -C $VENDOR status', then commit and push."
