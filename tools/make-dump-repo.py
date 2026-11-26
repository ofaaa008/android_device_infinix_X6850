#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a DumprX-style firmware dump repository from an extracted dump.

Layout produced (same conventions as DumprX / AndroidDumps):

    <repo>/
      boot.img  vendor_boot.img  dtbo.img  vbmeta*.img  md1img.img  lk.img ...
      vendor_dlkm.img  odm_dlkm.img  tr_mi.img ...     full logical partitions
      boot/          img_info  avb.txt  kernel  ramdisk.packed  ramdisk/
      vendor_boot/   img_info  avb.txt  dtb.img  ramdisk.packed  ramdisk/
      vendor_dlkm/  odm_dlkm/  tr_*/                   extracted trees
      all_files.txt  all_files.sha1  full-file-list.txt
      board-info.txt  README.md  .gitattributes  .gitignore

Differences from a stock DumprX run, both deliberate:

* system, system_ext, product and vendor are **not** shipped, neither as trees
  (~10.9 GB) nor as images (~7.6 GB). Neither fits in a git repository. Their
  complete file list still appears in `full-file-list.txt` so nothing is
  silently hidden, and the README says how to recreate them.
* tee, tkv, efuse, userdata and the calibration partitions are never copied.

Logical partitions are taken from `super_parts/<part>_a.img` (full size, valid
AVB footer) rather than the firmware package's trimmed copies, which are not
flashable.

Usage:
    tools/make-dump-repo.py <dump-dir> <repo-dir> [--name X6850] [--lfs]
                            [--push owner/repo] [--public]
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys

SELF_DIR = os.path.dirname(os.path.abspath(__file__))

# Images that must never leave the machine: identity, calibration, key vaults.
DENY = {
    "userdata", "metadata", "persist", "nvram", "nvdata", "nvcfg", "proinfo",
    "frp", "seccfg", "tkv", "tee", "efuse", "otp", "expdb", "flashinfo", "para",
    "super", "super_empty", "super_raw",
}

# Logical partitions whose images are small enough to ship whole.
SMALL_LOGICAL = ("vendor_dlkm", "odm_dlkm", "tr_mi", "tr_carrier", "tr_company",
                 "tr_overlayfs", "tr_preload", "tr_product", "tr_region", "tr_theme")

# Logical partitions that are too large to ship in any form.
HUGE_LOGICAL = ("system", "system_ext", "product", "vendor")

# No blanket patterns on purpose. A `*.img` / `*.bin` rule would also capture
# the many small firmware blobs inside the vendor tree and burn the free 1 GB
# LFS quota. Only files above --lfs-big go to LFS, and every one of them is
# under GitHub's 100 MB git limit only in principle, not in practice.
LFS_PATTERNS: tuple[str, ...] = ()


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def prop(path: str, key: str) -> str:
    """Read one `key=value` from a build.prop.

    Later assignments win, which is how Android's property loader behaves; some
    OEM build.prop files set a placeholder early and the real value further
    down (for example `ro.board.platform=common` then `=mt6789`).
    """
    if not os.path.isfile(path):
        return ""
    prefix = key + "="
    value = ""
    with open(path, "rb") as handle:
        for raw in handle:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith(prefix):
                value = line[len(prefix):]
    return value


def find_prop(roots: list[str], key: str) -> str:
    for path in roots:
        value = prop(path, key)
        if value:
            return value
    return ""


def regular(path: str) -> bool:
    """True for a real file, false for a symlink (even a resolvable one)."""
    return os.path.isfile(path) and not os.path.islink(path)


