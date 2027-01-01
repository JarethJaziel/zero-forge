#!/usr/bin/env python3
"""Generate procedural VFX meshes with clean [0, 1] UVs in headless Blender.

Supports 6 primitives designed for texture scrolling and engine-agnostic VFX:
  - slash_arc
  - aura_cylinder
  - shockwave_ring
  - beam_cone
  - impact_dome
  - spiral_ribbon

Compatible with Blender 3.6, 4.0, and 4.2+ LTS.
Usage:
  blender -b -P generate_vfx_meshes.py -- --manifest ./asset_manifest.json [--project-dir .] [--only-ids a,b] [--format glb|fbx]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import bmesh  # type: ignore
import bpy  # type: ignore
from mathutils import Matrix, Vector  # type: ignore


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Generate procedural VFX meshes from asset_manifest.json.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument("--project-dir", type=Path, default=None, help="Project root (defaults to manifest parent).")
    parser.add_argument("--only-ids", default="", help="Comma-separated VFX mesh IDs to generate.")
    parser.add_argument("--format", choices=["glb", "fbx", "manifest"], default="manifest", help="Override export format.")
    return parser.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def save_manifest_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def build_grid_mesh(
    name: str,
    grid_verts: list[list[Vector]],
    wrap_u: bool = False,
    triangulate: bool = False,
) -> bpy.types.Object:
    """Create a smooth quad mesh with exact [0, 1] UVs from a (v_rows x u_cols) point grid."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.verify()

    rows = len(grid_verts)
    cols = len(grid_verts[0])
    bm_verts = [[bm.verts.new(pt) for pt in row] for row in grid_verts]

    u_steps = cols if wrap_u else cols - 1
    v_steps = rows - 1

    for j in range(v_steps):
        v0 = j / v_steps
        v1 = (j + 1) / v_steps
        for i in range(u_steps):
            i_next = (i + 1) % cols if wrap_u else i + 1
            u0 = i / u_steps
            u1 = (i + 1) / u_steps
            try:
                face = bm.faces.new((
                    bm_verts[j][i],
                    bm_verts[j][i_next],
                    bm_verts[j + 1][i_next],
                    bm_verts[j + 1][i],
                ))
                face.smooth = True
                uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
                for loop, uv in zip(face.loops, uvs):
                    loop[uv_layer].uv = uv
            except ValueError:
                # Degenerate pole/collapsed edge; skip duplicate vertex face safely.
                continue

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if triangulate:
        bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return obj


def make_slash_arc(name: str, params: dict[str, Any]) -> bpy.types.Object:
    inner_r = float(params.get("inner_radius", 2.0))
    outer_r = float(params.get("outer_radius", 5.5))
    arc_deg = float(params.get("arc_angle_deg", 150.0))
    thickness = float(params.get("thickness", 0.4))
    tilt_deg = float(params.get("tilt_deg", 10.0))
    segments = max(6, int(params.get("segments", 24)))
    rings = max(2, int(params.get("rings", 4)))
    triangulate = bool(params.get("triangulate", False))

    arc_rad = math.radians(arc_deg)
    start_angle = -arc_rad * 0.5
    tilt_mat = Matrix.Rotation(math.radians(tilt_deg), 4, "X")

    grid: list[list[Vector]] = []
    for j in range(segments + 1):
        v = j / segments
        angle = start_angle + v * arc_rad
        # Taper thickness and crescent width cleanly to 0 at both ends
        taper = math.sin(v * math.pi)
        local_outer = inner_r + (outer_r - inner_r) * (0.25 + 0.75 * taper)
        local_inner = inner_r + (local_outer - inner_r) * 0.12 * (1.0 - taper)
        row: list[Vector] = []
        for i in range(rings + 1):
            u = i / rings
            r = local_inner + (local_outer - local_inner) * u
            # Arch subtly along Z for crisp readable crescent volume
            z = thickness * math.sin(u * math.pi) * taper
            # Forward is -Z in Roblox/Godot standard (arc sweeps around +Y -> XY plane -> tilted)
            x = math.sin(angle) * r
            y = -math.cos(angle) * r
            pt = tilt_mat @ Vector((x, y, z))
            row.append(pt)
        grid.append(row)

    return build_grid_mesh(name, grid, wrap_u=False, triangulate=triangulate)


