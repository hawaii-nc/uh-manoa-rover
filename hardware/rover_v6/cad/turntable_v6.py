"""The review page's turntable: the model drawn from every side, for viewers where 3D (WebGL) does not start.

    python cad/review_v6.py --embed          # first: writes the review page
    python cad/turntable_v6.py               # then: writes spin/*.jpg beside it

It opens the review page in headless Chromium (software 3D), calls the page's own capture hook (index.html#capture)
for each angle and saves the frames as JPEG. The page shows them as a turntable you drag to turn, so what it shows
is the same model and colours as the 3D view. Run it with the repo venv (needs playwright).
"""
import argparse
import base64
import functools
import http.server
import os
import socketserver
import threading

WORK = os.environ.get("ROVER_V6_WORK", os.path.expanduser("~/rover_v6_work"))
CHROMIUM = os.environ.get("CHROMIUM")

# Azimuth 0 looks at the front (+x); angles go round anticlockwise seen from above.
SPIN = {"step": 10, "n": 36, "w": 960, "h": 640, "start": [4, 1],
        "sets": {"closed": {"name": "Lid closed", "lid": 0, "els": [10, 30, 55], "t": [0, 0, 240], "dist": 1950},
                 "open": {"name": "Lid open", "lid": 100, "els": [35, 60], "t": [-90, 0, 450], "dist": 3150}}}


def frame_name(s, ei, ai):
    return f"spin/{s}_{ei}_{ai:02d}.jpg"


def frames():
    """(file, capture options) for every frame of every set."""
    out = []
    for s, d in SPIN["sets"].items():
        for ei, el in enumerate(d["els"]):
            for ai in range(SPIN["n"]):
                out.append((frame_name(s, ei, ai), {"az": ai * SPIN["step"], "el": el, "lid": d["lid"],
                                                    "t": d["t"], "dist": d["dist"], "w": SPIN["w"], "h": SPIN["h"]}))
    return out


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():  # pragma: no cover - needs a browser
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", default=os.path.join(WORK, "out", "review"), help="the review page folder")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    os.makedirs(os.path.join(a.dir, "spin"), exist_ok=True)
    srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=a.dir))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM,
                              args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        pg = b.new_page(viewport={"width": 1200, "height": 800})
        pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html#capture")
        pg.wait_for_function("typeof window.__cap === 'function'", timeout=120000)
        fs = frames()
        for i, (f, o) in enumerate(fs):
            url = pg.evaluate("o => window.__cap(o)", o)
            with open(os.path.join(a.dir, f), "wb") as fh:
                fh.write(base64.b64decode(url.split(",", 1)[1]))
            if i % 36 == 35:
                print(f"turntable: {i + 1} of {len(fs)} frames")
        b.close()
    srv.shutdown()


if __name__ == "__main__":
    main()
