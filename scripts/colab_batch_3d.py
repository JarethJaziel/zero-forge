#!/usr/bin/env python3
"""Batch 3D generation (Hunyuan3D / TRELLIS) + auto-rigging (UniRig) runner for Colab GPU.

Reads asset_manifest.json, processes entities with status='ref_ready' (or 'planned' when
their ref_2d_path already exists), and updates asset_manifest.json atomically after each
entity so disconnected Colab sessions can resume cleanly.

Use --dry-run anywhere (no GPU or ML libraries required) to inspect the exact batch plan.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def save_manifest_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


class Hunyuan3DRunner:
    """Adapter for Tencent Hunyuan3D-2 image-to-3D generation."""

    def __init__(self) -> None:
        self._pipe = None

    def _ensure_loaded(self) -> None:
        if self._pipe is not None:
            return
        from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline  # type: ignore

        model_id = os.environ.get("HUNYUAN3D_MODEL_ID", "tencent/Hunyuan3D-2")
        self._pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(model_id)

    def generate(self, ref_image: Path, out_glb: Path) -> None:
        self._ensure_loaded()
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        mesh = self._pipe(image=str(ref_image))[0]  # type: ignore[misc]
        mesh.export(str(out_glb))


class TrellisRunner:
    """Adapter for Microsoft TRELLIS image-to-3D generation."""

    def __init__(self) -> None:
        self._pipe = None

    def _ensure_loaded(self) -> None:
        if self._pipe is not None:
            return
        from trellis.pipelines import TrellisImageTo3DPipeline  # type: ignore

        model_id = os.environ.get("TRELLIS_MODEL_ID", "JETT/TRELLIS-image-large")
        self._pipe = TrellisImageTo3DPipeline.from_pretrained(model_id)
        self._pipe.cuda()

    def generate(self, ref_image: Path, out_glb: Path) -> None:
        from PIL import Image  # type: ignore
        from trellis.utils import postprocessing_utils  # type: ignore

        self._ensure_loaded()
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        img = Image.open(ref_image).convert("RGBA")
        outputs = self._pipe.run(img, seed=1)  # type: ignore[misc]
        glb = postprocessing_utils.to_glb(outputs["gaussian"][0], outputs["mesh"][0], simplify=0.9, texture_size=1024)
        glb.export(str(out_glb))


class UniRigRunner:
    """Adapter invoking VAST-AI-Research/UniRig CLI on generated meshes."""

    def __init__(self, unirig_dir: Path) -> None:
        self.unirig_dir = unirig_dir

    def rig(self, input_mesh: Path, out_fbx: Path) -> None:
        out_fbx.parent.mkdir(parents=True, exist_ok=True)
        skeleton_script = self.unirig_dir / "launch" / "inference" / "generate_skeleton.sh"
        skin_script = self.unirig_dir / "launch" / "inference" / "generate_skin.sh"
        if not skeleton_script.exists() or not skin_script.exists():
            raise FileNotFoundError(
                f"UniRig inference scripts not found under {self.unirig_dir}. "
                "Set --unirig-dir or clone VAST-AI-Research/UniRig."
            )
        skel_out = out_fbx.with_suffix(".skeleton.fbx")
        subprocess.run(
            ["bash", str(skeleton_script), "--input", str(input_mesh), "--output", str(skel_out)],
            cwd=str(self.unirig_dir),
            check=True,
        )
        subprocess.run(
            ["bash", str(skin_script), "--input", str(skel_out), "--output", str(out_fbx)],
            cwd=str(self.unirig_dir),
            check=True,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Batch 3D generation + UniRig auto-rigging from asset_manifest.json.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument("--project-dir", type=Path, default=None, help="Project root (defaults to manifest parent).")
    parser.add_argument(
        "--engine",
        choices=["auto", "hunyuan3d", "trellis"],
        default="auto",
        help="Force a 3D generator or use per-entity 'generator' field (auto).",
    )
    parser.add_argument(
        "--auto-rig-humanoids",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto-rig humanoid_mocap entities when rig_source=='unirig' (default: true).",
    )
    parser.add_argument(
        "--unirig-dir",
        type=Path,
        default=Path(os.environ.get("UNIRIG_DIR", "/content/UniRig")),
        help="Path to cloned UniRig repository.",
    )
    parser.add_argument("--only-ids", default="", help="Comma-separated entity IDs to process.")
    parser.add_argument("--dry-run", action="store_true", help="Print batch plan without loading models or writing files.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.manifest.exists():
        print(f"[error] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project_dir = (args.project_dir or args.manifest.parent).resolve()
    only_ids = {s.strip() for s in args.only_ids.split(",") if s.strip()}

    entities = manifest.get("assets", {}).get("entities", [])
    plan: list[dict[str, Any]] = []

    for ent in entities:
        eid = ent.get("id", "")
        if only_ids and eid not in only_ids:
            continue
        status = ent.get("status", "planned")
        ref_rel = ent.get("ref_2d_path", "")
        ref_path = project_dir / ref_rel if ref_rel else None
        ref_exists = bool(ref_path and ref_path.exists())

        needs_3d = status == "ref_ready" or (status == "planned" and ref_exists)
        needs_rig_only = status == "generated" and ent.get("rig_type") in ("creature_autorig", "humanoid_mocap")

        if not (needs_3d or needs_rig_only):
            if args.dry_run:
                plan.append(
                    {
                        "id": eid,
                        "action": "skip",
                        "reason": f"status={status}, ref_exists={ref_exists}",
                        "generator": ent.get("generator", "hunyuan3d") if args.engine == "auto" else args.engine,
                        "will_rig": False,
                    }
                )
            continue

        gen_name = ent.get("generator", "hunyuan3d") if args.engine == "auto" else args.engine
        rig_type = ent.get("rig_type", "static")
        rig_source = ent.get("rig_source", "none")
        will_rig = (
            (rig_type == "creature_autorig" and rig_source == "unirig")
            or (rig_type == "humanoid_mocap" and rig_source == "unirig" and args.auto_rig_humanoids)
        )

        plan.append(
            {
                "id": eid,
                "action": "rig_only" if needs_rig_only else "generate_3d",
                "generator": gen_name,
                "ref_2d_path": ref_rel,
                "ref_exists": ref_exists,
                "raw_3d_path": ent.get("raw_3d_path") or f"assets/3d_raw/{eid}.glb",
                "rig_type": rig_type,
                "rig_source": rig_source,
                "will_rig": will_rig,
                "rigged_3d_path": ent.get("rigged_3d_path") or f"assets/3d_rigged/{eid}.fbx",
                "_entity": ent,
            }
        )

    print(f"=== zero-forge Colab Batch Plan ({len(plan)} entity entries, dry_run={args.dry_run}) ===")
    for step in plan:
        if step["action"] == "skip":
            print(f"  [SKIP] {step['id']}: {step['reason']}")
        else:
            rig_info = f" -> UniRig ({step['rigged_3d_path']})" if step["will_rig"] else (
                " -> manual Mixamo Auto-Rigger" if step["rig_source"] == "mixamo" else " -> static (no rig)"
            )
            print(
                f"  [{step['action'].upper()}] {step['id']} | engine={step['generator']} | "
                f"ref_exists={step['ref_exists']} -> {step['raw_3d_path']}{rig_info}"
            )

    if args.dry_run:
        print("[ok] Dry-run complete. No GPU models loaded and no files modified.")
        return 0

    hunyuan = Hunyuan3DRunner()
    trellis = TrellisRunner()
    unirig = UniRigRunner(args.unirig_dir)

    for step in plan:
        if step["action"] == "skip":
            continue
        ent = step["_entity"]
        eid = step["id"]
        raw_out = project_dir / step["raw_3d_path"]

        if step["action"] == "generate_3d":
            ref_path = project_dir / step["ref_2d_path"]
            if not ref_path.exists():
                print(f"[warn] {eid}: missing ref_2d_path {ref_path}, skipping.", file=sys.stderr)
                continue
            print(f"[run] {eid}: generating 3D via {step['generator']} ...")
            if step["generator"] == "trellis":
                trellis.generate(ref_path, raw_out)
            elif step["generator"] == "hunyuan3d":
                hunyuan.generate(ref_path, raw_out)
            else:
                raise ValueError(f"Unsupported 3D generator '{step['generator']}' for {eid}.")
            ent["raw_3d_path"] = step["raw_3d_path"]
            ent["status"] = "generated"
            save_manifest_atomic(args.manifest, manifest)
            print(f"[ok] {eid}: saved {raw_out}")

        if step["will_rig"]:
            rig_out = project_dir / step["rigged_3d_path"]
            print(f"[run] {eid}: auto-rigging via UniRig ...")
            unirig.rig(raw_out, rig_out)
            ent["rigged_3d_path"] = step["rigged_3d_path"]
            ent["status"] = "rigged"
            save_manifest_atomic(args.manifest, manifest)
            print(f"[ok] {eid}: rigged -> {rig_out}")

    print("[done] Batch 3D processing complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
