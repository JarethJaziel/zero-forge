# Adaptadores de Motor (`targets/`)

Las **Fases 1 a 4** de `zero-forge` son completamente agnósticas al motor: usan `engine_id` genérico en `asset_manifest.json`, formatos estándar (`GLB`, `FBX`, `PNG`, `OGG`) y `rig_type` (`humanoid_mocap`, `creature_autorig`, `static`).

La **Fase 5 (Ingesta y Coreografía)** se delega a un adaptador en esta carpeta (`targets/<target_engine>.md`).

## Estado Actual de Adaptadores

| Target | Archivo | Estado | `units` | Frente / Arriba | `rig_standard` | Formato de `engine_id` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `roblox` | [`./roblox.md`](./roblox.md) | Implementado | `studs` (`1 = 0.28m`) | `-Z` / `+Y` | `roblox_r15` | `rbxassetid://<id>` |
| `unity` | `unity.md` *(futuro)* | Pendiente | `meters` (`1 = 1m`) | `+Z` / `+Y` | `humanoid_standard` | `Assets/...` / GUID |
| `godot` | `godot.md` *(futuro)* | Pendiente | `meters` (`1 = 1m`) | `-Z` / `+Y` | `humanoid_standard` | `res://...` |
| `unreal` | `unreal.md` *(futuro)* | Pendiente | `centimeters` (`1 = 0.01m`) | `+X` / `+Z` | `humanoid_standard` | `/Game/...` |

## Contrato para Añadir un Nuevo Adaptador

Todo archivo `targets/<engine>.md` debe definir exactamente estas 5 secciones:

1. **Perfil de Fase 4:** Valores de `units.scale_unit`, `units.unit_to_meters`, `units.forward_axis`, `units.up_axis`, `rig_standard`, presupuestos `max_tris` por defecto y formatos preferidos (`glb`/`fbx`/`png`/`ogg`).
2. **Formato de `engine_id`:** Convención exacta que se escribirá en `asset_manifest.json` tras importar/subir cada asset.
3. **Procedimiento de Ingesta Batch:** Script en `scripts/targets/<engine>/` (con soporte `--dry-run`) y manejo explícito de limitaciones del motor (por ejemplo, assets que requieran importación desde el editor).
4. **Generador de Registro Tipado:** Script que convierta `asset_manifest.json` en un módulo nativo del motor (ej. `AssetRegistry.luau`, `AssetRegistry.cs`, `asset_registry.gd`, `DataAsset`).
5. **Sistema Modular de VFX (3 Capas):** Plantilla en `templates/targets/<engine>/` implementando:
   - *Anticipación* (carga / destello / `sfx_cast`)
   - *Ejecución* (mesh VFX animado + trail/beam + flipbook 4x4)
   - *Impacto ("Juice")* (`Hitstop` 0.04–0.06s, flash de luz/material, `CameraShake`, `sfx_impact`)
