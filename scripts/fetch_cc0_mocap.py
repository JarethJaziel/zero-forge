#!/usr/bin/env python3
"""Download and bundle CC0 1.0 humanoid & creature animation packs into mocap_library/cc0/.

Uses urllib first, falling back to `gh api` so it works cleanly in both standard
environments and sandboxes authenticated via GitHub CLI.

Bundled packs (both CC0 1.0 Public Domain):
1. Quaternius Universal Animation Library (Standard, 46 clips, Rigify DEF skeleton)
   Source mirror: J-Ponzo/gltf-universal-animation-library
   Output: mocap_library/cc0/quaternius_humanoid_cc0.glb (single self-contained GLB v2)
2. GameShipKit Free 3D Game Animations - 6 Creatures
   Source: johnisking/free-3d-game-animations/creatures/
   Output: mocap_library/cc0/creatures/{bird,dog,dragon,fish,snake,spider}_all_motions.glb
"""

from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

QUATERNIUS_REPO = "J-Ponzo/gltf-universal-animation-library"
QUATERNIUS_BRANCH = "main"
QUATERNIUS_GLTF = "glTF/AnimationLibrary_Godot_Standard.gltf"
QUATERNIUS_BIN = "glTF/AnimationLibrary_Godot_Standard.bin"
QUATERNIUS_LICENSE = "LICENSE"

GAMESHIPKIT_REPO = "johnisking/free-3d-game-animations"
GAMESHIPKIT_BRANCH = "main"
GAMESHIPKIT_CREATURES = [
    "bird_all_motions.glb",
    "dog_all_motions.glb",
    "dragon_all_motions.glb",
    "fish_all_motions.glb",
    "snake_all_motions.glb",
    "spider_all_motions.glb",
]
GAMESHIPKIT_LICENSE = "LICENSE"


