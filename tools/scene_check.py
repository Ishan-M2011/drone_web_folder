"""Render development contact sheet and check perspective with the evaluator."""

from flight_lab.world import THEMES, generate, checks, obstacles
from flight_lab.geometry import camera
from flight_lab.geometry import Setup
from flight_lab.render import render
from PIL import Image
import sys

if __name__ == "__main__":
    out = Image.new("RGB", (1440, 810))
    for i, name in enumerate(THEMES):
        c = Setup(
            n=10,
            terrain=name,
            target="mixed",
            locations=((5, 6), (4, 6), (6, 6)),
            count=3,
        )
        start, events = generate(c)
        img = render(c, events, (5, 5), 0, 0)
        cam = camera(c, (5, 5), 0)
        print(
            name,
            [x["crop_points"] for x in checks(c, cam, events, 0, obstacles(c, cam))],
        )
        out.paste(img, (480 * (i % 3), 270 * (i // 3)))
    out.save(sys.argv[1])
