#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Extract a partition image (or a super image) into a directory tree.

Supported inputs, detected from the first 4 KiB:

  sparse image   unsparsed with simg2img first
  super image    split with lpunpack, then each logical partition recursed
  ext4           extracted with debugfs rdump
  erofs          extracted with fsck.erofs --extract
  f2fs           not supported (needs dump.f2fs, not packaged on most distros)

Usage:
    tools/extract-partition.py <image> <outdir> [--keep-images DIR]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

SPARSE_MAGIC = b"\x3a\xff\x26\xed"
SUPER_MAGIC = b"\x30\x50\x4c\x41"   # LP_METADATA_HEADER_MAGIC, at 4096
EXT4_MAGIC = b"\x53\xef"            # at 1080
EROFS_MAGIC = b"\xe2\xe1\xf5\xe0"   # at 1024
F2FS_MAGIC = b"\x10\x20\xf5\xf2"    # at 1024

EROFS_MIN = (1, 8)


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{' '.join(cmd[:3])}... failed ({proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[:400]}"
        )
    return proc


def erofs_version() -> tuple[int, ...] | None:
    exe = shutil.which("fsck.erofs")
    if exe is None:
        return None
    try:
        out = subprocess.run([exe, "-V"], capture_output=True, text=True).stdout
    except OSError:
        return None
    for token in out.replace("fsck.erofs", " ").split():
        if token[:1].isdigit() and "." in token:
            parts = token.split(".")[:2]
            try:
                return tuple(int(p) for p in parts)
            except ValueError:
                continue
    return None


def detect(path: str) -> str:
    with open(path, "rb") as handle:
        head = handle.read(8192)
    if head[:4] == SPARSE_MAGIC:
        return "sparse"
    if head[4096:4100] == SUPER_MAGIC:
        return "super"
    if head[1024:1028] == EROFS_MAGIC:
        return "erofs"
    if head[1024:1028] == F2FS_MAGIC:
        return "f2fs"
    if head[1080:1082] == EXT4_MAGIC:
        return "ext4"
    return "unknown"


def extract_fs(kind: str, image: str, outdir: str) -> None:
    os.makedirs(outdir, exist_ok=True)

    if kind == "ext4":
        if shutil.which("debugfs") is None:
            raise RuntimeError("debugfs missing (install e2fsprogs)")
        run(["debugfs", "-R", f"rdump / {os.path.abspath(outdir)}", image])
        return

    if kind == "erofs":
        if shutil.which("fsck.erofs") is None:
            raise RuntimeError("fsck.erofs missing (install erofs-utils)")
        version = erofs_version()
        if version is not None and version < EROFS_MIN:
            log(
                f"warning: erofs-utils {'.'.join(map(str, version))} is older than "
                f"{'.'.join(map(str, EROFS_MIN))}; chunk-based files can be "
                "silently truncated. Verify the extracted tree before publishing."
            )
        run(["fsck.erofs", f"--extract={outdir}", image])
        return

    if kind == "f2fs":
        raise RuntimeError(
            "f2fs image: no dump.f2fs available. Mount it read-only "
            "(mount -o loop,ro) or install f2fs-tools with dump.f2fs."
        )

    raise RuntimeError(f"cannot extract filesystem type '{kind}'")


def unpack_super(image: str, outdir: str) -> list[str]:
    if shutil.which("lpunpack") is None:
        raise RuntimeError("lpunpack missing (AOSP system/extras/partition_tools)")
    os.makedirs(outdir, exist_ok=True)
    log(f"  lpunpack {os.path.basename(image)}")
    run(["lpunpack", "--slot=0", image, outdir])
    return sorted(
        os.path.join(outdir, name)
        for name in os.listdir(outdir)
        if name.endswith(".img")
    )


def unsparse(image: str, workdir: str) -> str:
    if shutil.which("simg2img") is None:
        raise RuntimeError("simg2img missing (android-sdk-libsparse-utils)")
    raw = os.path.join(workdir, os.path.basename(image) + ".raw")
    log(f"  simg2img {os.path.basename(image)}")
    run(["simg2img", image, raw])
    return raw


def process(image: str, outdir: str, workdir: str, keep: str | None) -> None:
    kind = detect(image)
    log(f"{os.path.basename(image)}: {kind}")

    if kind == "sparse":
        image = unsparse(image, workdir)
        kind = detect(image)
        log(f"  -> {kind}")

    if kind == "super":
        parts = unpack_super(image, os.path.join(workdir, "super_parts"))
        for part in parts:
            name = os.path.splitext(os.path.basename(part))[0]
            part_kind = detect(part)
            if part_kind in ("ext4", "erofs", "f2fs", "sparse"):
                if part_kind == "sparse":
                    part = unsparse(part, workdir)
                    part_kind = detect(part)
                try:
                    extract_fs(part_kind, part, os.path.join(outdir, name))
                    log(f"  {name}: {part_kind} ok")
                except RuntimeError as exc:
                    log(f"  {name}: skipped ({exc})")
            if keep:
                os.makedirs(keep, exist_ok=True)
                shutil.copy2(part, os.path.join(keep, f"{name}.img"))
        return

    if kind == "unknown":
        raise RuntimeError(
            f"unrecognised image format in {image}; first bytes: "
            f"{open(image, 'rb').read(4).hex()}"
        )

    extract_fs(kind, image, outdir)
    log(f"  {kind} ok")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("outdir")
    parser.add_argument(
        "--keep-images",
        metavar="DIR",
        help="also keep the unpacked partition images (from super) in DIR",
    )
    args = parser.parse_args()

    if not os.path.isfile(args.image):
        log(f"error: no such image: {args.image}")
        return 1

    with tempfile.TemporaryDirectory(prefix="x6850-fs.") as workdir:
        try:
            process(args.image, args.outdir, workdir, args.keep_images)
        except RuntimeError as exc:
            log(f"error: {exc}")
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