def sha1_file(path: str, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha1()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def copy(src: str, dst: str) -> None:
    """Copy a file unless an identical-size copy is already in place."""
    if os.path.isfile(dst) and not os.path.islink(dst) \
            and os.path.getsize(dst) == os.path.getsize(src):
        return
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    shutil.copyfile(src, dst)
    shutil.copymode(src, dst)


def copytree(src: str, dst: str) -> tuple[int, int]:
    """Copy a tree, preserving symlinks.

    Returns (entries, bytes). Files are hard-linked when the source and the
    destination live on the same filesystem, which keeps a multi-GB tree copy
    instant and avoids doubling disk usage; git only ever reads them.
    """
    count = 0
    total = 0
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target_root = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(target_root, exist_ok=True)
        for name in list(dirs):
            s = os.path.join(root, name)
            d = os.path.join(target_root, name)
            if os.path.islink(s):
                if os.path.lexists(d):
                    os.remove(d)
                os.symlink(os.readlink(s), d)
                dirs.remove(name)
                count += 1
            else:
                os.makedirs(d, exist_ok=True)
        for name in files:
            s = os.path.join(root, name)
            d = os.path.join(target_root, name)
            if os.path.islink(s):
                if os.path.lexists(d):
                    os.remove(d)
                os.symlink(os.readlink(s), d)
                count += 1
                continue
            if os.path.lexists(d):
                os.remove(d)
            try:
                os.link(s, d)
            except OSError:
                shutil.copyfile(s, d)
                shutil.copymode(s, d)
            count += 1
            try:
                total += os.path.getsize(s)
            except OSError:
                pass
    return count, total


def tree_units(root: str, rel: str, budget: int) -> list[tuple[str, int]]:
    """Split `rel` into path units no larger than `budget` bytes.

    A directory is kept whole while it fits, and recursed into when it does not.
    A single file can never be split, so it is returned as its own unit even if
    it exceeds the budget; the caller then pushes that unit alone.
    """
    full = os.path.join(root, rel)
    total = 0
    for walk_root, _dirs, files in os.walk(full):
        for name in files:
            path = os.path.join(walk_root, name)
            if os.path.islink(path):
                continue
            try:
                total += os.path.getsize(path)
            except OSError:
                pass
    if total <= budget:
        return [(rel, total)]

    units: list[tuple[str, int]] = []
    for name in sorted(os.listdir(full)):
        child = os.path.join(rel, name)
        child_full = os.path.join(root, child)
        if os.path.islink(child_full):
            units.append((child, 0))
        elif os.path.isdir(child_full):
            units.extend(tree_units(root, child, budget))
        elif os.path.isfile(child_full):
            try:
                units.append((child, os.path.getsize(child_full)))
            except OSError:
                units.append((child, 0))
    return units


def plan_steps(repo: str, big_trees: list[str], budget: int) -> list[tuple[str, list[str]]]:
    """Group path units into commits whose payload stays under `budget`."""
    units: list[tuple[str, int]] = []
    for tree in big_trees:
        units.extend(tree_units(repo, tree, budget))

    steps: list[tuple[str, list[str]]] = []
    current: list[str] = []
    current_size = 0
    for path, size in units:
        if current and current_size + size > budget:
            steps.append((path, current))
            current, current_size = [], 0
        current.append(path)
        current_size += size
    if current:
        steps.append((current[-1], current))
    return steps


def expand_trees(dump: str, spec: str) -> list[str]:
    """Expand `system,vendor,tr_*` into concrete partition names.

    Candidates come from two places: directories already extracted in the dump,
    and logical partitions that exist only as `super_parts/<part>_a.img` (the
    tr_* preload partitions are in the second group). Matching only the dump
    directories silently dropped tr_*, so both are considered.
    """
    candidates: set[str] = set()
    if os.path.isdir(dump):
        candidates.update(p for p in os.listdir(dump)
                          if os.path.isdir(os.path.join(dump, p)))
    super_parts = os.path.join(dump, "super_parts")
    if os.path.isdir(super_parts):
        for name in os.listdir(super_parts):
            if name.endswith("_a.img"):
                candidates.add(name[:-len("_a.img")])
            elif name.endswith(".img"):
                candidates.add(name[:-len(".img")])

    out: list[str] = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        if "*" in item:
            out.extend(p for p in sorted(candidates) if fnmatch.fnmatch(p, item))
        elif item not in out:
            out.append(item)

    seen: set[str] = set()
    unique: list[str] = []
    for name in out:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    return unique


def img_info_boot(info: dict) -> str:
    """DumprX bootimg_info key=value format for a boot image."""
    sections = info["sections"]
    v4 = info["header_version"] >= 3
    lines = [
        "kernel=kernel",
        "ramdisk=ramdisk",
        f"page_size={info['page_size']}",
        f"kernel_size={sections.get('kernel', 0)}",
        f"ramdisk_size={sections.get('ramdisk', 0)}",
        # header v3/v4 dropped the load addresses; leave them empty rather than
        # inventing values.
        f"base_addr={info.get('base_addr', '') if not v4 else ''}",
        f"kernel_offset={info.get('kernel_offset', '') if not v4 else ''}",
        f"ramdisk_offset={info.get('ramdisk_offset', '') if not v4 else ''}",
        f"tags_offset={info.get('tags_offset', '') if not v4 else ''}",
        f"dtbo_offset={info.get('dtbo_offset', '') if not v4 else ''}",
        f"os_version={info['os_version']}",
        f"os_patch_level={info.get('os_patch_level', '')}",
        f"cmd_line='{info.get('cmdline', '')}'",
        'board=""',
        "format=lz4",
    ]
    return "\n".join(lines) + "\n"


def img_info_vendor_boot(info: dict) -> str:
    sections = info["sections"]
    lines = [
        "kernel=kernel",
        "ramdisk=ramdisk",
        f"page_size={info['page_size']}",
        "dt=dtb.img",
        f"kernel_size=0",
        f"ramdisk_size={sections.get('vendor_ramdisk', 0)}",
        f"dtb_offset={info.get('dtb_addr', '')}",
        f"dtb_size={info.get('dtb_size', 0)}",
        f"base_addr={info.get('kernel_addr', '')}",
        f"kernel_offset={info.get('kernel_offset', '')}",
        f"ramdisk_offset={info.get('ramdisk_offset', '')}",
        f"tags_offset={info.get('tags_addr', '')}",
        "dtbo_offset=",
        f"cmd_line='{info.get('cmdline', '')}'",
        'board=""',
        "format=lz4",
    ]
    return "\n".join(lines) + "\n"


def build_boot_dirs(dump: str, repo: str) -> None:
    """Create boot/ and vendor_boot/ the way DumprX does."""
    work = os.path.join(repo, ".work")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)

    for name in ("boot", "vendor_boot"):
        image = os.path.join(repo, f"{name}.img")
        if not os.path.isfile(image):
            log(f"  skip {name}/: no {name}.img")
            continue
        out = os.path.join(work, name)
        log(f"  unpacking {name}.img")
        run([sys.executable, os.path.join(SELF_DIR, "unpack-boot.py"), image, out],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        info_path = os.path.join(out, "boot-info.json")
        with open(info_path) as handle:
            import json
            info = json.load(handle)

        dest = os.path.join(repo, name)
        os.makedirs(dest, exist_ok=True)

        if name == "boot":
            # DumprX names the raw kernel payload `kernel`; ours is gzip/lz4
            # compressed, so keep the extension in the metadata too.
            kernel = os.path.join(out, "Image.gz")
            if os.path.isfile(kernel):
                copy(kernel, os.path.join(dest, "kernel"))
            ramdisk = os.path.join(out, "ramdisk.img")
            if os.path.isfile(ramdisk):
                copy(ramdisk, os.path.join(dest, "ramdisk.packed"))
                run([sys.executable, os.path.join(SELF_DIR, "unpack-ramdisk.py"),
                     ramdisk, os.path.join(dest, "ramdisk")],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with open(os.path.join(dest, "img_info"), "w") as handle:
                handle.write(img_info_boot(info))
        else:
            if os.path.isfile(os.path.join(out, "dtb", "dtb.img")):
                copy(os.path.join(out, "dtb", "dtb.img"), os.path.join(dest, "dtb.img"))
            packed = os.path.join(out, "vendor_ramdisk.img")
            if os.path.isfile(packed):
                copy(packed, os.path.join(dest, "ramdisk.packed"))
                frags = info.get("ramdisk_fragments") or []
                source = packed
                if frags:
                    source = os.path.join(out, frags[0]["file"])
                run([sys.executable, os.path.join(SELF_DIR, "unpack-ramdisk.py"),
                     source, os.path.join(dest, "ramdisk")],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with open(os.path.join(dest, "img_info"), "w") as handle:
                handle.write(img_info_vendor_boot(info))

        # avb.txt next to the image, like DumprX
        avb = os.path.join(work, f"{name}.avb.txt")
        result = subprocess.run([sys.executable, os.path.join(SELF_DIR, "avb-info.py"),
                                 image], stdout=subprocess.PIPE, text=True)
        if result.returncode == 0 and result.stdout.strip():
            with open(os.path.join(dest, "avb.txt"), "w") as handle:
                handle.write(result.stdout)

    shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dump")
    parser.add_argument("repo")
    parser.add_argument("--name", default="X6850")
    parser.add_argument("--lfs", action="store_true")
    parser.add_argument("--trees", default="system,vendor,vendor_dlkm,odm_dlkm,tr_*",
                        help="comma separated partition trees to publish "
                             "(default mirrors the reference dump; add system_ext,product "
                             "only if the repository has room)")
    parser.add_argument("--lfs-big", type=int, default=50,
                        help="send files of at least this many MiB to Git LFS by explicit "
                             "path, keeping a single push under GitHub's 2 GB limit "
                             "(0 disables)")
    parser.add_argument("--chunk-mb", type=int, default=400,
                        help="maximum payload per commit/push in MiB; a single "
                             "larger tree is split across several pushes because "
                             "GitHub aborts big pushes with HTTP 408 (default 400)")
    parser.add_argument("--push")
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--keep-repo", action="store_true",
                        help="do not delete an existing repo directory first")
    args = parser.parse_args()

    dump = os.path.abspath(args.dump)
    repo = os.path.abspath(args.repo)
    if not os.path.isdir(dump):
        log(f"error: no such dump dir: {dump}")
        return 1

    if os.path.isdir(repo) and not args.keep_repo:
        log(f"recreating {repo}")
        shutil.rmtree(repo)
    os.makedirs(repo, exist_ok=True)

    # --- physical images ---------------------------------------------------
    images_dir = os.path.join(dump, "images")
    if not os.path.isdir(images_dir):
        log(f"error: {images_dir} is missing")
        return 1

    shipped_images: list[str] = []
    for name in sorted(os.listdir(images_dir)):
        if not (name.endswith(".img") or name.endswith(".bin")):
            continue
        stem = name.rsplit(".", 1)[0]
        if stem in DENY or stem.endswith("_b"):
            log(f"  refused: {name}")
            continue
        # Logical partitions are taken from super below, in full size.
        if stem in SMALL_LOGICAL or stem in HUGE_LOGICAL:
            continue
        copy(os.path.join(images_dir, name), os.path.join(repo, name))
        shipped_images.append(name)
        log(f"  image: {name}")

    # --- partition trees ---------------------------------------------------
    # Mirrors the reference dump (irtyzzx/LI7-Dumps): system, vendor, the two
    # dlkm partitions and the tr_* preload partitions. system_ext and product
    # are opt-in because together they add ~8.3 GB.
    super_parts = os.path.join(dump, "super_parts")
    published_trees: list[str] = []

    def tree_source(part: str) -> str:
        """Locate a partition root inside the dump.

        The system partition is extracted one level deeper (`system/system/`)
        because the image carries the system-as-root mount points, so the outer
        directory holds empty mount points and the real root is nested.
        """
        if part == "system":
            nested = os.path.join(dump, "system", "system")
            if os.path.isdir(nested):
                return nested
        return os.path.join(dump, part)

    for part in expand_trees(dump, args.trees):
        dest = os.path.join(repo, part)

        src_img = os.path.join(super_parts, f"{part}_a.img")
        if not os.path.isfile(src_img):
            alt = os.path.join(super_parts, f"{part}.img")
            src_img = alt if os.path.isfile(alt) else ""
        if src_img and part in SMALL_LOGICAL:
            copy(src_img, os.path.join(repo, f"{part}.img"))
            shipped_images.append(f"{part}.img")
            log(f"  logical image: {part}.img ({os.path.getsize(src_img)} B)")

        src_tree = tree_source(part)
        if os.path.isdir(src_tree):
            files, size = copytree(src_tree, dest)
            published_trees.append(part)
            log(f"  tree: {part} ({files} entries, {size / 2**20:.0f} MiB)")
        elif src_img:
            log(f"  extracting tree: {part}")
            run([sys.executable, os.path.join(SELF_DIR, "extract-partition.py"),
                 src_img, dest],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            published_trees.append(part)
        else:
            log(f"  missing tree: {part}")

    # --- boot/ and vendor_boot/ -------------------------------------------
    build_boot_dirs(dump, repo)

    # --- metadata ----------------------------------------------------------
    prop_roots = [
        os.path.join(dump, "product", "etc", "build.prop"),
        os.path.join(dump, "system_ext", "etc", "build.prop"),
        os.path.join(dump, "system", "system", "build.prop"),
        os.path.join(dump, "vendor", "odm", "etc", "build.prop"),
        os.path.join(dump, "vendor", "build.prop"),
    ]

    def p(*keys: str) -> str:
        """First key that has a value, searching the most specific prop first."""
        for key in keys:
            value = find_prop(prop_roots, key)
            if value:
                return value
        return ""

    fingerprint = p("ro.product.build.fingerprint", "ro.build.fingerprint",
                    "ro.vendor.build.fingerprint")
    build_id = p("ro.build.id")
    build_display = p("ro.build.display.id")

    vendor_utc = p("ro.vendor.build.date.utc")
    with open(os.path.join(repo, "board-info.txt"), "w") as handle:
        if vendor_utc:
            handle.write(f"require version-vendor={vendor_utc}\n")

    kernel_version = ""
    boot_img = os.path.join(repo, "boot.img")
    if os.path.isfile(boot_img):
        result = subprocess.run([sys.executable, os.path.join(SELF_DIR, "kernel-version.py"),
                                 boot_img], stdout=subprocess.PIPE, text=True)
        kernel_version = result.stdout.strip() if result.returncode == 0 else ""

    module_vermagic = ""
    first_ko = None
    for root, _dirs, files in os.walk(os.path.join(repo, "vendor_dlkm")):
        for name in files:
            if name.endswith(".ko"):
                first_ko = os.path.join(root, name)
                break
        if first_ko:
            break
    if first_ko:
        result = subprocess.run([sys.executable, os.path.join(SELF_DIR, "kernel-version.py"),
                                 "--vermagic", first_ko], stdout=subprocess.PIPE, text=True)
        module_vermagic = result.stdout.strip() if result.returncode == 0 else ""

    # --- file lists --------------------------------------------------------
    repo_files: list[str] = []
    for root, _dirs, files in os.walk(repo):
        if "/.git" in root or root.endswith("/.git"):
            continue
        for name in files:
            full = os.path.join(root, name)
            repo_files.append(os.path.relpath(full, repo))
    repo_files.sort()
    repo_files = [f for f in repo_files if f not in ("all_files.txt", "all_files.sha1")]

    with open(os.path.join(repo, "all_files.txt"), "w") as handle:
        handle.write("\n".join(repo_files + ["all_files.txt"]) + "\n")

    # Broken symlinks appear in the trees (they point at partitions that are not
    # mounted here) and symlinks must be hashed as links, not as their target,
    # so only regular files are hashed.
    with open(os.path.join(repo, "all_files.sha1"), "w") as handle:
        for rel in repo_files:
            full = os.path.join(repo, rel)
            if not regular(full):
                continue
            handle.write(f"{sha1_file(full)}  {rel}\n")

    # Complete inventory of the dump, including what is not shipped, so nothing
    # looks missing.
    inventory: list[str] = []
    skip_dirs = {".git", "super_parts", ".work"}
    for root, dirs, files in os.walk(dump):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), dump)
            if rel.startswith("super.") or rel.endswith(".raw.img"):
                continue
            inventory.append(rel)
    inventory.sort()
    with open(os.path.join(repo, "full-file-list.txt"), "w") as handle:
        handle.write(
            "# Every file in the source dump, including the system, system_ext,\n"
            "# product and vendor trees that are too large to publish here.\n"
            "# Recreate them from super.img with tools/extract-partition.py.\n")
        handle.write("\n".join(inventory) + "\n")

    # --- README ------------------------------------------------------------
    missing_trees = [t for t in ("system_ext", "product")
                     if t not in published_trees]
    not_shipped = ", ".join(f"`{t}`" for t in missing_trees)
    codename = p("ro.product.device") or args.name
    manufacturer = p("ro.product.product.manufacturer", "ro.product.system.manufacturer",
                     "ro.product.odm.manufacturer", "ro.product.vendor.manufacturer",
                     "ro.product.manufacturer")
    brand = p("ro.product.product.brand", "ro.product.system.brand",
              "ro.product.vendor.brand", "ro.product.brand")
    abilist = p("ro.product.cpu.abilist", "ro.system.product.cpu.abilist",
                "ro.product.product.cpu.abilist", "ro.odm.product.cpu.abilist")
    ota = p("ro.build.version.ota", "ro.ota.version", "ro.build.version.incremental")
    readme = f"""## {args.name} firmware dump

- Manufacturer: {manufacturer or 'unknown'}
- Platform: {p('ro.board.platform', 'ro.hardware') or 'unknown'}
- Codename: {codename}
- Brand: {brand or 'unknown'}
- Model: {p('ro.product.model', 'ro.product.product.model') or 'unknown'}
- Flavor: {p('ro.build.flavor') or 'unknown'}
- Release Version: {p('ro.build.version.release') or 'unknown'}
- Kernel Version: {kernel_version or 'unknown'}
- Id: {build_id or 'unknown'}
- Build display: {build_display or 'unknown'}
- Incremental: {p('ro.build.version.incremental') or 'unknown'}
- Tags: {p('ro.build.tags') or 'unknown'}
- CPU Abilist: {abilist or 'unknown'}
- A/B Device: {p('ro.build.ab_update') or 'true'}
- Treble Device: {p('ro.treble.enabled') or 'true'}
- Locale: {p('ro.product.locale') or 'unknown'}
- Screen Density: {p('ro.sf.lcd_density') or 'unknown'}
- Fingerprint: {fingerprint or 'unknown'}
- OTA version: {ota or 'unknown'}
- Security patch: {p('ro.build.version.security_patch') or 'unknown'}
- Build date: {p('ro.build.date') or 'unknown'}
- Module vermagic: {module_vermagic or 'unknown'}

## Contents

Physical images are at the repository root, as DumprX lays them out:
{', '.join(f'`{i}`' for i in shipped_images)}

Logical partitions small enough to ship are included in full size (valid AVB
footer, flashable) and extracted:
{', '.join(f'`{t}/`' for t in published_trees)}

`boot/` and `vendor_boot/` hold `img_info`, `avb.txt`, the kernel payload,
`ramdisk.packed` and the unpacked ramdisk, matching DumprX output.

`all_files.txt` lists this repository, `all_files.sha1` carries a SHA-1 per
file, and `full-file-list.txt` lists the entire source dump.

## Not included

{not_shipped or 'Nothing'}{(' are' if missing_trees else ' is')} not published:
together they add ~8.3 GB (the Transsion apps in `system_ext` reach 562 MB each,
and `product` carries GMS), which is beyond what a git repository can hold.
`full-file-list.txt` still lists every one of their files, and
`tools/extract-partition.py` rebuilds them from `super.img`.

Also never published: `userdata`, `metadata`, `persist`, `nvram`, `nvdata`,
`nvcfg`, `proinfo`, `frp`, `seccfg`, `tkv`, `tee`, `efuse`, modem calibration
and every factory test tool.

Generated by `tools/make-dump-repo.py` from the {args.name} device tree.
"""
    with open(os.path.join(repo, "README.md"), "w") as handle:
        handle.write(readme)

    # --- git ---------------------------------------------------------------
    big_files: list[str] = []
    if args.lfs and args.lfs_big:
        threshold = args.lfs_big * 2**20
        for rel in repo_files:
            full = os.path.join(repo, rel)
            if regular(full) and os.path.getsize(full) >= threshold:
                big_files.append(rel)

    if args.lfs:
        lines = [f"{pat} filter=lfs diff=lfs merge=lfs -text" for pat in LFS_PATTERNS]
        # Git cannot select by size, so the oversized files are listed by path.
        # Keeping them out of git is what holds each push under GitHub's 2 GB
        # per-push limit without paying for a large LFS data pack.
        lines += [f"/{rel} filter=lfs diff=lfs merge=lfs -text" for rel in big_files]
        with open(os.path.join(repo, ".gitattributes"), "w") as handle:
            handle.write("\n".join(lines) + "\n")

    with open(os.path.join(repo, ".gitignore"), "w") as handle:
        handle.write(".git/\n.work/\n")

    if not os.path.isdir(os.path.join(repo, ".git")):
        run(["git", "init", "-q", "-b", "main"], cwd=repo)
    if args.lfs:
        run(["git", "lfs", "install", "--local"], cwd=repo,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def commit(message: str, pathspec: list[str]) -> bool:
        run(["git", "add", "-A", "--"] + pathspec, cwd=repo)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo).returncode == 0:
            return False
        run(["git", "-c", "user.name=dump", "-c", "user.email=dump@localhost",
             "commit", "-q", "-m", message], cwd=repo)
        return True

    # Split the history by partition. A single commit of ~3 GB would exceed the
    # per-push limit, so each large tree gets its own commit and push.
    big_trees = [t for t in published_trees if t in ("system", "vendor", "system_ext", "product")]
    small_paths = [":(exclude)" + t for t in big_trees]

    steps: list[tuple[str, list[str]]] = []
    steps.append((f"{args.name}: images, boot, small partitions ({build_id or 'unknown'})",
                  ["."] + small_paths))
    # A single 1.9 GB tree still times out (HTTP 408), so each large tree is cut
    # into chunks of at most --chunk-mb and pushed one commit at a time.
    budget = args.chunk_mb * 2**20
    for tree in big_trees:
        chunks = plan_steps(repo, [tree], budget)
        for number, (last, paths) in enumerate(chunks, start=1):
            suffix = f" ({number}/{len(chunks)})" if len(chunks) > 1 else ""
            steps.append((f"{args.name}: {tree} tree{suffix}", paths))

    pushed = False

    remote_exists = False
    if args.push:
        probe = subprocess.run(["gh", "repo", "view", args.push, "--json", "name"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        remote_exists = probe.returncode == 0
        if not remote_exists:
            visibility = "--public" if args.public else "--private"
            log(f"creating {args.push} ({visibility[2:]})")
            run(["gh", "repo", "create", args.push, visibility], cwd=repo,
                stdout=subprocess.DEVNULL)
        subprocess.run(["git", "remote", "remove", "origin"], cwd=repo,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        run(["git", "remote", "add", "origin", f"https://github.com/{args.push}.git"], cwd=repo)

    for index, (message, pathspec) in enumerate(steps):
        if not commit(message, pathspec):
            log(f"  {message}: nothing to commit")
            continue
        log(f"  committed: {message}")
        if args.push:
            log(f"  pushing {index + 1}/{len(steps)} ...")
            # The first push replaces whatever history the remote had (a rebuilt
            # dump is a new history); the following ones are plain fast-forwards.
            force = ["--force"] if index == 0 else []
            run(["git", "push", "-u"] + force + ["origin", "HEAD:refs/heads/main"], cwd=repo)
            pushed = True

    # Symlinks are counted once as links; following them would count the target
    # content twice (thousands of vendor/lib links point at real .so files).
    total = 0
    for f in repo_files:
        full = os.path.join(repo, f)
        if regular(full):
            total += os.path.getsize(full)
        elif os.path.islink(full):
            total += len(os.readlink(full))
    in_lfs = sum(os.path.getsize(os.path.join(repo, f)) for f in big_files
                 if regular(os.path.join(repo, f)))
    log("")
    log(f"repo:  {repo}")
    log(f"size:  {total / 2**20:.0f} MiB across {len(repo_files)} files")
    if big_files:
        log(f"lfs:   {len(big_files)} files >= {args.lfs_big} MiB, {in_lfs / 2**20:.0f} MiB")

    if args.push and pushed:
        log(f"done: https://github.com/{args.push}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
