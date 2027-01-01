#!/usr/bin/env python3
"""Batch audio converter and loudness normalizer (.ogg / Vorbis) using ffmpeg.

Reads asset_manifest.json (assets.audio), converts music and SFX files to .ogg
with EBU R128 loudness normalization (-14 LUFS for music, -12 LUFS for SFX by
default), writes safely via a temporary file so in-place .ogg normalization never
truncates inputs, and updates asset_manifest.json atomically.

Uses only the Python standard library + ffmpeg (and optional ffprobe) in PATH.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SOURCE_EXTENSIONS = (".wav", ".mp3", ".flac", ".m4a", ".aac", ".aiff", ".ogg")
SKIP_STATUSES = {"processed", "uploaded", "approved"}


def save_manifest_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def resolve_input_audio(item: dict[str, Any], project_dir: Path) -> Path | None:
    raw_rel = str(item.get("raw_audio_path") or "").strip()
    if raw_rel:
        raw_path = project_dir / raw_rel
        if raw_path.exists():
            return raw_path

    local_rel = str(item.get("local_path") or "").strip()
    if local_rel:
        local_path = project_dir / local_rel
        if local_path.exists():
            return local_path
        stem_parent = local_path.parent
        stem_name = local_path.stem
        for ext in SOURCE_EXTENSIONS:
            candidate = stem_parent / f"{stem_name}{ext}"
            if candidate.exists():
                return candidate

    return None


def resolve_output_rel(item: dict[str, Any]) -> str:
    local_rel = str(item.get("local_path") or "").strip()
    if local_rel:
        return Path(local_rel).with_suffix(".ogg").as_posix()
    category = str(item.get("category") or "sfx").strip().lower()
    subdir = "music" if category == "music" else "sfx"
    return f"assets/audio/{subdir}/{item['id']}.ogg"


def probe_audio_metadata(ffprobe_bin: str | None, audio_path: Path) -> dict[str, Any]:
    if not ffprobe_bin:
        return {}
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=channels,codec_name:format=duration",
        "-of",
        "json",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)
    if res.returncode != 0:
        return {}
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return {}
    meta: dict[str, Any] = {}
    fmt = data.get("format") or {}
    if fmt.get("duration") is not None:
        try:
            meta["duration_sec"] = round(float(fmt["duration"]), 3)
        except ValueError:
            pass
    streams = data.get("streams") or []
    if streams and streams[0].get("channels") is not None:
        meta["channels"] = int(streams[0]["channels"])
    if streams and streams[0].get("codec_name"):
        meta["codec"] = str(streams[0]["codec_name"])
    return meta


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize and convert audio assets to .ogg using ffmpeg.")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to asset_manifest.json.")
    parser.add_argument("--project-dir", type=Path, default=None, help="Project root (defaults to manifest parent).")
    parser.add_argument("--only-ids", default="", help="Comma-separated audio IDs to process.")
    parser.add_argument("--music-lufs", type=float, default=-14.0, help="Target LUFS for music (default: -14.0).")
    parser.add_argument("--sfx-lufs", type=float, default=-12.0, help="Target LUFS for SFX (default: -12.0).")
    parser.add_argument("--true-peak", type=float, default=-1.5, help="Max true peak in dBTP (default: -1.5).")
    parser.add_argument("--lra", type=float, default=11.0, help="Loudness range target (default: 11.0).")
    parser.add_argument("--sample-rate", type=int, default=44100, help="Output sample rate in Hz (default: 44100).")
    parser.add_argument("--quality", type=float, default=5.0, help="libvorbis VBR quality -q:a (default: 5.0).")
    parser.add_argument("--force", action="store_true", help="Re-process audio even if status is already processed/uploaded/approved.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned conversions without running ffmpeg or editing manifest.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.manifest.exists():
        print(f"[error] Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin and not args.dry_run:
        print("[error] 'ffmpeg' not found in PATH. Install ffmpeg or run scripts/doctor.py.", file=sys.stderr)
        return 1
    ffprobe_bin = shutil.which("ffprobe")

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    project_dir = (args.project_dir or args.manifest.parent).resolve()
    only_ids = {s.strip() for s in args.only_ids.split(",") if s.strip()}

    audio_items = manifest.get("assets", {}).get("audio", [])
    processed = 0
    skipped = 0
    planned = 0

    for item in audio_items:
        aid = str(item.get("id", ""))
        if only_ids and aid not in only_ids:
            continue

        status = str(item.get("status", "planned"))
        if status in SKIP_STATUSES and not args.force:
            print(f"[skip] {aid}: status={status} (pass --force to re-normalize)")
            skipped += 1
            continue

        src_path = resolve_input_audio(item, project_dir)
        if src_path is None:
            print(f"[skip] {aid}: no input audio file found (status={status})")
            skipped += 1
            continue

        category = str(item.get("category") or "sfx").strip().lower()
        target_lufs = args.music_lufs if category == "music" else args.sfx_lufs
        out_rel = resolve_output_rel(item)
        out_path = project_dir / out_rel
        src_rel = src_path.relative_to(project_dir).as_posix() if src_path.is_relative_to(project_dir) else str(src_path)

        loudnorm = f"loudnorm=I={target_lufs}:TP={args.true_peak}:LRA={args.lra}"
        if args.dry_run:
            print(
                f"[dry-run] {aid} ({category}): {src_rel} -> {out_rel} | "
                f"{loudnorm}, {args.sample_rate}Hz, libvorbis -q:a {args.quality}"
            )
            planned += 1
            continue

        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out_path.with_name(f"{out_path.stem}.zf_tmp.ogg")
        if tmp_out.exists():
            tmp_out.unlink()

        cmd = [
            ffmpeg_bin,  # type: ignore[list-item]
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_path),
            "-vn",
            "-af",
            loudnorm,
            "-ar",
            str(args.sample_rate),
            "-c:a",
            "libvorbis",
            "-q:a",
            str(args.quality),
            str(tmp_out),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0 or not tmp_out.exists() or tmp_out.stat().st_size == 0:
            if tmp_out.exists():
                tmp_out.unlink()
            print(f"[error] {aid}: ffmpeg failed: {res.stderr.strip()}", file=sys.stderr)
            return 1

        tmp_out.replace(out_path)
        metrics: dict[str, Any] = {
            "target_lufs": target_lufs,
            "true_peak_db": args.true_peak,
            "sample_rate": args.sample_rate,
            "codec": "libvorbis",
            "source_file": src_rel,
            "size_bytes": out_path.stat().st_size,
        }
        probe = probe_audio_metadata(ffprobe_bin, out_path)
        if "duration_sec" in probe:
            metrics["duration_sec"] = probe["duration_sec"]
        if "channels" in probe:
            metrics["channels"] = probe["channels"]

        item["local_path"] = out_rel
        item["format"] = "ogg"
        item["status"] = "processed"
        item["metrics"] = metrics
        save_manifest_atomic(args.manifest, manifest)
        processed += 1

        dur_str = f", dur={metrics['duration_sec']}s" if "duration_sec" in metrics else ""
        print(f"[ok] {aid} ({category}) -> {out_rel} | target={target_lufs} LUFS, size={metrics['size_bytes']}B{dur_str}")

    if args.dry_run:
        print(f"[done] Dry-run complete: {planned} planned, {skipped} skipped.")
    else:
        print(f"[done] Processed {processed} audio asset(s), {skipped} skipped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
