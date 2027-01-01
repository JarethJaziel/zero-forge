#!/usr/bin/env python3
"""Standardize humanoid rigs (UniRig/Mixamo -> roblox_r15 / humanoid_standard) and
retarget animations from mocap_library/ in headless Blender.

Resolution order for mocap clips:
  1. --mocap-dir
  2. $ZERO_FORGE_MOCAP_LIBRARY
  3. $ROBLOX_MOCAP_LIBRARY
  4. <SKILL_DIR>/mocap_library/mixamo/   (personal Mixamo overrides, gitignored)
  5. <SKILL_DIR>/mocap_library/cc0/quaternius_humanoid_cc0.glb (bundled CC0 1.0)

Uses exact rest-pose-compensated world-space delta quaternion math so differing bone
rolls between Rigify DEF-*, Mixamo, and target R15/humanoid armatures never twist limbs.

Compatible with Blender 3.6, 4.0, and 4.2+ LTS.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import bpy  # type: ignore
from mathutils import Matrix, Quaternion, Vector  # type: ignore

# ---------------------------------------------------------------------------
# Canonical skeleton bone definitions (target standards)
# ---------------------------------------------------------------------------

ROBLOX_R15_BONES: dict[str, str | None] = {
    "HumanoidRootPart": None,
    "LowerTorso": "HumanoidRootPart",
    "UpperTorso": "LowerTorso",
    "Head": "UpperTorso",
    "LeftUpperArm": "UpperTorso",
    "LeftLowerArm": "LeftUpperArm",
    "LeftHand": "LeftLowerArm",
    "RightUpperArm": "UpperTorso",
    "RightLowerArm": "RightUpperArm",
    "RightHand": "RightLowerArm",
    "LeftUpperLeg": "LowerTorso",
    "LeftLowerLeg": "LeftUpperLeg",
    "LeftFoot": "LeftLowerLeg",
    "RightUpperLeg": "LowerTorso",
    "RightLowerLeg": "RightUpperLeg",
    "RightFoot": "RightLowerLeg",
}

HUMANOID_STANDARD_BONES: dict[str, str | None] = {
    "Root": None,
    "Hips": "Root",
    "Chest": "Hips",
    "Head": "Chest",
    "LeftUpperArm": "Chest",
    "LeftLowerArm": "LeftUpperArm",
    "LeftHand": "LeftLowerArm",
    "RightUpperArm": "Chest",
    "RightLowerArm": "RightUpperArm",
    "RightHand": "RightLowerArm",
    "LeftUpperLeg": "Hips",
    "LeftLowerLeg": "LeftUpperLeg",
    "LeftFoot": "LeftLowerLeg",
    "RightUpperLeg": "Hips",
    "RightLowerLeg": "RightUpperLeg",
    "RightFoot": "RightLowerLeg",
}

# Canonical semantic role -> target bone name per target rig standard
TARGET_ROLE_MAP: dict[str, dict[str, str]] = {
    "roblox_r15": {
        "root": "HumanoidRootPart",
        "hips": "LowerTorso",
        "chest": "UpperTorso",
        "head": "Head",
        "l_upper_arm": "LeftUpperArm",
        "l_lower_arm": "LeftLowerArm",
        "l_hand": "LeftHand",
        "r_upper_arm": "RightUpperArm",
        "r_lower_arm": "RightLowerArm",
        "r_hand": "RightHand",
        "l_upper_leg": "LeftUpperLeg",
        "l_lower_leg": "LeftLowerLeg",
        "l_foot": "LeftFoot",
        "r_upper_leg": "RightUpperLeg",
        "r_lower_leg": "RightLowerLeg",
        "r_foot": "RightFoot",
    },
    "humanoid_standard": {
        "root": "Root",
        "hips": "Hips",
        "chest": "Chest",
        "head": "Head",
        "l_upper_arm": "LeftUpperArm",
        "l_lower_arm": "LeftLowerArm",
        "l_hand": "LeftHand",
        "r_upper_arm": "RightUpperArm",
        "r_lower_arm": "RightLowerArm",
        "r_hand": "RightHand",
        "l_upper_leg": "LeftUpperLeg",
        "l_lower_leg": "LeftLowerLeg",
        "l_foot": "LeftFoot",
        "r_upper_leg": "RightUpperLeg",
        "r_lower_leg": "RightLowerLeg",
        "r_foot": "RightFoot",
    },
}

# Source bone name lookup (normalized lowercase, prefix-stripped) -> semantic role
ROLE_ALIASES: dict[str, list[str]] = {
    "hips": ["def-hips", "hips", "pelvis", "root_hip", "mixamorig:hips", "lower_torso", "lowertorso"],
    "chest": [
        "def-spine.002",
        "def-spine.003",
        "spine2",
        "spine1",
        "upperchest",
        "chest",
        "spine",
        "uppertorso",
        "upper_torso",
        "def-spine.001",
    ],
    "head": ["def-head", "head"],
    "l_upper_arm": ["def-upper_arm.l", "leftarm", "leftupperarm", "upperarm_l", "upper_arm_l", "l_upperarm", "shoulder_l"],
    "l_lower_arm": ["def-forearm.l", "leftforearm", "leftlowerarm", "lowerarm_l", "forearm_l", "l_forearm"],
    "l_hand": ["def-hand.l", "lefthand", "hand_l", "l_hand"],
    "r_upper_arm": ["def-upper_arm.r", "rightarm", "rightupperarm", "upperarm_r", "upper_arm_r", "r_upperarm", "shoulder_r"],
    "r_lower_arm": ["def-forearm.r", "rightforearm", "rightlowerarm", "lowerarm_r", "forearm_r", "r_forearm"],
    "r_hand": ["def-hand.r", "righthand", "hand_r", "r_hand"],
    "l_upper_leg": ["def-thigh.l", "leftupleg", "leftupperleg", "thigh_l", "upperleg_l", "l_thigh"],
    "l_lower_leg": ["def-shin.l", "leftleg", "leftlowerleg", "shin_l", "calf_l", "lowerleg_l", "l_shin"],
    "l_foot": ["def-foot.l", "leftfoot", "foot_l", "l_foot"],
    "r_upper_leg": ["def-thigh.r", "rightupleg", "rightupperleg", "thigh_r", "upperleg_r", "r_thigh"],
    "r_lower_leg": ["def-shin.r", "rightleg", "rightlowerleg", "shin_r", "calf_r", "lowerleg_r", "r_shin"],
    "r_foot": ["def-foot.r", "rightfoot", "foot_r", "r_foot"],
}


def strip_rig_prefix(name: str) -> str:
    low = name.strip().lower()
    low = re.sub(r"^mixamorig\d*[:_]", "", low)
    low = re.sub(r"^armature\|", "", low)
    return low


def detect_role_to_bone(arm_obj: bpy.types.Object) -> dict[str, str]:
    """Map semantic roles to actual bone names inside an armature."""
    bone_names = list(arm_obj.data.bones.keys())
    norm_to_actual: dict[str, str] = {}
    for bn in bone_names:
        norm = strip_rig_prefix(bn)
        norm_to_actual[norm] = bn
        norm_to_actual[bn.lower()] = bn

    mapping: dict[str, str] = {}
    for role, aliases in ROLE_ALIASES.items():
        for alias in aliases:
            if alias in norm_to_actual:
                mapping[role] = norm_to_actual[alias]
                break
    return mapping


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Standardize humanoid rigs and retarget mocap animations.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument("--project-dir", type=Path, default=None, help="Project root (defaults to manifest parent).")
    parser.add_argument("--mocap-dir", type=Path, default=None, help="Highest-priority override directory for .fbx mocap.")
    parser.add_argument(
        "--catalog",
        type=Path,
        default=None,
        help="Path to mocap_library/catalog.json (default: <skill>/mocap_library/catalog.json).",
    )
    parser.add_argument(
        "--mode",
        choices=["shared_library", "per_character", "standardize_rig", "all"],
        default="shared_library",
        help="Pipeline mode (default: shared_library).",
    )
    parser.add_argument("--target-rig", default="", help="Override rig standard (roblox_r15 or humanoid_standard).")
    parser.add_argument("--fps", type=int, default=30, help="Target animation FPS (default: 30).")
    parser.add_argument("--only-ids", default="", help="Comma-separated entity or animation IDs.")
    return parser.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def save_manifest_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def import_any(path: Path) -> None:
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False)
    else:
        raise ValueError(f"Unsupported rig/mocap format: {ext}")


def resolve_mocap_source(
    mocap_id: str,
    catalog: dict[str, Any],
    skill_root: Path,
    cli_mocap_dir: Path | None,
) -> tuple[Path, str | None, str]:
    """Return (source_file_path, clip_name_or_None, source_pack_label)."""
    if mocap_id.startswith("custom:"):
        custom_name = mocap_id.split(":", 1)[1].strip()
        candidate_dirs = [
            cli_mocap_dir,
            Path(os.environ["ZERO_FORGE_MOCAP_LIBRARY"]) if os.environ.get("ZERO_FORGE_MOCAP_LIBRARY") else None,
            Path(os.environ["ROBLOX_MOCAP_LIBRARY"]) if os.environ.get("ROBLOX_MOCAP_LIBRARY") else None,
            skill_root / "mocap_library" / "mixamo",
        ]
        for cdir in candidate_dirs:
            if cdir and (cdir / custom_name).exists():
                return cdir / custom_name, None, "custom"
        raise FileNotFoundError(f"Custom mocap file '{custom_name}' not found in override directories.")

    entry = catalog.get("humanoid_animations", {}).get(mocap_id)
    if not entry:
        raise KeyError(f"mocap_id '{mocap_id}' not found in catalog.json.")

    override_name = entry.get("mixamo_override_file", f"{mocap_id}.fbx")
    override_candidates: list[tuple[Path, str]] = []
    if cli_mocap_dir:
        override_candidates.append((cli_mocap_dir / override_name, "cli_override"))
    if os.environ.get("ZERO_FORGE_MOCAP_LIBRARY"):
        override_candidates.append((Path(os.environ["ZERO_FORGE_MOCAP_LIBRARY"]) / override_name, "env_mixamo"))
    if os.environ.get("ROBLOX_MOCAP_LIBRARY"):
        override_candidates.append((Path(os.environ["ROBLOX_MOCAP_LIBRARY"]) / override_name, "env_mixamo"))
    override_candidates.append((skill_root / "mocap_library" / "mixamo" / override_name, "local_mixamo"))

    for path, label in override_candidates:
        if path.exists():
            return path, None, label

    cc0_pack = catalog.get("humanoid_cc0_pack", {})
    cc0_file = skill_root / "mocap_library" / cc0_pack.get("file", "cc0/quaternius_humanoid_cc0.glb")
    if not cc0_file.exists():
        raise FileNotFoundError(
            f"CC0 humanoid pack missing at {cc0_file}. Run scripts/fetch_cc0_mocap.py first."
        )
    return cc0_file, entry.get("cc0_clip"), "cc0_quaternius"


def build_canonical_armature(rig_standard: str, target_height: float = 5.5) -> bpy.types.Object:
    """Create a clean canonical roblox_r15 or humanoid_standard armature scaled to target_height."""
    scale = target_height / 5.5
    role_map = TARGET_ROLE_MAP[rig_standard]
    hierarchy = ROBLOX_R15_BONES if rig_standard == "roblox_r15" else HUMANOID_STANDARD_BONES

    # Proportions in studs (total ~5.5 studs tall, facing Blender -Y / glTF -Z)
    coords: dict[str, tuple[Vector, Vector]] = {
        "root": (Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.5))),
        "hips": (Vector((0.0, 0.0, 2.55)), Vector((0.0, 0.0, 3.05))),
        "chest": (Vector((0.0, 0.0, 3.05)), Vector((0.0, 0.0, 4.35))),
        "head": (Vector((0.0, 0.0, 4.40)), Vector((0.0, 0.0, 5.45))),
        "l_upper_arm": (Vector((0.85, 0.0, 4.15)), Vector((1.75, 0.0, 4.15))),
        "l_lower_arm": (Vector((1.75, 0.0, 4.15)), Vector((2.65, 0.0, 4.15))),
        "l_hand": (Vector((2.65, 0.0, 4.15)), Vector((3.05, 0.0, 4.15))),
        "r_upper_arm": (Vector((-0.85, 0.0, 4.15)), Vector((-1.75, 0.0, 4.15))),
        "r_lower_arm": (Vector((-1.75, 0.0, 4.15)), Vector((-2.65, 0.0, 4.15))),
        "r_hand": (Vector((-2.65, 0.0, 4.15)), Vector((-3.05, 0.0, 4.15))),
        "l_upper_leg": (Vector((0.48, 0.0, 2.50)), Vector((0.48, 0.0, 1.40))),
        "l_lower_leg": (Vector((0.48, 0.0, 1.40)), Vector((0.48, 0.0, 0.30))),
        "l_foot": (Vector((0.48, 0.0, 0.30)), Vector((0.48, -0.55, 0.08))),
        "r_upper_leg": (Vector((-0.48, 0.0, 2.50)), Vector((-0.48, 0.0, 1.40))),
        "r_lower_leg": (Vector((-0.48, 0.0, 1.40)), Vector((-0.48, 0.0, 0.30))),
        "r_foot": (Vector((-0.48, 0.0, 0.30)), Vector((-0.48, -0.55, 0.08))),
    }

    arm_data = bpy.data.armatures.new(f"{rig_standard}_Armature")
    arm_obj = bpy.data.objects.new(rig_standard, arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    created: dict[str, bpy.types.EditBone] = {}
    for role, (head, tail) in coords.items():
        bname = role_map[role]
        eb = arm_data.edit_bones.new(bname)
        eb.head = head * scale
        eb.tail = tail * scale
        eb.roll = 0.0
        created[bname] = eb

    for bname, parent_name in hierarchy.items():
        if parent_name and bname in created and parent_name in created:
            created[bname].parent = created[parent_name]
            created[bname].use_connect = False

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def standardize_rig_file(
    src_path: Path,
    out_path: Path,
    rig_standard: str,
    target_height: float,
) -> dict[str, Any]:
    """Rename bones and vertex groups from Mixamo/UniRig to target standard and ensure root bone."""
    clear_scene()
    import_any(src_path)
    bpy.context.view_layer.update()

    arm_objs = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not arm_objs:
        raise RuntimeError(f"No armature found in {src_path}")

    arm_obj = arm_objs[0]
    role_to_src = detect_role_to_bone(arm_obj)
    target_roles = TARGET_ROLE_MAP[rig_standard]

    # Rename bones + matching vertex groups in all skinned meshes
    rename_map: dict[str, str] = {}
    for role, src_bname in role_to_src.items():
        if role in target_roles:
            dst_bname = target_roles[role]
            if src_bname != dst_bname:
                rename_map[src_bname] = dst_bname

    # Two-phase rename to avoid name collisions
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    tmp_map: dict[str, str] = {}
    for old, new in rename_map.items():
        eb = arm_obj.data.edit_bones.get(old)
        if eb:
            tmp_name = f"__zf_tmp_{new}"
            eb.name = tmp_name
            tmp_map[tmp_name] = new
    for tmp_name, final_name in tmp_map.items():
        eb = arm_obj.data.edit_bones.get(tmp_name)
        if eb:
            eb.name = final_name

    # Ensure root bone exists at origin
    root_name = target_roles["root"]
    hips_name = target_roles["hips"]
    root_eb = arm_obj.data.edit_bones.get(root_name)
    if root_eb is None:
        root_eb = arm_obj.data.edit_bones.new(root_name)
        root_eb.head = Vector((0.0, 0.0, 0.0))
        root_eb.tail = Vector((0.0, 0.0, 0.5))
    hips_eb = arm_obj.data.edit_bones.get(hips_name)
    if hips_eb and hips_eb.parent is None:
        hips_eb.parent = root_eb
    bpy.ops.object.mode_set(mode="OBJECT")

    for mobj in mesh_objs:
        for old, new in rename_map.items():
            vg = mobj.vertex_groups.get(old)
            if vg:
                vg.name = f"__zf_tmp_{new}"
        for tmp_name, final_name in tmp_map.items():
            vg = mobj.vertex_groups.get(tmp_name)
            if vg:
                vg.name = final_name

    # Uniformly scale armature to target_height if meshes exist
    if mesh_objs:
        zs = [(o.matrix_world @ Vector(c)).z for o in mesh_objs for c in o.bound_box]
        cur_h = max(zs) - min(zs)
        if cur_h > 1e-5:
            sf = target_height / cur_h
            arm_obj.scale = arm_obj.scale * sf
            arm_obj.location.z -= min(zs) * sf
            bpy.context.view_layer.update()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    for m in mesh_objs:
        m.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.export_scene.fbx(
        filepath=str(out_path),
        use_selection=True,
        axis_forward="-Z",
        axis_up="Y",
        add_leaf_bones=False,
        bake_anim=False,
    )
    return {
        "bone_count": len(arm_obj.data.bones),
        "mapped_roles": len(role_to_src),
        "renamed_bones": len(rename_map),
        "rig_standard": rig_standard,
    }


def find_action(clip_name: str | None) -> bpy.types.Action | None:
    if not bpy.data.actions:
        return None
    if clip_name:
        if clip_name in bpy.data.actions:
            return bpy.data.actions[clip_name]
        low = clip_name.lower()
        actions = list(bpy.data.actions)
        # 1. Exact case-insensitive match
        for act in actions:
            if act.name.lower() == low:
                return act
        # 2. Exact match ignoring Blender glTF import suffixes (e.g. "_Rig", "_Armature")
        for act in actions:
            base = re.sub(r"(_rig|_armature)(\.\d+)?$", "", act.name.lower())
            if base == low:
                return act
        # 3. Prefix match (prefer shortest name to avoid Crouch_Idle matching Idle)
        prefix_matches = [act for act in actions if act.name.lower().startswith(low + "_")]
        if prefix_matches:
            return min(prefix_matches, key=lambda a: len(a.name))
        # 4. Fallback substring match (prefer shortest name)
        sub_matches = [act for act in actions if low in act.name.lower()]
        if sub_matches:
            return min(sub_matches, key=lambda a: len(a.name))
    return bpy.data.actions[0]


def retarget_action_to_armature(
    src_arm: bpy.types.Object,
    src_action: bpy.types.Action,
    dst_arm: bpy.types.Object,
    rig_standard: str,
    out_action_name: str,
    fps: int = 30,
) -> tuple[bpy.types.Action, int, int, int]:
    """Deterministic frame-by-frame retargeting with exact rest-pose delta compensation."""
    src_roles = detect_role_to_bone(src_arm)
    dst_roles = TARGET_ROLE_MAP[rig_standard]

    # Build ordered parent-first list of mapped (role, src_bone_name, dst_bone_name)
    hierarchy = ROBLOX_R15_BONES if rig_standard == "roblox_r15" else HUMANOID_STANDARD_BONES
    ordered_dst: list[str] = []
    visited: set[str] = set()

    def visit(bn: str) -> None:
        if bn in visited:
            return
        parent = hierarchy.get(bn)
        if parent:
            visit(parent)
        visited.add(bn)
        ordered_dst.append(bn)

    for bn in hierarchy:
        visit(bn)

    dst_to_role = {v: k for k, v in dst_roles.items()}
    mapped_pairs: list[tuple[str, str, str]] = []
    for dst_bn in ordered_dst:
        role = dst_to_role.get(dst_bn)
        if role and role in src_roles and dst_bn in dst_arm.data.bones:
            mapped_pairs.append((role, src_roles[role], dst_bn))

    if not mapped_pairs:
        raise RuntimeError(
            f"Could not map any bones from source armature ({list(src_arm.data.bones.keys())[:10]}) to {rig_standard}."
        )

    # Prepare source animation
    src_arm.animation_data_create()
    src_arm.animation_data.action = src_action
    f_start = int(round(src_action.frame_range[0]))
    f_end = int(round(src_action.frame_range[1]))
    if f_end <= f_start:
        f_end = f_start + 1

    scene = bpy.context.scene
    scene.render.fps = fps
    scene.frame_start = f_start
    scene.frame_end = f_end

    # Precompute rest world 3x3 rotations and pelvis height scaling
    src_mw_3 = src_arm.matrix_world.to_3x3().normalized()
    dst_mw_3 = dst_arm.matrix_world.to_3x3().normalized()

    src_rest_world: dict[str, Matrix] = {
        src_bn: src_mw_3 @ src_arm.data.bones[src_bn].matrix_local.to_3x3().normalized()
        for _, src_bn, _ in mapped_pairs
    }
    dst_rest_world: dict[str, Matrix] = {
        bn.name: dst_mw_3 @ bn.matrix_local.to_3x3().normalized()
        for bn in dst_arm.data.bones
    }
    dst_local_rest: dict[str, Matrix] = {}
    for bn in dst_arm.data.bones:
        parent_rw = dst_rest_world[bn.parent.name] if bn.parent else dst_mw_3
        dst_local_rest[bn.name] = parent_rw.inverted() @ dst_rest_world[bn.name]

    # Pelvis height ratio for proportional translation
    hips_src_bn = src_roles.get("hips")
    hips_dst_bn = dst_roles.get("hips")
    height_ratio = 1.0
    src_hips_rest_pos = Vector((0, 0, 0))
    if hips_src_bn and hips_dst_bn and hips_dst_bn in dst_arm.data.bones:
        src_hips_rest_pos = src_arm.matrix_world @ src_arm.data.bones[hips_src_bn].head_local
        dst_hips_rest_pos = dst_arm.matrix_world @ dst_arm.data.bones[hips_dst_bn].head_local
        if abs(src_hips_rest_pos.z) > 1e-4:
            height_ratio = dst_hips_rest_pos.z / src_hips_rest_pos.z

    # Create target action
    dst_action = bpy.data.actions.new(name=out_action_name)
    dst_arm.animation_data_create()
    dst_arm.animation_data.action = dst_action
    for pbone in dst_arm.pose.bones:
        pbone.rotation_mode = "QUATERNION"

    prev_quats: dict[str, Quaternion] = {}
    mapped_dict = {dst_bn: (role, src_bn) for role, src_bn, dst_bn in mapped_pairs}

    for frame in range(f_start, f_end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()

        dst_pose_world: dict[str, Matrix] = {}
        for dst_bn in ordered_dst:
            bn_data = dst_arm.data.bones.get(dst_bn)
            if not bn_data:
                continue
            parent_pw = dst_pose_world[bn_data.parent.name] if bn_data.parent and bn_data.parent.name in dst_pose_world else dst_mw_3
            pbone = dst_arm.pose.bones[dst_bn]

            if dst_bn in mapped_dict:
                role, src_bn = mapped_dict[dst_bn]
                src_pb = src_arm.pose.bones[src_bn]
                r_src_pose = src_mw_3 @ src_pb.matrix.to_3x3().normalized()
                delta_world = r_src_pose @ src_rest_world[src_bn].inverted()
                r_dst_pose = delta_world @ dst_rest_world[dst_bn]
                dst_pose_world[dst_bn] = r_dst_pose

                local_basis = (parent_pw @ dst_local_rest[dst_bn]).inverted() @ r_dst_pose
                q = local_basis.to_quaternion().normalized()
                if dst_bn in prev_quats and q.dot(prev_quats[dst_bn]) < 0.0:
                    q = -q
                prev_quats[dst_bn] = q.copy()
                pbone.rotation_quaternion = q
                pbone.keyframe_insert(data_path="rotation_quaternion", frame=frame)

                if role == "hips" and hips_src_bn:
                    src_pos_w = src_arm.matrix_world @ src_pb.head
                    disp_w = (src_pos_w - src_hips_rest_pos) * height_ratio
                    local_loc = dst_rest_world[dst_bn].inverted() @ disp_w
                    pbone.location = local_loc
                    pbone.keyframe_insert(data_path="location", frame=frame)
            else:
                # Keep unmapped root bone at rest identity relative to parent
                dst_pose_world[dst_bn] = parent_pw @ dst_local_rest[dst_bn]

    return dst_action, f_start, f_end, len(mapped_pairs)


def export_armature_action_fbx(arm_obj: bpy.types.Object, action: bpy.types.Action, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    arm_obj.animation_data_create()
    arm_obj.animation_data.action = action
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.export_scene.fbx(
        filepath=str(out_path),
        use_selection=True,
        axis_forward="-Z",
        axis_up="Y",
        apply_unit_scale=True,
        add_leaf_bones=False,
        bake_anim=True,
        bake_anim_use_all_actions=False,
        bake_anim_use_nla_strips=False,
        bake_anim_use_all_bones=True,
        bake_anim_simplify_factor=0.0,
    )


def main() -> int:
    skill_root = Path(__file__).resolve().parent.parent
    args = parse_args()
    if not args.manifest.exists():
        print(f"[error] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project_dir = (args.project_dir or args.manifest.parent).resolve()
    catalog_path = (args.catalog or (skill_root / "mocap_library" / "catalog.json")).resolve()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8")) if catalog_path.exists() else {}
    only_ids = {s.strip() for s in args.only_ids.split(",") if s.strip()}

    default_rig_std = args.target_rig or manifest.get("units", {}).get("rig_standard", "roblox_r15")
    if default_rig_std not in TARGET_ROLE_MAP:
        print(f"[error] Unsupported rig_standard '{default_rig_std}'. Valid: {sorted(TARGET_ROLE_MAP)}", file=sys.stderr)
        return 1

    # 1. Optional rig standardization for entities
    if args.mode in ("standardize_rig", "all"):
        for ent in manifest.get("assets", {}).get("entities", []):
            eid = ent["id"]
            if only_ids and eid not in only_ids:
                continue
            if ent.get("rig_type") != "humanoid_mocap":
                continue
            rigged_rel = ent.get("rigged_3d_path", "")
            if not rigged_rel or not (project_dir / rigged_rel).exists():
                print(f"[skip] standardize_rig {eid}: missing {rigged_rel}")
                continue
            out_rel = ent.get("local_path") or f"assets/3d_ready/{eid}.fbx"
            stats = standardize_rig_file(
                project_dir / rigged_rel,
                project_dir / out_rel,
                default_rig_std,
                float(ent.get("target_height", 5.5)),
            )
            ent["local_path"] = out_rel
            ent["format"] = "fbx"
            ent.setdefault("metrics", {}).update(stats)
            ent["status"] = "processed"
            save_manifest_atomic(args.manifest, manifest)
            print(f"[ok] Standardized rig {eid} -> {out_rel} ({stats})")

    # 2. Animation retargeting (shared_library or per_character)
    if args.mode in ("shared_library", "per_character", "all"):
        animations = manifest.get("assets", {}).get("animations", [])
        entities_by_id = {e["id"]: e for e in manifest.get("assets", {}).get("entities", [])}
        exported_count = 0

        for anim in animations:
            aid = anim["id"]
            if only_ids and aid not in only_ids:
                continue
            mocap_id = anim.get("mocap_id", "")
            if not mocap_id:
                print(f"[warn] {aid}: missing mocap_id, skipping.", file=sys.stderr)
                continue
            rig_std = args.target_rig or anim.get("rig_standard") or default_rig_std
            if rig_std not in TARGET_ROLE_MAP:
                print(f"[error] {aid}: unsupported rig_standard '{rig_std}'.", file=sys.stderr)
                return 1

            src_file, clip_name, source_pack = resolve_mocap_source(mocap_id, catalog, skill_root, args.mocap_dir)

            clear_scene()
            import_any(src_file)
            bpy.context.view_layer.update()
            src_arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
            if not src_arms:
                raise RuntimeError(f"No armature found in mocap file: {src_file}")
            src_arm = src_arms[0]
            src_action = find_action(clip_name)
            if src_action is None:
                raise RuntimeError(f"No animation action matching '{clip_name}' in {src_file}")

            # Build or load destination armature
            dst_height = 5.5
            use_per_char = args.mode == "per_character" or (args.mode == "all" and anim.get("mode") == "per_character")
            if use_per_char:
                owner = entities_by_id.get(anim.get("entity_id", ""))
                char_rel = owner.get("local_path") if owner else ""
                if char_rel and (project_dir / char_rel).exists():
                    prev_objs = set(bpy.context.scene.objects)
                    import_any(project_dir / char_rel)
                    new_arms = [o for o in bpy.context.scene.objects if o not in prev_objs and o.type == "ARMATURE"]
                    if not new_arms:
                        raise RuntimeError(f"Character rig {char_rel} has no Armature.")
                    dst_arm = new_arms[0]
                else:
                    print(f"[warn] {aid}: per_character rig not found; using canonical {rig_std} armature.", file=sys.stderr)
                    dst_arm = build_canonical_armature(rig_std, dst_height)
            else:
                dst_arm = build_canonical_armature(rig_std, dst_height)

            bpy.context.view_layer.update()
            dst_action, f_start, f_end, mapped_bones = retarget_action_to_armature(
                src_arm, src_action, dst_arm, rig_std, aid, fps=args.fps
            )

            out_rel = anim.get("local_path") or f"assets/animations/{aid}.fbx"
            out_path = project_dir / out_rel
            export_armature_action_fbx(dst_arm, dst_action, out_path)

            anim["local_path"] = out_rel
            anim["format"] = "fbx"
            anim["status"] = "processed"
            anim["metrics"] = {
                "frame_start": f_start,
                "frame_end": f_end,
                "frame_count": f_end - f_start + 1,
                "fps": args.fps,
                "bone_count": len(dst_arm.data.bones),
                "mapped_bones": mapped_bones,
                "source_pack": source_pack,
                "source_clip": src_action.name,
                "rig_standard": rig_std,
            }
            save_manifest_atomic(args.manifest, manifest)
            exported_count += 1
            print(
                f"[ok] Anim {aid} ({source_pack}:{src_action.name}) -> {out_rel} | "
                f"frames={f_start}..{f_end}, mapped_bones={mapped_bones}, rig={rig_std}"
            )

        print(f"[done] Retargeted {exported_count} animation(s).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
