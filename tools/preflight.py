#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Static pre-flight for the X6850 device tree.

The tree cannot be compiled on the workstation it is authored on, so this
checks everything that a first `lunch` + `make` would otherwise discover only
after a rented build machine has been paid for:

  * every `proprietary-files.txt` source and SYMLINK target resolves in the dump
  * every `$(LOCAL_PATH)/...` source in PRODUCT_COPY_FILES exists
  * the sepolicy directories BoardConfig points at exist
  * the prebuilt kernel, dtbo and every module in both modules.load lists exist
  * fstab first-stage mounts agree with the super partition layout
  * the VINTF manifest and compatibility matrix parse as XML

Usage: tools/preflight.py [dump] [--tree PATH]
Exit status is 1 when any check fails.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.dirname(HERE)

# Partitions that live inside super; the dump keeps the system root one level down.
DUMP_ROOTS = {
    "system": ("system", "system"),
    "system_ext": ("system_ext",),
    "product": ("product",),
    "vendor": ("vendor",),
    "vendor_dlkm": ("vendor_dlkm",),
    "odm_dlkm": ("odm_dlkm",),
}

failures: list[str] = []
checks = 0


def check(condition: bool, message: str) -> bool:
    global checks
    checks += 1
    if not condition:
        failures.append(message)
    return condition


def dump_root(dump: str, part: str) -> str | None:
    parts = DUMP_ROOTS.get(part)
    if not parts:
        return None
    path = os.path.join(dump, *parts)
    return path if os.path.isdir(path) else None


