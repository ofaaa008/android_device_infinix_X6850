#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Extract an Android ramdisk into a directory.

Handles the compression formats used by boot/vendor_boot/init_boot ramdisks
(gzip, lz4, lz4-legacy, zstd, xz, bzip2, or none) and concatenated newc cpio
archives, which is what vendor_boot v4 produces when it carries several
fragments (platform, recovery, dlkm) back to back.

Device nodes, fifos and sockets cannot be created without root; they are
recorded in ``_special_files.txt`` instead of being skipped silently.

Usage:
    tools/unpack-ramdisk.py <ramdisk-or-boot-image-blob> <outdir>
"""

from __future__ import annotations

import argparse
import bz2
import gzip
import lzma
import os
import shutil
import stat
import subprocess
import sys

MAGICS = (
    (b"\x1f\x8b", "gzip"),
    (b"\x04\x22\x4d\x18", "lz4"),
    (b"\x02\x21\x4c\x18", "lz4"),  # legacy frame
    (b"\x28\xb5\x2f\xfd", "zstd"),
    (b"\xfd7zXZ\x00", "xz"),
    (b"BZh", "bzip2"),
)

CPIO_MAGICS = (b"070701", b"070702")


def decompress(data: bytes) -> tuple[bytes, str]:
    for magic, kind in MAGICS:
        if not data.startswith(magic):
            continue
        if kind == "gzip":
            return gzip.decompress(data), kind
        if kind == "xz":
            return lzma.decompress(data), kind
        if kind == "bzip2":
            return bz2.decompress(data), kind
        exe = shutil.which(kind)
        if exe is None:
            raise SystemExit(f"ramdisk is {kind}-compressed but {kind} is not installed")
        proc = subprocess.run([exe, "-dc"], input=data, capture_output=True)
        if proc.returncode != 0:
            raise SystemExit(f"{kind} decompression failed: {proc.stderr.decode()[:200]}")
        return proc.stdout, kind
    return data, "none"


def safe_parts(name: str) -> list[str] | None:
    parts = [p for p in name.lstrip("/").split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return parts


def extract(buf: bytes, outdir: str) -> tuple[int, int, list[str]]:
    files = 0
    links = 0
    specials: list[str] = []
    hardlinks: dict[tuple[int, int, int, int], str] = {}
    pos = 0
    archive = 0
    end = len(buf)

    while pos + 110 <= end:
        if buf[pos:pos + 6] not in CPIO_MAGICS:
            nxt = min(
                (i for i in (buf.find(m, pos) for m in CPIO_MAGICS) if i != -1),
                default=-1,
            )
            if nxt == -1:
                break
            pos = nxt
            continue

        header = buf[pos:pos + 110]
        try:
            fields = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
        except ValueError:
            break

        (ino, mode, _uid, _gid, nlink, _mtime, filesize,
         devmajor, devminor, _rdevmajor, _rdevminor, namesize, _check) = fields

        name = buf[pos + 110:pos + 110 + namesize - 1].decode("utf-8", "replace")
        pos += 110 + namesize
        pos = (pos + 3) & ~3
        data = buf[pos:pos + filesize]
        pos = (pos + filesize + 3) & ~3

        if name == "TRAILER!!!":
            archive += 1
            continue

        parts = safe_parts(name)
        if parts is None:
            specials.append(f"skipped-unsafe {name}")
            continue

        dest = os.path.join(outdir, *parts)
        kind = stat.S_IFMT(mode)

        if kind == stat.S_IFDIR:
            os.makedirs(dest, exist_ok=True)
            continue

        os.makedirs(os.path.dirname(dest), exist_ok=True)

        if kind == stat.S_IFREG:
            key = (archive, devmajor, devminor, ino)
            if nlink > 1 and key in hardlinks:
                if os.path.lexists(dest):
                    os.unlink(dest)
                os.link(hardlinks[key], dest)
                links += 1
            else:
                with open(dest, "wb") as handle:
                    handle.write(data)
                if nlink > 1:
                    hardlinks[key] = dest
                files += 1
        elif kind == stat.S_IFLNK:
            target = data.decode("utf-8", "replace")
            if os.path.lexists(dest):
                os.unlink(dest)
            os.symlink(target, dest)
            links += 1
        else:
            specials.append(name)
            continue

        try:
            os.chmod(dest, mode & 0o7777)
        except OSError:
            pass

    return files, links, specials


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("outdir")
    args = parser.parse_args()

    with open(args.input, "rb") as handle:
        raw = handle.read()

    data, kind = decompress(raw)
    if data[:6] not in CPIO_MAGICS:
        print(f"{args.input}: not a cpio ramdisk (compression={kind})", file=sys.stderr)
        return 1

    os.makedirs(args.outdir, exist_ok=True)
    files, links, specials = extract(data, args.outdir)

    if specials:
        with open(os.path.join(args.outdir, "_special_files.txt"), "w") as handle:
            handle.write("# device nodes / fifos / unsafe paths, not extracted\n")
            handle.writelines(f"{entry}\n" for entry in specials)

    print(
        f"{args.outdir}: {kind}, {files} files, {links} links, "
        f"{len(specials)} special entries",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
