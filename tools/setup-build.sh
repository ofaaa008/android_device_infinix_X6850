#!/bin/bash
#
# Prepare a freshly synced LineageOS 23.2 tree to build for the Infinix Note 40
# Pro 4G (X6850).
#
# The three X6850 repositories are cloned by tools/local_manifest.xml. This
# script then re-applies the two things that live outside of them:
#
#   1. hardware/mediatek/wpa_supplicant_8_lib — LineageOS' hardware/mediatek has
#      no lib_driver_cmd_mt66xx, but the stock wpa_supplicant blob needs it. The
#      sources are kept in tools/hardware-mediatek/ in this repository.
#   2. vendor/lineage-priv/keys — the signing keys. They are generated once and
#      must be reused for every build, otherwise updates cannot be installed over
#      each other.
#
# Usage:
#   tools/setup-build.sh [KEYS_TARBALL]
#
# KEYS_TARBALL is optional: point it at a backup of vendor/lineage-priv/keys
# (the .pk8 and .x509.pem files) to restore the keys used by the previous build.
# Without it, keys are generated if they are missing.
#
set -euo pipefail

DT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ROOT=$(cd "$DT/../../.." && pwd)
KEYS_TARBALL=${1:-}

say() { printf '\n=== %s\n' "$1"; }

say "tree layout"
if [ ! -f "$ROOT/build/envsetup.sh" ]; then
    echo "$ROOT is not a LineageOS tree (no build/envsetup.sh)" >&2
    echo "this script is meant to run inside a synced tree, not a bare checkout" >&2
    exit 1
fi
for p in "$DT" "$ROOT/device/infinix/X6850-kernel" "$ROOT/vendor/infinix/X6850"; do
    if [ ! -d "$p" ]; then
        echo "missing $p" >&2
        echo "add tools/local_manifest.xml to .repo/local_manifests/ and re-run repo sync" >&2
        exit 1
    fi
    echo "ok  ${p#$ROOT/}"
done

say "hardware/mediatek wpa_supplicant sources"
WPA_SRC=$DT/tools/hardware-mediatek/wpa_supplicant_8_lib
WPA_DST=$ROOT/hardware/mediatek/wpa_supplicant_8_lib
if [ -d "$ROOT/hardware/mediatek" ]; then
    if [ -f "$WPA_DST/Android.bp" ]; then
        echo "already installed"
    else
        mkdir -p "$WPA_DST"
        cp -a "$WPA_SRC"/. "$WPA_DST"/
        # Kept as a template in this repository: an Android.bp under tools/
        # would be picked up by Soong and define lib_driver_cmd_mt66xx twice.
        mv "$WPA_DST/Android.bp.template" "$WPA_DST/Android.bp"
        echo "installed lib_driver_cmd_mt66xx sources"
    fi
else
    echo "hardware/mediatek is not synced, skipping" >&2
fi

say "signing keys"
KEYS=$ROOT/vendor/lineage-priv/keys
if ls "$KEYS"/*.pk8 >/dev/null 2>&1; then
    echo "already present ($(ls "$KEYS"/*.pk8 | wc -l) keys)"
elif [ -n "$KEYS_TARBALL" ] && [ -f "$KEYS_TARBALL" ]; then
    mkdir -p "$KEYS"
    tar xzf "$KEYS_TARBALL" -C "$KEYS"
    echo "restored from $KEYS_TARBALL"
else
    if [ ! -d "$KEYS" ]; then
        git clone https://github.com/DAFTBOT1/android_vendor_lineage-priv_keys "$KEYS"
    fi
    if ! python3 -c 'import OpenSSL, cryptography' 2>/dev/null; then
        echo "pyOpenSSL and cryptography are required:" >&2
        echo "  pip install --user --break-system-packages pyOpenSSL cryptography" >&2
        exit 1
    fi
    (cd "$KEYS" && ./gen_keys.py)
    echo "generated $(ls "$KEYS"/*.pk8 | wc -l) keys"
    echo "BACK THESE UP: without them, future builds cannot update over this one"
fi

say "build helper"
cat > "$ROOT/build.sh" << 'EOF'
#!/bin/bash
set -e
cd "$(dirname "${BASH_SOURCE[0]}")"
source build/envsetup.sh
lunch lineage_X6850-bp4a-userdebug
m bacon
EOF
chmod +x "$ROOT/build.sh"
echo "wrote $ROOT/build.sh"

say "ready"
cat << EOF
Build with:

    cd $ROOT
    bash build.sh 2>&1 | tee build.log

Watch it live from another shell:

    tail -f $ROOT/build.log

The release has to be bp4a: frameworks/hardware/interfaces/automotive/power/aidl
declares min_sdk_version 36, which ap3a (SDK 35) cannot satisfy.
EOF