def fetch_github_raw(repo: str, path: str, branch: str = "main") -> bytes:
    """Fetch a raw file from GitHub via urllib, falling back to `gh api`."""
    raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{path}"
    req = urllib.request.Request(raw_url, headers={"User-Agent": "zero-forge-fetch/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
            if data:
                return data
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"  [info] urllib fallback for {repo}/{path}: {exc}", file=sys.stderr)

    cmd = [
        "gh",
        "api",
        "-H",
        "Accept: application/vnd.github.raw",
        f"repos/{repo}/contents/{path}?ref={branch}",
    ]
    res = subprocess.run(cmd, capture_output=True, check=False)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Failed to download {repo}/{path} via gh api: {err}")
    return res.stdout


def pack_gltf_to_glb(gltf_bytes: bytes, bin_bytes: bytes) -> bytes:
    """Pack a glTF JSON + external .bin buffer into a valid self-contained GLB v2."""
    gltf = json.loads(gltf_bytes.decode("utf-8"))
    buffers = gltf.get("buffers", [])
    if not buffers:
        raise ValueError("Source glTF has no buffers entry.")
    if len(buffers) > 1:
        raise ValueError(f"Expected 1 buffer in Quaternius glTF, found {len(buffers)}.")

    buffers[0].pop("uri", None)
    buffers[0]["byteLength"] = len(bin_bytes)

    json_payload = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_pad = (4 - (len(json_payload) % 4)) % 4
    if json_pad:
        json_payload += b" " * json_pad

    bin_payload = bin_bytes
    bin_pad = (4 - (len(bin_payload) % 4)) % 4
    if bin_pad:
        bin_payload += b"\x00" * bin_pad

    # GLB v2 header (12 bytes) + JSON chunk header (8) + JSON + BIN chunk header (8) + BIN
    total_length = 12 + 8 + len(json_payload) + 8 + len(bin_payload)
    header = struct.pack("<III", 0x46546C67, 2, total_length)  # 'glTF', version 2
    json_chunk_header = struct.pack("<II", len(json_payload), 0x4E4F534A)  # 'JSON'
    bin_chunk_header = struct.pack("<II", len(bin_payload), 0x004E4942)  # 'BIN\0'

    return header + json_chunk_header + json_payload + bin_chunk_header + bin_payload


def validate_glb_header(data: bytes, label: str) -> None:
    if len(data) < 20:
        raise ValueError(f"{label}: file too small ({len(data)} bytes)")
    magic, version, total_length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2:
        raise ValueError(f"{label}: invalid GLB v2 header (magic={magic:#x}, version={version})")
    if total_length != len(data):
        raise ValueError(f"{label}: length mismatch (header={total_length}, actual={len(data)})")


def main() -> int:
    skill_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Fetch and bundle CC0 animation packs into mocap_library/cc0/.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=skill_root / "mocap_library",
        help="Path to mocap_library directory (default: <skill_root>/mocap_library).",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip downloading files that already exist and are non-empty.",
    )
    parser.add_argument(
        "--skip-creatures",
        action="store_true",
        help="Skip downloading the 6 GameShipKit creature packs.",
    )
    args = parser.parse_args()

    out_dir: Path = args.out_dir.resolve()
    cc0_dir = out_dir / "cc0"
    creatures_dir = cc0_dir / "creatures"
    cc0_dir.mkdir(parents=True, exist_ok=True)
    creatures_dir.mkdir(parents=True, exist_ok=True)

    # 1. Quaternius Universal Animation Library (Standard, CC0 1.0)
    quaternius_out = cc0_dir / "quaternius_humanoid_cc0.glb"
    q_license_text = ""
    if args.skip_existing and quaternius_out.exists() and quaternius_out.stat().st_size > 0:
        print(f"[skip] {quaternius_out} already exists ({quaternius_out.stat().st_size:,} bytes)")
    else:
        print(f"[fetch] {QUATERNIUS_REPO}/{QUATERNIUS_GLTF} ...")
        gltf_bytes = fetch_github_raw(QUATERNIUS_REPO, QUATERNIUS_GLTF, QUATERNIUS_BRANCH)
        print(f"[fetch] {QUATERNIUS_REPO}/{QUATERNIUS_BIN} ...")
        bin_bytes = fetch_github_raw(QUATERNIUS_REPO, QUATERNIUS_BIN, QUATERNIUS_BRANCH)
        glb_bytes = pack_gltf_to_glb(gltf_bytes, bin_bytes)
        validate_glb_header(glb_bytes, "quaternius_humanoid_cc0.glb")
        quaternius_out.write_bytes(glb_bytes)
        print(f"[ok] Wrote {quaternius_out} ({len(glb_bytes):,} bytes)")

    try:
        q_license_text = fetch_github_raw(QUATERNIUS_REPO, QUATERNIUS_LICENSE, QUATERNIUS_BRANCH).decode("utf-8", errors="replace")
    except Exception as exc:
        print(f"[warn] Could not fetch Quaternius LICENSE: {exc}", file=sys.stderr)

    # 2. GameShipKit 6 Creatures (CC0 1.0)
    g_license_text = ""
    if not args.skip_creatures:
        for fname in GAMESHIPKIT_CREATURES:
            target = creatures_dir / fname
            if args.skip_existing and target.exists() and target.stat().st_size > 0:
                print(f"[skip] {target} already exists ({target.stat().st_size:,} bytes)")
                continue
            print(f"[fetch] {GAMESHIPKIT_REPO}/creatures/{fname} ...")
            data = fetch_github_raw(GAMESHIPKIT_REPO, f"creatures/{fname}", GAMESHIPKIT_BRANCH)
            validate_glb_header(data, fname)
            target.write_bytes(data)
            print(f"[ok] Wrote {target} ({len(data):,} bytes)")
        try:
            g_license_text = fetch_github_raw(GAMESHIPKIT_REPO, GAMESHIPKIT_LICENSE, GAMESHIPKIT_BRANCH).decode("utf-8", errors="replace")
        except Exception as exc:
            print(f"[warn] Could not fetch GameShipKit LICENSE: {exc}", file=sys.stderr)

    # 3. Consolidated CC0 1.0 license & optional attribution notice
    license_out = out_dir / "LICENSE-CC0.txt"
    cc0_body = (q_license_text or g_license_text).strip()
    header_notice = "\n".join(
        [
            "zero-forge bundled CC0 animation assets",
            "========================================",
            "",
            "All files inside mocap_library/cc0/ are distributed under CC0 1.0 Universal",
            "(Public Domain Dedication). Attribution is not legally required, but we",
            "gratefully credit the original creators:",
            "",
            "1. mocap_library/cc0/quaternius_humanoid_cc0.glb",
            "   Creator: Quaternius (https://quaternius.com)",
            "   Pack: Universal Animation Library (Standard free edition, CC0 1.0)",
            f"   Mirror: https://github.com/{QUATERNIUS_REPO}",
            "",
            "2. mocap_library/cc0/creatures/*.glb",
            "   Creator: Jaehyun Cho / GameShipKit (https://gameshipkit.com)",
            "   Pack: Free 3D Game Animations (CC0 1.0)",
            f"   Source: https://github.com/{GAMESHIPKIT_REPO}",
            "",
            "------------------------------------------------------------------------",
            "",
        ]
    )
    if cc0_body:
        license_out.write_text(header_notice + cc0_body + "\n", encoding="utf-8")
        print(f"[ok] Wrote {license_out}")
    elif not license_out.exists():
        license_out.write_text(
            header_notice
            + "Full CC0 1.0 text: https://creativecommons.org/publicdomain/zero/1.0/legalcode\n",
            encoding="utf-8",
        )
        print(f"[ok] Wrote {license_out} (URL reference)")

    print("[done] CC0 mocap library ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
