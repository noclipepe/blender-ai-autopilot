"""Builds row.mp4 (main) and final.mp4 with Blender's video sequencer.  DO NOT EDIT.

    blender -b --python make_video.py

row.mp4 (main): 2160x1080, 30 fps, H.264, always exactly 10.0 s (300 frames).
  left half   turntable/0001.png ... 0300.png, the full spin over the 10 s
  right half  timelapse of steps/NN.png stretched to 10 s (6 to 14 steps), short
              crossfades, step label from steps/log.txt in the top-left corner;
              the last step stays on screen for the last ~1 s
  a 4 px dark divider between the halves

final.mp4: 1080x1080, 30 fps, H.264, always exactly 22.0 s (660 frames).
 0 - 12 s  timelapse of steps/NN.png (same crossfades and labels)
12 - 22 s  turntable/0001.png ... 0300.png
"""

import glob
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.abspath(__file__))
STEPS_DIR = os.path.join(ROOT, "steps")
TURN_DIR = os.path.join(ROOT, "turntable")
OUT = os.path.join(ROOT, "final.mp4")
ROW_OUT = os.path.join(ROOT, "row.mp4")

RES = 1080
FPS = 30
LAPSE_FRAMES = 12 * FPS       # 360
TURN_FRAMES = 10 * FPS        # 300
TOTAL_FRAMES = LAPSE_FRAMES + TURN_FRAMES
XFADE = 8                     # crossfade length in frames
MIN_STEPS, MAX_STEPS = 6, 14
ROW_W = 2 * RES               # 2160
ROW_FRAMES = 10 * FPS         # 300
ROW_HOLD = FPS                # last step stays ~1 s
DIVIDER = 4                   # px


def fail(msg):
    print("[make_video] ERROR: " + msg)
    sys.exit(1)


def collect():
    steps = sorted(glob.glob(os.path.join(STEPS_DIR, "[0-9][0-9].png")))
    if not MIN_STEPS <= len(steps) <= MAX_STEPS:
        fail(f"found {len(steps)} step images in steps/, need {MIN_STEPS} to {MAX_STEPS}")
    labels = {}
    log = os.path.join(STEPS_DIR, "log.txt")
    if os.path.isfile(log):
        with open(log, encoding="utf-8") as f:
            for line in f:
                num, _, label = line.rstrip("\n").partition("\t")
                labels[num.strip()] = label.strip()
    turn = [os.path.join(TURN_DIR, f"{i:04d}.png") for i in range(1, TURN_FRAMES + 1)]
    missing = [p for p in turn if not os.path.isfile(p)]
    if missing:
        fail(f"{len(missing)} turntable frames missing (first: {os.path.basename(missing[0])}), "
             "run scene.turntable() first")
    return steps, labels, turn


def set_length(strip, frames):
    if hasattr(strip, "duration"):          # Blender 5.x name
        strip.duration = frames
    else:
        strip.frame_final_duration = frames


def fade_in(strip, frame):
    strip.blend_type = "ALPHA_OVER"
    strip.blend_alpha = 0.0
    strip.keyframe_insert("blend_alpha", frame=frame)
    strip.blend_alpha = 1.0
    strip.keyframe_insert("blend_alpha", frame=frame + XFADE)


def add_label(strips, name, label, t0, t1, x, box_margin):
    t = strips.new_effect(name=name, type="TEXT", channel=MAX_STEPS + 3,
                          frame_start=t0, length=t1 - t0)
    t.text = label
    t.font_size = 30
    t.color = (1.0, 1.0, 1.0, 1.0)
    t.use_shadow = False
    t.use_outline = False
    t.use_box = True
    t.box_color = (0.0, 0.0, 0.0, 0.5)
    t.box_margin = box_margin
    t.box_roundness = 1.0
    t.alignment_x = "LEFT"
    t.anchor_x, t.anchor_y = "LEFT", "TOP"
    t.location = (x, 0.955)
    t.wrap_width = 0.0
    t.blend_type = "ALPHA_OVER"


