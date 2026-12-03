"""Render a segmented story clip end to end.

    python bounce/tools/story_render.py <clip_dir> [--res 540x960] [--samples 12] [--quality preview|final]
                                        [--segs 0,3,5] [--only-post]

<clip_dir>/story.py defines SEGMENTS and build(index); timings.json holds word times; audio/vo.wav the voice.
Steps: each segment -> run.py (frames in <clip>/segs/<i>/frames). As soon as a segment is rendered, its frames are
graded and captioned and written into <clip>/frames (absolute numbering), while the other segments keep rendering.
Then sfx.json from the segments' "sfx" effects + impacts -> audio mix (audio_tools/mix.py) -> <clip>/out.mp4.
"""
import argparse
import glob
import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.dirname(HERE)
ROOT = os.path.dirname(B)
sys.path.insert(0, HERE)
import grade  # noqa: E402
import post  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("clip")
ap.add_argument("--res", default="540x960")
ap.add_argument("--samples", type=int, default=12)
ap.add_argument("--quality", default=None)
ap.add_argument("--segs", default=None)
ap.add_argument("--only-post", action="store_true")
ap.add_argument("--ambience", action="store_true", help="add per-set ambience beds (off by default: user 2026-11-18)")
ap.add_argument("--jobs", type=int, default=3, help="segments rendered at the same time")
ap.add_argument("--grade", default="vivid", help="colour grade preset from grade.py, or none")
ap.add_argument("--music-db", default="21", help="music bed level under the voice, dB")
args = ap.parse_args()
clip = os.path.abspath(args.clip)

spec = importlib.util.spec_from_file_location("story", os.path.join(clip, "story.py"))
story = importlib.util.module_from_spec(spec)
spec.loader.exec_module(story)
FPS = story.FPS
segs = list(range(len(story.SEGMENTS))) if not args.segs else [int(s) for s in args.segs.split(",")]

fdir = os.path.join(clip, "frames")
os.makedirs(fdir, exist_ok=True)
for f in glob.glob(os.path.join(fdir, "*.png")):
    os.remove(f)

# ------------------------------------------------------------------ word captions (one word at a time, lowercase)
tm = json.load(open(os.path.join(clip, "timings.json")))
words, times = tm["words"], tm["times"]
cp = os.path.join(clip, "captions.json")       # a dub (tools/dub.py): staging keeps the source words, captions
if os.path.exists(cp):                         # show the spoken language
    c = json.load(open(cp, encoding="utf8"))
    words, times = c["words"], c["times"]
caps = []
for k, w in enumerate(words):
    t0 = times[k][0]
    t1 = times[k + 1][0] if k + 1 < len(words) else tm["duration"]
    text = w.strip('".,!?;:¿¡').lower()
    if text:
        caps.append([t0, t1, text, "word"])
PRESET = grade.PRESETS[args.grade] if args.grade != "none" else None


def finish_frame(job):
    """One rendered frame -> graded -> captioned -> written as <clip>/frames/NNNN.png. Same pixels as the old
    grade-every-frame pass followed by the caption pass, but one read and one write per frame."""
    src, dst, t = job
    bgr = cv2.imread(src, cv2.IMREAD_COLOR)
    if PRESET is not None:
        rgb = bgr[..., ::-1].astype(np.float32) / 255
        out = grade.grade(rgb, PRESET)
        bgr = (out[..., ::-1] * 255 + 0.5).astype(np.uint8)
    live = [c for c in caps if c[0] <= t + 1e-6 < c[1]]
    if live:
        img = Image.fromarray(np.ascontiguousarray(bgr[..., ::-1])).convert("RGBA")
        post._draw_caps(img, live, t, FPS)
        bgr = np.asarray(img.convert("RGB"))[..., ::-1]
    cv2.imwrite(dst, np.ascontiguousarray(bgr))


def process_segment(i):
    """Grade + caption + number the frames of one finished segment."""
    name, t0, t1, set_name, fn = story.SEGMENTS[i]
    f0, f1 = story.frames_of(t0, t1)
    src = sorted(glob.glob(os.path.join(clip, "segs", str(i), "frames", "*.png")))
    if len(src) != f1 - f0:
        print("segment %d has %d frames, expected %d" % (i, len(src), f1 - f0), flush=True)
    jobs = [(s, os.path.join(fdir, "%04d.png" % (f0 + k + 1)), (f0 + k) / FPS)
            for k, s in enumerate(src[: f1 - f0])]
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as ex:
        list(ex.map(finish_frame, jobs))
    print("frames ready: segment %d (%d frames)" % (i, len(jobs)), flush=True)


# ------------------------------------------------------------------ 1. render segments (+ finish each one as it lands)
if not args.only_post:
    def render_seg(i):
        out = os.path.join(clip, "segs", str(i))
        cmd = [sys.executable, os.path.join(B, "run.py"), os.path.join(clip, "story.py"), "--fps", str(FPS),
               "--res", args.res, "--samples", str(args.samples), "--sheet-only", "--out", out]
        if args.quality:
            cmd += ["--quality", args.quality]
        env = dict(os.environ, SEG=str(i))
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        ok = "done ->" in r.stdout
        print("segment %d %s %s" % (i, story.SEGMENTS[i][0], "ok" if ok else "FAILED"), flush=True)
        if not ok:
            print(r.stdout[-2000:], r.stderr[-2000:], flush=True)
        return ok

    failed = []
    with ThreadPoolExecutor(max(1, args.jobs)) as ex:
        futures = {ex.submit(render_seg, i): i for i in segs}
        for fut in as_completed(futures):
            i = futures[fut]
            if fut.result():
                process_segment(i)          # runs while the other segments are still rendering
            else:
                failed.append(i)
    if failed:
        print("FAILED segments:", sorted(failed), flush=True)
        sys.exit(1)
else:
    for i in segs:
        process_segment(i)

# ------------------------------------------------------------------ 2. sound events (in story order)
import foley  # noqa: E402
sfx, amb = [], []
prev_set = None
for i, (name, t0, t1, set_name, fn) in enumerate(story.SEGMENTS):
    f0, f1 = story.frames_of(t0, t1)
    bake = json.load(open(os.path.join(clip, "segs", str(i), "bake.json")))
    base = f0 / FPS
    fx, bed = foley.segment(bake, base, set_name, prev_set)
    sfx += fx
    if bed and args.ambience:          # ambience beds read as hiss/noise to the user: off unless asked for
        amb.append(bed)
    prev_set = set_name
    for e in bake.get("effects", []):
        if e["kind"] == "sfx":
            sfx.append([round(base + e["t"], 3), e["name"], e.get("gain", 1.0), e.get("dur")])
sfx.sort(key=lambda e: e[0])
json.dump(sfx, open(os.path.join(clip, "sfx.json"), "w"))
json.dump(amb, open(os.path.join(clip, "amb.json"), "w"))

# ------------------------------------------------------------------ 3. audio + encode
subprocess.run([sys.executable, os.path.join(ROOT, "audio_tools", "mix.py"), "%.3f" % tm["duration"]], cwd=clip,
               check=True, env=dict(os.environ, MUSIC_DB=args.music_db))
post.sheet(fdir, clip, FPS, per=FPS * 3, cols=8, w=120)
silent = os.path.join(clip, "silent.mp4")
post.encode(fdir, silent, FPS)
out = os.path.join(clip, "out.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", silent, "-i", os.path.join(clip, "audio", "final_audio.wav"),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out], check=True)
print("done ->", out)
