#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regenerate the VNDK 31 shim libraries under `vndk/v31/`.

Why these exist: the stock vendor image was built against `ro.vndk.version=31`
and does not ship `libbinder.so`, `libhidlbase.so` or `libutils.so` itself, so
its blobs resolve them from the system image. This ROM ships a newer system, so
the stock copies are installed into `/vendor/lib64` under a `-v31` suffix and
every affected blob has its `DT_NEEDED` re-pointed by `extract-files.py`
(`replace_needed`). The suffix keeps them from colliding with the current
system libraries.

The libraries are copied from this device's own stock system image, never from
another device: they have to match the ABI the stock vendor blobs were built
against.

`DT_SONAME` has to change too, otherwise the dynamic linker registers the file
under its old name and a second copy gets loaded from `/system`. That rewrite
needs `patchelf` (`pip install patchelf`, or the distro package).

Usage:
    tools/make-vndk-shims.py <dump-dir> [--out vndk/v31]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

LIBS = ("libbinder", "libhidlbase", "libutils")
ABIS = (("arm64", "lib64"), ("arm", "lib"))


def find_system_root(dump: str) -> str:
    """Return the directory that holds `lib64/` for the system partition."""
    for candidate in (
        os.path.join(dump, "system", "system"),  # erofs layout with a system/ dir
        os.path.join(dump, "system"),            # flat layout
    ):
        if os.path.isdir(os.path.join(candidate, "lib64")):
            return candidate
    raise SystemExit(f"error: no system/lib64 under {dump}")


def soname(path: str) -> str:
    out = subprocess.run(["readelf", "-d", path], stdout=subprocess.PIPE,
                         text=True, check=True).stdout
    for line in out.splitlines():
        if "(SONAME)" in line:
            return line.split("[", 1)[1].rstrip("]")
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump")
    parser.add_argument("--out", default="vndk/v31")
    args = parser.parse_args()

    patchelf = shutil.which("patchelf")
    if not patchelf:
        print("error: patchelf is required (pip install patchelf)", file=sys.stderr)
        return 1

    root = find_system_root(args.dump)
    print(f"system root: {root}", file=sys.stderr)

    for abi, libdir in ABIS:
        dest_dir = os.path.join(args.out, abi)
        os.makedirs(dest_dir, exist_ok=True)
        for lib in LIBS:
            src = os.path.join(root, libdir, f"{lib}.so")
            if not os.path.isfile(src):
                print(f"  skip {abi}/{lib}: {src} is missing", file=sys.stderr)
                continue
            dest = os.path.join(dest_dir, f"{lib}-v31.so")
            shutil.copyfile(src, dest)
            os.chmod(dest, 0o644)
            new = f"{lib}-v31.so"
            subprocess.run([patchelf, "--set-soname", new, dest], check=True)
            got = soname(dest)
            print(f"  {abi}/{new}: {os.path.getsize(dest)} bytes, soname {got!r}",
                  file=sys.stderr)
            if got != new:
                print(f"  error: {dest} still reports soname {got!r}", file=sys.stderr)
                return 1

    print("done", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
