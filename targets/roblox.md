# Adaptador de Motor: Roblox (`target_engine: "roblox"`)

Este adaptador define el perfil de Fase 4 y la ejecución completa de la **Fase 5 (Ingesta y Coreografía)** para juegos de **Roblox** usando un flujo híbrido **Open Cloud Assets API v1 + Roblox Studio MCP / Rojo**.

---

## 1. Perfil de Fase 4 para Roblox

| Parámetro | Valor | Notas |
| :--- | :--- | :--- |
| `units.scale_unit` | `"studs"` | `1 unidad de Blender = 1 stud` (personaje humanoide ≈ `5.5 studs`). |
| `units.unit_to_meters` | `0.28` | Referencia física estándar de Roblox. |
| `units.forward_axis` | `"-Z"` | Estándar de `LookVector` en Roblox. |
| `units.up_axis` | `"Y"` | Convención Y-up al exportar glTF/FBX desde Blender. |
| `rig_standard` | `"roblox_r15"` | `HumanoidRootPart` → `LowerTorso` → `UpperTorso` → `Head` + brazos/piernas de 3 segmentos. |
| `max_tris` (personaje/prop) | `10000` | Límite seguro de rendimiento y MeshPart estándar (`6000` props, `1500` VFX). |
| Formatos preferidos | `.glb` (estáticos/VFX), `.fbx` (rigs/animaciones R15), `.png` (UI/flipbooks), `.ogg` (audio) | En Roblox Studio `Import 3D`, selecciona **Scale Unit: Studs**. |

> **Ventaja R15:** Si tus personajes humanoides están estandarizados a `roblox_r15`, un único set de animaciones exportado con `--mode shared_library` funciona en todos tus personajes jugables y NPCs sin hornear 45 clips por personaje.

---

## 2. Formato de `engine_id`
- Todos los assets subidos a Roblox guardan `"engine_id": "rbxassetid://<asset_id>"`.

---

## 3. Fase 5 — Ingesta Híbrida (Open Cloud + Studio MCP)

### Paso 5.1 — Credenciales (solo variables de entorno)
Configura en tu shell (nunca en archivos del repo):
```bash
export ROBLOX_OPEN_CLOUD_API_KEY="<tu_api_key_open_cloud>"
export ROBLOX_CREATOR_USER_ID="<tu_user_id>"
# O si subes a un grupo:
# export ROBLOX_CREATOR_GROUP_ID="<tu_group_id>"
```
Permisos requeridos en la API key: **Assets API** (`Read`, `Write`).

### Paso 5.2 — Subida en lote (Modelos, Imágenes/Flipbooks y Audio)
Primero previsualiza el lote con `--dry-run`:
```bash
python3 <SKILL_DIR>/scripts/targets/roblox/upload_to_roblox.py \
  --manifest ./asset_manifest.json \
  --project-dir . \
  --dry-run
```
Luego ejecuta la subida real:
```bash
python3 <SKILL_DIR>/scripts/targets/roblox/upload_to_roblox.py \
  --manifest ./asset_manifest.json \
  --project-dir .
```
El script:
- Sube `entities` y `vfx_meshes` (`.glb`/`.fbx`) como `assetType: "Model"`.
- Sube `ui` y flipbooks (`.png`/`.jpg`) como `assetType: "Decal"` (o `"Image"` con `--image-type Image`, según el flujo de tu cuenta/API).
- Sube `audio` (`.ogg`/`.mp3`) como `assetType: "Audio"`.
- Hace *polling* hasta `done == true`, guarda `rbxassetid://<id>` en `engine_id` y marca `status: "uploaded"` de forma atómica tras cada archivo.
- **No** intenta subir `assets.animations` vía Open Cloud (la Assets API v1 no publica `Animation` clips directamente): genera en su lugar `./assets/animations/studio_upload_checklist.json`.

### Paso 5.3 — Subida de Animaciones R15 (Roblox Studio / Studio MCP)
Para cada entrada en `./assets/animations/studio_upload_checklist.json`:
1. En Roblox Studio (o vía **Roblox Studio MCP**), abre un rig R15 limpio (o el personaje del juego) en **Animation Editor**.
2. Importa el archivo `.fbx` indicado en `local_path`.
3. Ajusta **Looping** (`looped`) y **Animation Priority** (`priority`: `Core` / `Idle` / `Movement` / `Action`).
4. Publica en Roblox (*Publish to Roblox*) y copia el ID resultante (`rbxassetid://<id>`).
5. Registra ese `engine_id` y cambia `status` a `"uploaded"` en `./asset_manifest.json`.

---

## 4. Registro Tipado en Luau (`AssetRegistry.luau`)
Una vez registrados los `engine_id` en `asset_manifest.json`, genera el módulo Luau automáticamente:
```bash
python3 <SKILL_DIR>/scripts/targets/roblox/export_luau_registry.py \
  --manifest ./asset_manifest.json \
  --output ./src/ReplicatedStorage/ZeroForge/AssetRegistry.luau
```

Si usas **Rojo**, copia [`../templates/targets/roblox/default.project.json`](../templates/targets/roblox/default.project.json) a tu proyecto (o fusiona la entrada `ZeroForge` en tu `default.project.json` existente).

---

## 5. Sistema Modular de VFX (3 Capas) en Luau
Copia [`../templates/targets/roblox/VfxController.luau`](../templates/targets/roblox/VfxController.luau) a `./src/ReplicatedStorage/ZeroForge/VfxController.luau`.

Uso rápido desde el cliente:
```lua
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local VfxController = require(ReplicatedStorage.ZeroForge.VfxController)

VfxController.PlayAbility("ability_solar_slash", rootPart.CFrame, targetModel, {
	HitstopDuration = 0.05,
	ShakeIntensity = 0.65,
	AccentColor = Color3.fromRGB(255, 196, 64),
})
```

Las 3 capas implementadas:
1. **Anticipación:** Flash/carga breve (`PointLight` + escala inicial + `sfx_cast`).
2. **Ejecución:** `MeshPart` VFX (instanciado desde plantilla o `InsertService`/carpeta `VfxTemplates`) animado con `TweenService` + `Trail`/`Beam` temporal + `ParticleEmitter` con `FlipbookLayout = Enum.ParticleFlipbookLayout.Grid4x4` (`OneShot`).
3. **Impacto ("Juice"):** `Hitstop` (`0.04`–`0.06s`), flash breve de `Highlight` + `PointLight` en el objetivo, `CameraShake` con decaimiento exponencial, `sfx_impact` y limpieza con `Debris:AddItem`.

> **Nota sobre `MeshId` en runtime:** En Roblox, los clientes no pueden escribir directamente `MeshPart.MeshId` por script en producción (ni crear `MeshPart` con mesh nuevo sin `InsertService:CreateMeshPartAsync`). `VfxController.luau` busca primero una plantilla pre-importada en `ReplicatedStorage.ZeroForge.VfxTemplates[meshId]`, y si no existe intenta un fallback seguro (`Part` con efecto de energía/glow) para que nunca rompa en pruebas.
