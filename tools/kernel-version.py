#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Print the kernel release string from a boot image or a raw kernel payload.

Android boot images carry the kernel compressed (gzip, lz4, lz4-legacy, zstd or
xz depending on the OEM), so `strings boot.img` finds nothing. This walks the
boot header, decompresses the payload and greps the `Linux version` banner.

Usage:
    tools/kernel-version.py <boot.img|Image.gz|Image>
    tools/kernel-version.py --vermagic <module.ko|boot.img>
"""

from __future__ import annotations

import argparse
import gzip
import lzma
import re
import struct
import subprocess
import sys

BOOT_MAGIC = b"ANDROID!"
VENDOR_BOOT_MAGIC = b"VNDRBOOT"

COMPRESSORS = (
    (b"\x1f\x8b", "gzip"),
    (b"\x04\x22\x4d\x18", "lz4"),
    (b"\x02\x21\x4c\x18", "lz4"),
    (b"\x28\xb5\x2f\xfd", "zstd"),
    (b"\xfd7zXZ\x00", "xz"),
    (b"BZh", "bzip2"),
)

LINUX_VERSION = re.compile(rb"Linux version ([0-9][0-9A-Za-z._+-]{2,80})")
VERMAGIC = re.compile(rb"vermagic=([0-9][0-9A-Za-z._+ ()-]{2,120})")


def decompress(blob: bytes) -> bytes:
    for magic, kind in COMPRESSORS:
        if not blob.startswith(magic):
            continue
        if kind == "gzip":
            return gzip.decompress(blob)
        if kind == "xz":
            return lzma.decompress(blob)
        tool = {"lz4": ["lz4", "-d", "-c"], "zstd": ["zstd", "-d", "-c"],
                "bzip2": ["bzip2", "-d", "-c"]}[kind]
        try:
            return subprocess.run(tool, input=blob, stdout=subprocess.PIPE,
                                  check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            return b""
    return blob


def kernel_payload(data: bytes) -> bytes:
    """Return the kernel section of a boot image, or the input unchanged."""
    if data.startswith(BOOT_MAGIC):
        header_version = struct.unpack_from("<I", data, 40)[0]
        if header_version >= 3:
            kernel_size, _ramdisk = struct.unpack_from("<2I", data, 8)
            header_size = struct.unpack_from("<I", data, 20)[0]
            page = 4096
        else:
            kernel_size = struct.unpack_from("<I", data, 8)[0]
            page = struct.unpack_from("<I", data, 36)[0] or 4096
            header_size = struct.unpack_from("<I", data, 1644)[0]
        start = (header_size + page - 1) // page * page
        return data[start:start + kernel_size]
    if data.startswith(VENDOR_BOOT_MAGIC):
        # vendor_boot has no kernel.
        return b""
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--vermagic", action="store_true",
                        help="print the module vermagic instead of the release")
    args = parser.parse_args()

    with open(args.image, "rb") as handle:
        data = handle.read()

    payload = kernel_payload(data)
    if not payload:
        print("unknown", file=sys.stderr)
        return 1

    if args.vermagic:
        match = VERMAGIC.search(data) or VERMAGIC.search(decompress(payload))
        if not match:
            print("unknown", file=sys.stderr)
            return 1
        print(match.group(1).decode("utf-8", "replace").strip())
        return 0

    body = decompress(payload)
    match = LINUX_VERSION.search(body) or LINUX_VERSION.search(data)
    if not match:
        print("unknown", file=sys.stderr)
        return 1
    print(match.group(1).decode("utf-8", "replace"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
