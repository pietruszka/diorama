# Diorama

A 120 × 90 cm wall diorama of a sandstone rock labyrinth: rock massifs, wooden
boardwalks with two terraces, and forest around the edge. Built from stacked XPS
foam on plywood.

## Dimensions

- Board: 120 cm wide (X) × 90 cm high (Y). Origin is the top-left corner, Y runs down.
- Relief: 0–10 cm above the plywood (0 cm).
- Foam: five 20 mm XPS layers, so cut lines are the 2, 4, 6 and 8 cm contours.
- Forest zone: 0–1.5 cm. NW terrace: about 4.5 cm. SE terrace: about 3.5 cm.
- Highest summit: 10.0 cm, near X 55, Y 38.

## Files (`wejscie/` = input)

- `heightfield.npy`: the height data to use. float32, shape (360, 480) = (rows Y, columns X),
  values in cm, 4 cells per cm (2.5 mm). Cell centre: x = (col + 0.5) / 4, y = (row + 0.5) / 4.
- `mapa-topograficzna-120x90cm.png`: topographic map. Its summit heights match `heightfield.npy`.
- `zdjecie-wzorcowe.jpg`: reference photo for the look and layout.
- `drzewa/*.glb`: three pine and three spruce variants. Not modelled at diorama scale, so
  measure and scale them on import.
- `build_heightfield.py`: generates a heightfield from the photo.

## Height data warning

`build_heightfield.py` does not reproduce the saved `heightfield.npy`: results differ by
0.35 cm on average and up to 1.4 cm. Treat the saved file as the source of truth and do not
replace it with a script run unless asked. The script writes to `build/` (git-ignored).

    python3 wejscie/build_heightfield.py   # needs numpy and pillow

## Tools

- `blender` MCP needs Blender open on the same computer with the MCP for Blender add-on
  running. It can run any Python in Blender, so save the .blend file first.
- `playwright` MCP: use it to check web previews.
- Blender's Y axis points up, so flip Y when importing the height data.

## Walk-through app

`blender/` builds the 3D scene (1 cm = 1 m), `web/` is the Three.js walk. See README.md (Polish).

- `blender/build.sh` rebuilds scene and renders into `wynik/`; then `cd web && npm run optimize-model`.
- Rocks follow the Błędne Skały cross-section (`PROFIL_*` in `blender/rocks.py`). The traced outline
  is the cap edge; walls are carved inwards. The caps are model-only, `heightfield.npy` is unchanged.
- To rebuild inside an open Blender (MCP), import `scene` from `blender/` and call `clear()`,
  `build_ground_and_rocks()`, `build_plants(d)`, `export()`. `clear()` deletes every object, so back up first.
- After changing geometry or viewpoints: `npm run check-walk`. Browser test: `npm run screenshots`.
- Light: `blender/bake.py` bakes overcast sky and bounce light into `_SWIATLO` on `skaly` and `grunt`; `web/src/light.ts`
  reads it. Both share `web/src/mood.json`: changing sky or sun values there needs a new bake, then `export()` and
  `npm run optimize-model`. Piotr chose overcast with light mist; `?nastroj=dawne` keeps the old light for comparison only.
- Rock surface: `web/src/rock.ts` (triplanar rock, one wetness mask, algae, moss, puddles; `?lekko` = phone version).
  Blender paints dry stone only; `_MASKI` carries height above ground, grooves and the mossy rock. Do not paint damp or moss there.
- Passage floor: `blender/floor.py` reshapes the ground between rocks after `rocks.build` (so `ground_z()` changes from then on),
  floods the low points, joins rock ledges into `skaly` and writes the `dno` mask (r = water depth, 0.5 = waterline; g = mud;
  b = distance to rock / 4 m), which `optimize-model` ships as `web/public/model/dno.webp`. Mesh and mask must come from the same build.
- Ground forms: `floor.py` also writes masks `formy` (r = fine height ±8 cm: ruts and rills; g = gravel; b > 0.5 bare rock, < 0.5 moss) and
  `slady` (nearest boot print per 10 cm cell, read with `texelFetch` only). `optimize-model` stacks `dno`, `formy`, `slady` vertically in
  `dno.webp`. The ground shader uses all 16 texture units on computers, so pack anything new into an existing texture.
