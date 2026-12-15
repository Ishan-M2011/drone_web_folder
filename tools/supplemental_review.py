"""Build pixel-only review sheets from the locked originals before any scoring."""

from PIL import Image, ImageDraw
import av
from flight_lab.model import _rgb_input, sha256_file
from flight_lab.core import ROOT, ASSETS, save

BASE = ROOT / "exports/local"
CODES = {
    "K7": ("ill-river", "full"),
    "L4": ("austin", "crop"),
    "Y9": ("austin", "full"),
    "Q3": ("ill-river", "crop"),
}
EXPECTED = {
    "ill-river": "e848b5492ed69c36b4d4063f1b69653b77769fdc5b5cf0f58f2bda5263adb058",
    "austin": "311b7e44698fef24e970af3d545e6655c6608e79c7c247b6240c9252aad898e4",
}


def sheets():
    folder = BASE / "blind-frames"
    folder.mkdir(exist_ok=False)
    key = {}
    for code, (src, role) in CODES.items():
        p = ASSETS / "recordings" / (src + ".webm")
        assert sha256_file(p) == EXPECTED[src]
        target = folder / code
        target.mkdir()
        pts = []
        width = 128 if role == "crop" else 192
        height = 128 if role == "crop" else 108
        columns = 12 if role == "crop" else 9
        page = columns * 10

        def emit():
            sheet.save(target / f"{i // page:02d}.jpg", quality=90)

        with av.open(str(p)) as v:
            stream = v.streams.video[0]
            stream.cctx.thread_count = 1
            for i, f in enumerate(v.decode(stream)):
                if i % page == 0:
                    sheet = Image.new("RGB", (columns * width, (height + 14) * 10))
                im = f.to_image(threads=1)
                if role == "crop":
                    im = _rgb_input(im)[0]
                if not i:
                    origin = f.pts * f.time_base
                t = float(f.pts * f.time_base - origin)
                pts.append(t)
                x = i % columns * width
                y = ((i % page) // columns) * (height + 14)
                sheet.paste(
                    im.resize((width, height), Image.Resampling.BILINEAR), (x, y)
                )
                ImageDraw.Draw(sheet).text((x, y + height), f"{i}   {t:.3f} s")
                if i < 6 or i >= stream.frames - 6 and stream.frames > 0:
                    im.save(target / f"frame-{i:04d}.png", compress_level=1)
                if i % page == page - 1:
                    emit()
            if i % page != page - 1:
                emit()
        with av.open(str(p)) as v:
            stream = v.streams.video[0]
            stream.cctx.thread_count = 1
            v.seek(max(0, int((pts[-1] - 1) / stream.time_base)), stream=stream)
            for f in v.decode(stream):
                t = float(f.pts * f.time_base - origin)
                if t < pts[-6]:
                    continue
                im = f.to_image(threads=1)
                if role == "crop":
                    im = _rgb_input(im)[0]
                im.save(target / f"frame-{pts.index(t):04d}.png", compress_level=1)
        save(target / "pts.json", pts)
        key[code] = dict(source=src, role=role, frames=len(pts), sha256=sha256_file(p))
        print(code, len(pts))
    save(BASE / "supplement-key.json", key)


if __name__ == "__main__":
    sheets()
