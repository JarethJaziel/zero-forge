#!/usr/bin/env python3
"""Fast environment diagnostic CLI for zero-forge (< 1s, stdlib only).

Checks:
  - Python version (>= 3.10)
  - Packages declared in requirements.txt (if any)
  - blender binary in PATH (or $BLENDER_BIN) and version (>= 3.6)
  - ffmpeg binary in PATH
  - mocap_library/catalog.json and bundled CC0 base .glb files

Exit code 0 if all required checks pass, 1 otherwise.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def parse_requirements(req_path: Path) -> list[str]:
    """Extract package names from requirements.txt, ignoring comments, blanks, and flags."""
    packages: list[str] = []
    for raw_line in req_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        # Strip extras and version specifiers/markers
        name = re.split(r"[<>=!~;\[\s]", line, maxsplit=1)[0].strip()
        if name:
            packages.append(name)
    return packages


def check_python() -> dict[str, Any]:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info >= (3, 10)
    return {
        "name": "python",
        "ok": ok,
        "detail": f"Python {ver} (>= 3.10 requerida)" if not ok else f"Python {ver} (>= 3.10)",
    }


def check_requirements(req_path: Path) -> dict[str, Any]:
    if not req_path.exists():
        return {"name": "requirements", "ok": False, "detail": f"No encontrado: {req_path}"}
    pkgs = parse_requirements(req_path)
    if not pkgs:
        return {
            "name": "requirements",
            "ok": True,
            "detail": f"Dependencias Python ({req_path.name}): 0 paquetes externos requeridos (stdlib-only)",
        }
    missing: list[str] = []
    for pkg in pkgs:
        try:
            importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            missing.append(pkg)
    if missing:
        return {
            "name": "requirements",
            "ok": False,
            "detail": f"Faltan paquetes de {req_path.name}: {', '.join(missing)} (pip install -r {req_path})",
        }
    return {
        "name": "requirements",
        "ok": True,
        "detail": f"Dependencias Python ({req_path.name}): {len(pkgs)}/{len(pkgs)} instaladas",
    }


def check_blender() -> dict[str, Any]:
    env_bin = os.environ.get("BLENDER_BIN", "").strip()
    if env_bin:
        blender_path = shutil.which(env_bin) or (env_bin if Path(env_bin).is_file() else None)
    else:
        blender_path = shutil.which("blender")

    if not blender_path:
        return {
            "name": "blender",
            "ok": False,
            "detail": "blender no encontrado en PATH (ni en $BLENDER_BIN)",
        }
    try:
        res = subprocess.run([blender_path, "--version"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": "blender", "ok": False, "detail": f"No se pudo ejecutar {blender_path}: {exc}"}

    first_line = (res.stdout or res.stderr).splitlines()[0].strip() if (res.stdout or res.stderr) else ""
    m = re.search(r"Blender\s+(\d+)\.(\d+)(?:\.(\d+))?", first_line)
    if not m or res.returncode != 0:
        return {"name": "blender", "ok": False, "detail": f"Versión inválida de Blender en {blender_path}: {first_line}"}

    major, minor = int(m.group(1)), int(m.group(2))
    ok = (major, minor) >= (3, 6)
    suffix = "" if ok else " (se requiere >= 3.6)"
    return {"name": "blender", "ok": ok, "detail": f"Blender: {first_line} ({blender_path}){suffix}"}


def check_ffmpeg() -> dict[str, Any]:
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        return {
            "name": "ffmpeg",
            "ok": False,
            "detail": "ffmpeg no encontrado en PATH (requerido para scripts/process_audio.py)",
        }
    try:
        res = subprocess.run([ffmpeg_path, "-version"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": "ffmpeg", "ok": False, "detail": f"No se pudo ejecutar {ffmpeg_path}: {exc}"}

    first_line = (res.stdout or res.stderr).splitlines()[0].strip() if (res.stdout or res.stderr) else "ffmpeg"
    if res.returncode != 0:
        return {"name": "ffmpeg", "ok": False, "detail": f"ffmpeg retornó código {res.returncode} ({ffmpeg_path})"}
    return {"name": "ffmpeg", "ok": True, "detail": f"ffmpeg: {first_line} ({ffmpeg_path})"}


def is_valid_glb(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 12:
        return False
    try:
        with path.open("rb") as fh:
            return fh.read(4) == b"glTF"
    except OSError:
        return False


def check_mocap_library(mocap_dir: Path) -> tuple[dict[str, Any], list[str]]:
    catalog_path = mocap_dir / "catalog.json"
    notes: list[str] = []
    if not catalog_path.exists():
        return (
            {
                "name": "mocap_library",
                "ok": False,
                "detail": f"Falta {catalog_path}",
            },
            notes,
        )
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return (
            {
                "name": "mocap_library",
                "ok": False,
                "detail": f"catalog.json inválido en {catalog_path}: {exc}",
            },
            notes,
        )

    expected_glbs: list[str] = []
    humanoid_file = catalog.get("humanoid_cc0_pack", {}).get("file")
    if humanoid_file:
        expected_glbs.append(str(humanoid_file))
    for pack in catalog.get("creature_cc0_packs", {}).values():
        if isinstance(pack, dict) and pack.get("file"):
            expected_glbs.append(str(pack["file"]))

    missing_or_invalid: list[str] = []
    for rel in expected_glbs:
        full = mocap_dir / rel
        if not is_valid_glb(full):
            missing_or_invalid.append(rel)

    # Optional non-blocking info about personal Mixamo overrides
    mixamo_local = mocap_dir / "mixamo"
    if mixamo_local.is_dir():
        overrides = [p for p in mixamo_local.iterdir() if p.suffix.lower() in (".fbx", ".glb")]
        if overrides:
            notes.append(f"Overrides locales de Mixamo detectados: {len(overrides)} archivo(s) en {mixamo_local}")
    env_mocap = os.environ.get("ZERO_FORGE_MOCAP_LIBRARY") or os.environ.get("ROBLOX_MOCAP_LIBRARY")
    if env_mocap:
        ep = Path(env_mocap)
        if ep.is_dir():
            overrides = [p for p in ep.iterdir() if p.suffix.lower() in (".fbx", ".glb")]
            notes.append(f"Overrides globales en {ep}: {len(overrides)} archivo(s)")
        else:
            notes.append(f"Variable de override configurada pero la carpeta no existe: {ep}")

    if missing_or_invalid:
        return (
            {
                "name": "mocap_library",
                "ok": False,
                "detail": (
                    f"mocap_library/catalog.json OK, pero faltan/son inválidos {len(missing_or_invalid)}/{len(expected_glbs)} "
                    f".glb base: {', '.join(missing_or_invalid)} — ejecuta: python3 scripts/fetch_cc0_mocap.py"
                ),
            },
            notes,
        )

    anim_count = len(catalog.get("humanoid_animations", {}))
    creature_count = len(catalog.get("creature_cc0_packs", {}))
    return (
        {
            "name": "mocap_library",
            "ok": True,
            "detail": (
                f"mocap_library: catalog.json OK ({anim_count} clips humanoides, {creature_count} criaturas) "
                f"y {len(expected_glbs)}/{len(expected_glbs)} .glb base válidos"
            ),
        },
        notes,
    )


def main() -> int:
    skill_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Diagnose zero-forge local runtime readiness.")
    parser.add_argument(
        "--requirements",
        type=Path,
        default=skill_root / "requirements.txt",
        help="Path to requirements.txt.",
    )
    parser.add_argument(
        "--mocap-dir",
        type=Path,
        default=skill_root / "mocap_library",
        help="Path to mocap_library directory.",
    )
    parser.add_argument("--json", action="store_true", help="Output diagnostic report as JSON.")
    args = parser.parse_args()

    mocap_check, notes = check_mocap_library(args.mocap_dir.resolve())
    checks = [
        check_python(),
        check_requirements(args.requirements.resolve()),
        check_blender(),
        check_ffmpeg(),
        mocap_check,
    ]
    all_ok = all(c["ok"] for c in checks)

    if args.json:
        print(json.dumps({"ok": all_ok, "checks": checks, "notes": notes}, indent=2, ensure_ascii=False))
        return 0 if all_ok else 1

    print("zero-forge doctor")
    print("-" * 52)
    for c in checks:
        mark = "✔" if c["ok"] else "✖"
        print(f" {mark} {c['detail']}")
    for n in notes:
        print(f" ℹ {n}")
    print("-" * 52)
    if all_ok:
        print("✔ Entorno listo para ejecutar zero-forge.")
        return 0
    print("✖ Faltan requisitos obligatorios (revisa los puntos marcados con ✖).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
