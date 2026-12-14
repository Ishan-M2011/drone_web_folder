"""All clocks in experiment data refer to decoded media PTS, never player compute time."""

import av
from PIL import Image
from time import perf_counter
from fractions import Fraction
from .core import ASSETS, BUILD, TIME_RULE, read, model, digest, save
from .model import _rgb_input, sha256_file
from .engine import advance_streak
from .settings import BASE

FPS = 24
STEP = BASE["fields"]["sample_s"]["value"]
DELAY = BASE["fields"]["delay_s"]["value"]
if (STEP, DELAY) != (TIME_RULE["sample_s"], TIME_RULE["delay_s"]):
    raise RuntimeError("Timing drift")


def source(clip, study=False):
    return ASSETS / ("study" if study else "video") / (clip + ".mp4")


def describe(path):
    """Validate every PTS. Studied clips never pass through inference here."""
    with av.open(str(path)) as file:
        stream = file.streams.video[0]
        pts = [f.pts * f.time_base for f in file.decode(stream)]
        if not pts or any(t != Fraction(i, FPS) for i, t in enumerate(pts)):
            raise ValueError(
                f"Expected zero-based constant {FPS} fps presentation times in {path.name}"
            )
        w, h = stream.width, stream.height
        resize = (int(224 * w / h), 224) if w >= h else (224, int(224 * h / w))
        left, top = [round((s - 224) / 2) for s in resize]
        return dict(
            sha256=sha256_file(path),
            width=w,
            height=h,
            frames=len(pts),
            fps=FPS,
            duration_s=len(pts) / FPS,
            crop_fraction=[
                left / resize[0],
                top / resize[1],
                224 / resize[0],
                224 / resize[1],
            ],
        )


def get_frame(path, index):
    with av.open(str(path)) as file:
        stream = file.streams.video[0]
        target = Fraction(index, FPS)
        file.seek(int(target / stream.time_base), stream=stream)
        for frame in file.decode(stream):
            if frame.pts * frame.time_base == target:
                return frame.to_image().convert("RGB")
    raise ValueError("No such presentation timestamp")


def capture(path, index):
    im = get_frame(path, index)
    return im, _rgb_input(im)[0]


def analyze(path, spec, folder=None):
    """Fixed time-grid sampler. Only the five demos produce public PNGs or replay data."""
    if sha256_file(path) != spec["sha256"]:
        raise ValueError("Video changed")
    m = model()
    start = perf_counter()
    label = None
    streak = 0
    next_pts = 0
    samples = []
    with av.open(str(path)) as file:
        for i, f in enumerate(file.decode(video=0)):
            pts = f.pts * f.time_base
            if pts != Fraction(i, FPS):
                raise ValueError("Unexpected PTS")
            if pts < next_pts:
                continue
            t = float(pts)
            next_pts = pts + STEP
            ready = t + DELAY
            rgb = f.to_image().convert("RGB")
            tic = perf_counter()
            result = m.predict(rgb)
            process_ms = (perf_counter() - tic) * 1000
            crop = result["input"]
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
                crop.save(folder / f"{i}.png")
                if not i:
                    rgb.thumbnail((640, 420), Image.Resampling.LANCZOS)
                    rgb.save(folder / "poster.jpg", quality=92)
            scores = result["scores"]
            delivered = ready <= spec["duration_s"]
            winner = max(scores, key=scores.get)
            if delivered:
                label, streak, confirm = advance_streak(
                    label,
                    streak,
                    scores,
                    TIME_RULE["confidence"],
                    TIME_RULE["confirmations"],
                )
            else:
                confirm = False
            samples.append(
                dict(
                    frame=i,
                    capture_s=t,
                    pts=f.pts,
                    time_base=str(f.time_base),
                    available_s=ready if delivered else None,
                    delivered=delivered,
                    alert=dict(
                        label=label, delivered_s=ready, capture_s=t, score=scores[label]
                    )
                    if confirm
                    else None,
                    streak=streak,
                    winner=winner,
                    scores=scores,
                    crop_rgb_sha256=digest(crop.tobytes()),
                    forward_ms=result["inference_ms"],
                    processing_ms=process_ms,
                )
            )
    return dict(
        clip=spec,
        model=m.info,
        timing=TIME_RULE,
        decoder="PyAV " + av.__version__,
        wall_processing_ms=(perf_counter() - start) * 1000,
        samples=samples,
        alerts=[s["alert"] for s in samples if s["alert"]],
    )


def prepare_demos():
    items = read(BUILD.parent / "protocols" / "library.json")
    for spec in items:
        clip = spec["id"]
        f = source(clip)
        if any(spec[k] != v for k, v in describe(f).items()):
            raise ValueError(f"Stale spec for {clip}")
        trace = analyze(f, spec, BUILD / clip)
        save(BUILD / clip / "trace.json", trace)
        print(f"Built {clip}, {len(trace['samples'])} samples")
