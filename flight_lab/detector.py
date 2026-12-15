"""Offline person-only ONNX inference. A box is evidence of a person, never of injury."""

from pathlib import Path
from threading import Lock
from time import perf_counter

import numpy as np
from PIL import Image

from .model import sha256_file

SOURCE = "e9ec95b69ebabad97b42590b8b6c80209ba239273075bf6f1491df3748c3d4d7"
UNIFIED = "edab7d1ca1eb7a36da106788a1ae9933ab48754b7ec3de83f993cd1ee6ba2bd4"
UNIFIED_SOURCE = "39ba1eb91790a8bc642a5a5ea59c06a467c1de359fdad1aaf5fd1cddeb9dabd1"
SIZE = 1280
CONFIDENCE = 0.25
NMS_IOU = 0.50
CONTRACT = "flight-lab.land-e00.xywh.v1"


def letterbox(image, side=SIZE, rect=False):
    """OpenCV letterbox. The older dynamic model uses minimal stride-32 padding."""
    import cv2

    rgb = np.asarray(image.convert("RGB"))
    width, height = image.size
    gain = side / max(width, height)
    w, h = round(width * gain), round(height * gain)
    if not min(w, h):
        raise ValueError("The frame aspect ratio is outside the detector's input range.")
    pad_w, pad_h = side - w, side - h
    if rect:
        pad_w, pad_h = pad_w % 32, pad_h % 32
    left, top = pad_w // 2, pad_h // 2
    canvas = np.full((h + pad_h, w + pad_w, 3), 114, dtype=np.uint8)
    canvas[top : top + h, left : left + w] = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_LINEAR)
    batch = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32)
    batch /= np.float32(255)
    return canvas, batch, (gain, left, top)


def overlaps(box, others):
    """Axis-aligned IoU for one xyxy box against N xyxy boxes."""
    extent = np.minimum(box[2:], others[:, 2:]) - np.maximum(box[:2], others[:, :2])
    intersection = np.maximum(extent, 0).prod(axis=1)
    union = (
        np.prod(box[2:] - box[:2]) + np.prod(others[:, 2:] - others[:, :2], axis=1) - intersection
    )
    return intersection / np.maximum(union, 1e-12)


def decode(raw, size, geometry, confidence=CONFIDENCE, nms=NMS_IOU, anchors=33600):
    """One-class, descending-score NMS before undoing image padding."""
    if raw.shape != (1, 5, anchors) or not np.isfinite(raw).all():
        raise ValueError("Invalid detector tensor.")
    values = raw[0].T
    if (values[:, 4] < 0).any() or (values[:, 4] > 1).any():
        raise ValueError("Detector confidence outside [0, 1].")
    rows = values[values[:, 4] >= confidence]
    centers, half = rows[:, :2], rows[:, 2:4] / 2
    corners = np.column_stack((centers - half, centers + half))
    order = np.argsort(-rows[:, 4], kind="stable")[:30000]
    gain, left, top = geometry
    width, height = size
    result = []
    while order.size and len(result) < 300:
        i = order[0]
        order = order[1:][overlaps(corners[i], corners[order[1:]]) <= nms]
        box = corners[i].copy()
        box -= np.array([left, top, left, top], dtype=np.float32)
        box /= gain
        box = np.clip(box, 0, [width, height, width, height])
        if box[2] > box[0] and box[3] > box[1]:
            result.append(dict(label="person", box=box.tolist(), confidence=float(rows[i, 4])))
    return result


class PersonDetector:
    """Run COCO E00 or the archived NOMAD + MOBDrone unified land route on CPU."""

    def __init__(self, path):
        import cv2
        import onnxruntime as ort

        path = Path(path)
        cv2.setNumThreads(1)
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            path.read_bytes(), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        meta = self.session.get_modelmeta().custom_metadata_map
        (inp,) = self.session.get_inputs()
        (out,) = self.session.get_outputs()
        signature = sha256_file(path)
        self.unified = signature == UNIFIED
        if inp.type != "tensor(float)" or out.type != "tensor(float)":
            raise ValueError("Expected a full precision ONNX person detector.")
        if not self.unified and (
            meta.get("flight_lab") != CONTRACT
            or meta.get("source_sha256") != SOURCE
            or inp.shape != [1, 3, SIZE, SIZE]
            or out.shape != [1, 5, 33600]
        ):
            raise ValueError("Expected the archived one-class COCO E00 detector export.")
        self.lock = Lock()
        self.name = inp.name
        self.info = dict(
            sha256=signature,
            source_sha256=UNIFIED_SOURCE if self.unified else SOURCE,
            name=path.name,
            labels=["person"],
            input_size=960 if self.unified else SIZE,
            rect=self.unified,
            confidence=0.07884404808282852 if self.unified else CONFIDENCE,
            nms_iou=0.60 if self.unified else NMS_IOU,
            runtime="ONNX Runtime CPU",
            onnxruntime=ort.__version__,
            opencv=cv2.__version__,
            preprocessing="RGB OpenCV linear letterbox, fill 114, NCHW float32 /255",
            output="person boxes in source pixels, xyxy",
        )

    def predict(self, image):
        start = perf_counter()
        canvas, batch, geometry = letterbox(image, self.info["input_size"], self.unified)
        with self.lock:
            before = perf_counter()
            (raw,) = self.session.run(None, {self.name: batch})
            inference_ms = (perf_counter() - before) * 1000
        anchors = sum(
            (canvas.shape[0] // stride) * (canvas.shape[1] // stride) for stride in (8, 16, 32)
        )
        boxes = decode(
            raw, image.size, geometry, self.info["confidence"], self.info["nms_iou"], anchors
        )
        return dict(
            detections=boxes,
            inference_ms=inference_ms,
            input=Image.fromarray(canvas),
            processing_ms=(perf_counter() - start) * 1000,
        )
