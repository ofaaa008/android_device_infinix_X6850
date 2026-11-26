#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Print AVB metadata for an Android partition image.

Emits the same shape as `avbtool info_image` so a dump repo carries the
verification data next to the image without requiring avbtool at read time.
Pure standard library: no avbtool, no pip installs.

Usage:
    tools/avb-info.py <image> [<image> ...]
    tools/avb-info.py --out <dir> <image> ...
"""

from __future__ import annotations

import argparse
import hashlib
import os
import struct
import sys

FOOTER_MAGIC = b"AVBf"
VBMETA_MAGIC = b"AVB0"
FOOTER_SIZE = 64
HEADER_SIZE = 256

ALGORITHMS = {
    0: "NONE",
    1: "SHA256_RSA2048",
    2: "SHA256_RSA4096",
    3: "SHA256_RSA8192",
    4: "SHA512_RSA2048",
    5: "SHA512_RSA4096",
    6: "SHA512_RSA8192",
}

TAG_PROPERTY = 0
TAG_HASHTREE = 1
TAG_HASH = 2
TAG_KERNEL_CMDLINE = 3
TAG_CHAIN_PARTITION = 4


def cstr(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def read_footer(data: bytes) -> dict | None:
    """Return the AVB footer fields, or None when the image is unsigned."""
    if len(data) < FOOTER_SIZE:
        return None
    foot = data[-FOOTER_SIZE:]
    if foot[:4] != FOOTER_MAGIC:
        return None
    major, minor, original, vb_off, vb_size = struct.unpack_from(">2I3Q", foot, 4)
    return {
        "version": f"{major}.{minor}",
        "original_image_size": original,
        "vbmeta_offset": vb_off,
        "vbmeta_size": vb_size,
    }


def parse_header(vbmeta: bytes) -> dict:
    (major, minor, auth_size, aux_size, algorithm) = struct.unpack_from(">2I2QI", vbmeta, 4)
    (hash_off, hash_size, sig_off, sig_size, pk_off, pk_size,
     pkm_off, pkm_size, desc_off, desc_size) = struct.unpack_from(">10Q", vbmeta, 32)
    rollback_index = struct.unpack_from(">Q", vbmeta, 112)[0]
    flags, rb_location = struct.unpack_from(">2I", vbmeta, 120)
    release = cstr(vbmeta[128:176])
    # Offsets in the header are relative to the start of their own block, not to
    # the start of the vbmeta image: the auth block follows the 256-byte header
    # and the aux block follows the auth block.
    auth_start = HEADER_SIZE
    aux_start = HEADER_SIZE + auth_size
    return {
        "libavb": f"{major}.{minor}",
        "auth_size": auth_size,
        "aux_size": aux_size,
        "algorithm": ALGORITHMS.get(algorithm, f"UNKNOWN({algorithm})"),
        "hash": (auth_start + hash_off, hash_size),
        "signature": (auth_start + sig_off, sig_size),
        "public_key": (aux_start + pk_off, pk_size),
        "descriptors": (aux_start + desc_off, desc_size),
        "rollback_index": rollback_index,
        "flags": flags,
        "rollback_index_location": rb_location,
        "release_string": release,
    }


def parse_descriptors(vbmeta: bytes, offset: int, size: int) -> list[dict]:
    out: list[dict] = []
    pos = offset
    end = offset + size
    while pos + 16 <= end:
        tag, follow = struct.unpack_from(">2Q", vbmeta, pos)
        body = vbmeta[pos + 16:pos + 16 + follow]
        if len(body) < follow:
            break
        if tag == TAG_HASH:
            # image_size is 64-bit; the fixed part is 116 bytes and the
            # variable part is name + salt + digest, all length-prefixed with
            # no separators.
            image_size = struct.unpack_from(">Q", body, 0)[0]
            algorithm = cstr(body[8:40])
            name_len, salt_len, digest_len, flags = struct.unpack_from(">4I", body, 40)
            cursor = 116
            name = cstr(body[cursor:cursor + name_len])
            cursor += name_len
            salt = body[cursor:cursor + salt_len]
            cursor += salt_len
            digest = body[cursor:cursor + digest_len]
            out.append({
                "kind": "hash",
                "image_size": image_size,
                "algorithm": algorithm,
                "partition": name,
                "salt": salt.hex(),
                "digest": digest.hex(),
                "flags": flags,
            })
        elif tag == TAG_HASHTREE:
            dm_version = struct.unpack_from(">I", body, 0)[0]
            image_size = struct.unpack_from(">Q", body, 4)[0]
            tree_offset = struct.unpack_from(">Q", body, 12)[0]
            tree_size = struct.unpack_from(">Q", body, 20)[0]
            (data_block_size, hash_block_size, fec_roots) = struct.unpack_from(">3I", body, 28)
            fec_offset = struct.unpack_from(">Q", body, 40)[0]
            fec_size = struct.unpack_from(">Q", body, 48)[0]
            algorithm = cstr(body[56:88])
            name_len, salt_len, digest_len, flags = struct.unpack_from(">4I", body, 88)
            cursor = 164
            name = cstr(body[cursor:cursor + name_len])
            cursor += name_len
            salt = body[cursor:cursor + salt_len]
            cursor += salt_len
            digest = body[cursor:cursor + digest_len]
            out.append({
                "kind": "hashtree",
                "dm_version": dm_version,
                "image_size": image_size,
                "algorithm": algorithm,
                "partition": name,
                "tree_offset": tree_offset,
                "tree_size": tree_size,
                "data_block_size": data_block_size,
                "hash_block_size": hash_block_size,
                "fec_roots": fec_roots,
                "fec_offset": fec_offset,
                "fec_size": fec_size,
                "salt": salt.hex(),
                "digest": digest.hex(),
                "flags": flags,
            })
        elif tag == TAG_PROPERTY:
            # key and value are NUL-terminated strings after the two lengths.
            rest = body[16:]
            key = cstr(rest)
            value = cstr(rest[len(key) + 1:]) if len(rest) > len(key) else ""
            out.append({"kind": "prop", "key": key, "value": value})
        elif tag == TAG_CHAIN_PARTITION:
            rb_location, name_len, pk_len = struct.unpack_from(">3I", body, 0)
            name = cstr(body[76:76 + name_len])
            pk = body[76 + name_len:76 + name_len + pk_len]
            out.append({
                "kind": "chain",
                "partition": name,
                "rollback_index": rb_location,
                "public_key_sha1": hashlib.sha1(pk).hexdigest() if pk else "(none)",
            })
        elif tag == TAG_KERNEL_CMDLINE:
            (flags,) = struct.unpack_from(">I", body, 0)
            cmdline = cstr(body[4:])
            out.append({"kind": "cmdline", "flags": flags, "cmdline": cmdline})
        pos += 16 + follow
    return out


def _field(label: str, value, width: int = 26) -> str:
    return f"{label:<{width}}{value}"


def _desc_field(label: str, value, width: int = 23) -> str:
    return f"      {label:<{width}}{value}"


def render(name: str, data: bytes) -> str | None:
    """Render one image. Mirrors `avbtool info_image` line for line."""
    footer = read_footer(data)
    lines: list[str] = []

    if footer is not None:
        vb_off, vb_size = footer["vbmeta_offset"], footer["vbmeta_size"]
        vbmeta = data[vb_off:vb_off + vb_size]
        lines += [
            _field("Footer version:", footer["version"]),
            _field("Image size:", f"{len(data)} bytes"),
            _field("Original image size:", f"{footer['original_image_size']} bytes"),
            _field("VBMeta offset:", vb_off),
            _field("VBMeta size:", f"{vb_size} bytes"),
            "--",
        ]
    else:
        # A standalone vbmeta partition has no footer: the vbmeta image is the
        # whole file.
        vbmeta = data
        vb_off = 0
        vb_size = len(data)

    if len(vbmeta) < HEADER_SIZE or vbmeta[:4] != VBMETA_MAGIC:
        return None

    head = parse_header(vbmeta)
    pk_off, pk_size = head["public_key"]
    key = vbmeta[pk_off:pk_off + pk_size]

    lines += [
        _field("Minimum libavb version:", head["libavb"]),
        _field("Header Block:", f"{HEADER_SIZE} bytes"),
        _field("Authentication Block:", f"{head['auth_size']} bytes"),
        _field("Auxiliary Block:", f"{head['aux_size']} bytes"),
    ]
    if key:
        lines.append(_field("Public key (sha1):", hashlib.sha1(key).hexdigest()))
    lines += [
        _field("Algorithm:", head["algorithm"]),
        _field("Rollback Index:", head["rollback_index"]),
        _field("Flags:", head["flags"]),
        _field("Rollback Index Location:", head["rollback_index_location"]),
        _field("Release String:", f"'{head['release_string']}'"),
        "Descriptors:",
    ]

    desc_off, desc_size = head["descriptors"]
    for desc in parse_descriptors(vbmeta, desc_off, desc_size):
        kind = desc["kind"]
        if kind == "hash":
            lines += [
                "    Hash descriptor:",
                _desc_field("Image Size:", f"{desc['image_size']} bytes"),
                _desc_field("Hash Algorithm:", desc["algorithm"]),
                _desc_field("Partition Name:", desc["partition"]),
                _desc_field("Salt:", desc["salt"]),
                _desc_field("Digest:", desc["digest"]),
                _desc_field("Flags:", desc["flags"]),
            ]
        elif kind == "hashtree":
            lines += [
                "    Hashtree descriptor:",
                _desc_field("Version of dm-verity:", desc["dm_version"]),
                _desc_field("Image Size:", f"{desc['image_size']} bytes"),
                _desc_field("Tree Offset:", desc["tree_offset"]),
                _desc_field("Tree Size:", f"{desc['tree_size']} bytes"),
                _desc_field("Data Block Size:", f"{desc['data_block_size']} bytes"),
                _desc_field("Hash Block Size:", f"{desc['hash_block_size']} bytes"),
                _desc_field("FEC num roots:", desc["fec_roots"]),
                _desc_field("FEC offset:", desc["fec_offset"]),
                _desc_field("FEC size:", f"{desc['fec_size']} bytes"),
                _desc_field("Hash Algorithm:", desc["algorithm"]),
                _desc_field("Partition Name:", desc["partition"]),
                _desc_field("Salt:", desc["salt"]),
                _desc_field("Root Digest:", desc["digest"]),
                _desc_field("Flags:", desc["flags"]),
            ]
        elif kind == "prop":
            lines.append(f"    Prop: {desc['key']} -> '{desc['value']}'")
        elif kind == "chain":
            lines += [
                "    Chain Partition descriptor:",
                f"      {'Partition Name:':<25}{desc['partition']}",
                f"      {'Rollback Index Location:':<25}{desc['rollback_index']}",
                f"      {'Public key (sha1):':<25}{desc['public_key_sha1']}",
            ]
        elif kind == "cmdline":
            lines += [
                "    Kernel Cmdline descriptor:",
                _desc_field("Flags:", desc["flags"]),
                _desc_field("Kernel Cmdline:", f"'{desc['cmdline']}'"),
            ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+")
    parser.add_argument("--out", help="write <out>/<image basename>.txt instead of stdout")
    args = parser.parse_args()

    status = 0
    for path in args.images:
        with open(path, "rb") as handle:
            data = handle.read()
        text = render(os.path.basename(path), data)
        if text is None:
            print(f"{path}: no AVB footer", file=sys.stderr)
            status = 1
            continue
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            dest = os.path.join(args.out, os.path.basename(path) + ".txt")
            with open(dest, "w") as handle:
                handle.write(text)
            print(f"wrote {dest}", file=sys.stderr)
        else:
            print(text, end="")
    return status


if __name__ == "__main__":
    sys.exit(main())
