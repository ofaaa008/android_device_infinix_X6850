#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild the blob manifest from an extracted super-image dump.

tools/gen-proprietary-files.py reads a dump that is already laid out as
`<dump>/vendor/...`, `<dump>/system_ext/...`. A super image instead yields
`super_parts/vendor_a.img` plus an extracted tree, so this script walks the
extracted tree and emits the same companion outputs:

    proprietary-files.txt      blob manifest (vendor, vendor_dlkm,
                               odm_dlkm, system_ext)
    vendor/symlinks.json       real file -> link paths
    vendor/system-tree.json    partition -> names of the files we keep
    vendor/dump-info.json      build id, kernel, super geometry

The manifest is curated, not a raw file listing: OEM apps, RROs, framework
jars, preloaded media and the product partition are dropped because
LineageOS builds its own and shipping them adds gigabytes and breaks the
build. Hardware blobs are kept, including `vendor/app/mcRegistry` (the
Trustonic TA binaries keymaster loads) which an earlier revision missed.

Usage:
    tools/manifest-from-tree.py <dump-dir> [--tree DIR] [--out DEVICE_DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys

PARTITIONS = ("vendor", "vendor_dlkm", "odm_dlkm", "system_ext")
SLOT_SUFFIX = "_a"

# Paths the Android build regenerates for every image. Extracting them from a
# dump would fight the build system and ship stale properties.
GENERATED_PATHS = (
    "/build.prop",
    "/etc/build.prop",
    "/etc/fs_config_dirs",
    "/etc/fs_config_files",
    "/etc/NOTICE.xml.gz",
)
GENERATED_SUFFIXES = (".fsv_meta",)

# Partition-relative trees that hold OEM apps, RROs, framework jars, preloaded
# media and locale assets. LineageOS ships its own equivalents.
DENY_PARTITION_PREFIXES = {
    "vendor": (
        "app/",
        "data/",
        "overlay/",
        "framework/",
        "media/",
        "res/",
        "prebuilt_fuzzer",
    ),
    "system_ext": (
        "app/",
        "priv-app/",
        "framework/",
        "apex/",
        "usp/",
        "overlay/",
        "media/",
        "usr/",
    ),
}

# ... except these subtrees, which look like apps but are hardware blobs.
ALLOW_PARTITION_PREFIXES = {
    "vendor": ("app/mcRegistry/",),
}

# Same denials as tools/gen-proprietary-files.py: identity, calibration and
# per-device state that must never reach a redistributable vendor tree.
DENY_SUBSTRINGS = (
    "/nvram/",
    "/nvdata/",
    "/nvcfg/",
    "/persist/",
    "/proinfo",
    "/frp/",
    "/seccfg/",
    "/tkv/",
    "/tee/",
    "/userdata/",
    "/fstab.",
    "/media/0/",
    "/mnt/vendor/",
    "/etc/selinux/",
    "/etc/passwd",
    "/etc/group",
    "/etc/factory",
    "/etc/gbe.cfg",
    "/etc/qt.cfg",
    "/etc/xgf.cfg",
    "/etc/meow.cfg",
    "/etc/fstb.cfg",
    "/etc/factory.ini",
    "/analysis/",
    "/install/",
    "/etc/irda",
)

# OEM factory tooling and per-device identity files.
DENY_BASENAMES = {
    "AgentTest",
    "STFlashTool",
    "TransSchedTest",
    "doeapp-memtester",
    "factory",
    "meta_tst",
    "paytrigger_test",
    "smartpa_nvtest",
    "st_factorytests-vendor",
    "proinfo",
    "ro.prop",
    "rw.prop",
    "partition_permission.sh",
    "WIFI",
    "BT",
    "MAC",
}

# Providers built from source by device.mk; the stock copies would collide.
SKIP_EXACT = {
    "vendor/bin/hw/android.hardware.cas@1.2-service-lazy",
    "vendor/bin/hw/android.hardware.gatekeeper@1.0-service",
    "vendor/bin/hw/android.hardware.graphics.composer@2.3-service",
    "vendor/bin/hw/android.hardware.memtrack-service.mediatek",
    "vendor/lib64/libalsautils.so",
}

# Toybox applets are provided by hardware/mediatek's toybox_vendor package.
TOYBOX_TARGET = "vendor/bin/toybox_vendor"

MANUAL = """\
# --- manual overrides -------------------------------------------------------
#
# Blobs that must not be extracted are listed in SKIP_EXACT in
# tools/manifest-from-tree.py (extract_utils has no removal syntax: a leading
# "-" marks an APK, not an exclusion).

# Library the ROM builds under the same file name as the stock blob. Keep the
# stock copy as a versioned variant so vendor consumers keep working.
vendor/lib64/libalsautils.so:vendor/lib64/libalsautils-v31.so;FIX_SONAME
"""


def denied(rel: str, name: str, part: str) -> str | None:
    """Return a skip reason, or None when the blob should be kept."""
    local = rel[len(part) + 1:]
    for prefix in ALLOW_PARTITION_PREFIXES.get(part, ()):
        if local.startswith(prefix):
            break
    else:
        for prefix in DENY_PARTITION_PREFIXES.get(part, ()):
            if local.startswith(prefix):
                return "oem"
    for suffix in GENERATED_PATHS:
        if ("/" + local).endswith(suffix):
            return "generated"
    for suffix in GENERATED_SUFFIXES:
        if local.endswith(suffix):
            return "generated"
    if name in DENY_BASENAMES:
        return "identity"
    probe = "/" + rel
    if any(marker in probe for marker in DENY_SUBSTRINGS):
        return "identity"
    return None


def locate(dump: str, part: str, tree_dir: str | None) -> str | None:
    """Find the extracted root for one partition."""
    candidates = []
    if tree_dir:
        candidates.append(os.path.join(tree_dir, part + SLOT_SUFFIX, part + SLOT_SUFFIX))
        candidates.append(os.path.join(tree_dir, part + SLOT_SUFFIX))
    candidates.append(os.path.join(dump, part))
    for cand in candidates:
        if os.path.isdir(cand):
            return cand
    return None


def walk(root: str, part: str):
    """Yield (localpath, is_symlink, size) relative to the partition root.

    Directory symlinks are never descended: os.walk follows them, which would
    list the same files twice and produce prefix-duplicated paths.
    """
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        sub = os.path.relpath(dirpath, root)
        sub = "" if sub == "." else sub + "/"
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            st = os.lstat(full)
            yield sub + name, stat.S_ISLNK(st.st_mode), st.st_size


PROP_SEARCH_ORDER = ("product", "system", "vendor", "system_ext", "odm_dlkm")


def read_prop(dump: str, tree_dir: str | None, key: str,
              order: tuple[str, ...] = PROP_SEARCH_ORDER) -> str | None:
    """Read one property out of the first partition build.prop that has it.

    Works for both dump layouts: the canonical `<dump>/<part>/...` produced by
    `make tree`, and `<tree>/<part>_a/<part>_a/...` from extract.erofs.
    """
    for part in order:
        root = locate(dump, part, tree_dir)
        if root is None:
            continue
        for rel in ("system/build.prop", "etc/build.prop", "build.prop"):
            path = os.path.join(root, rel)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, errors="replace") as handle:
                    for line in handle:
                        line = line.strip()
                        if line.startswith(key + "="):
                            return line.split("=", 1)[1]
            except OSError:
                continue
    return None


