#!/usr/bin/env python3
"""Validate a zero-forge asset_manifest.json across pipeline phases and print a gate summary."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

VALID_STATUSES = {
    "planned",
    "ref_ready",
    "generated",
    "rigged",
    "processed",
    "uploaded",
    "approved",
    "deprecated",
}
VALID_RIG_TYPES = {"humanoid_mocap", "creature_autorig", "static"}
VALID_RIG_SOURCES = {"unirig", "mixamo", "none", "manual"}
VALID_GENERATORS = {"hunyuan3d", "trellis", "procedural", "manual"}
ASSET_SECTIONS = ("entities", "vfx_meshes", "animations", "ui", "audio")
GENERATED_OR_LATER = {"generated", "rigged", "processed", "uploaded", "approved"}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    skill_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Validate zero-forge asset_manifest.json.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument(
        "--catalog",
        type=Path,
        default=skill_root / "mocap_library" / "catalog.json",
        help="Path to mocap_library/catalog.json.",
    )
    parser.add_argument(
        "--phase",
        type=int,
        choices=[1, 2, 3, 4, 5],
        default=None,
        help="Optional gate phase (1-5) for phase-specific checks.",
    )
    parser.add_argument(
        "--strict-files",
        action="store_true",
        help="Fail if local_path files are missing for assets with status >= generated.",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=None,
        help="Project root for resolving relative paths (defaults to manifest parent dir).",
    )
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    if not args.manifest.exists():
        print(f"[ERROR] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    manifest = load_json(args.manifest)
    project_dir = (args.project_dir or args.manifest.parent).resolve()

    # Load mocap catalog
    humanoid_mocap_ids: set[str] = set()
    if args.catalog.exists():
        catalog = load_json(args.catalog)
        humanoid_mocap_ids = set(catalog.get("humanoid_animations", {}).keys())
    else:
        warnings.append(f"Mocap catalog not found at {args.catalog}; skipping mocap_id lookup.")

    # Root fields
    for key in ("schema_version", "project", "version", "target_engine", "units", "art_direction", "assets", "abilities"):
        if key not in manifest:
            errors.append(f"Missing required root field: '{key}'")

    assets = manifest.get("assets", {})
    if not isinstance(assets, dict):
        errors.append("'assets' must be a JSON object.")
        assets = {}

    budgets = manifest.get("budgets", {})
    by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    counts: dict[str, int] = {}
    status_counts: dict[str, int] = {}

    for section in ASSET_SECTIONS:
        items = assets.get(section, [])
        if not isinstance(items, list):
            errors.append(f"'assets.{section}' must be a list.")
            continue
        counts[section] = len(items)
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append(f"assets.{section}[{idx}] must be an object.")
                continue
            item_id = item.get("id")
            if not item_id or not isinstance(item_id, str):
                errors.append(f"assets.{section}[{idx}] missing valid string 'id'.")
                continue
            if item_id in by_id:
                prev_sec, _ = by_id[item_id]
                errors.append(f"Duplicate global asset id '{item_id}' in assets.{prev_sec} and assets.{section}.")
            else:
                by_id[item_id] = (section, item)

            status = item.get("status")
            if status not in VALID_STATUSES:
                errors.append(f"{item_id}: invalid status '{status}'. Expected one of {sorted(VALID_STATUSES)}.")
            else:
                status_counts[status] = status_counts.get(status, 0) + 1

            if "engine_id" not in item or not isinstance(item.get("engine_id"), str):
                errors.append(f"{item_id}: missing string field 'engine_id'.")

            if section == "entities":
                rt = item.get("rig_type")
                if rt not in VALID_RIG_TYPES:
                    errors.append(f"{item_id}: invalid rig_type '{rt}'. Expected {sorted(VALID_RIG_TYPES)}.")
                rs = item.get("rig_source", "none")
                if rs not in VALID_RIG_SOURCES:
                    errors.append(f"{item_id}: invalid rig_source '{rs}'. Expected {sorted(VALID_RIG_SOURCES)}.")
                gen = item.get("generator", "hunyuan3d")
                if gen not in VALID_GENERATORS:
                    errors.append(f"{item_id}: invalid generator '{gen}'. Expected {sorted(VALID_GENERATORS)}.")

            if section == "animations":
                mocap_id = item.get("mocap_id", "")
                if not mocap_id:
                    errors.append(f"{item_id}: missing 'mocap_id'.")
                elif humanoid_mocap_ids and not mocap_id.startswith("custom:") and mocap_id not in humanoid_mocap_ids:
                    errors.append(
                        f"{item_id}: mocap_id '{mocap_id}' not found in catalog.json (use 'custom:<file.fbx>' for custom clips)."
                    )

            if section == "audio":
                lic = str(item.get("license", "")).strip()
                if not lic:
                    errors.append(f"{item_id}: audio asset missing 'license' field (e.g. 'CC0-1.0', 'Google-Flow-Generated').")

            # Strict file check
            if args.strict_files and status in GENERATED_OR_LATER:
                local_path = item.get("local_path", "")
                if not local_path:
                    errors.append(f"{item_id}: status='{status}' requires non-empty 'local_path'.")
                elif not (project_dir / local_path).exists():
                    errors.append(f"{item_id}: missing local file '{project_dir / local_path}' (status='{status}').")

            # Phase-specific checks
            if args.phase == 2 and section == "entities":
                ref_path = item.get("ref_2d_path", "")
                if not ref_path:
                    errors.append(f"{item_id}: Phase 2 requires 'ref_2d_path'.")
                elif args.strict_files and not (project_dir / ref_path).exists():
                    errors.append(f"{item_id}: Phase 2 ref_2d_path not found: {project_dir / ref_path}")

            if args.phase == 4 and section in ("entities", "vfx_meshes"):
                metrics = item.get("metrics") or {}
                if status in ("processed", "uploaded", "approved"):
                    tri_count = metrics.get("tri_count")
                    if tri_count is None:
                        warnings.append(f"{item_id}: missing metrics.tri_count in Phase 4.")
                    else:
                        default_budget = (
                            budgets.get("max_tris_vfx", 1500)
                            if section == "vfx_meshes"
                            else budgets.get("max_tris_character", 10000)
                        )
                        max_tris = int(item.get("max_tris", default_budget))
                        if int(tri_count) > max_tris:
                            errors.append(f"{item_id}: tri_count ({tri_count}) exceeds budget max_tris ({max_tris}).")
                    if section == "vfx_meshes" and metrics.get("has_uvs") is False:
                        errors.append(f"{item_id}: VFX mesh has no UV layer.")

            if args.phase == 5:
                eid = str(item.get("engine_id", "")).strip()
                if not eid:
                    errors.append(f"{item_id}: Phase 5 requires non-empty 'engine_id'.")

    # Validate Regla del Paquete Completo (7 required linked pieces per ability)
    abilities = manifest.get("abilities", [])
    if not isinstance(abilities, list):
        errors.append("'abilities' must be a list.")
        abilities = []
    counts["abilities"] = len(abilities)

    seen_abilities: set[str] = set()
    for idx, ab in enumerate(abilities):
        ab_id = ab.get("id", f"abilities[{idx}]")
        if ab_id in seen_abilities:
            errors.append(f"Duplicate ability id '{ab_id}'.")
        seen_abilities.add(ab_id)

        owner = ab.get("owner_entity_id")
        if owner and (owner not in by_id or by_id[owner][0] != "entities"):
            errors.append(f"{ab_id}: owner_entity_id '{owner}' must exist in assets.entities.")

        # 1. icon_ui_id -> ui
        _require_ref(ab, ab_id, "icon_ui_id", {"ui"}, by_id, errors)
        # 2. animation_id -> animations
        _require_ref(ab, ab_id, "animation_id", {"animations"}, by_id, errors)
        # 3. anticipation_vfx_id -> vfx_meshes or ui
        _require_ref(ab, ab_id, "anticipation_vfx_id", {"vfx_meshes", "ui"}, by_id, errors)
        # 4. active_vfx_ids -> non-empty list in vfx_meshes or ui
        _require_ref_list(ab, ab_id, "active_vfx_ids", {"vfx_meshes", "ui"}, by_id, errors)
        # 5. impact_vfx_ids -> non-empty list in vfx_meshes or ui
        _require_ref_list(ab, ab_id, "impact_vfx_ids", {"vfx_meshes", "ui"}, by_id, errors)
        # 6. sfx_cast_id -> audio
        _require_ref(ab, ab_id, "sfx_cast_id", {"audio"}, by_id, errors)
        # 7. sfx_impact_id -> audio
        _require_ref(ab, ab_id, "sfx_impact_id", {"audio"}, by_id, errors)

    # Summary table (ready for Validation Gates)
    print(f"=== zero-forge Manifest Summary: {manifest.get('project')} ({manifest.get('target_engine')}) ===")
    if args.phase:
        print(f"Phase gate: {args.phase}")
    print("-" * 52)
    print(f"{'Category':<20} {'Count':>8}")
    print("-" * 52)
    for sec in (*ASSET_SECTIONS, "abilities"):
        print(f"{sec:<20} {counts.get(sec, 0):>8}")
    total_assets = sum(counts.get(sec, 0) for sec in ASSET_SECTIONS)
    print("-" * 52)
    print(f"{'Total Assets':<20} {total_assets:>8}")
    if status_counts:
        status_str = ", ".join(f"{k}={v}" for k, v in sorted(status_counts.items()))
        print(f"Statuses: {status_str}")
    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(f"  [WARN] {w}")
    if errors:
        print("\nErrors:")
        for e in errors:
            print(f"  [ERROR] {e}")
        print(f"\n[FAIL] {len(errors)} error(s) found.")
        return 1

    print("\n[PASS] Manifest is valid.")
    return 0


def _require_ref(
    ab: dict[str, Any],
    ab_id: str,
    field: str,
    allowed_sections: set[str],
    by_id: dict[str, tuple[str, dict[str, Any]]],
    errors: list[str],
) -> None:
    ref = ab.get(field)
    if not ref or not isinstance(ref, str):
        errors.append(f"{ab_id}: Full-Package Rule violation — missing required '{field}'.")
        return
    if ref not in by_id:
        errors.append(f"{ab_id}: '{field}' references unknown asset id '{ref}'.")
        return
    sec, _ = by_id[ref]
    if sec not in allowed_sections:
        errors.append(f"{ab_id}: '{field}'='{ref}' is in '{sec}', expected one of {sorted(allowed_sections)}.")


def _require_ref_list(
    ab: dict[str, Any],
    ab_id: str,
    field: str,
    allowed_sections: set[str],
    by_id: dict[str, tuple[str, dict[str, Any]]],
    errors: list[str],
) -> None:
    refs = ab.get(field)
    if not isinstance(refs, list) or len(refs) == 0:
        errors.append(f"{ab_id}: Full-Package Rule violation — '{field}' must be a non-empty list.")
        return
    for ref in refs:
        if not isinstance(ref, str) or ref not in by_id:
            errors.append(f"{ab_id}: '{field}' references unknown asset id '{ref}'.")
            continue
        sec, _ = by_id[ref]
        if sec not in allowed_sections:
            errors.append(f"{ab_id}: '{field}'='{ref}' is in '{sec}', expected one of {sorted(allowed_sections)}.")


if __name__ == "__main__":
    raise SystemExit(main())
