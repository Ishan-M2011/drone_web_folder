"""Whole-frame AIDER inference. Model files come from the local operator."""

import hashlib
import json
import os
from pathlib import Path
from threading import Lock
from time import perf_counter

import numpy as np
from PIL import Image, __version__ as pillow_version


LABELS = frozenset({"collapsed_building", "fire", "flooded_areas", "normal", "traffic_incident"})
FORMAT = "aider-flight-lab.classifier.v1"
META_KEY = "aider_flight_lab"
PREPROCESS = {
    "color": "RGB",
    "resize": "short edge 224, bilinear",
    "crop": "center 224 x 224",
    "layout": "NCHW float32",
    "scale": "1/255",
    "mean": [0, 0, 0],
    "std": [1, 1, 1],
}
CLASSIFICATION_SIZE = 224
PARITY_TOLERANCE = 1e-4


def sha256_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _check_labels(labels):
    if len(labels) != 5 or set(labels) != LABELS:
        raise ValueError("The checkpoint must identify all five AIDER classification labels.")


def _probabilities(raw):
    scores = np.asarray(raw, dtype=np.float32)
    if (
        scores.shape != (5,)
        or not np.isfinite(scores).all()
        or scores.min() < 0
        or scores.max() > 1
        or abs(scores.sum() - 1) > 1e-4
    ):
        raise ValueError("Model output must be five finite class probabilities that sum to one.")
    return scores


def _rgb_input(image):
    """PIL equivalent of the verified torchvision Resize / CenterCrop / ToTensor."""
    rgb = image.convert("RGB")
    width, height = rgb.size
    size = CLASSIFICATION_SIZE
    if width < height:
        resized = (size, int(size * height / width))
    else:
        resized = (int(size * width / height), size)
    rgb = rgb.resize(resized, Image.Resampling.BILINEAR)
    x = round((rgb.width - size) / 2)
    y = round((rgb.height - size) / 2)
    crop = rgb.crop((x, y, x + size, y + size))
    array = np.asarray(crop).astype(np.float32) / np.float32(255)
    return crop, np.ascontiguousarray(array.transpose(2, 0, 1)[None])


def _verify_transform(model):
    from torchvision.transforms import CenterCrop, Normalize, Resize, ToTensor, InterpolationMode

    seq = getattr(getattr(model, "transforms", None), "transforms", ())
    expected = (Resize, CenterCrop, ToTensor, Normalize)
    if tuple(type(op) for op in seq) != expected:
        raise ValueError(
            "Unsupported or missing checkpoint transform. Supply the original AIDER emergency_best.pt."
        )
    resize, crop, _, norm = seq
    if (
        resize.size != 224
        or resize.max_size is not None
        or resize.interpolation != InterpolationMode.BILINEAR
        or tuple(crop.size) != (224, 224)
        or list(map(float, norm.mean)) != [0, 0, 0]
        or list(map(float, norm.std)) != [1, 1, 1]
    ):
        raise ValueError("The transform differs from the supported AIDER 224-pixel RGB pipeline.")


def _ort_session(path):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return ort.InferenceSession(
        Path(path).read_bytes(), sess_options=options, providers=["CPUExecutionProvider"]
    )


class Classifier:
    def __init__(self, path: Path):
        path = Path(path).resolve(strict=True)
        self.lock = Lock()
        self.native = None
        self.session = None
        digest = sha256_file(path)
        if path.suffix.lower() == ".pt":
            os.environ["YOLO_OFFLINE"] = "true"
            os.environ["YOLO_AUTOINSTALL"] = "false"
            import torch
            import torchvision
            import ultralytics
            from ultralytics import YOLO

            self.native = YOLO(str(path))
            if self.native.task != "classify":
                raise ValueError(
                    "Choose the AIDER whole-frame classifier checkpoint with task 'classify'."
                )
            labels = [self.native.names[i] for i in range(len(self.native.names))]
            _check_labels(labels)
            _verify_transform(self.native.model)
            source_hash = digest
            runtime = "Ultralytics CPU"
            versions = {
                "ultralytics": ultralytics.__version__,
                "torch": str(torch.__version__),
                "torchvision": str(torchvision.__version__),
            }
            parity = None
        elif path.suffix.lower() == ".onnx":
            import onnxruntime

            self.session = _ort_session(path)
            try:
                entry = json.loads(self.session.get_modelmeta().custom_metadata_map[META_KEY])
                labels = entry["labels"]
                parity = entry["parity"]
                source_hash = entry["source_sha256"]
                valid = (
                    entry["format"] == FORMAT
                    and entry["preprocessing"] == PREPROCESS
                    and entry["output"] == "probabilities"
                    and len(source_hash) == 64
                    and parity["reference_count"] > 0
                    and parity["argmax_agreement"]
                    and parity["input_bytes_match"]
                    and 0 <= parity["max_abs_score_error"] <= PARITY_TOLERANCE
                )
            except (KeyError, ValueError, TypeError) as error:
                raise ValueError(
                    "This ONNX file needs the metadata and parity record from verify_export."
                ) from error
            (inp,) = self.session.get_inputs()
            (out,) = self.session.get_outputs()
            if (
                not valid
                or inp.shape != [1, 3, 224, 224]
                or inp.type != "tensor(float)"
                or out.shape != [1, 5]
                or out.type != "tensor(float)"
            ):
                raise ValueError("The ONNX file does not match the verified AIDER model contract.")
            _check_labels(labels)
            runtime = "ONNX Runtime CPU"
            versions = {"onnxruntime": onnxruntime.__version__}
        else:
            raise ValueError(
                "Choose the original .pt classifier or a parity-verified Flight Lab .onnx export."
            )
        self.info = {
            "ready": True,
            "id": digest,
            "sha256": digest,
            "source_sha256": source_hash,
            "name": path.name,
            "labels": labels,
            "runtime": runtime,
            "device": "cpu",
            "preprocessing": PREPROCESS.copy(),
            "output": "five whole-frame softmax probabilities",
            "versions": {**versions, "pillow": pillow_version, "numpy": np.__version__},
            "parity": parity,
        }

    def predict(self, image: Image.Image):
        if self.session is not None:
            crop, batch = _rgb_input(image)
            name = self.session.get_inputs()[0].name
            with self.lock:
                before = perf_counter()
                values = self.session.run(None, {name: batch})[0][0]
                elapsed = (perf_counter() - before) * 1000
        else:
            bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
            with self.lock:
                result = self.native.predict(
                    source=[bgr], imgsz=224, device="cpu", half=False, save=False, verbose=False
                )[0]
                values = result.probs.data.detach().cpu().numpy()
                elapsed = result.speed["inference"]
                # Reuse the predictor's exact transform on the same decoded pixels for its preview.
                tensor = self.native.predictor.preprocess([bgr])[0].cpu().numpy()
                crop = Image.fromarray((tensor.transpose(1, 2, 0) * 255).round().astype("uint8"))
        scores = dict(zip(self.info["labels"], map(float, _probabilities(values)), strict=True))
        return {"scores": scores, "inference_ms": float(elapsed), "input": crop}
