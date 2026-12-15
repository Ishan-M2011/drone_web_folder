"""Optional local ONNX research models. Person boxes do not measure distress."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import perf_counter

import numpy as np
from PIL import Image

from . import detector

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "assets" / "detectors"
PRIVATE = "No license embedded · private research only"
AGPL = "AGPL-3.0 License (https://ultralytics.com/license)"
TILE, STRIDE = 768, 576
DETECTORS = {
    "e00": dict(
        name="COCO E00 · person",
        sha256="1f8f9247fa851f4df0514754a13d06875676748e516a109ec5e5b163be5ef094",
        source_sha256=detector.SOURCE,
        input_size=1280,
        confidence=0.25,
        nms_iou=0.50,
        mode="square",
        scope="Single-frame COCO comparator. Small or occluded people can be missed.",
        license=PRIVATE,
    ),
    "land": dict(
        name="Unified · land",
        sha256=detector.UNIFIED,
        source_sha256=detector.UNIFIED_SOURCE,
        input_size=960,
        confidence=0.07884404808282852,
        nms_iou=0.60,
        mode="whole960",
        scope="Single-frame NOMAD and MOBDrone model at the land cutoff. Review false alarms.",
        license="AGPL-3.0",
    ),
    "water": dict(
        name="MOBDrone · water",
        sha256="e2594b2848b90f1e0b82989884b2281c39c202596cb55a0ce4203b3b24d117cc",
        source_sha256="81b5dcbde54e34f964b7eed6c5f1084e116d1d08bd3c5fe049294a205c9fc14f",
        input_size=960,
        confidence=0.45112302899360657,
        nms_iou=0.60,
        mode="single_frame_tiles",
        scope="Experimental single-frame screen with the temporal cutoff. No motion confirmation.",
        license="AGPL-3.0",
    ),
}
ACTIONS = (
    "carrying",
    "drinking",
    "handshaking",
    "hugging",
    "kicking",
    "lying",
    "punching",
    "reading",
    "running",
    "sitting",
    "standing",
    "walking",
    "waving",
)
HASHES = {
    **{key: config["sha256"] for key, config in DETECTORS.items()},
    "encoder": "2250c3114e4669d8ad94ecce43efd7ecc9dadff4de8727ede92580e6710f9493",
    "temporal": "933e292ad28b4cbdb63055013ad137e6395d4f1c6297840da7f924ebe6bedd1a",
}
_DYNAMIC = (
    "images",
    ["batch", 3, "height", "width"],
    "output0",
    ["batch", "Concatoutput0_dim_1", "anchors"],
)
SIGNATURES = {
    "e00": ("rgb", [1, 3, 1280, 1280], "person", [1, 5, 33600]),
    "land": _DYNAMIC,
    "water": _DYNAMIC,
    "encoder": ("rgb", [1, 3, 112, 112], "embedding", [1, 576]),
    "temporal": ("embeddings", [1, 8, 576], "logits", [1, 13]),
}
_CPU = Lock()


def verified_session(key, data):
    """Hash before parsing. All five allowlisted graphs have self-contained weights."""
    if sha256(data).hexdigest() != HASHES[key]:
        raise ValueError(f"Unexpected {key} ONNX checksum.")
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    session = ort.InferenceSession(
        data, sess_options=options, providers=["CPUExecutionProvider"]
    )
    (inp,) = session.get_inputs()
    (out,) = session.get_outputs()
    if (inp.name, inp.shape, out.name, out.shape) != SIGNATURES[key] or not (
        inp.type == out.type == "tensor(float)"
    ):
        raise ValueError(f"Unexpected {key} input or output contract.")
    meta = session.get_modelmeta().custom_metadata_map
    expected = {}
    if key in ("land", "water"):
        expected = dict(task="detect", stride="32", names="{0: 'person'}", license=AGPL)
    if key == "e00":
        expected = dict(flight_lab=detector.CONTRACT, source_sha256=detector.SOURCE)
    if any(meta.get(k) != value for k, value in expected.items()):
        raise ValueError(f"Unexpected {key} provenance or license metadata.")
    return session


@lru_cache(maxsize=len(HASHES))
def _cached(key, path, revision):
    return verified_session(key, path.read_bytes())


def _load(key):
    path = DIRECTORY / f"{key}.onnx"
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"Optional {key} model is not installed.")
    stat = path.stat()
    return _cached(
        key, path, (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    )


def available():
    """Return only installed, verified image detectors. No network or implicit installation."""
    models = []
    for key, spec in DETECTORS.items():
        try:
            _load(key)
        except (OSError, ValueError):
            continue
        models.append(dict(id=key, **spec))
    return models


def _linear(image, w, h):
    """Separable half-pixel bilinear resize without an antialiasing downsample filter."""
    if image.size == (w, h):
        return image

    def weights(src, dst):
        pos = ((np.arange(dst) + 0.5) * (src / dst) - 0.5).clip(0, src - 1)
        lo = pos.astype(np.intp)
        return (
            lo,
            np.minimum(lo + 1, src - 1),
            np.rint((pos - lo) * 2048).astype(np.int32),
        )

    x0, x1, wx = weights(image.width, w)
    y0, y1, wy = weights(image.height, h)
    rgb = np.asarray(image)
    output = np.empty((h, w, 3), dtype=np.uint8)
    # Limit temporary interpolation buffers on high-resolution source frames.
    for row in range(0, h, 64):
        band = slice(row, row + 64)
        ys, index = np.unique(np.r_[y0[band], y1[band]], return_inverse=True)
        horizontal = (
            rgb[ys[:, None], x0] * (2048 - wx[:, None])
            + rgb[ys[:, None], x1] * wx[:, None]
        )
        top, bottom = np.split(index, 2)
        fy = wy[band, None, None]
        value = horizontal[top] * (2048 - fy) + horizontal[bottom] * fy
        output[band] = (value + (1 << 21)) >> 22
    return Image.fromarray(output)


def _letterbox(image, side, rect):
    gain = side / max(image.size)
    w, h = round(image.width * gain), round(image.height * gain)
    if min(w, h) < 1:
        raise ValueError("Unsupported image aspect ratio.")
    dx, dy = side - w, side - h
    if rect:
        dx, dy = dx % 32, dy % 32
    left, top = dx // 2, dy // 2
    canvas = Image.new("RGB", (w + dx, h + dy), (114, 114, 114))
    canvas.paste(_linear(image, w, h), (left, top))
    return canvas, (gain, left, top)


def _starts(length):
    end = max(0, length - TILE)
    return [*range(0, end, STRIDE), end]


def _merge(boxes):
    """Suppress duplicate detections from overlapping water tiles in source coordinates."""
    if not boxes:
        return []
    edges = np.asarray([b["xyxy"] for b in boxes], dtype=np.float32)
    order = np.argsort([-b["confidence"] for b in boxes], kind="stable")
    selected = []
    while order.size:
        first, rest = order[0], order[1:]
        selected.append(boxes[first])
        order = rest[detector.overlaps(edges[first], edges[rest]) <= 0.45]
    return selected


def _run(session, name, tensor):
    with _CPU:
        start = perf_counter()
        (result,) = session.run(None, {name: tensor})
        return result, (perf_counter() - start) * 1000


def _batch(image):
    return (
        np.ascontiguousarray(np.asarray(image).transpose(2, 0, 1)[None], np.float32)
        / 255
    )


def detect(id, image):
    """Return source-pixel person boxes and the exact input image or row-major tile sheet."""
    if id not in DETECTORS:
        raise ValueError("Unknown image detector.")
    if image.mode != "RGB" or min(image.size) < 1:
        raise ValueError("Expected a nonempty RGB image.")
    start = perf_counter()
    session = _load(id)
    spec = DETECTORS[id]
    side = spec["input_size"]
    tiles = id == "water"
    xs, ys = (_starts(image.width), _starts(image.height)) if tiles else ([0], [0])
    if len(xs) * len(ys) > 32:
        raise ValueError("Water inference supports at most 32 native tiles per frame.")
    inputs = Image.new("RGB", (len(xs) * side, len(ys) * side)) if tiles else None
    boxes, inference_ms = [], 0.0
    for row, y in enumerate(ys):
        for col, x in enumerate(xs):
            patch = image
            if tiles:
                patch = Image.new("RGB", (TILE, TILE), (114, 114, 114))
                patch.paste(image, (-x, -y))
            canvas, geometry = _letterbox(patch, side, id != "e00")
            if tiles:
                inputs.paste(canvas, (col * side, row * side))
            else:
                inputs = canvas
            raw, elapsed = _run(session, SIGNATURES[id][0], _batch(canvas))
            inference_ms += elapsed
            anchors = sum(
                (canvas.width // s) * (canvas.height // s) for s in (8, 16, 32)
            )
            # Lower scores cannot suppress higher ones in descending-score NMS.
            rows = detector.decode(
                raw, patch.size, geometry, spec["confidence"], spec["nms_iou"], anchors
            )
            for hit in rows:
                a, b, c, d = hit["box"]
                if x + (a + c) / 2 >= image.width or y + (b + d) / 2 >= image.height:
                    continue
                bounds = [
                    x + a,
                    y + b,
                    min(image.width, x + c),
                    min(image.height, y + d),
                ]
                boxes.append(
                    dict(xyxy=bounds, confidence=hit["confidence"], label="person")
                )
    return dict(
        id=id,
        **spec,
        boxes=_merge(boxes) if tiles else boxes,
        input=inputs,
        tile_origins=[[x, y] for y in ys for x in xs],
        inference_ms=inference_ms,
        processing_ms=(perf_counter() - start) * 1000,
    )


def _person_crop(image, xyxy):
    coords = np.asarray(xyxy, dtype=float)
    if coords.shape != (4,) or not np.isfinite(coords).all():
        raise ValueError("Expected four finite person coordinates.")
    a, b, c, d = coords
    if not (0 <= a < c <= image.width and 0 <= b < d <= image.height):
        raise ValueError("Person box lies outside the source frame.")
    x, y, right, bottom = map(round, coords)
    if x >= right or y >= bottom:
        raise ValueError("Person crop has no pixels.")
    dx, dy = round(0.18 * (right - x)), round(0.18 * (bottom - y))
    crop = image.crop(
        (
            max(x - dx, 0),
            max(y - dy, 0),
            min(right + dx, image.width),
            min(bottom + dy, image.height),
        )
    )
    ratio = 112 / max(crop.size)
    w, h = (max(1, round(ratio * length)) for length in crop.size)
    canvas = Image.new("RGB", (112, 112))
    canvas.paste(_linear(crop, w, h), ((112 - w) // 2, (112 - h) // 2))
    return canvas


def classify_track(samples):
    """Research only. Each sample is (frame_index, track_id, RGB frame, source xyxy)."""
    if len(samples) != 8:
        raise ValueError("Aeriform requires eight observations of the same person.")
    first, track, frame, _ = samples[0]
    if (
        not isinstance(track, str)
        or not track.strip()
        or not isinstance(first, int)
        or first < 0
    ):
        raise ValueError(
            "Supply a track identity and a nonnegative source frame index."
        )
    crops = []
    for i, (index, identity, image, bounds) in enumerate(samples):
        if identity != track or index != first + i * 4:
            raise ValueError(
                "The track must be continuous and sampled every four frames."
            )
        if image.mode != "RGB" or image.size != frame.size:
            raise ValueError("All track frames must be RGB and have the same geometry.")
        crops.append(_person_crop(image, bounds))
    encoder, temporal = _load("encoder"), _load("temporal")
    frames = [_run(encoder, "rgb", _batch(crop)) for crop in crops]
    features = np.stack([e for e, _ in frames], axis=1)
    if not np.isfinite(features).all():
        raise ValueError("Invalid Aeriform frame embedding.")
    logits, elapsed = _run(temporal, "embeddings", features)
    if not np.isfinite(logits).all():
        raise ValueError("Invalid Aeriform logits.")
    probabilities = np.exp(logits[0].astype(float) - logits.max())
    probabilities /= probabilities.sum()
    return dict(
        id="aeriform-early",
        track_id=track,
        label=ACTIONS[int(probabilities.argmax())],
        scores=dict(zip(ACTIONS, probabilities.tolist(), strict=True)),
        inference_ms=elapsed + sum(ms for _, ms in frames),
        sha256={k: HASHES[k] for k in ("encoder", "temporal")},
        license=PRIVATE,
        scope="Supplied person track. Action guesses cannot establish injury or distress.",
    )
