"""Prepare separate anonymous sequences without invoking the classifier.

Run python -m tools.blind_frames DIRECTORY. Only hand out individual random
subdirectories. The key in the parent directory is private to the coordinator.
"""

from pathlib import Path
from fractions import Fraction
from secrets import token_hex
from hashlib import sha256
import argparse
import av
from PIL import Image, ImageDraw
from flight_lab.core import save
from flight_lab.media import source, describe, FPS
from flight_lab.model import _rgb_input
from flight_lab.study import frozen


def extract(dest):
    spec, identity = frozen()
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    key = {"protocol_sha256": identity, "views": {}}
    for c in spec["clips"]:
        path = source(c["id"], True)
        if any(c[k] != v for k, v in describe(path).items()):
            raise ValueError("Unexpected source or decode")
        dirs, sums, sheets = {}, {}, {}
        for channel in ("original", "crop"):
            folder = dest / token_hex(8)
            folder.mkdir()
            dirs[channel] = folder
            sums[channel] = sha256()
        with av.open(str(path)) as video:
            for i, frame in enumerate(video.decode(video=0)):
                t = frame.pts * frame.time_base
                if t != Fraction(i, FPS):
                    raise ValueError("Unexpected frame PTS")
                full = frame.to_image().convert("RGB")
                crop, _ = _rgb_input(full)
                for name, im in (("original", full), ("crop", crop)):
                    folder = dirs[name]
                    sums[name].update(im.tobytes())
                    im.save(folder / f"{i:04d}.png", compress_level=1)
                    tile = im if name == "crop" else im.resize((240, 135), Image.Resampling.LANCZOS)
                    w, h = tile.width, tile.height + 16
                    if i % 48 == 0:
                        sheets[name] = Image.new("RGB", (w * 6, h * 8))
                    sheet = sheets[name]
                    x, y = (i % 6) * w, ((i % 48) // 6) * h
                    sheet.paste(tile, (x, y))
                    ImageDraw.Draw(sheet).text((x + 3, y + h - 15), f"#{i}    {float(t):.6f} s", "white")
                    if i % 48 == 47 or i + 1 == c["frames"]:
                        sheet.save(folder / f"sheet-{i // 48:02d}.png", compress_level=1)
        for name, folder in dirs.items():
            key["views"][folder.name] = dict(
                clip=c["id"], channel=name, frames=c["frames"],
                source_sha256=c["sha256"], decoded_rgb_sha256=sums[name].hexdigest()
            )
            print(folder, name, c["id"], flush=True)
        save(dest / "key.json", key)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    extract(parser.parse_args().directory)
