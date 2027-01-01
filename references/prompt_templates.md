# Plantillas de Prompts (Fase 2 y Fase 3)

Sustituye los valores entre `<...>` usando la sección `art_direction` de `asset_manifest.json` (`style`, `palette`, `rendering`, `notes`).

---

## Fase 2 — Referencias 2D para Conversión a 3D (NanoBanana 3)

### Personaje Humanoide (`rig_type: "humanoid_mocap"`)
```text
Full body character turnaround reference, STRICT FRONT ORTHOGRAPHIC VIEW, neutral symmetrical T-POSE (arms straight out horizontally at 90 degrees, palms down, legs straight and slightly apart, feet flat facing forward).
Subject: <nombre_y_descripcion_del_personaje>.
Art style: <art_direction.style>, palette: <art_direction.palette>, rendering: <art_direction.rendering>.
Clean separated silhouette: generous empty gap between arms and torso, and between both legs. NO weapons, NO shields, NO capes covering arms, NO floating particles.
Even flat studio lighting, zero cast shadows, crisp edges, centered in frame with 10% margin.
Transparent background (or pure flat neutral #FFFFFF background if alpha unavailable).
```

### Criatura / Enemigo No Humanoide (`rig_type: "creature_autorig"`)
```text
Full body creature design sheet, CLEAN FRONT ORTHOGRAPHIC VIEW (or slight neutral stance if quadruped/flying), all limbs/wings/tails clearly separated from the body core.
Subject: <nombre_y_descripcion_de_la_criatura>.
Art style: <art_direction.style>, palette: <art_direction.palette>, rendering: <art_direction.rendering>.
No overlapping props, no smoke, no ground plane, even neutral lighting, zero cast shadows.
Transparent background, centered in frame with 12% margin.
```

### Prop / Estructura Estática (`rig_type: "static"`)
```text
Single game asset concept render, CLEAN 3/4 VIEW showing readable volume and silhouette, resting on an invisible flat plane.
Subject: <nombre_y_descripcion_del_prop>.
Art style: <art_direction.style>, palette: <art_direction.palette>, rendering: <art_direction.rendering>.
No characters, no text, no watermark, no ground shadow, no background scenery, crisp geometry details suited for 3D reconstruction.
Transparent background, centered in frame with 10% margin.
```

---

## Fase 3 — UI, Iconos y Flipbooks 4x4 (En Paralelo al Batch 3D)

### Icono de Habilidad (`assets.ui`, `kind: "icon"`)
```text
Stylized video game ability icon, bold centered silhouette readable at 64x64 pixels.
Ability: <nombre_y_fantasia_visual>.
Art style: <art_direction.style>, dominant colors: <color_principal_y_acento>.
High contrast lighting, crisp rim light, NO text, NO numbers, NO border frame (border added in engine).
Square 1:1 composition, 512x512 or 1024x1024, transparent background.
```

### Elemento de UI / Marco / Botón (`assets.ui`, `kind: "hud" | "button" | "badge"`)
```text
Clean modular game UI asset, <tipo_elemento>, symmetrical front-facing orthographic layout suitable for 9-slice scaling.
Theme: <art_direction.style>, colors: <paleta_ui>.
Crisp vector-like shading, subtle beveled highlight, NO baked text, NO letters, NO icons inside.
Transparent background.
```

### Flipbook de VFX 4x4 (`assets.ui`, `kind: "flipbook_4x4"`)
```text
4x4 sprite sheet animation flipbook texture, 1024x1024 pixels total (16 equal square cells of 256x256 arranged strictly in 4 columns x 4 rows, zero gutter lines, zero borders, zero numbers).
Effect: <descripcion_efecto_ej_solar_energy_burst_explosion>.
Temporal progression strictly left-to-right, top-to-bottom:
- Row 1 (frames 1-4): small ignition / anticipation spark expanding into core flash.
- Row 2 (frames 5-8): peak energy burst / crisp stylized ribbons radiating outward.
- Row 3 (frames 9-12): expansion breaking into smaller energy arcs and embers.
- Row 4 (frames 13-16): fading dissipation down to completely empty frame 16.
Each frame MUST stay strictly centered inside its 256x256 cell with 15% safety padding so sprites never clip or bleed across cells.
Art style: <art_direction.style>, colors: <color_efecto>.
Transparent background (RGBA PNG).
```

---

## Fase 3 — Música (Google Flow Music)

Genera una pista por cada estado de juego definido en `assets.audio` (`category: "music"`):
```text
Track ID: <id>
State: <lobby | exploration | combat | boss | victory | defeat>
Prompt: Instrumental video game soundtrack, <genero_y_instrumentacion>, mood: <emocion>, tempo: <BPM> BPM, seamless loopable structure (clean introless loop), balanced mids leaving headroom for combat SFX, no vocals, high production clarity.
Target duration: <60-120s>.
```

---

## Fase 3 — Propuesta Curada de SFX CC0 (Formato de Reporte para Gate 3)

| ID Manifiesto | Uso / Habilidad | Fuente | URL | Licencia Verificada | Loop | Notas |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `sfx_ejemplo_cast` | Anticipación / Cast | Freesound / Kenney / Pixabay / OpenGameArt | `https://...` | `CC0-1.0` | No | Recortar silencio inicial; exportar `.ogg` 44.1kHz mono |