def make_aura_cylinder(name: str, params: dict[str, Any]) -> bpy.types.Object:
    r_bot = float(params.get("radius_bottom", 1.8))
    r_top = float(params.get("radius_top", 2.5))
    height = float(params.get("height", 5.0))
    flare = float(params.get("flare", 0.35))
    twist_deg = float(params.get("twist_deg", 30.0))
    segments = max(8, int(params.get("segments", 24)))
    rings = max(2, int(params.get("rings", 6)))
    triangulate = bool(params.get("triangulate", False))

    twist_rad = math.radians(twist_deg)
    grid: list[list[Vector]] = []
    for j in range(rings + 1):
        v = j / rings
        z = v * height
        r = r_bot + (r_top - r_bot) * v + flare * (v ** 2)
        twist = v * twist_rad
        row: list[Vector] = []
        for i in range(segments):
            u = i / segments
            theta = u * 2.0 * math.pi + twist
            row.append(Vector((math.cos(theta) * r, math.sin(theta) * r, z)))
        grid.append(row)

    return build_grid_mesh(name, grid, wrap_u=True, triangulate=triangulate)


def make_shockwave_ring(name: str, params: dict[str, Any]) -> bpy.types.Object:
    inner_r = float(params.get("inner_radius", 1.0))
    outer_r = float(params.get("outer_radius", 6.0))
    height_cup = float(params.get("height_cup", 0.45))
    segments = max(8, int(params.get("segments", 32)))
    rings = max(2, int(params.get("rings", 3)))
    triangulate = bool(params.get("triangulate", False))

    # U = radial (0->1), V = circumference (0->1) for radial scrolling rings
    grid: list[list[Vector]] = []
    for j in range(segments + 1):
        v = j / segments
        theta = v * 2.0 * math.pi
        row: list[Vector] = []
        for i in range(rings + 1):
            u = i / rings
            r = inner_r + (outer_r - inner_r) * u
            z = height_cup * (1.0 - math.cos(u * math.pi)) * 0.5
            row.append(Vector((math.cos(theta) * r, math.sin(theta) * r, z)))
        grid.append(row)

    return build_grid_mesh(name, grid, wrap_u=False, triangulate=triangulate)


def make_beam_cone(name: str, params: dict[str, Any]) -> bpy.types.Object:
    r_base = float(params.get("radius_base", 1.2))
    r_tip = float(params.get("radius_tip", 0.15))
    length = float(params.get("length", 8.0))
    segments = max(8, int(params.get("segments", 20)))
    rings = max(2, int(params.get("rings", 6)))
    triangulate = bool(params.get("triangulate", False))

    # Oriented forward along Blender +Y so glTF/FBX Y-up (-Z forward) matches Roblox LookVector.
    grid: list[list[Vector]] = []
    for j in range(rings + 1):
        v = j / rings
        y = v * length
        r = max(0.005, r_base + (r_tip - r_base) * v)
        row: list[Vector] = []
        for i in range(segments):
            u = i / segments
            theta = u * 2.0 * math.pi
            row.append(Vector((math.cos(theta) * r, y, math.sin(theta) * r)))
        grid.append(row)

    return build_grid_mesh(name, grid, wrap_u=True, triangulate=triangulate)


def make_impact_dome(name: str, params: dict[str, Any]) -> bpy.types.Object:
    radius = float(params.get("radius", 4.0))
    height_ratio = float(params.get("height_ratio", 0.85))
    segments = max(8, int(params.get("segments", 24)))
    rings = max(4, int(params.get("rings", 10)))
    triangulate = bool(params.get("triangulate", False))

    # Open hemisphere (equator at Z=0, pole slightly open to avoid UV pinch singularity)
    grid: list[list[Vector]] = []
    for j in range(rings + 1):
        v = j / rings
        phi = v * (math.pi * 0.495)
        r = max(0.01, math.cos(phi) * radius)
        z = math.sin(phi) * radius * height_ratio
        row: list[Vector] = []
        for i in range(segments):
            u = i / segments
            theta = u * 2.0 * math.pi
            row.append(Vector((math.cos(theta) * r, math.sin(theta) * r, z)))
        grid.append(row)

    return build_grid_mesh(name, grid, wrap_u=True, triangulate=triangulate)


