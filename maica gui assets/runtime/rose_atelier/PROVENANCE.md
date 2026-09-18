# Rose Atelier artwork

These new environment assets are separate from the existing MAS character and
Classic classroom. No upstream MAS image was overwritten. The exact existing
Monika sprite and its foreground table are still composed by `assets.py`.

## Source

Created for this project with Codex's built-in image generation tool, September
2026. The day room, its night variant and birthday flowers were visually approved
as v0.14.0 design previews before implementation. Rain is a lighting/weather edit
of the same approved day room. No stock photograph, external scraped illustration,
new character, Live2D model or proprietary Cubism Core is included in these files.
The four PNGs are independently hash-pinned in the public packaging allowlist.

## Prompts and constraints

- `room-day.png`: anime-illustrated romantic atelier, warm ivory wall panels,
  blush curtains, rose-gold lamp, sparse flowers and books. Fixed wide interior
  composition with empty central character space. No people, foreground desk,
  lettering, UI or watermark. Soft daylight. 1536 x 1024.
- `room-night.png`: edit the approved day room, keeping geometry, framing and
  object positions unchanged. Evening blue outside; warm lamp, low-luminance
  rosy light inside. Not a global black overlay. No new people or furniture.
- `room-rain.png`: edit the approved day room, keeping all geometry, wall panels,
  framing and object positions. Pale blue-grey overcast sky outside the left
  window, subtle rain on glass, diffuse rosy daylight and softly lit wall sconce.
  Warm ivory and blush remain readable. Empty center, no people, foreground desk,
  text, UI or watermark. 1536 x 1024.
- `birthday-roses.png`: separate transparent-background cutout of three pink
  garden roses in a cream porcelain vase with a small rose-gold band. Soft anime
  illustration matching the room. No text, shadow baked into a room, or character.

Seasonal event cards, small tree/pumpkin/celebration motifs, light and gold dots
are programmatically drawn Qt UI graphics, not extra generated raster assets.
Other same-day events are available from Menu > Details. Decorations never
generate dialogue, grant rewards or infer missing personal dates.

The tool output is used as supplied, without manual bitmap editing. Generated
art provenance is not a claim about exclusive copyright or upstream MAS rights.
