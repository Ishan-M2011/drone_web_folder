"""No predictions. Deliver sheets and requested native pixels under random IDs only."""

from pathlib import Path
from secrets import token_hex
from fractions import Fraction
import argparse
import av
from PIL import Image, ImageDraw
from flight_lab.model import _rgb_input, sha256_file
from flight_lab.core import save, read


def emit(file, out, channel, frames=None):
    out.mkdir(exist_ok=True, parents=True)
    with av.open(str(file)) as video:
        st = video.streams.video[0]
        st.thread_count = 1
        if frames:
            video.seek(int(Fraction(min(frames), 24) / st.time_base), stream=st)
        n = 0
        w, h = (192, 108) if channel == "original" else (136, 136)
        for frame in video.decode(st):
            pts = frame.pts * frame.time_base
            i = int(pts * 24)
            if pts != Fraction(i, 24) or not frames and i != n:
                raise ValueError("Irregular clock")
            n += 1
            if frames and i not in frames:
                if i > max(frames):
                    break
                continue
            im = frame.to_image().convert("RGB")
            if channel == "crop":
                im = _rgb_input(im)[0]
            if frames:
                im.save(out / f"f{i:05d}.png")
                continue
            for step, cols, rows, prefix in [(1, 12, 10, "scan"), (12, 6, 6, "detail")]:
                if i % step:
                    continue
                if step == 1:
                    a, b = w // 2, h // 2
                else:
                    a, b = (288, 162) if channel == "original" else (224, 224)
                j = i // step % (cols * rows)
                if not j:
                    sheet = Image.new("RGB", (a * cols, (b + 14) * rows))
                    if step == 1:
                        scan = sheet
                    else:
                        detail = sheet
                sheet = scan if step == 1 else detail
                x, y = j % cols * a, j // cols * (b + 14)
                sheet.paste(im.resize((a, b), Image.Resampling.BILINEAR), (x, y))
                ImageDraw.Draw(sheet).text(
                    (x + 1, y + b), f"{i} {float(pts):.3f}s", "white", font_size=10
                )
                if j == cols * rows - 1:
                    sheet.save(
                        out / f"{prefix}-{i // (step * cols * rows):03d}.png",
                        compress_level=1,
                    )
        if not frames:
            for sheet, prefix, length in [(scan, "scan", 120), (detail, "detail", 432)]:
                sheet.save(
                    out / f"{prefix}-{(n - 1) // length:03d}.png", compress_level=1
                )
    return n


def main():
    p = argparse.ArgumentParser()
    p.add_argument("work", type=Path)
    p.add_argument("paths", nargs="*", type=Path)
    p.add_argument("--pixels", nargs=3)
    a = p.parse_args()
    key = a.work / "key.json"
    data = read(key) if key.exists() else {}
    if a.pixels:
        name, start, end = a.pixels
        rec = data[name]
        if not 0 <= int(start) <= int(end) < rec["frames"]:
            raise ValueError("outside sequence")
        emit(
            Path(rec["path"]),
            a.work / name,
            rec["channel"],
            range(int(start), int(end) + 1),
        )
        return
    for file in a.paths:
        for channel in ["original", "crop"]:
            if any(
                r["channel"] == channel and r["path"] == str(file.resolve())
                for r in data.values()
            ):
                continue
            name = token_hex(5)
            count = emit(file, a.work / name, channel)
            data[name] = dict(
                path=str(file.resolve()),
                sha256=sha256_file(file),
                channel=channel,
                frames=count,
            )
            save(key, data)
            print(name, channel, file.stem, count, flush=True)


if __name__ == "__main__":
    main()
