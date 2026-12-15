"""Read only the registered real flights. Time comes from displayed frames."""

from bisect import bisect_right
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import av

from .core import ASSETS, ROOT, read
from .model import sha256_file

_MANIFEST = read(ROOT / "protocols" / "recordings.json")
_RECORDINGS = {row["id"]: row for row in _MANIFEST["recordings"]}
_FOLDERS = {
    "research": "research",
    "study": "study",
    "library": "video",
    "government": "recordings",
    "commons": "recordings",
}


@lru_cache(maxsize=64)
def _digest(path, identity):
    # Range requests for an unchanged file must not rehash the entire movie.
    return sha256_file(path)


def path_for(id: str) -> Path:
    """A verified path within AIDER_ASSETS. Never interpret an ID as a path."""
    row = _RECORDINGS[id]
    path = ASSETS / _FOLDERS[row["group"]] / row["filename"]
    if path.is_symlink() or not path.resolve().is_relative_to(ASSETS.resolve()):
        raise ValueError(f"Unsafe recording path for {id}")
    stat = path.stat()
    identity = (
        stat.st_dev,
        stat.st_ino,
        stat.st_size,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
    )
    if stat.st_size != row["bytes"] or _digest(path, identity) != row["sha256"]:
        raise ValueError(f"Recording failed verification: {id}")
    return path


def catalog() -> list[dict]:
    """Include unavailable entries for inventory without allowing their playback."""
    result = []
    for key, row in _RECORDINGS.items():
        item = {k: v for k, v in row.items() if k != "download"}
        try:
            path_for(key)
        except (OSError, ValueError):
            item["available"] = False
        else:
            item["available"] = True
        result.append(item)
    return result


def _video(container):
    stream = container.streams.video[0]
    stream.cctx.thread_count = 1
    return stream


def _timestamp(frame):
    if frame.pts is None or frame.time_base is None:
        raise ValueError("Frame has no presentation timestamp")
    return frame.pts * frame.time_base


def _samples(frames, rate):
    """First displayed frame at/after each grid time, skipping missed ticks."""
    origin = previous = None
    next_tick = 0
    for index, frame in enumerate(frames):
        stamp = _timestamp(frame)
        if origin is None:
            origin = stamp
        if previous is not None and stamp <= previous:
            raise ValueError("Non-increasing presentation timestamp")
        previous = stamp
        seconds = stamp - origin
        tick = int(seconds * rate)
        if tick >= next_tick:
            next_tick = tick + 1
            yield frame.to_image(threads=1), float(seconds), index


class Flight:
    """Single-pass decoder with a separate clock for each recording."""

    def __init__(self, id: str, hz):
        rate = Fraction(str(hz))
        if rate <= 0:
            raise ValueError("Sampling frequency must be positive")
        self._file = av.open(str(path_for(id)))
        try:
            self._frames = _samples(self._file.decode(_video(self._file)), rate)
        except Exception:
            self._file.close()
            raise

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self._frames)
        except Exception:  # Includes exhaustion. Release the decoder on all exits.
            self.close()
            raise

    next = __next__

    def close(self):
        self._frames.close()
        self._file.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@lru_cache(maxsize=32)
def _timeline(path, expected_frames):
    """Display order for these verified one-packet-per-frame video tracks."""
    with av.open(str(path)) as file:
        stream = _video(file)
        stamps = tuple(sorted(p.pts for p in file.demux(stream) if p.pts is not None))
    if len(stamps) != expected_frames or len(set(stamps)) != expected_frames:
        raise ValueError("Recording packet index disagrees with the manifest")
    return stamps


def preview(id: str, seconds: float):
    """Read the displayed frame at a playback time, including the final frame."""
    target = Fraction(str(seconds))
    if target < 0:
        raise ValueError("Time must be nonnegative")
    path = path_for(id)
    stamps = _timeline(path, _RECORDINGS[id]["frames"])
    with av.open(str(path)) as file:
        stream = _video(file)
        unit = stream.time_base
        # Use the same float representation we returned to the caller so
        # seek(sample.pts_s) can never land one frame early by rounding.
        index = (
            bisect_right(
                stamps, float(target), key=lambda pts: float((pts - stamps[0]) * unit)
            )
            - 1
        )
        wanted = stamps[index]
        file.seek(wanted, stream=stream, backward=True)
        for frame in file.decode(stream):
            stamp = _timestamp(frame)
            if stamp == wanted * unit:
                return frame.to_image(threads=1), float(stamp - stamps[0] * unit), index
            if stamp > wanted * unit:
                break
    raise ValueError(f"Expected display timestamp missing from {id}")
