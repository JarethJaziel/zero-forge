# Stack Activo de Producción (100% Gratuito)

Actualiza este archivo cuando cambies de modelo o proveedor gratuito. `SKILL.md` permanece intacto.

| Rol | Herramienta Actual | Modo de Uso | Notas / Restricciones |
| :--- | :--- | :--- | :--- |
| **Generación 2D / UI / Flipbooks** | NanoBanana 3 | Manual asistido (prompts en lote) | Soporta salida sin fondo directo. Pedir cuadrículas 4x4 (1024x1024) para flipbooks. |
| **Generación 3D** | Hunyuan3D 2.x / TRELLIS | Automatizado (`templates/colab_batch_3d.ipynb` + `scripts/colab_batch_3d.py`, GPU L4/A100 en Colab) | Ejecutar siempre en lote leyendo `asset_manifest.json`. |
| **Auto-Rig Criaturas y Humanoides (batch)** | UniRig | Automatizado (Colab MCP / notebook) | Prioritario para `creature_autorig` y `humanoid_mocap` masivos. |
| **Fallback Rigging Humanoide (mayor precisión)** | Mixamo Auto-Rigger | Manual asistido (1 min por personaje en T-Pose) | Recomendado para protagonistas/jefes humanoides con `rig_source: "mixamo"`. |
| **Rig Final, Retargeting y Animación** | Blender CLI (`bpy`, 4.2+ LTS / 3.6–4.x) + `mocap_library/` | Automatizado local (headless) | Incluye CC0 Quaternius (46 clips humanoides) + GameShipKit (6 criaturas). Prioriza tus `.fbx` personales de Mixamo en `mocap_library/mixamo/`. |
| **Meshes de VFX** | Blender CLI (`bpy`) | Automatizado local (`scripts/generate_vfx_meshes.py`) | 6 primitivas procedurales (`slash_arc`, `aura_cylinder`, `shockwave_ring`, `beam_cone`, `impact_dome`, `spiral_ribbon`) con UVs `[0, 1]`. |
| **SFX** | Librerías CC0 (Freesound CC0 / Kenney / Pixabay / OpenGameArt CC0) | Deep research del agente + validación | Verificar licencia libre de derechos antes de descargar y registrarla en `license`. |
| **Música** | Google Flow Music | Manual asistido (prompts en lote) | Generar en paralelo mientras corre el batch 3D en Colab. |
| **Ingesta y Ensamblaje (Fase 5)** | Adaptador en `targets/<target_engine>.md` | Híbrido automatizado según motor | Para Roblox: Open Cloud Assets API v1 + Studio MCP / Rojo (`targets/roblox.md`). |

## Variables de Entorno Opcionales

| Variable | Uso |
| :--- | :--- |
| `ZERO_FORGE_MOCAP_LIBRARY` | Carpeta global compartida de overrides `.fbx` (ej. tus animaciones de Mixamo fuera del repo). |
| `ROBLOX_MOCAP_LIBRARY` | Alias legacy aceptado por `retarget_mocap.py` si `ZERO_FORGE_MOCAP_LIBRARY` no está definida. |
| `BLENDER_BIN` | Ruta opcional al binario de Blender si no está en `PATH`. |
| `ROBLOX_OPEN_CLOUD_API_KEY` | API key de Roblox Open Cloud (solo Fase 5 target `roblox`). |
| `ROBLOX_CREATOR_USER_ID` / `ROBLOX_CREATOR_GROUP_ID` | ID de usuario o grupo destino para subidas en Roblox Open Cloud. |

## Prioridad de Resolución de Animaciones (`mocap_library/`)
1. Argumento CLI `--mocap-dir <ruta>`
2. Variable `ZERO_FORGE_MOCAP_LIBRARY`
3. Variable `ROBLOX_MOCAP_LIBRARY`
4. `<SKILL_DIR>/mocap_library/mixamo/` (ignorada en `.gitignore`, ideal para tus `.fbx` personales de Mixamo)
5. `<SKILL_DIR>/mocap_library/cc0/quaternius_humanoid_cc0.glb` (incluida en el repo bajo CC0 1.0)
