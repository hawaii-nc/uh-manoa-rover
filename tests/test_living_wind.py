"""`viewer/living/wind.js`: what it exports, and that its pure helpers follow from the clock."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[1] / "src/campus_rover/viewer/living/wind.js"

SCRIPT = """
import * as w from './wind.mjs';
const field = w.cloudField(128), edge = w.cloudEdge(field);
let above = 0; for (const v of field) if (v / 255 > edge) above++;
const named = ['turf_full_0_0', 'crown_dome_2_1_1_canopy_0', 'palm_coconut_0_0_canopy_1',
  'palm_areca_0_0', 'tree_narrow_0', 'shrub_ti_1_0', 'bark_palm_8a7a6b',
  'litter_grass_0', 'banner_0', 'banner_bracket_0'];
console.log(JSON.stringify({
  exports: ['start', 'WIND_GLSL', 'windUniforms'].map((n) => typeof w[n]),
  same: w.cloudField(128).every((v, i) => v === field[i]),
  shift: [w.cloudShift(12.5), w.cloudShift(12.5), w.cloudShift(13.5), w.cloudShift(1e6)],
  cover: above / field.length,
  kinds: named.map((n) => w.windKind(n)),
  amps: Object.values(w.KINDS).map((k) => k[0] + k[1]),
  to: w.WIND_TO,
  still: w.windUniforms({ userData: {} }).uWindKind.value,
}));
"""


@pytest.fixture(scope="module")
def told(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    folder = tmp_path_factory.mktemp("wind")
    shutil.copy(SOURCE, folder / "wind.mjs")
    (folder / "run.mjs").write_text(SCRIPT)
    done = subprocess.run([node, "run.mjs"], cwd=folder, capture_output=True, text=True,
                          check=True)
    return json.loads(done.stdout)


def test_exports_and_determinism(told):
    assert told["exports"] == ["function", "string", "function"]
    assert told["same"]
    assert told["shift"][0] == told["shift"][1] != told["shift"][2]
    assert all(0 <= v < 4096 for v in told["shift"][3])


def test_what_moves_and_how_far(told):
    assert told["kinds"] == ["turf", "crown", "palm", "clump", "scan", "shrub", None, None,
                             "banner", None]
    assert max(told["amps"]) <= 0.2                       # a trade wind, not a storm
    assert told["to"][0] < 0 < told["to"][1]              # from the ENE, blowing to the WSW
    assert told["still"] == {"x": 0, "y": 0, "z": 0, "w": 0}


def test_cloud_cover(told):
    assert 0.3 <= told["cover"] <= 0.4