def add_steps(strips, steps, labels, starts, end_frame, offset_x, label_x, box_margin):
    """Timelapse: every strip stays until the next one has faded in on top of it."""
    n = len(steps)
    for i, path in enumerate(steps):
        s = strips.new_image(name=f"step{i + 1:02d}", filepath=path, channel=i + 2,
                             frame_start=starts[i], fit_method="FIT")
        set_length(s, min(starts[i + 1] + XFADE, end_frame) - starts[i])
        s.transform.offset_x = offset_x
        s.blend_type = "ALPHA_OVER"
        if i:
            fade_in(s, starts[i])
        label = labels.get(os.path.basename(path)[:2], "")
        if label:
            t0 = starts[i] + (XFADE // 2 if i else 0)
            t1 = starts[i + 1] + (XFADE // 2 if i < n - 1 else 0)
            add_label(strips, f"label{i + 1:02d}", label, t0, min(t1, end_frame),
                      label_x, box_margin)


def add_turntable(strips, turn, channel, start, offset_x):
    tt = strips.new_image(name="turntable", filepath=turn[0], channel=channel,
                          frame_start=start, fit_method="FIT")
    for path in turn[1:]:
        tt.elements.append(os.path.basename(path))
    set_length(tt, TURN_FRAMES)
    tt.transform.offset_x = offset_x
    tt.blend_type = "ALPHA_OVER"
    return tt


def new_scene(width, frames, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    r = sc.render
    r.resolution_x, r.resolution_y = width, RES
    r.resolution_percentage = 100
    r.fps, r.fps_base = FPS, 1.0
    sc.frame_start, sc.frame_end = 1, frames
    r.use_sequencer = True
    r.use_compositing = False
    sc.view_settings.view_transform = "Standard"    # the PNGs already carry the look
    sc.view_settings.look = "None"
    sc.view_settings.exposure, sc.view_settings.gamma = 0.0, 1.0

    r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.image_settings.color_mode = "RGB"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = "HIGH"
    r.ffmpeg.ffmpeg_preset = "GOOD"
    r.ffmpeg.gopsize = FPS // 2
    r.ffmpeg.audio_codec = "NONE"
    r.use_file_extension = False
    r.filepath = path
    return sc, sc.sequence_editor_create().strips


def build_final(steps, labels, turn):
    sc, strips = new_scene(RES, TOTAL_FRAMES, OUT)
    n = len(steps)
    starts = [1 + round(i * LAPSE_FRAMES / n) for i in range(n)] + [1 + LAPSE_FRAMES]
    add_steps(strips, steps, labels, starts, 1 + TOTAL_FRAMES, 0, 0.04, 0.012)
    # turntable: starts at exactly 12.0 s, fading in over the last step
    tt = add_turntable(strips, turn, MAX_STEPS + 2, 1 + LAPSE_FRAMES, 0)
    fade_in(tt, 1 + LAPSE_FRAMES)


def build_row(steps, labels, turn):
    sc, strips = new_scene(ROW_W, ROW_FRAMES, ROW_OUT)
    half = RES / 2
    add_turntable(strips, turn, 1, 1, -half)
    # the last step starts ROW_HOLD frames before the end and stays to the end
    n = len(steps)
    lapse = ROW_FRAMES - ROW_HOLD
    starts = [1 + round(i * lapse / (n - 1)) for i in range(n)] + [1 + ROW_FRAMES]
    # label sits in the right half at the same spot as in final.mp4
    add_steps(strips, steps, labels, starts, 1 + ROW_FRAMES, half, 0.5 + 0.04 / 2, 0.006)
    d = strips.new_effect(name="divider", type="COLOR", channel=MAX_STEPS + 4,
                          frame_start=1, length=ROW_FRAMES)
    d.color = (0.03, 0.03, 0.03)
    d.transform.scale_x = DIVIDER / ROW_W
    d.blend_type = "ALPHA_OVER"


def verify(path, width, total):
    """Read the video back and check length and size."""
    name = os.path.basename(path)
    sc = bpy.context.scene
    probe = sc.sequence_editor.strips.new_movie(name="probe", filepath=path, channel=MAX_STEPS + 5,
                                                frame_start=1)
    frames = probe.content_duration if hasattr(probe, "content_duration") else probe.frame_duration
    el = probe.elements[0]
    w, h = el.orig_width, el.orig_height
    fps = getattr(el, "orig_fps", FPS)
    seconds = frames / fps
    print(f"[make_video] {name}: {w}x{h}, {fps:.2f} fps, {frames} frames, {seconds:.2f} s")
    if (w, h) != (width, RES) or frames != total or abs(fps - FPS) > 0.01:
        fail(f"{name} does not match {width}x{RES} / {FPS} fps / {total} frames")


def render(builder, path, width, total, steps, labels, turn):
    builder(steps, labels, turn)
    if os.path.isfile(path):
        os.remove(path)
    bpy.ops.render.render(animation=True)
    if not os.path.isfile(path):
        fail(os.path.basename(path) + " was not written")
    verify(path, width, total)


def main():
    steps, labels, turn = collect()
    render(build_final, OUT, RES, TOTAL_FRAMES, steps, labels, turn)
    render(build_row, ROW_OUT, ROW_W, ROW_FRAMES, steps, labels, turn)   # main output, checked last
    print("[make_video] OK")


main()
