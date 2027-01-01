# zero-forge

Skill y suite de automatización **100% gratuita y agnóstica al motor** para producir assets de videojuegos de principio a fin (2D → 3D → Rigging → Animaciones → VFX procedurales → UI → Audio → Ingesta en motor), con adaptadores por motor en [`targets/`](./targets/) (actualmente implementado: **Roblox**).

## Instalación rápida

- **Global (disponible en todos tus proyectos):**
  ```bash
  pnpx skills add JarethJaziel/zero-forge -g
  # Equivalente con npx:
  npx skills add JarethJaziel/zero-forge -g
  ```
- **Local (solo en el proyecto actual):**
  ```bash
  pnpx skills add JarethJaziel/zero-forge
  # Equivalente con npx:
  npx skills add JarethJaziel/zero-forge
  ```

> **Nota (repositorio privado):** Mientras `JarethJaziel/zero-forge` sea privado, necesitas tener Git autenticado en tu máquina (SSH configurado o `gh auth login`), o instalar directamente mediante la URL SSH:
> ```bash
> pnpx skills add git@github.com:JarethJaziel/zero-forge.git -g
> ```

## Qué incluye
- **[`SKILL.md`](./SKILL.md)** — Runbook de 5 fases con 4 compuertas de validación (*Validation Gates*).
- **[`stack.md`](./stack.md)** — Stack gratuito desacoplado (NanoBanana 3, Hunyuan3D / TRELLIS, UniRig, Mixamo fallback, Blender headless, CC0 SFX, Google Flow Music).
- **[`targets/`](./targets/)** — Adaptadores de Fase 5 (`roblox.md` completo con Open Cloud + Studio MCP/Rojo + `AssetRegistry.luau` + `VfxController.luau`; contrato listo en `targets/README.md` para `unity`, `godot` y `unreal`).
- **[`mocap_library/`](./mocap_library/)** — **Plug-and-play CC0 1.0 incluido**:
  - 46 clips humanoides hechos a mano de *Quaternius Universal Animation Library* (`quaternius_humanoid_cc0.glb`).
  - 6 criaturas animadas de *GameShipKit* (`bird`, `dog`, `dragon`, `fish`, `snake`, `spider`).
  - Prioridad automática para tus `.fbx` personales de **Mixamo** colocados en `mocap_library/mixamo/` (ignorada en Git) o en `$ZERO_FORGE_MOCAP_LIBRARY`.
- **[`requirements.txt`](./requirements.txt)** — Contrato de dependencias Python (scripts locales 100% stdlib; `blender` y `ffmpeg` como binarios del sistema).
- **[`scripts/`](./scripts/)**:
  - `doctor.py` — Diagnóstico rápido (`✔` / `✖`) de Python, `requirements.txt`, `blender`, `ffmpeg` y `mocap_library`.
  - `init_project.py` — Crea la estructura de un juego nuevo y su `asset_manifest.json`.
  - `validate_manifest.py` — Audita esquema, IDs únicos, presupuestos de triángulos, licencias y la **Regla del Paquete Completo** (7 piezas por habilidad).
  - `fetch_cc0_mocap.py` — Descarga y empaqueta los packs CC0 1.0 si necesitas reconstruirlos.
  - `colab_batch_3d.py` — Lote 3D (Hunyuan3D / TRELLIS) + auto-rigging (UniRig) para Colab.
  - `generate_vfx_meshes.py` — Genera proceduralmente 6 primitivas VFX en Blender (`slash_arc`, `aura_cylinder`, `shockwave_ring`, `beam_cone`, `impact_dome`, `spiral_ribbon`) con UVs `[0, 1]`.
  - `clean_meshes.py` — Centra pivotes (`Z=0`), escala a unidades del target, decima a `max_tris` y exporta `.glb`/`.fbx`.
  - `retarget_mocap.py` — Estandariza rigs (UniRig/Mixamo → `roblox_r15` / `humanoid_standard`) y realiza *retargeting* con compensación exacta de *rest pose* desde `mocap_library/`.
  - `process_audio.py` — Convierte música y SFX a `.ogg` normalizado vía `ffmpeg` (`-14 LUFS` música, `-12 LUFS` SFX) y actualiza `asset_manifest.json`.
  - `targets/roblox/upload_to_roblox.py` — Subida en lote vía Roblox Open Cloud Assets API v1 + generación de `studio_upload_checklist.json` para animaciones.
  - `targets/roblox/export_luau_registry.py` — Genera `AssetRegistry.luau` tipado (`--!strict`).
- **[`templates/`](./templates/)** — `asset_manifest.json`, `colab_batch_3d.ipynb`, `VfxController.luau` (VFX de 3 capas + Juice), `default.project.json` (Rojo).

## Inicio rápido

```bash
# 0. Verificar entorno y dependencias
pip install -r requirements.txt
python3 scripts/doctor.py

# 1. Crear proyecto de juego nuevo
python3 scripts/init_project.py --project-dir ../mi-juego --name "MiJuego" --target roblox

# 2. Validar manifiesto (Fase 1)
python3 scripts/validate_manifest.py --manifest ../mi-juego/asset_manifest.json --phase 1

# 3. Fase 4 local (meshes VFX, limpieza, retargeting y normalización de audio)
blender -b -P scripts/generate_vfx_meshes.py -- --manifest ../mi-juego/asset_manifest.json --project-dir ../mi-juego
blender -b -P scripts/clean_meshes.py -- --manifest ../mi-juego/asset_manifest.json --project-dir ../mi-juego
blender -b -P scripts/retarget_mocap.py -- --manifest ../mi-juego/asset_manifest.json --project-dir ../mi-juego --mode shared_library
python3 scripts/process_audio.py --manifest ../mi-juego/asset_manifest.json --project-dir ../mi-juego

# 4. Fase 5 target Roblox (dry-run seguro primero)
python3 scripts/targets/roblox/upload_to_roblox.py --manifest ../mi-juego/asset_manifest.json --project-dir ../mi-juego --dry-run
python3 scripts/targets/roblox/export_luau_registry.py --manifest ../mi-juego/asset_manifest.json --output ../mi-juego/src/ReplicatedStorage/ZeroForge/AssetRegistry.luau
```

## Usar tus animaciones de Mixamo (Mayor Calidad Local)
Coloca tus `.fbx` descargados de Mixamo ("Without Skin", "In Place" para locomoción) en `mocap_library/mixamo/` usando los nombres de [`mocap_library/catalog.json`](./mocap_library/catalog.json) (por ejemplo `combat_sword_slash.fbx`), o define `ZERO_FORGE_MOCAP_LIBRARY=/ruta/a/tu/carpeta/mixamo`. `retarget_mocap.py` les dará prioridad automáticamente sobre el pack CC0 sin subirlos a Git.

## Licencias
- Código, scripts, plantillas y documentación: **MIT** ([`LICENSE`](./LICENSE)).
- Assets en `mocap_library/cc0/`: **CC0 1.0 Universal (Dominio Público)** ([`mocap_library/LICENSE-CC0.txt`](./mocap_library/LICENSE-CC0.txt)).
