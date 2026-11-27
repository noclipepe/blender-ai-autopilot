"""Fixed studio for the blender-race comparison videos.  DO NOT EDIT.

Every model gets exactly the same camera, lights, floor, render settings and
video timing, so that only the object differs between two videos.

    import scene
    scene.setup_scene()        # once, at the top of build.py
    ... build stage ...
    scene.snap("blockout")     # after every stage / visible fix (6 to 14 in total)
    scene.turntable()          # final run only: 300 frames into turntable/
    scene.write_report()       # final run only: report.txt

Conventions: Z is up, the FRONT of the object faces -Y.  Size and position are
free: the camera, the lights and the floor follow the object automatically.
"""

import datetime
import math
import os
import shutil

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.abspath(__file__))
STEPS_DIR = os.path.join(ROOT, "steps")
TURN_DIR = os.path.join(ROOT, "turntable")
LOG_PATH = os.path.join(STEPS_DIR, "log.txt")
RUNS_PATH = os.path.join(ROOT, "runs.log")
REPORT_PATH = os.path.join(ROOT, "report.txt")

# ---- fixed look (identical for every model) --------------------------------
RES = 1080
FPS = 30
TURN_SECONDS = 10
TURN_FRAMES = FPS * TURN_SECONDS        # 300
MIN_SNAPS, MAX_SNAPS = 6, 14
FILL = 0.75                             # object fills 75 % of the frame
LENS, SENSOR = 85.0, 36.0               # mm
CAM_AZIMUTH = math.radians(35.0)        # from the front (-Y) towards +X
CAM_ELEVATION = math.radians(20.0)      # slightly above
SAMPLES = 16
BG = (0.016, 0.017, 0.019)              # dark neutral backdrop
FLOOR = (0.055, 0.055, 0.058)
PREFIX = "STUDIO_"

# name: (azimuth deg relative to the camera, elevation deg, distance, size, watts, color)
# distance / size are in units of the object radius, watts are for radius = 1.
LIGHTS = {
    "key":  (-48.0, 48.0, 4.5, 2.0, 300.0, (1.00, 0.97, 0.93)),
    "fill": (58.0, 18.0, 5.0, 6.0, 55.0, (0.90, 0.95, 1.00)),
    "rim":  (168.0, 42.0, 4.5, 2.5, 320.0, (1.00, 1.00, 1.00)),
}

_snaps = 0


# ---- helpers ---------------------------------------------------------------
def _is_studio(ob):
    return ob.name.startswith(PREFIX)


def _direction(azimuth, elevation):
    """Unit vector pointing from the object towards (azimuth, elevation)."""
    ce = math.cos(elevation)
    return Vector((math.sin(azimuth) * ce, -math.cos(azimuth) * ce, math.sin(elevation)))


def _camera_rotation():
    return _direction(CAM_AZIMUTH, CAM_ELEVATION).to_track_quat("Z", "Y")


def _geometry():
    """World space vertices (N x 3) and triangle count of everything that is
    not part of the studio, with modifiers applied."""
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    chunks, tris = [], 0
    for inst in deps.object_instances:
        ob = inst.object
        src = inst.parent.original if inst.is_instance and inst.parent else ob.original
        if _is_studio(src) or src.hide_render:
            continue
        if ob.type not in {"MESH", "CURVE", "SURFACE", "FONT", "META"}:
            continue
        try:
            me = ob.to_mesh()
        except RuntimeError:
            continue
        if me is None:
            continue
        n = len(me.vertices)
        if n:
            co = np.empty(n * 3, dtype=np.float32)
            me.vertices.foreach_get("co", co)
            mat = np.array(inst.matrix_world, dtype=np.float32)
            chunks.append(co.reshape(n, 3) @ mat[:3, :3].T + mat[:3, 3])
            tris += sum(len(p.vertices) - 2 for p in me.polygons)
        ob.to_mesh_clear()
    if not chunks:
        raise RuntimeError("scene.py: nothing to frame, add at least one mesh object first")
    return np.concatenate(chunks).astype(np.float64), tris


def _swept(points, pivot):
    """Points covering the object in every turntable rotation around `pivot`."""
    r = np.hypot(points[:, 0] - pivot[0], points[:, 1] - pivot[1])
    z = points[:, 2]
    bins = 256
    z0, z1 = float(z.min()), float(z.max())
    idx = np.minimum(((z - z0) / max(z1 - z0, 1e-9) * bins).astype(int), bins - 1)
    rmax = np.zeros(bins)
    np.maximum.at(rmax, idx, r)
    edges = np.linspace(z0, z1, bins + 1)
    pr = np.concatenate([rmax, rmax])
    pz = np.concatenate([edges[:-1], edges[1:]])
    ang = np.linspace(0.0, 2.0 * math.pi, 48, endpoint=False)
    x = pivot[0] + np.outer(pr, np.cos(ang)).ravel()
    y = pivot[1] + np.outer(pr, np.sin(ang)).ravel()
    return np.column_stack([x, y, np.repeat(pz, len(ang))])


