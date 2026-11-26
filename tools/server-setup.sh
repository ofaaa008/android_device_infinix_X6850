#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# One-time preparation of a rented build machine for LineageOS 23.2.
# Run this ON THE SERVER, from a checkout of the device tree:
#
#   ssh user@server
#   git clone https://github.com/ofaaa008/android_device_infinix_X6850
#   cd android_device_infinix_X6850 && tools/server-setup.sh
#
# It installs the toolchain, initialises the LineageOS 23.2 manifest and syncs
# it. The sync is the long part (roughly 250 GB and a few hours); everything
# after it is minutes.
#
# Requirements: Ubuntu 22.04 or 24.04, 250 GB free, 16 GB RAM (32 GB better),
# 8+ cores. The 8 GB / Ryzen 5 5500GT workstation is not enough, which is why
# this script exists.

set -euo pipefail

MANIFEST="${MANIFEST:-https://github.com/LineageOS/android.git}"
BRANCH="${BRANCH:-lineage-23.2}"
ROOT="${ROOT:-$HOME/android}"
JOBS="${JOBS:-$(nproc)}"

log() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }

if [ "$(id -u)" -ne 0 ]; then
    SUDO=sudo
else
    SUDO=
fi

log "Installing build dependencies"
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq \
    bc bison build-essential ccache curl flex g++-multilib \
    gcc-multilib git git-lfs gnupg gperf imagemagick \
    lib32readline-dev lib32z1-dev libelf-dev liblz4-tool \
    libsdl1.2-dev libssl-dev libxml2 libxml2-utils lzop \
    pngcrush rsync schedtool squashfs-tools xsltproc zip zlib1g-dev \
    libncurses-dev python3 python3-pip python3-venv \
    libgtk-3-dev libgl1-mesa-dev libpulse-dev libasound2-dev \
    openjdk-21-jdk

log "Installing repo"
if ! command -v repo >/dev/null 2>&1; then
    curl -fsSL https://storage.googleapis.com/git-repo-downloads/repo \
        -o /usr/local/bin/repo
    $SUDO chmod a+x /usr/local/bin/repo
fi

log "Configuring git"
git config --global user.name  "${GIT_USER_NAME:-builder}"
git config --global user.email "${GIT_USER_EMAIL:-builder@localhost}"
git config --global color.ui false
git config --global http.postBuffer 1048576000

log "Initialising $MANIFEST ($BRANCH) in $ROOT"
mkdir -p "$ROOT"
cd "$ROOT"
if [ ! -d .repo ]; then
    repo init -u "$MANIFEST" -b "$BRANCH" --git-lfs --depth=1
fi

log "Syncing (this takes hours on a first run)"
repo sync -c -j"$JOBS" --force-sync --no-clone-bundle --current-branch

log "Done. Next: tools/server-build.sh from the workstation"