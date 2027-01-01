#!/usr/bin/env python3
"""Clean, center, scale, decimate, and export entity meshes in headless Blender.

Reads asset_manifest.json, centers pivots (X/Y=0, min Z=0), scales height uniformly
to target_height (in target units, e.g., studs or meters), applies optional rotation
fix, decimates polygons when exceeding max_tris, and exports .glb (static) or .fbx (rigged).

Compatible with Blender 3.6, 4.0, and 4.2+ LTS.
Usage:
  blender -b -P clean_meshes.py -- --manifest ./asset_manifest.json [--project-dir .] [--only-ids id1,id2]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import bpy  # type: ignore
from mathutils import Euler, Vector  # type: ignore


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Clean and optimize entity meshes from asset_manifest.json.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument("--project-dir", type=Path, default=None, help="Project root (defaults to manifest parent).")
    parser.add_argument("--only-ids", default="", help="Comma-separated entity IDs to process.")
    return parser.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def save_manifest_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def import_model(path: Path) -> None:
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            bpy.ops.import_scene.obj(filepath=str(path))
    else:
        raise ValueError(f"Unsupported input model format: {ext}")


def world_bbox(mesh_objs: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for obj in mesh_objs:
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            xs.append(wc.x)
            ys.append(wc.y)
            zs.append(wc.z)
    return Vector((min(xs), min(ys), min(zs))), Vector((max(xs), max(ys), max(zs)))


def count_tris(mesh_objs: list[bpy.types.Object]) -> tuple[int, int]:
    tris = 0
    verts = 0
    for obj in mesh_objs:
        mesh = obj.data
        tris += sum(max(1, len(p.vertices) - 2) for p in mesh.polygons)
        verts += len(mesh.vertices)
    return int(tris), int(verts)


def decimate_if_needed(mesh_objs: list[bpy.types.Object], max_tris: int) -> None:
    current_tris, _ = count_tris(mesh_objs)
    if current_tris <= max_tris or current_tris == 0:
        return

    ratio = max(0.05, min(1.0, (max_tris * 0.96) / current_tris))
    print(f"  [decimate] {current_tris} tris > {max_tris} budget; applying ratio={ratio:.4f}")
    for obj in mesh_objs:
        if obj.data.shape_keys is not None:
            print(f"  [warn] {obj.name} has shape keys; skipping destructive Decimate.", file=sys.stderr)
            continue
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        mod = obj.modifiers.new(name="_ZeroForgeDecimate", type="DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)


def process_entity(ent: dict[str, Any], project_dir: Path, default_max_tris: int) -> dict[str, Any]:
    clear_scene()
    rigged_rel = ent.get("rigged_3d_path", "")
    raw_rel = ent.get("raw_3d_path", "")
    src_path: Path | None = None
    if rigged_rel and (project_dir / rigged_rel).exists():
        src_path = project_dir / rigged_rel
    elif raw_rel and (project_dir / raw_rel).exists():
        src_path = project_dir / raw_rel

    if src_path is None:
        raise FileNotFoundError(f"No input model found for {ent['id']} (checked rigged_3d_path & raw_3d_path).")

    import_model(src_path)
    bpy.context.view_layer.update()

    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    arm_objs = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if not mesh_objs:
        raise RuntimeError(f"No mesh objects found after importing {src_path}")

    root_objs = [o for o in bpy.context.scene.objects if o.parent is None and o.type in ("MESH", "ARMATURE", "EMPTY")]

    # Optional rotation fix (degrees XYZ)
    rot_fix = ent.get("rotation_fix_deg")
    if rot_fix and len(rot_fix) == 3:
        rx, ry, rz = (math.radians(float(a)) for a in rot_fix)
        rot_eul = Euler((rx, ry, rz), "XYZ")
        for ro in root_objs:
            ro.rotation_euler = (rot_eul.to_matrix() @ ro.rotation_euler.to_matrix()).to_euler()
        bpy.context.view_layer.update()

    # Scale uniformly to target_height (Z axis in Blender)
    bb_min, bb_max = world_bbox(mesh_objs)
    height = bb_max.z - bb_min.z
    target_height = float(ent.get("target_height", height if height > 1e-4 else 5.0))
    if height > 1e-5:
        scale_factor = target_height / height
        for ro in root_objs:
            ro.scale = ro.scale * scale_factor
            ro.location = ro.location * scale_factor
        bpy.context.view_layer.update()

    # Center X/Y at 0 and place base at Z=0
    bb_min, bb_max = world_bbox(mesh_objs)
    cx = (bb_min.x + bb_max.x) * 0.5
    cy = (bb_min.y + bb_max.y) * 0.5
    offset = Vector((-cx, -cy, -bb_min.z))
    for ro in root_objs:
        ro.location = ro.location + offset
    bpy.context.view_layer.update()

    # Apply transforms safely (skip scale apply on parented meshes if armature holds transforms)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in arm_objs:
        obj.select_set(True)
    for obj in mesh_objs:
        if obj.parent is None or obj.parent.type != "ARMATURE":
            obj.select_set(True)
    if bpy.context.selected_objects:
        bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.context.view_layer.update()

    # Decimate if exceeding budget
    max_tris = int(ent.get("max_tris", default_max_tris))
    decimate_if_needed(mesh_objs, max_tris)
    bpy.context.view_layer.update()

    # Export
    fmt = ent.get("format") or ("fbx" if arm_objs or ent.get("rig_type") != "static" else "glb")
    out_rel = ent.get("local_path") or f"assets/3d_ready/{ent['id']}.{fmt}"
    out_path = project_dir / out_rel
    out_path.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs + arm_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_objs[0] if arm_objs else mesh_objs[0]

    if out_path.suffix.lower() == ".glb":
        bpy.ops.export_scene.gltf(
            filepath=str(out_path),
            export_format="GLB",
            use_selection=True,
            export_yup=True,
            export_texcoords=True,
            export_normals=True,
        )
    else:
        bpy.ops.export_scene.fbx(
            filepath=str(out_path),
            use_selection=True,
            axis_forward="-Z",
            axis_up="Y",
            apply_unit_scale=True,
            add_leaf_bones=False,
        )

    tri_count, vert_count = count_tris(mesh_objs)
    bone_count = sum(len(a.data.bones) for a in arm_objs)
    bb_min, bb_max = world_bbox(mesh_objs)
    dims = [round(bb_max.x - bb_min.x, 4), round(bb_max.y - bb_min.y, 4), round(bb_max.z - bb_min.z, 4)]

    ent["local_path"] = out_rel
    ent["format"] = out_path.suffix.lstrip(".").lower()
    return {
        "tri_count": tri_count,
        "vertex_count": vert_count,
        "bone_count": bone_count,
        "dimensions_xyz": dims,
        "min_z": round(bb_min.z, 4),
        "center_xy": [round((bb_min.x + bb_max.x) * 0.5, 4), round((bb_min.y + bb_max.y) * 0.5, 4)],
        "source_file": str(src_path.relative_to(project_dir)),
    }


def main() -> int:
    args = parse_args()
    if not args.manifest.exists():
        print(f"[error] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project_dir = (args.project_dir or args.manifest.parent).resolve()
    only_ids = {s.strip() for s in args.only_ids.split(",") if s.strip()}
    budgets = manifest.get("budgets", {})

    processed = 0
    for ent in manifest.get("assets", {}).get("entities", []):
        eid = ent["id"]
        if only_ids and eid not in only_ids:
            continue
        status = ent.get("status", "planned")
        has_input = bool(
            (ent.get("rigged_3d_path") and (project_dir / ent["rigged_3d_path"]).exists())
            or (ent.get("raw_3d_path") and (project_dir / ent["raw_3d_path"]).exists())
        )
        if not has_input and status not in ("generated", "rigged"):
            print(f"[skip] {eid}: no raw/rigged 3D file yet (status={status})")
            continue
        if not has_input:
            print(f"[warn] {eid}: status={status} but input 3D file missing, skipping.", file=sys.stderr)
            continue

        default_budget = budgets.get("max_tris_prop", 6000) if ent.get("rig_type") == "static" else budgets.get("max_tris_character", 10000)
        metrics = process_entity(ent, project_dir, int(default_budget))
        ent["metrics"] = metrics
        ent["status"] = "processed"
        save_manifest_atomic(args.manifest, manifest)
        processed += 1
        print(
            f"[ok] Entity {eid} -> {ent['local_path']} | tris={metrics['tri_count']}, "
            f"bones={metrics['bone_count']}, dims={metrics['dimensions_xyz']}, min_z={metrics['min_z']}"
        )

    print(f"[done] Cleaned {processed} entity mesh(es).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