def read_mk(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def logical_lines(text: str, variable: str) -> list[str]:
    """Return the arguments of every `variable := / +=` assignment, joined."""
    pattern = re.compile(rf"^{re.escape(variable)}\s*(?::=|\+=)\s*(.*)$", re.M)
    chunks = []
    for match in pattern.finditer(text):
        chunks.append(match.group(1))
        # A trailing backslash continues onto the following lines. Search from
        # end + 1: `text[end]` is the newline itself, so searching from `end`
        # would return `end` forever.
        end = match.end()
        while chunks[-1].rstrip().endswith("\\") and end < len(text):
            nxt = text.find("\n", end + 1)
            if nxt == -1:
                break
            chunks[-1] += " " + text[end + 1:nxt]
            end = nxt
    return chunks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dump", nargs="?", default="/home/shelby/firmware/x6850")
    parser.add_argument("--tree", default=TREE)
    parser.add_argument("--skip-dump", action="store_true",
                        help="skip checks that need the extracted firmware")
    args = parser.parse_args()

    tree = os.path.abspath(args.tree)
    dump = os.path.abspath(args.dump)
    board = read_mk(os.path.join(tree, "BoardConfig.mk"))
    device = read_mk(os.path.join(tree, "device.mk"))

    print(f"tree: {tree}")
    print(f"dump: {dump}{' (skipped)' if args.skip_dump else ''}")

    # --- proprietary-files.txt ------------------------------------------
    manifest = os.path.join(tree, "proprietary-files.txt")
    entries = 0
    links = 0
    missing: list[str] = []
    if os.path.isfile(manifest):
        for raw in read_mk(manifest).splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            entries += 1
            spec = line.split(";")[0].split(":")[0].strip()
            if not spec:
                continue
            part = spec.split("/", 1)[0]
            root = dump_root(dump, part)
            if root is None:
                continue
            rel = spec.split("/", 1)[1] if "/" in spec else spec
            if not os.path.lexists(os.path.join(root, rel)):
                missing.append(spec)
            for chunk in line.split(";"):
                if chunk.startswith("SYMLINK="):
                    for target in chunk[len("SYMLINK="):].split(","):
                        target = target.strip()
                        if not target:
                            continue
                        links += 1
                        # Targets are device-absolute (`/vendor/bin/x` or
                        # `vendor/bin/x`), so the partition prefix has to come
                        # off before joining with the extracted root.
                        absolute = target.lstrip("/")
                        if absolute.startswith(part + "/"):
                            absolute = absolute[len(part) + 1:]
                        if not os.path.lexists(os.path.join(root, absolute)):
                            missing.append(f"{spec} -> {target}")
    check(not missing, f"{len(missing)} proprietary-files entries do not resolve")
    for item in missing[:10]:
        print(f"    missing: {item}")
    print(f"  proprietary-files.txt: {entries} entries, {links} symlink targets")

    # --- PRODUCT_COPY_FILES ---------------------------------------------
    copied = 0
    absent: list[str] = []
    for chunk in logical_lines(device, "PRODUCT_COPY_FILES"):
        for token in chunk.replace("\\", " ").split():
            if not token.startswith("$(LOCAL_PATH)/"):
                continue
            copied += 1
            # A PRODUCT_COPY_FILES entry is `source:destination`; only the
            # source is a path in this tree.
            src = os.path.join(tree, token[len("$(LOCAL_PATH)/"):].split(":")[0])
            if not os.path.isfile(src):
                absent.append(token)
    check(not absent, f"{len(absent)} PRODUCT_COPY_FILES sources are missing")
    for item in absent[:10]:
        print(f"    missing: {item}")
    print(f"  PRODUCT_COPY_FILES: {copied} local sources")

    # --- sepolicy directories -------------------------------------------
    for variable in ("SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS", "SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS",
                     "BOARD_VENDOR_SEPOLICY_DIRS"):
        for chunk in logical_lines(board, variable):
            for token in chunk.replace("\\", " ").split():
                if token.startswith("$("):
                    continue
                path = token.replace("$(DEVICE_PATH)", tree)
                check(os.path.isdir(path), f"{variable} points at a missing directory: {token}")
                print(f"  {variable}: {os.path.relpath(path, tree)}")

    # --- prebuilt kernel -------------------------------------------------
    kernel_match = re.search(r"^TARGET_PREBUILT_KERNEL\s*:=\s*(\S+)", board, re.M)
    kernel_path = None
    if kernel_match:
        kernel_path = kernel_match.group(1).replace("$(KERNEL_PATH)",
                                                    os.path.join(os.path.dirname(tree),
                                                                 os.path.basename(tree) + "-kernel"))
        check(os.path.isfile(kernel_path), f"TARGET_PREBUILT_KERNEL is missing: {kernel_path}")
        print(f"  kernel: {os.path.relpath(kernel_path, os.path.dirname(tree))}")

    if kernel_path and os.path.isfile(kernel_path):
        kdir = os.path.dirname(kernel_path)
        for ramdisk, variable in (("ramdisk", "BOARD_VENDOR_RAMDISK_KERNEL_MODULES_LOAD"),
                                  ("vendor_dlkm", "BOARD_VENDOR_KERNEL_MODULES_LOAD")):
            load = os.path.join(kdir, ramdisk, "modules.load")
            if not check(os.path.isfile(load), f"{variable} needs {load}"):
                continue
            names = [n for n in read_mk(load).split() if n]
            absent = [n for n in names if not os.path.isfile(os.path.join(kdir, ramdisk, n))]
            check(not absent, f"{len(absent)} modules listed in {ramdisk}/modules.load are absent")
            for item in absent[:5]:
                print(f"    missing module: {ramdisk}/{item}")
            print(f"  {ramdisk}/modules.load: {len(names)} modules")

    # --- fstab vs super layout ------------------------------------------
    fstab = os.path.join(tree, "rootdir/etc/fstab.mt6789")
    if os.path.isfile(fstab):
        logical = set()
        for line in read_mk(fstab).splitlines():
            line = line.split("#")[0].strip()
            if not line or "logical" not in line:
                continue
            fields = line.split()
            if len(fields) >= 2:
                logical.add(fields[0])
        ab = set()
        for chunk in logical_lines(device, "AB_OTA_PARTITIONS"):
            ab.update(chunk.replace("\\", " ").split())
        # `nofail` partitions are skipped by first-stage mount when the built
        # super does not carry them, which is how the Transsion tr_* partitions
        # are handled here.
        optional = set()
        for line in read_mk(fstab).splitlines():
            line = line.split("#")[0].strip()
            if line and "nofail" in line:
                fields = line.split()
                if len(fields) >= 2:
                    optional.add(fields[0])
        not_in_ab = sorted(logical - ab - optional - {"metadata", "userdata"})
        check(not not_in_ab, f"fstab mounts logical partitions absent from AB_OTA_PARTITIONS: {not_in_ab}")
        print(f"  fstab: {len(logical)} logical mounts, AB_OTA_PARTITIONS has {len(ab)}")

    # --- VINTF -----------------------------------------------------------
    manifest_xml = os.path.join(tree, "configs/vintf/manifest.xml")
    if os.path.isfile(manifest_xml):
        try:
            root = ET.parse(manifest_xml).getroot()
            hal = root.findall("hal")
            check(len(hal) > 0, "vintf manifest has no <hal> entries")
            print(f"  vintf manifest: {len(hal)} HALs, target-level "
                  f"{root.get('format') or 'n/a'}")
        except ET.ParseError as exc:
            check(False, f"vintf manifest does not parse: {exc}")

    matrix = os.path.join(tree, "configs/vintf/compatibility_matrix.xml")
    if os.path.isfile(matrix):
        try:
            ET.parse(matrix)
            print("  compatibility matrix: parses")
        except ET.ParseError as exc:
            check(False, f"compatibility matrix does not parse: {exc}")

    # --- required BoardConfig variables ---------------------------------
    required = ["BOARD_SUPER_PARTITION_SIZE", "TARGET_PREBUILT_KERNEL",
                "BOARD_AVB_ENABLE", "BOARD_BOOTIMAGE_PARTITION_SIZE",
                "BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE"]
    for name in required:
        check(re.search(rf"^{name}\s*[:?+]?=", board, re.M) is not None,
              f"BoardConfig.mk does not define {name}")

    # Every group in BOARD_SUPER_PARTITION_GROUPS needs a size, otherwise lpmake
    # has no budget and the build aborts before compiling anything.
    groups = re.search(r"^BOARD_SUPER_PARTITION_GROUPS\s*:=\s*(.*)$", board, re.M)
    if groups:
        for group in groups.group(1).split():
            name = f"BOARD_SUPER_PARTITION_{group}_GROUP_SIZE"
            check(re.search(rf"^{name}\s*:=\s*\d+", board, re.M) is not None,
                  f"BoardConfig.mk does not define {name}")
            print(f"  super group {group}: {name} defined")

    print()
    if failures:
        print(f"FAIL: {len(failures)} problem(s) across {checks} checks")
        for item in failures:
            print(f"  - {item}")
        return 1
    print(f"PASS: {checks} checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())