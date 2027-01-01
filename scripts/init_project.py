#!/usr/bin/env python3
"""Initialize a new zero-forge game project directory and asset_manifest.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TARGET_PROFILES = {
    "roblox": {
        "scale_unit": "studs",
        "unit_to_meters": 0.28,
        "forward_axis": "-Z",
        "up_axis": "Y",
        "rig_standard": "roblox_r15",
    },
    "unity": {
        "scale_unit": "meters",
        "unit_to_meters": 1.0,
        "forward_axis": "+Z",
        "up_axis": "Y",
        "rig_standard": "humanoid_standard",
    },
    "godot": {
        "scale_unit": "meters",
        "unit_to_meters": 1.0,
        "forward_axis": "-Z",
        "up_axis": "Y",
        "rig_standard": "humanoid_standard",
    },
    "unreal": {
        "scale_unit": "centimeters",
        "unit_to_meters": 0.01,
        "forward_axis": "+X",
        "up_axis": "Z",
        "rig_standard": "humanoid_standard",
    },
    "generic": {
        "scale_unit": "meters",
        "unit_to_meters": 1.0,
        "forward_axis": "-Z",
        "up_axis": "Y",
        "rig_standard": "humanoid_standard",
    },
}

ASSET_SUBDIRS = [
    "assets/2d_refs",
    "assets/3d_raw",
    "assets/3d_rigged",
    "assets/3d_ready",
    "assets/vfx_meshes",
    "assets/animations",
    "assets/ui",
    "assets/flipbooks",
    "assets/audio/music",
    "assets/audio/sfx",
]


def main() -> int:
    skill_root = Path(__file__).resolve().parent.parent
    template_path = skill_root / "templates" / "asset_manifest.json"

    parser = argparse.ArgumentParser(description="Initialize a zero-forge project folder and manifest.")
    parser.add_argument("--project-dir", type=Path, required=True, help="Target project directory.")
    parser.add_argument("--name", required=True, help="Project/game name.")
    parser.add_argument(
        "--target",
        default="roblox",
        choices=sorted(TARGET_PROFILES.keys()),
        help="Target engine adapter (default: roblox).",
    )
    parser.add_argument("--style", default="", help="Optional initial art_direction.style override.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing asset_manifest.json.")
    args = parser.parse_args()

    if not template_path.exists():
        print(f"[error] Template not found: {template_path}", file=sys.stderr)
        return 1

    project_dir = args.project_dir.resolve()
    project_dir.mkdir(parents=True, exist_ok=True)
    for rel in ASSET_SUBDIRS:
        (project_dir / rel).mkdir(parents=True, exist_ok=True)

    manifest_path = project_dir / "asset_manifest.json"
    if manifest_path.exists() and not args.force:
        print(f"[error] {manifest_path} already exists. Pass --force to overwrite.", file=sys.stderr)
        return 1

    manifest = json.loads(template_path.read_text(encoding="utf-8"))
    profile = TARGET_PROFILES[args.target]
    manifest["project"] = args.name
    manifest["target_engine"] = args.target
    manifest["units"] = dict(profile)
    if args.style:
        manifest.setdefault("art_direction", {})["style"] = args.style

    # Keep rig_standard on animation entries aligned with target profile.
    for anim in manifest.get("assets", {}).get("animations", []):
        anim["rig_standard"] = profile["rig_standard"]

    # Adjust target_height if target uses meters/centimeters vs studs.
    if args.target != "roblox":
        factor = 0.28 / profile["unit_to_meters"]
        for ent in manifest.get("assets", {}).get("entities", []):
            if "target_height" in ent:
                ent["target_height"] = round(float(ent["target_height"]) * factor, 3)

    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)

    print(f"[ok] Initialized project '{args.name}' at {project_dir}")
    print(f"[ok] Target engine: {args.target} (units={profile['scale_unit']}, rig={profile['rig_standard']})")
    print(f"[ok] Created {len(ASSET_SUBDIRS)} asset directories and {manifest_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
