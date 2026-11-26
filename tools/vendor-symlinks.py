#!/usr/bin/env python3
"""
Derive vendor/symlinks.json from a materialized X6850 dump.

Output orientation is the one extract_utils wants:

    { "vendor/bin/mt6789/camerahalserver": ["vendor/bin/hw/camerahalserver"] }

i.e. real file -> list of paths that should be symlinks to it.

Only symlinks whose target exists in the dump are recorded, and toybox
applets are left out (hardware/mediatek provides them).

Usage: tools/vendor-symlinks.py <dump-root> [out.json]
"""
import json
import os
import posixpath
import sys

SKIP_REAL = {"vendor/bin/toybox_vendor"}
PARTITIONS = ("vendor", "vendor_dlkm", "system_ext")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)

    dump_root = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "vendor", "symlinks.json",
    )

    regular, links = set(), {}
    for partition in PARTITIONS:
        root = os.path.join(dump_root, partition)
        if not os.path.isdir(root):
            continue
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                full = os.path.join(dirpath, name)
                repo_path = os.path.relpath(full, dump_root).replace(os.sep, "/")
                if os.path.islink(full):
                    links[repo_path] = os.readlink(full)
                else:
                    regular.add(repo_path)

    result = {}
    unresolved = 0
    for link, target in links.items():
        if target.startswith("/"):
            dest = target.lstrip("/")
        else:
            dest = posixpath.normpath(
                posixpath.join(posixpath.dirname(link), target)
            )
        if dest not in regular:
            unresolved += 1
            continue
        result.setdefault(dest, []).append(link)

    result = {k: sorted(v) for k, v in sorted(result.items()) if k not in SKIP_REAL}
    with open(out_path, "w") as handle:
        json.dump(result, handle, indent=4)
        handle.write("\n")

    print(f"symlinks found: {len(links)}")
    print(f"real files with symlinks: {len(result)}")
    print(f"skipped/unresolved: {unresolved}")


if __name__ == "__main__":
    main()