def make_spiral_ribbon(name: str, params: dict[str, Any]) -> bpy.types.Object:
    r_bot = float(params.get("radius_bottom", 1.5))
    r_top = float(params.get("radius_top", 2.8))
    height = float(params.get("height", 6.0))
    turns = float(params.get("turns", 2.0))
    ribbon_width = float(params.get("ribbon_width", 0.65))
    segments = max(12, int(params.get("segments", 48)))
    triangulate = bool(params.get("triangulate", False))

    grid: list[list[Vector]] = []
    for j in range(segments + 1):
        v = j / segments
        theta = v * turns * 2.0 * math.pi
        r = r_bot + (r_top - r_bot) * v
        z_center = v * height
        taper = 0.25 + 0.75 * math.sin(v * math.pi)
        half_w = ribbon_width * 0.5 * taper
        cx = math.cos(theta) * r
        cy = math.sin(theta) * r
        grid.append([
            Vector((cx, cy, z_center - half_w)),
            Vector((cx, cy, z_center + half_w)),
        ])

    return build_grid_mesh(name, grid, wrap_u=False, triangulate=triangulate)


BUILDERS = {
    "slash_arc": make_slash_arc,
    "aura_cylinder": make_aura_cylinder,
    "shockwave_ring": make_shockwave_ring,
    "beam_cone": make_beam_cone,
    "impact_dome": make_impact_dome,
    "spiral_ribbon": make_spiral_ribbon,
}


def compute_metrics(obj: bpy.types.Object) -> dict[str, Any]:
    mesh = obj.data
    tri_count = sum(max(1, len(p.vertices) - 2) for p in mesh.polygons)
    vert_count = len(mesh.vertices)
    has_uvs = len(mesh.uv_layers) > 0
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    dims = [round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4), round(max(zs) - min(zs), 4)]
    return {
        "tri_count": int(tri_count),
        "vertex_count": int(vert_count),
        "has_uvs": bool(has_uvs),
        "dimensions": dims,
    }


def export_object(obj: bpy.types.Object, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    ext = out_path.suffix.lower()
    if ext == ".glb":
        bpy.ops.export_scene.gltf(
            filepath=str(out_path),
            export_format="GLB",
            use_selection=True,
            export_yup=True,
            export_texcoords=True,
            export_normals=True,
        )
    elif ext == ".fbx":
        bpy.ops.export_scene.fbx(
            filepath=str(out_path),
            use_selection=True,
            axis_forward="-Z",
            axis_up="Y",
            apply_unit_scale=True,
            bake_space_transform=True,
        )
    else:
        raise ValueError(f"Unsupported VFX export format: {ext}")


def main() -> int:
    args = parse_args()
    if not args.manifest.exists():
        print(f"[error] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project_dir = (args.project_dir or args.manifest.parent).resolve()
    only_ids = {s.strip() for s in args.only_ids.split(",") if s.strip()}

    items = manifest.get("assets", {}).get("vfx_meshes", [])
    generated = 0

    for item in items:
        vid = item["id"]
        if only_ids and vid not in only_ids:
            continue
        primitive = item.get("primitive", "")
        if primitive not in BUILDERS:
            print(f"[error] {vid}: unknown VFX primitive '{primitive}'. Valid: {sorted(BUILDERS)}", file=sys.stderr)
            return 1

        fmt = item.get("format", "glb") if args.format == "manifest" else args.format
        local_rel = item.get("local_path") or f"assets/vfx_meshes/{vid}.{fmt}"
        if args.format != "manifest":
            local_rel = str(Path(local_rel).with_suffix(f".{fmt}"))
        out_path = project_dir / local_rel

        clear_scene()
        obj = BUILDERS[primitive](vid, item.get("params") or {})
        bpy.context.view_layer.update()
        metrics = compute_metrics(obj)
        export_object(obj, out_path)

        item["local_path"] = local_rel
        item["format"] = fmt
        item["metrics"] = metrics
        item["status"] = "processed"
        save_manifest_atomic(args.manifest, manifest)
        generated += 1
        print(
            f"[ok] VFX {vid} ({primitive}) -> {local_rel} | "
            f"tris={metrics['tri_count']}, verts={metrics['vertex_count']}, uvs={metrics['has_uvs']}, dims={metrics['dimensions']}"
        )

    print(f"[done] Generated {generated} procedural VFX mesh(es).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
