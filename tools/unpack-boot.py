#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Split an Android boot or vendor_boot image into its parts.

Writes `Image.gz`/`Image`, `ramdisk.img`, `dtb/` and a `boot-info.json` so a
prebuilt-kernel device tree can be filled without a kernel source tree.

Supports boot header v0-v2 (separate kernel/ramdisk/second/DTB fields) and
v3/v4 (kernel + ramdisk + AVB signature, no addresses in the header), plus
vendor_boot v3/v4 with the v4 ramdisk fragment table decoded into separate
platform/recovery/dlkm cpio files.

Usage:
    tools/unpack-boot.py <boot.img|vendor_boot.img> <outdir>
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys

BOOT_MAGIC = b"ANDROID!"
VENDOR_BOOT_MAGIC = b"VNDRBOOT"

BOOT_PAGE = 4096


def align(value: int, page: int) -> int:
    return (value + page - 1) // page * page


def cstr(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def write(path: str, data: bytes) -> int:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return len(data)


def decode_os_version(raw: int) -> tuple[str, str]:
    """Split the packed os_version field into version and patch level.

    Bits 31..25 are the major version, 24..18 the minor, 17..11 the patch, and
    the low 11 bits hold (year - 2000) << 4 | month. OEMs frequently leave the
    version at 12 even on newer releases, so report what the header says.
    """
    major = (raw >> 25) & 0x7F
    minor = (raw >> 18) & 0x7F
    patch = (raw >> 11) & 0x7F
    year = 2000 + ((raw >> 4) & 0x7F)
    month = raw & 0xF
    version = f"{major}.{minor}.{patch}"
    level = f"{year}:{month}" if year >= 2000 and 1 <= month <= 12 else ""
    return version, level


def unpack_boot_v3(data: bytes, outdir: str) -> dict:
    """boot header v3/v4: kernel_size, ramdisk_size, os_version, header_size."""
    kernel_size, ramdisk_size, os_version, header_size = struct.unpack_from("<4I", data, 8)
    header_version = struct.unpack_from("<I", data, 40)[0]
    cmdline = cstr(data[44:44 + 1536])
    signature_size = 0
    if header_version >= 4 and header_size >= 1584:
        signature_size = struct.unpack_from("<I", data, 1580)[0]

    version, patch_level = decode_os_version(os_version)
    info = {
        "image": "boot",
        "header_version": header_version,
        "page_size": BOOT_PAGE,
        "header_size": header_size,
        "os_version": version,
        "os_patch_level": patch_level,
        "cmdline": cmdline,
        "signature_size": signature_size,
        "sections": {},
    }

    off = align(header_size, BOOT_PAGE)
    info["sections"]["kernel"] = write(
        os.path.join(outdir, "Image.gz"), data[off:off + kernel_size])
    off = align(off + kernel_size, BOOT_PAGE)

    info["sections"]["ramdisk"] = write(
        os.path.join(outdir, "ramdisk.img"), data[off:off + ramdisk_size])
    off = align(off + ramdisk_size, BOOT_PAGE)

    if signature_size:
        info["sections"]["signature"] = write(
            os.path.join(outdir, "signature.img"), data[off:off + signature_size])
    return info


def unpack_boot_legacy(data: bytes, outdir: str) -> dict:
    """boot header v0-v2: kernel/ramdisk/second/recovery_dtbo/dtb fields."""
    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second_size,
     second_addr, tags_addr, page_size, header_version, os_version) = \
        struct.unpack_from("<10I", data, 8)
    header_size = struct.unpack_from("<I", data, 1644)[0]
    dtb_size = struct.unpack_from("<I", data, 1648)[0]
    dtb_addr = struct.unpack_from("<Q", data, 1652)[0]

    info = {
        "image": "boot",
        "header_version": header_version,
        "page_size": page_size,
        "header_size": header_size,
        "os_version": decode_os_version(os_version)[0],
        "os_patch_level": decode_os_version(os_version)[1],
        "cmdline": cstr(data[64:576]),
        "kernel_addr": hex(kernel_addr),
        "ramdisk_addr": hex(ramdisk_addr),
        "second_addr": hex(second_addr),
        "tags_addr": hex(tags_addr),
        "dtb_size": dtb_size,
        "dtb_addr": hex(dtb_addr),
        "sections": {},
    }

    off = align(header_size, page_size)
    info["sections"]["kernel"] = write(
        os.path.join(outdir, "Image.gz"), data[off:off + kernel_size])
    off = align(off + kernel_size, page_size)
    if ramdisk_size:
        info["sections"]["ramdisk"] = write(
            os.path.join(outdir, "ramdisk.img"), data[off:off + ramdisk_size])
        off = align(off + ramdisk_size, page_size)
    if second_size:
        info["sections"]["second"] = write(
            os.path.join(outdir, "second.img"), data[off:off + second_size])
        off = align(off + second_size, page_size)
    if header_version >= 2:
        recovery_dtbo_size = struct.unpack_from("<I", data, 1632)[0]
        if recovery_dtbo_size:
            info["sections"]["recovery_dtbo"] = write(
                os.path.join(outdir, "recovery_dtbo.img"),
                data[off:off + recovery_dtbo_size])
            off = align(off + recovery_dtbo_size, page_size)
    if dtb_size:
        info["sections"]["dtb"] = write(
            os.path.join(outdir, "dtb", "dtb.img"), data[off:off + dtb_size])
    return info


