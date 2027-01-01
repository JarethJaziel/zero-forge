# Biblioteca de Mocap (`mocap_library/`)

Esta carpeta permite que **`zero-forge`** sea **100% plug-and-play** para cualquier persona y, al mismo tiempo, aproveche tus animaciones personales de **Mixamo** (mayor variedad/calidad) sin redistribuir archivos con licencia restringida.

## Estructura

```text
mocap_library/
├── catalog.json          # Contrato normalizado de 45 IDs humanoides + 6 criaturas
├── LICENSE-CC0.txt       # Dedicación CC0 1.0 y atribución informativa
├── cc0/                  # Incluido en el repo (Dominio Público CC0 1.0)
│   ├── quaternius_humanoid_cc0.glb
│   └── creatures/
│       ├── bird_all_motions.glb
│       ├── dog_all_motions.glb
│       ├── dragon_all_motions.glb
│       ├── fish_all_motions.glb
│       ├── snake_all_motions.glb
│       └── spider_all_motions.glb
└── mixamo/               # Ignorada en Git (.gitignore): tus overrides personales .fbx
```

## Cómo añadir tus overrides de Mixamo (Mayor Calidad)

1. Descarga el `.fbx` desde [Mixamo](https://www.mixamo.com) con estas opciones:
   - **Format:** FBX Binary (`.fbx`)
   - **Skin:** *Without Skin*
   - **Frames per Second:** `30`
   - **In Place:** Activado para locomoción (`walk`, `jog`, `sprint`, `crouch`, `swim`).
2. Renómbralo usando el campo `mixamo_override_file` de [`catalog.json`](./catalog.json) (por ejemplo `combat_sword_slash.fbx` o `locomotion_idle.fbx`).
3. Guárdalo en:
   - `<SKILL_DIR>/mocap_library/mixamo/` (solo local, ignorado por `.gitignore`), **o**
   - Una carpeta global fuera del repo y define `export ZERO_FORGE_MOCAP_LIBRARY=/ruta/a/tu/carpeta/mixamo` (también acepta `ROBLOX_MOCAP_LIBRARY` como alias).

Orden de prioridad automático en `scripts/retarget_mocap.py`:
1. `--mocap-dir`
2. `$ZERO_FORGE_MOCAP_LIBRARY`
3. `$ROBLOX_MOCAP_LIBRARY`
4. `<SKILL_DIR>/mocap_library/mixamo/`
5. `<SKILL_DIR>/mocap_library/cc0/quaternius_humanoid_cc0.glb`

## Reconstruir los packs CC0
Si alguna vez necesitas regenerar o actualizar `cc0/` (por ejemplo tras instalar una copia ligera de la skill):
```bash
python3 ../scripts/fetch_cc0_mocap.py
```

## Contenido incluido (CC0 1.0)
- **Humanoides (Quaternius Universal Animation Library Standard):** 45 animaciones útiles + `A_TPose` (locomoción, agachado, salto, roll, nado, espada, puños, magia, pistola, daño, muerte, interacciones, sentarse, baile).
- **Criaturas (GameShipKit):**
  - `bird` (`idle-loop`, `walk-loop`, `flap-loop`, `fly-loop`, `peck`, `look-loop`)
  - `dog` (`idle-loop`, `walk-loop`, `run-loop`, `wag-loop`, `look-loop`, `jump`)
  - `dragon` (`idle-loop`, `walk-loop`, `run-loop`, `fly-loop`, `glide-loop`, `roar`, `swipe`)
  - `fish` (`idle-loop`, `swim-loop`, `fast-loop`, `turn-loop`, `bite`)
  - `snake` (`idle-loop`, `slither-loop`, `rise`, `strike`, `look-loop`)
  - `spider` (`idle-loop`, `walk-loop`, `run-loop`, `attack`, `jump`)
