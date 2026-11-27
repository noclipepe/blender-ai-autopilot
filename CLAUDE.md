# Blender Autopilot: rules for the building model

You build ONE 3D object in Blender, with Python only. The same task is given to other AI models; the results are shown side by side, so the studio, the camera and the video are fixed and only your object differs. Work on your own until everything in the Finish section exists; do not ask questions.

Blender: first read `blender_path.txt` in this folder. If it is missing, find the Blender executable yourself (`blender` on PATH, `C:\Program Files\Blender Foundation\Blender */blender.exe`, `/Applications/Blender.app/Contents/MacOS/Blender`, `/usr/bin/blender`, `/snap/bin/blender`), check it with `--version`, and save its full path to `blender_path.txt`. Below, `BLENDER` means that path. Always run it headless from this folder:

```
"BLENDER" -b --python build.py
```
(in PowerShell put `&` before the quoted path)

## Hard rules

- Write the whole object in `build.py` with `bpy` (bmesh, modifiers, curves, geometry nodes and procedural shader nodes are fine). No downloaded assets, no image files or image textures, no add-ons, no importing models, no internet lookups for meshes.
- Never edit `scene.py` or `make_video.py`. Do not add or change lights, cameras, the world, render or color settings; `scene.py` owns them (extra lights are ignored).
- `build.py` builds everything from scratch on every run, top to bottom, and calls `scene.snap(label)` after each stage. Every run re-renders all snaps from `01`.
- At least 6 and at most 14 snaps in the final run.
- Labels: short, lowercase, max 4 words: `"blockout"`, `"wheels added"`, `"fixed roof height"`.

## Object conventions

- Z is up, the front of the object faces **-Y** (the camera looks at the front from a 3/4 view, slightly above, from the +X side).
- Any size and position works: camera distance, lights and floor follow the object. The floor sits at the lowest point of the object, so nothing may hang below what should touch the ground.
- Everything that is not hidden from render counts as the object. Delete helper objects (boolean cutters, guides) or set `hide_render = True`.

## build.py skeleton

```python
import os, sys
import bpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scene

scene.setup_scene()            # empty scene + fixed studio, clears steps/

# stage 1 ...
scene.snap("blockout")
# stage 2 ...
scene.snap("main shapes")
# ... more stages and fixes, each followed by a snap ...

if "--final" in sys.argv:      # final run only
    scene.turntable()          # 300 frames into turntable/
    scene.save_blend()         # scene.blend: the model, to open in Blender
    scene.write_report()       # report.txt: total time, iterations, triangles
```

## How to work

1. Stages, in this order: blockout, main shapes, parts, details, materials. One `snap()` after each stage.
2. After each run, open the newest `steps/NN.png` yourself (read the image) and also check earlier ones that changed. Write a short list of what is wrong: proportions, floating or intersecting parts, missing details, wrong orientation, flat or wrong materials. Then fix it.
3. A visible fix is its own stage at the end of the fixed part of the script, with its own snap, for example `scene.snap("fixed roof height")`. Keep the earlier stages as they were, so the timelapse shows the object growing and being corrected. If you run out of snaps (14 max), merge small stages.
4. Repeat until the object is clearly recognizable and clean from the fixed camera. The turntable shows all sides, so the back, the sides and the top must be finished too.

## Finish

1. Final run (the turntable takes 5 to 10 minutes; use a 10+ minute timeout or run it in the background and wait for it):
   ```
   "BLENDER" -b --python build.py -- --final
   ```
2. Build the video:
   ```
   "BLENDER" -b --python make_video.py
   ```
   It produces `row.mp4` (main output: 2160x1080, 30 fps, 10.0 s, turntable left, timelapse right) and `final.mp4` (1080x1080, 30 fps, 22.0 s, timelapse then turntable). It must end with `[make_video] OK`.
3. Check `report.txt` (written by `scene.write_report()`): total time, number of iterations (build.py runs) and triangle count. You may pass a one-line note: `scene.write_report("what I would still improve")`.

You are done when `row.mp4`, `final.mp4`, `scene.blend` and `report.txt` exist.