def _fit(points, fit_points=None):
    """Place camera, lights and floor for the given object points."""
    sc = bpy.context.scene
    lo, hi = points.min(axis=0), points.max(axis=0)
    center = (lo + hi) / 2.0
    radius = max(float(np.linalg.norm(hi - lo)) / 2.0, 1e-4)
    floor_z = float(lo[2])

    # camera: fixed orientation, only the distance (and centering) changes
    rot = _camera_rotation()
    axes = np.array(rot.to_matrix(), dtype=np.float64)       # columns: right, up, back
    q = ((points if fit_points is None else fit_points) - center) @ axes
    tan = (SENSOR / 2.0) / LENS
    sx = sy = 0.0
    dist = radius * 10.0
    for _ in range(12):
        depth = np.maximum(dist - q[:, 2], 1e-6)
        u, v = (q[:, 0] - sx) / depth, (q[:, 1] - sy) / depth
        sx += 0.5 * (u.max() + u.min()) * dist
        sy += 0.5 * (v.max() + v.min()) * dist
        need = q[:, 2] + np.maximum(np.abs(q[:, 0] - sx), np.abs(q[:, 1] - sy)) / (FILL * tan)
        dist = float(need.max())
    cam = bpy.data.objects[PREFIX + "camera"]
    pos = center + axes[:, 0] * sx + axes[:, 1] * sy + axes[:, 2] * dist
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = rot
    cam.location = pos
    cam.data.clip_start = dist * 0.02
    cam.data.clip_end = dist * 50.0
    sc.camera = cam

    # lights: same angles for every object, distance / size / power scale with it
    c = Vector(center)
    for name, (az, el, d, size, watts, _col) in LIGHTS.items():
        ob = bpy.data.objects[PREFIX + name]
        direction = _direction(CAM_AZIMUTH + math.radians(az), math.radians(el))
        ob.location = c + direction * (d * radius)
        ob.rotation_mode = "QUATERNION"
        ob.rotation_quaternion = direction.to_track_quat("Z", "Y")
        ob.scale = (1.0, 1.0, 1.0)
        ob.data.size = size * radius
        ob.data.energy = watts * radius * radius
        ob.data.shadow_maximum_resolution = 0.0005 * radius

    floor = bpy.data.objects[PREFIX + "floor"]
    floor.location = (center[0], center[1], floor_z)
    floor.scale = (60.0 * radius,) * 3

    sc.eevee.fast_gi_distance = 3.0 * radius
    sc.eevee.fast_gi_thickness_near = 0.25 * radius
    bpy.context.view_layer.update()
    return center, radius, floor_z


def _apply_settings():
    """(Re)apply every setting that defines the look; called before each render."""
    sc = bpy.context.scene
    r = sc.render
    r.engine = "BLENDER_EEVEE"
    r.resolution_x = r.resolution_y = RES
    r.resolution_percentage = 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1.0
    r.fps, r.fps_base = FPS, 1.0
    r.film_transparent = False
    r.filter_size = 1.5
    r.use_compositing = False
    r.use_sequencer = False
    r.use_border = False
    r.use_motion_blur = False
    r.use_file_extension = True
    r.use_overwrite = True
    r.image_settings.media_type = "IMAGE"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 15

    e = sc.eevee
    e.taa_render_samples = SAMPLES
    e.use_shadows = True
    e.shadow_ray_count = 2
    e.shadow_step_count = 6
    e.shadow_resolution_scale = 1.0
    e.use_raytracing = True
    e.ray_tracing_method = "SCREEN"
    e.use_fast_gi = True
    e.use_overscan = True
    e.overscan_size = 5.0
    e.use_volumetric_shadows = False

    sc.display_settings.display_device = "sRGB"
    vs = sc.view_settings
    vs.view_transform = "AgX"
    vs.look = "AgX - Medium High Contrast"
    vs.exposure = 0.0
    vs.gamma = 1.0
    vs.use_curve_mapping = False

    sc.world = bpy.data.worlds[PREFIX + "world"]
    sc.camera = bpy.data.objects[PREFIX + "camera"]
    cam = sc.camera.data
    cam.type = "PERSP"
    cam.lens, cam.sensor_width, cam.sensor_fit = LENS, SENSOR, "HORIZONTAL"
    cam.shift_x = cam.shift_y = 0.0
    cam.dof.use_dof = False

    # only the studio lights may light the object
    for ob in sc.objects:
        if ob.type in {"LIGHT", "LIGHT_PROBE"} and not _is_studio(ob) and not ob.hide_render:
            print(f"[scene] ignoring extra light '{ob.name}' (the studio lighting is fixed)")
            ob.hide_render = True


