#!/usr/bin/env python3
"""Batch upload zero-forge assets to Roblox via Open Cloud Assets API v1 (stdlib only).

- Uploads entities & vfx_meshes (.glb/.fbx) as assetType='Model'.
- Uploads ui & flipbooks (.png/.jpg) as assetType='Decal' (configurable via --image-type).
- Uploads audio (.ogg/.mp3) as assetType='Audio'.
- Does NOT upload animations directly (Open Cloud Assets API v1 does not publish Animation
  clips); instead writes assets/animations/studio_upload_checklist.json for Roblox Studio
  or Roblox Studio MCP import.

Updates asset_manifest.json atomically with engine_id='rbxassetid://<id>' and status='uploaded'.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

OPEN_CLOUD_BASE = "https://apis.roblox.com/assets/v1"


def save_manifest_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def build_multipart(request_json: dict[str, Any], file_path: Path) -> tuple[bytes, str]:
    boundary = f"----ZeroForgeBoundary{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    if file_path.suffix.lower() == ".glb":
        mime_type = "model/gltf-binary"
    elif file_path.suffix.lower() == ".fbx":
        mime_type = "application/octet-stream"
    elif file_path.suffix.lower() == ".ogg":
        mime_type = "audio/ogg"

    parts: list[bytes] = []
    # Part 1: JSON metadata
    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(b'Content-Disposition: form-data; name="request"\r\n')
    parts.append(b"Content-Type: application/json\r\n\r\n")
    parts.append(json.dumps(request_json).encode("utf-8"))
    parts.append(b"\r\n")

    # Part 2: Binary file content
    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="fileContent"; filename="{file_path.name}"\r\n'.encode("utf-8")
    )
    parts.append(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
    parts.append(file_path.read_bytes())
    parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    content_type = f"multipart/form-data; boundary={boundary}"
    return body, content_type


def upload_asset(api_key: str, creator: dict[str, Any], asset_type: str, item: dict[str, Any], file_path: Path, poll_timeout: int) -> str:
    payload = {
        "assetType": asset_type,
        "displayName": str(item.get("name") or item["id"])[:50],
        "description": f"zero-forge asset {item['id']}",
        "creationContext": {"creator": creator},
    }
    body, content_type = build_multipart(payload, file_path)
    req = urllib.request.Request(
        f"{OPEN_CLOUD_BASE}/assets",
        data=body,
        method="POST",
        headers={
            "x-api-key": api_key,
            "Content-Type": content_type,
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        op_data = json.loads(resp.read().decode("utf-8"))

    if op_data.get("done") and op_data.get("response", {}).get("assetId"):
        return str(op_data["response"]["assetId"])

    op_path = op_data.get("path")
    if not op_path:
        raise RuntimeError(f"Unexpected Open Cloud response (no operation path): {op_data}")

    deadline = time.time() + poll_timeout
    while time.time() < deadline:
        poll_req = urllib.request.Request(
            f"{OPEN_CLOUD_BASE}/{op_path.lstrip('/')}",
            method="GET",
            headers={"x-api-key": api_key},
        )
        with urllib.request.urlopen(poll_req, timeout=60) as poll_resp:
            status_data = json.loads(poll_resp.read().decode("utf-8"))
        if status_data.get("done"):
            if "error" in status_data:
                raise RuntimeError(f"Open Cloud operation failed: {status_data['error']}")
            asset_id = status_data.get("response", {}).get("assetId")
            if not asset_id:
                raise RuntimeError(f"Operation completed without assetId: {status_data}")
            return str(asset_id)
        time.sleep(2.0)

    raise TimeoutError(f"Timed out waiting for Open Cloud operation {op_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload zero-forge assets to Roblox Open Cloud Assets API v1.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument("--project-dir", type=Path, default=None, help="Project root (defaults to manifest parent).")
    parser.add_argument(
        "--types",
        default="entities,vfx_meshes,ui,audio",
        help="Comma-separated sections to upload via Open Cloud (default: entities,vfx_meshes,ui,audio).",
    )
    parser.add_argument(
        "--image-type",
        choices=["Decal", "Image"],
        default="Decal",
        help="Open Cloud assetType for UI/flipbook PNGs (default: Decal).",
    )
    parser.add_argument("--poll-timeout", type=int, default=120, help="Polling timeout per asset in seconds.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect payloads and write animation checklist without HTTP calls.")
    args = parser.parse_args()

    if not args.manifest.exists():
        print(f"[error] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project_dir = (args.project_dir or args.manifest.parent).resolve()
    selected_types = {t.strip() for t in args.types.split(",") if t.strip()}

    api_key = os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY", "").strip()
    user_id = os.environ.get("ROBLOX_CREATOR_USER_ID", "").strip()
    group_id = os.environ.get("ROBLOX_CREATOR_GROUP_ID", "").strip()

    if not args.dry_run:
        if not api_key:
            print("[error] ROBLOX_OPEN_CLOUD_API_KEY is not set.", file=sys.stderr)
            return 1
        if not (user_id or group_id):
            print("[error] Set ROBLOX_CREATOR_USER_ID or ROBLOX_CREATOR_GROUP_ID.", file=sys.stderr)
            return 1

    creator: dict[str, Any] = {"groupId": group_id} if group_id else {"userId": user_id or "0000000"}

    section_asset_type = {
        "entities": "Model",
        "vfx_meshes": "Model",
        "ui": args.image_type,
        "audio": "Audio",
    }

    # Always generate animation Studio/MCP upload checklist
    animations = manifest.get("assets", {}).get("animations", [])
    checklist_items = []
    for anim in animations:
        if anim.get("engine_id") and anim.get("status") == "uploaded":
            continue
        checklist_items.append(
            {
                "id": anim["id"],
                "name": anim.get("name", anim["id"]),
                "local_path": anim.get("local_path", ""),
                "file_exists": bool(anim.get("local_path") and (project_dir / anim["local_path"]).exists()),
                "rig_standard": anim.get("rig_standard", "roblox_r15"),
                "looped": bool(anim.get("looped", False)),
                "priority": anim.get("priority", "Action"),
                "instructions": [
                    "Open Roblox Studio (or use Roblox Studio MCP) with a clean R15 rig.",
                    "Animation Editor -> Import -> From FBX Animation -> select local_path.",
                    f"Set Looping={bool(anim.get('looped', False))}, Priority={anim.get('priority', 'Action')}.",
                    "Publish to Roblox and write engine_id='rbxassetid://<id>', status='uploaded' in asset_manifest.json.",
                ],
            }
        )

    checklist_path = project_dir / "assets" / "animations" / "studio_upload_checklist.json"
    checklist_path.parent.mkdir(parents=True, exist_ok=True)
    checklist_path.write_text(
        json.dumps(
            {
                "note": "Roblox Open Cloud Assets API v1 does not directly publish Animation clips. Import these via Roblox Studio or Studio MCP.",
                "pending_animations": checklist_items,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"[ok] Wrote animation checklist: {checklist_path} ({len(checklist_items)} pending)")

    # Upload / preview Open Cloud compatible assets
    assets = manifest.get("assets", {})
    planned_count = 0
    uploaded_count = 0
    for section, asset_type in section_asset_type.items():
        if section not in selected_types:
            continue
        for item in assets.get(section, []):
            item_id = item["id"]
            if item.get("status") == "uploaded" and str(item.get("engine_id", "")).startswith("rbxassetid://"):
                print(f"  [SKIP] {section}/{item_id}: already uploaded ({item['engine_id']})")
                continue
            local_rel = item.get("local_path", "")
            local_file = project_dir / local_rel if local_rel else None
            exists = bool(local_file and local_file.exists())
            planned_count += 1
            payload_preview = {
                "assetType": asset_type,
                "displayName": str(item.get("name") or item_id)[:50],
                "creationContext": {"creator": creator},
                "file": local_rel,
                "exists": exists,
            }
            if args.dry_run:
                print(f"  [DRY-RUN] POST /assets -> {json.dumps(payload_preview, ensure_ascii=False)}")
                continue
            if not exists or local_file is None:
                print(f"  [WARN] {section}/{item_id}: missing file '{local_rel}', skipping.", file=sys.stderr)
                continue
            try:
                asset_id = upload_asset(api_key, creator, asset_type, item, local_file, args.poll_timeout)
                item["engine_id"] = f"rbxassetid://{asset_id}"
                item["status"] = "uploaded"
                save_manifest_atomic(args.manifest, manifest)
                uploaded_count += 1
                print(f"  [OK] {section}/{item_id} -> {item['engine_id']}")
            except (urllib.error.HTTPError, urllib.error.URLError, RuntimeError, TimeoutError) as exc:
                print(f"  [ERROR] {section}/{item_id}: {exc}", file=sys.stderr)
                return 1

    if args.dry_run:
        print(f"[done] Dry-run complete: {planned_count} Open Cloud uploads planned, {len(checklist_items)} animations routed to Studio checklist.")
    else:
        print(f"[done] Uploaded {uploaded_count}/{planned_count} assets via Open Cloud.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