- Loose stones, chips, twigs, cones and roots: `blender/debris.py`, no collision, placed with `terrain.mesh_z` (not `ground_z`).
  Twig and cone shapes: `blender/litter.py`. `web/src/debris.ts` tints each piece and draws only the near ones. Debris is not baked, so changing it
  needs no new bake: rebuild without `bake.run()` and copy `_SWIATLO` from the old .blend (`skaly` and `grunt` vertices come out identical).
- Ground plants: `blender/plants.py` (28 models, one material `rosliny` with a grey atlas drawn in code; vertex colours carry the real colour).
  Positions come from Piotr's plan `wejscie/runo-plan.csv` (12,540 rows). `scatter` moves plants that land in rock, water, a path or a trunk by up to
  1.2 m, and sets their height (`NAMES`): bilberry is wider than the model but not taller. `paint` then colours the forest floor (needles, straw) and adds
  moss to the `formy` mask. Call it after `debris.scatter`, which reads the moss. Drawn by `web/src/debris.ts` like the debris, and not baked either.
  A new model name must match `PLANT` in `debris.ts`, `NO_SHADOW` in `world.ts` and `PARTS` in `perf.ts`.
- Distant versions: every plant and cone also has a simple mesh `<name>_daleko` (`common.FAR`, one copy parked at z = -20); `debris.ts` swaps it in from
  20% of the item's range, never closer than 7 m. The glTF loader makes separate material copies for single and instanced meshes, so patch materials by uuid, not by name.
- `main.ts` creates the WebGL context itself with `alpha: false`; with three.js's own context the page background shines through smoothed leaf edges.
- Ground scans: `npm run pack-ground` packs the CC0 photos in `wejscie/tekstury/` into `web/public/model/ziemia/` (`-512` = phone);
  `patchGround` in `rock.ts` blends sand, mud, litter, gravel and bare rock by height. Blender's vertex colours still set the tint; its `sciolka`
  texture is only for Blender renders.
- Frame: `blender/frame.py` (3 cm wide, 9 cm high, mesh dense enough to hold its own `_SWIATLO`), material `dab`. The oak grain, mossy foot and mitre
  joint are drawn in `web/src/frame.ts` from world position, so the model ships no texture for it; the pencil marks (map coordinates every 10 cm) are there too.
- Room above the frame: `npm run paint-room` paints `web/public/model/pokoj.webp`, the dome in `world.ts` shows it. Light and reflections still come from the
  overcast sky in `mood.json`, as baked. `?pokoj=nie` shows the plain sky.
- No Blender in the container: `pip install bpy "numpy==2.2.*"` and run `python blender/scene.py` (rebuilds the same scene; newer numpy breaks `np.cross`).
- Small life: `web/src/life.ts` (drips, water striders, midges, falling needles and leaves), rings on water in `rings.ts` (read by the ground shader).
  Drip places come from `blender/drips.py` as `krople.json`. `?zycie=nie` turns it off.
- Water mirror: `web/src/reflections.ts` renders one planar reflection, desktop only, for the best-visible puddle listed in
  `web/public/model/kaluze.json` (written by `optimize-model`). `?lustro=nie` turns it off for comparison.
- Slow? `?debug`, then key P (or `await pomiar()` in the console): `web/src/perf.ts` draws the current view without one part at a time and lists the milliseconds
  each part costs. Name new meshes so that they match a pattern in `PARTS`. Part costs overlap, so they do not add up to the whole frame.
- `web/src/sharpness.ts` lowers the resolution by itself below 50 FPS. Add `?ostro` for pictures, comparisons and timing. The ground is by far the dearest
  part: keep `dig()` in `rock.ts` at few steps and read a scan only where it lies. Ground and sky draw last (`renderOrder`), so hidden pixels cost nothing.
- Trial rebuild without touching `wynik/`: `DIORAMA_WYNIK=build/proba blender/build.sh`, then the same variable for `npm run optimize-model`. `DIORAMA_WYPALANIE=1x12` gives a quick, noisy bake.
- User-facing text and code comments are in Polish. The rock is sandstone
  (Piotr confirmed; the original brief said granite).
