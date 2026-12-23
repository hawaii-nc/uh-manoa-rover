"""`viewer/living/sound.js`: the pure helpers that decide what is heard, run in node."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

LIVING = Path(__file__).parents[1] / "src/campus_rover/viewer/living"

SCRIPT = """
import * as s from './sound.js';
let seed = 1; const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const calls = {};
for (const sp of Object.keys(s.CALLS)) {
  const f = [], len = [];
  for (let i = 0; i < 200; i++) {
    const n = s.callNotes(sp, r);
    for (const x of n) f.push(x.f0, x.f1);
    len.push(n[n.length - 1].at + n[n.length - 1].dur);
  }
  calls[sp] = { low: Math.min(...f), high: Math.max(...f), long: Math.max(...len),
                band: s.BANDS[sp] };
}
let was, steps = [];
for (let i = 0; i <= 600; i++) {                 // 10 s at 60 fps, one loop (two steps) a 1.1 s
  const c = i / 60 / 1.1 + 0.2;
  if (s.landed(was, c)) steps.push(i / 60);
  was = c;
}
const car = { model: 'bus', loop: 100, at: 0, t: [0, 10, 20, 30],
              pts: [[0, 0, 0], [50, 0, 0], [50, 0, 0], [100, 0, 0]] };
const bird = { stops: [[1, 0, 0], [2, 0, 0]], period: 10, phase: 0 };
console.log(JSON.stringify({
  calls, steps,
  gust: [s.gust(3, 4, 5), s.gust(3, 4, 5),
         ...Array.from({ length: 200 }, (_, i) => s.gust(i, 7, 2))],
  wind: [s.windLevel(0, 0, 1.7), s.windLevel(1, 0, 1.7), s.windLevel(1, 1, 1.7),
         s.windLevel(1, 1, 60)],
  fade: [s.fade(1, 2, 12), s.fade(6, 2, 12), s.fade(12, 2, 12)],
  pan: [s.pan(5, 0, [1, 0]), s.pan(-5, 0, [1, 0]), s.pan(0, 0, [1, 0])],
  doppler: [s.doppler(-10), s.doppler(0), s.doppler(10)],
  car: [s.carAt(car, 5), s.carAt(car, 15), s.carAt(car, 40), s.carAt(car, 105)],
  bird: [s.birdAt(bird, 5)[0], s.birdAt(bird, 15)[0], s.birdAt({ at: [9, 0, 0] }, 1)[0]],
  talk: s.talkGroups([{ act: 'talk', pts: [100, 0, 0], seed: 3, group: 1 },
                      { act: 'listen', pts: [300, 0, 0], seed: 4, group: 1 },
                      { act: 'walk', pts: [0, 0, 0], seed: 5 }]),
  held: s.VOICES,
  silent: await s.start({ q: new URLSearchParams('') }),      // no WebAudio here: nothing at all
}));
"""


@pytest.fixture(scope="module")
def told(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    folder = tmp_path_factory.mktemp("sound")
    for name in ("sound.js", "wind.js"):
        shutil.copy(LIVING / name, folder / name)
    (folder / "package.json").write_text('{"type": "module"}')
    (folder / "run.js").write_text(SCRIPT)
    done = subprocess.run([node, "run.js"], cwd=folder, capture_output=True, text=True,
                          check=True)
    return json.loads(done.stdout)


def test_each_bird_stays_in_its_band(told):
    assert set(told["calls"]) == {"zebra_dove", "myna", "bulbul", "rooster"}
    for sp, c in told["calls"].items():
        assert c["band"][0] <= c["low"] < c["high"] <= c["band"][1], sp
        assert c["long"] < 3.0, sp


def test_a_foot_lands_twice_a_loop(told):
    steps = told["steps"]
    assert len(steps) == 18                               # halves 1 to 18 of 0.2 .. 9.29 loops
    gaps = [b - a for a, b in zip(steps, steps[1:], strict=False)]
    assert all(abs(g - 0.55) <= 1 / 60 + 1e-9 for g in gaps)


def test_wind_follows_the_gusts_trees_and_height(told):
    first, again, *along = told["gust"]
    assert first == again and min(along) >= 0 and max(along) <= 1 and max(along) > min(along)
    calm, gusty, among, high = told["wind"]
    assert calm["leaves"] < gusty["leaves"] < among["leaves"]
    assert high["air"] > among["air"]


def test_distance_side_and_movement(told):
    near, far, gone = told["fade"]
    assert near > far > gone == 0
    assert told["pan"] == [1, -1, 0]
    towards, still, away = told["doppler"]
    assert towards > still == 1 > away


def test_where_things_are(told):
    moving, stopped, gone, again = told["car"]
    assert moving["x"] == 25 and moving["speed"] == 5
    assert stopped["speed"] == 0                          # the bus at its stop
    assert gone is None and again["x"] == 25
    assert told["bird"] == [1, 2, 9]
    assert len(told["talk"]) == 1 and told["talk"][0]["n"] == 2 and told["talk"][0]["x"] == 2
    assert told["held"] <= 24 and told["silent"] is None