def dump_info(tree_dir: str | None, dump: str) -> dict:
    """Collect the provenance facts a later build will want to compare."""
    def prop(key: str) -> str | None:
        return read_prop(dump, tree_dir, key)

    info: dict[str, object] = {}
    info["build_display_id"] = prop("ro.build.display.id")
    info["build_date"] = prop("ro.build.date")
    info["vendor_build_date"] = prop("ro.vendor.build.date")
    info["security_patch"] = prop("ro.build.version.security_patch")
    info["build_version_release"] = prop("ro.build.version.release")
    info["lcd_density"] = prop("ro.sf.lcd_density")
    info["product_device"] = prop("ro.product.product.device")
    info["product_name"] = prop("ro.product.product.name")
    fingerprint = prop("ro.product.build.fingerprint")
    if fingerprint is None:
        fingerprint = prop("ro.build.fingerprint")
    info["build_fingerprint"] = fingerprint
    raw = os.path.join(dump, "super.raw.img")
    if os.path.isfile(raw):
        info["super_partition_size"] = os.path.getsize(raw)
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump")
    parser.add_argument("--tree", help="directory holding vendor_a/, system_a/, ...")
    parser.add_argument(
        "--out",
        default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        help="device tree to write into (default: this tree)",
    )
    args = parser.parse_args()

    if not os.path.isdir(args.dump):
        print(f"error: no such dump dir: {args.dump}", file=sys.stderr)
        return 1

    sections: dict[str, list[str]] = {}
    symlinks: dict[str, list[str]] = {}
    tree_index: dict[str, list[str]] = {}
    skipped: dict[str, int] = {}

    def note(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    for part in PARTITIONS:
        root = locate(args.dump, part, args.tree)
        if root is None:
            print(f"{part}: not found", file=sys.stderr)
            continue
        entries: list[str] = []
        names: list[str] = []
        for local, is_link, _size in walk(root, part):
            # walk() yields partition-local paths; readlink() must address the
            # on-disk entry so the link chain is not resolved twice.
            on_disk = os.path.join(root, local)
            rel = f"{part}/{local}"
            name = os.path.basename(local)
            reason = denied(rel, name, part)
            if reason:
                note(reason)
                continue
            if rel in SKIP_EXACT:
                note("built-from-source")
                continue
            if is_link:
                try:
                    link = os.readlink(on_disk)
                except OSError:
                    note("broken-link")
                    continue
                target = link[1:] if link.startswith("/") else link
                if target.startswith(TOYBOX_TARGET) or target == "toybox_vendor":
                    note("toybox")
                    continue
                if link.startswith("/"):
                    # Absolute links point into the mounted partition, e.g.
                    # /vendor/bin/hw/mt6789/x; rebase onto this partition.
                    real = link.lstrip("/")
                    if real.startswith(part + "/"):
                        real = real[len(part) + 1:]
                    else:
                        note("cross-partition-link")
                        continue
                else:
                    real = os.path.join(os.path.dirname(local), link)
                real = os.path.normpath(real)
                if ".." in real.split("/") or not os.path.lexists(os.path.join(root, real)):
                    note("broken-link")
                    continue
                symlinks.setdefault(f"{part}/{real}", []).append(rel)
                continue
            entries.append(rel)
            names.append(name)
        sections[part] = entries
        tree_index[part] = sorted(names)
        print(f"{part}: {len(entries)} files, root={root}", file=sys.stderr)

    overrides = MANUAL
    manual_src = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "gen-proprietary-files.py")
    if os.path.exists(manual_src):
        text = open(manual_src).read()
        match = re.search(r'MANUAL = """\\\n(.*?)"""', text, re.S)
        if match:
            overrides = match.group(1)

    lines = [
        "# Generated by tools/manifest-from-tree.py from the X6850 firmware",
        "# (super image, slot a). Re-run the generator instead of editing the",
        "# generated sections; the manual block below is written verbatim.",
        "",
        overrides.rstrip("\n"),
    ]
    placed: set[str] = set()
    for part in PARTITIONS:
        entries = sections.get(part, [])
        if not entries:
            continue
        lines.append("")
        lines.append(f"# --- {part} " + "-" * max(0, 58 - len(part)))
        for rel in entries:
            links = symlinks.get(rel, [])
            if links:
                lines.append(f"{rel};SYMLINK=" + ",".join(sorted(links)))
                placed.add(rel)
            else:
                lines.append(rel)

    # Symlink targets that were filtered out of the manifest are reported so a
    # real regression is not mistaken for the curation rules doing their job.
    orphan = sorted(set(symlinks) - placed)

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "proprietary-files.txt"), "w") as handle:
        handle.write("\n".join(lines).rstrip("\n") + "\n")

    os.makedirs(os.path.join(args.out, "vendor"), exist_ok=True)
    with open(os.path.join(args.out, "vendor", "symlinks.json"), "w") as handle:
        json.dump({k: sorted(v) for k, v in sorted(symlinks.items())}, handle, indent=1)
        handle.write("\n")
    with open(os.path.join(args.out, "vendor", "system-tree.json"), "w") as handle:
        json.dump(tree_index, handle, indent=1)
        handle.write("\n")
    with open(os.path.join(args.out, "vendor", "dump-info.json"), "w") as handle:
        json.dump(dump_info(args.tree, args.dump), handle, indent=1, sort_keys=True)
        handle.write("\n")

    total = sum(len(v) for v in sections.values())
    links = sum(len(v) for v in symlinks.values())
    print(
        f"proprietary-files.txt: {total} entries, {links} symlink targets, "
        f"skipped={skipped}",
        file=sys.stderr,
    )
    if orphan:
        print(f"note: {len(orphan)} symlink targets were filtered out "
              f"(first: {orphan[0]})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