def unpack_vendor_boot(data: bytes, outdir: str) -> dict:
    (header_version, page_size, kernel_addr, ramdisk_addr,
     vendor_ramdisk_size) = struct.unpack_from("<5I", data, 8)
    cmdline = cstr(data[28:28 + 2048])
    tags_addr = struct.unpack_from("<I", data, 2076)[0]
    name = cstr(data[2080:2096])
    header_size, dtb_size = struct.unpack_from("<2I", data, 2096)
    dtb_addr = struct.unpack_from("<Q", data, 2104)[0]
    table_size, table_num, table_entry_size = struct.unpack_from("<3I", data, 2112)
    bootconfig_size = struct.unpack_from("<I", data, 2124)[0]

    info = {
        "image": "vendor_boot",
        "header_version": header_version,
        "page_size": page_size,
        "header_size": header_size,
        "name": name,
        "cmdline": cmdline,
        "kernel_addr": hex(kernel_addr),
        "ramdisk_addr": hex(ramdisk_addr),
        "tags_addr": hex(tags_addr),
        "dtb_size": dtb_size,
        "dtb_addr": hex(dtb_addr),
        "bootconfig_size": bootconfig_size,
        "sections": {},
        "ramdisk_fragments": [],
    }

    off = align(header_size, page_size)
    ramdisk = data[off:off + vendor_ramdisk_size]
    info["sections"]["vendor_ramdisk"] = write(
        os.path.join(outdir, "vendor_ramdisk.img"), ramdisk)
    off = align(off + vendor_ramdisk_size, page_size)

    if dtb_size:
        info["sections"]["dtb"] = write(
            os.path.join(outdir, "dtb", "dtb.img"), data[off:off + dtb_size])
        off = align(off + dtb_size, page_size)

    if header_version >= 4 and table_size and table_num:
        table = data[off:off + table_size]
        for index in range(table_num):
            entry = table[index * table_entry_size:(index + 1) * table_entry_size]
            frag_size, frag_offset, frag_type = struct.unpack_from("<3I", entry, 0)
            frag_name = cstr(entry[12:12 + 32]) or {
                1: "platform", 2: "recovery", 3: "dlkm",
            }.get(frag_type, f"type{frag_type}")
            frag = ramdisk[frag_offset:frag_offset + frag_size]
            dest = os.path.join(outdir, "ramdisk", f"{frag_name}.cpio")
            info["ramdisk_fragments"].append({
                "name": frag_name,
                "type": frag_type,
                "offset": frag_offset,
                "size": frag_size,
                "file": os.path.relpath(dest, outdir),
            })
            write(dest, frag)
        off = align(off + table_size, page_size)

    if bootconfig_size:
        info["sections"]["bootconfig"] = write(
            os.path.join(outdir, "bootconfig"), data[off:off + bootconfig_size])
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("outdir")
    args = parser.parse_args()

    with open(args.image, "rb") as handle:
        data = handle.read()
    if len(data) < 4096:
        print(f"error: {args.image} is too small to be a boot image", file=sys.stderr)
        return 1

    magic = data[:8]
    if magic == BOOT_MAGIC:
        header_version = struct.unpack_from("<I", data, 40)[0]
        info = unpack_boot_v3(data, args.outdir) if header_version >= 3 \
            else unpack_boot_legacy(data, args.outdir)
    elif magic == VENDOR_BOOT_MAGIC:
        info = unpack_vendor_boot(data, args.outdir)
    else:
        print(f"error: unknown boot image magic {magic!r}", file=sys.stderr)
        return 1

    info["source"] = os.path.abspath(args.image)
    info["source_size"] = len(data)
    os.makedirs(args.outdir, exist_ok=True)
    with open(os.path.join(args.outdir, "boot-info.json"), "w") as handle:
        json.dump(info, handle, indent=1, sort_keys=True)
        handle.write("\n")

    for name, size in sorted(info["sections"].items()):
        print(f"  {name}: {size} bytes", file=sys.stderr)
    for frag in info.get("ramdisk_fragments", []):
        print(f"  ramdisk fragment: {frag['name']} ({frag['size']} bytes)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