def _build_world():
    w = bpy.data.worlds.new(PREFIX + "world")
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    n = nt.nodes.new
    out = n("ShaderNodeOutputWorld")
    mix = n("ShaderNodeMixShader")
    lp = n("ShaderNodeLightPath")
    seen = n("ShaderNodeBackground")            # what the camera sees
    seen.inputs["Color"].default_value = (*BG, 1.0)
    seen.inputs["Strength"].default_value = 1.0
    amb = n("ShaderNodeBackground")             # soft dome for ambient light and reflections
    geo = n("ShaderNodeNewGeometry")
    sep = n("ShaderNodeSeparateXYZ")
    ramp = n("ShaderNodeMapRange")
    ramp.inputs["From Min"].default_value = -0.15
    ramp.inputs["From Max"].default_value = 1.0
    ramp.inputs["To Min"].default_value = 0.02
    ramp.inputs["To Max"].default_value = 0.16
    amb.inputs["Strength"].default_value = 1.0
    nt.links.new(geo.outputs["Incoming"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Value"])
    nt.links.new(ramp.outputs["Result"], amb.inputs["Color"])
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(amb.outputs[0], mix.inputs[1])
    nt.links.new(seen.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return w


def _build_floor(coll):
    me = bpy.data.meshes.new(PREFIX + "floor")
    me.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(PREFIX + "floor", me)
    coll.objects.link(ob)

    mat = bpy.data.materials.new(PREFIX + "floor")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    n = nt.nodes.new
    out = n("ShaderNodeOutputMaterial")
    mix = n("ShaderNodeMixShader")
    lit = n("ShaderNodeBsdfPrincipled")         # catches the soft shadow
    lit.inputs["Base Color"].default_value = (*FLOOR, 1.0)
    lit.inputs["Roughness"].default_value = 0.7
    lit.inputs["Specular IOR Level"].default_value = 0.15
    far = n("ShaderNodeEmission")               # fades into the backdrop: no horizon line
    far.inputs["Color"].default_value = (*BG, 1.0)
    far.inputs["Strength"].default_value = 1.0
    tc = n("ShaderNodeTexCoord")
    length = n("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    fade = n("ShaderNodeMapRange")
    fade.interpolation_type = "SMOOTHSTEP"
    fade.inputs["From Min"].default_value = 1.2 / 60.0     # in object radii / floor scale
    fade.inputs["From Max"].default_value = 9.0 / 60.0
    nt.links.new(tc.outputs["Object"], length.inputs[0])
    nt.links.new(length.outputs["Value"], fade.inputs["Value"])
    nt.links.new(fade.outputs["Result"], mix.inputs["Fac"])
    nt.links.new(lit.outputs[0], mix.inputs[1])
    nt.links.new(far.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    me.materials.append(mat)
    return ob


# ---- public API ------------------------------------------------------------
def setup_scene():
    """Empty scene + the fixed studio.  Also clears steps/ (a build.py run
    always re-renders all of its snaps from 01)."""
    global _snaps
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.frame_start = sc.frame_current = 1
    sc.frame_end = TURN_FRAMES

    coll = bpy.data.collections.new(PREFIX + "studio")
    sc.collection.children.link(coll)

    cam = bpy.data.objects.new(PREFIX + "camera", bpy.data.cameras.new(PREFIX + "camera"))
    coll.objects.link(cam)
    for name, (_az, _el, _d, _size, _watts, color) in LIGHTS.items():
        la = bpy.data.lights.new(PREFIX + name, "AREA")
        la.shape = "DISK"
        la.color = color
        la.use_shadow = True
        la.use_shadow_jitter = True
        la.shadow_jitter_overblur = 10.0
        la.shadow_filter_radius = 1.0
        coll.objects.link(bpy.data.objects.new(PREFIX + name, la))
    _build_floor(coll)
    _build_world()
    _apply_settings()

    if os.path.isdir(STEPS_DIR):
        shutil.rmtree(STEPS_DIR)
    os.makedirs(STEPS_DIR)
    _snaps = 0
    with open(RUNS_PATH, "a", encoding="utf-8") as f:
        f.write(datetime.datetime.now().isoformat(timespec="seconds") + "\n")
    print("[scene] studio ready")


def frame_object():
    """Set the camera distance so the whole object fills about 75 % of the
    frame.  The view angle never changes.  snap() calls this automatically."""
    points, _ = _geometry()
    return _fit(points)


def snap(label):
    """Render the current state to steps/NN.png and log 'NN<TAB>label'."""
    global _snaps
    if _snaps >= MAX_SNAPS:
        raise RuntimeError(f"scene.py: at most {MAX_SNAPS} snaps are allowed, merge some stages")
    words = str(label).replace("\t", " ").lower().split()
    if len(words) > 4:
        print(f"[scene] label '{label}' cut to 4 words")
    label = " ".join(words[:4])[:32] or "step"

    _apply_settings()
    points, tris = _geometry()
    _fit(points)
    _snaps += 1
    path = os.path.join(STEPS_DIR, f"{_snaps:02d}.png")
    sc = bpy.context.scene
    sc.frame_set(1)
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"{_snaps:02d}\t{label}\n")
    size = points.max(axis=0) - points.min(axis=0)
    print(f"[snap {_snaps:02d}] {label} | {tris} tris | size {size[0]:.3f} x {size[1]:.3f} x {size[2]:.3f}"
          f" | steps/{_snaps:02d}.png")
    return path


def turntable():
    """Render the 10 s / 30 fps / 360 degree turntable of the final object to
    turntable/0001.png ... 0300.png (same camera angle, height and lighting)."""
    if not MIN_SNAPS <= _snaps <= MAX_SNAPS:
        raise RuntimeError(f"scene.py: {_snaps} snaps in this run, need {MIN_SNAPS} to {MAX_SNAPS}")
    _apply_settings()
    sc = bpy.context.scene
    sc.frame_set(1)
    points, _ = _geometry()
    lo, hi = points.min(axis=0), points.max(axis=0)
    pivot = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, float(lo[2]))
    _fit(points, _swept(points, pivot))         # distance that fits every rotation

    spin = bpy.data.objects.new(PREFIX + "spin", None)
    sc.collection.objects.link(spin)
    spin.location = pivot
    bpy.context.view_layer.update()
    inverse = spin.matrix_world.inverted()
    for ob in sc.objects:
        if ob.parent is None and not _is_studio(ob):
            world = ob.matrix_world.copy()
            ob.parent = spin
            ob.matrix_parent_inverse = inverse
            ob.matrix_world = world

    if os.path.isdir(TURN_DIR):
        shutil.rmtree(TURN_DIR)
    os.makedirs(TURN_DIR)
    sc.frame_start, sc.frame_end = 1, TURN_FRAMES
    print(f"[scene] rendering turntable, {TURN_FRAMES} frames ...")
    for frame in range(1, TURN_FRAMES + 1):
        spin.rotation_euler = (0.0, 0.0, 2.0 * math.pi * (frame - 1) / TURN_FRAMES)
        sc.frame_set(frame)
        sc.render.filepath = os.path.join(TURN_DIR, f"{frame:04d}.png")
        bpy.ops.render.render(write_still=True)
        if frame % 30 == 0:
            print(f"[scene] turntable {frame}/{TURN_FRAMES}", flush=True)
    spin.rotation_euler = (0.0, 0.0, 0.0)
    sc.frame_set(1)
    print("[scene] turntable done -> turntable/")


def triangle_count():
    return _geometry()[1]


def save_blend(name="scene.blend"):
    """Final run only: saves the finished scene (object + studio) next to build.py, to open in Blender."""
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, name), check_existing=False)


def write_report(notes=""):
    """Write report.txt: total time (since the first Blender run in this
    folder), number of iterations (build.py runs) and the triangle count."""
    with open(RUNS_PATH, encoding="utf-8") as f:
        runs = [line.strip() for line in f if line.strip()]
    first = datetime.datetime.fromisoformat(runs[0])
    seconds = int((datetime.datetime.now() - first).total_seconds())
    lines = [
        f"total time: {seconds // 60} min {seconds % 60:02d} s (since the first build.py run)",
        f"iterations: {len(runs)} (build.py runs)",
        f"snaps: {_snaps}",
        f"triangles: {triangle_count()}",
    ]
    if notes:
        lines.append(f"notes: {notes}")
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[scene] report.txt\n  " + "\n  ".join(lines))
