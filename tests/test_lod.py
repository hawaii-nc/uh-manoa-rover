"""The page's coarser far shapes (`viewer/lod.js`): run in node on made-up shapes."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

VIEWER = Path(__file__).parents[1] / "src" / "campus_rover" / "viewer"
NODE = shutil.which("node")

SCRIPT = """
const L = await import(process.argv[1]);
// 400 leaf cards scattered through a ball, each a square of side 0.2
const P = [], U = [], I = [];
for (let c = 0; c < 400; c++) {
  const x = Math.sin(c * 12.9) * 3, y = Math.sin(c * 78.2) * 3, z = Math.sin(c * 37.7) * 3;
  for (const [u, v] of [[0, 0], [1, 0], [1, 1], [0, 1]]) { P.push(x + u * 0.2, y + v * 0.2, z); U.push(u, v); }
  I.push(c * 4, c * 4 + 1, c * 4 + 2, c * 4, c * 4 + 2, c * 4 + 3);
}
const crown = { attrs: { position: { data: P, size: 3 }, uv: { data: U, size: 2 } }, index: I };
const [mid, far] = L.coarser(crown, 5, true);
const area = (s) => { let a = 0; const Q = s.attrs.position.data;
  for (let t = 0; t < s.index.length; t += 3) {
    const [p, q, r] = [0, 1, 2].map((k) => Array.from(Q.slice(s.index[t + k] * 3, s.index[t + k] * 3 + 3)));
    const e = q.map((v, j) => v - p[j]), f = r.map((v, j) => v - p[j]);
    a += Math.hypot(e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]) / 2;
  }
  return a; };
// a frond: 5 columns by 8 rows of one picture
const FP = [], FU = [], FI = [];
for (let r = 0; r < 8; r++) for (let c = 0; c < 5; c++) { FP.push(c, r, 0); FU.push(c / 4, r / 7); }
for (let r = 0; r < 7; r++) for (let c = 0; c < 4; c++) {
  const a = r * 5 + c; FI.push(a, a + 1, a + 6, a, a + 6, a + 5);
}
const frond = L.sheets({ attrs: { position: { data: FP, size: 3 }, uv: { data: FU, size: 2 } }, index: FI }, 2);
let ratio = [], step = 0;
const govern = L.governor((s) => ratio.push(s.ratio));
for (let i = 0; i < 100; i++) step = govern(60);
const slow = step;
for (let i = 0; i < 4000; i++) step = govern(10);
const crawl = L.governor(() => {});              // two frames a second, or one long gap
let crawled = 0; for (let i = 0; i < 30; i++) crawled = crawl(900);
const gap = L.governor(() => {});
let gapped = 0; for (let i = 0; i < 300; i++) gapped = gap(i % 30 ? 15 : 5000);
// 30 a second whatever is taken away (a battery saver): the picture may as well be good
const saver = L.governor(() => {}); let saved = 0; for (let i = 0; i < 1200; i++) saved = saver(33.4);
const held = L.governor(() => {}); held.hold(3); for (let i = 0; i < 400; i++) held(9);
const kept = held.step; held.hold(null); for (let i = 0; i < 100; i++) held(60);
const cards = ['Apple M2', 'Google SwiftShader', 'Mali-G57', 'NVIDIA GeForce RTX 3060'].map((n) => L.guess(null, 1, n));
console.log(JSON.stringify({
  saved, kept, freed: held.step, cards, last: L.LEVELS.length - 1, tris: [I.length / 3, mid.index.length / 3, far.index.length / 3], area: [area(crown), area(mid), area(far)],
  frond: [frond.index.length / 3, Math.max(...frond.attrs.position.data.filter((_, i) => i % 3 === 0))],
  levels: [L.levelAt(10, 24, 85), L.levelAt(50, 24, 85), L.levelAt(200, 24, 85), L.levelAt(83, 24, 85, 2), L.levelAt(70, 24, 85, 2)],
  slow, back: step, ratio, crawled, gapped }));
"""  # noqa: E501


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_far_shapes_are_lighter_and_cover_about_as_much(tmp_path):
    module = tmp_path / "lod.mjs"
    shutil.copy(VIEWER / "lod.js", module)
    run = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, module.as_uri()],
                         capture_output=True, text=True, check=True)
    got = json.loads(run.stdout)
    full, mid, far = got["tris"]
    assert mid <= full / 2.5 and far <= full / 6
    for kept in got["area"][1:]:
        assert 0.5 < kept / got["area"][0] < 1.1
    assert got["frond"][0] < 56 / 2 and got["frond"][1] == 4          # the outline stays
    assert got["levels"] == [0, 1, 2, 2, 1]                           # the hold on the way back
    assert got["slow"] > 0 and got["back"] == 0 and got["ratio"]
    assert got["crawled"] == got["last"] and got["gapped"] == 0       # slow all along, or one gap
    assert got["saved"] == 0                                          # slow for another reason
    assert got["kept"] == 3 and 0 < got["freed"]                      # held, and let go again
    assert got["cards"][1] == got["last"] and got["cards"][3] <= got["cards"][0] <= got["cards"][2]


def test_the_page_leaves_ground_whole_and_can_switch_all_of_it_off():
    page = (VIEWER / "explorer.html").read_text()
    assert re.search(r"q\.get\('lod'\) === '0' \? null : await import\('\./lod\.js'\)", page)
    assert "GROUND.has(cls) || BUILDINGISH.has(cls) || isTurf(o)" in page
    assert "prepare(root, receive, false)" in page                   # what moves is left alone


FRAME = """
const F = await import(process.argv[1]);
let all = 0, twice = 0;
for (let k = 0; k < F.SLICES; k += 4) {
  const m = F.sliceMask(k, 4) >>> 0; twice |= all & m; all |= m;
}
const bits = all.toString(2).replace(/0/g, '').length;
console.log(JSON.stringify({ slices: F.SLICES, twice, bits, still: F.stale(null, {}, false) }));
"""


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_kept_shadows_are_drawn_in_slices_that_share_nothing(tmp_path):
    shutil.copy(VIEWER / "frame.js", tmp_path / "frame.mjs")
    module = (tmp_path / "frame.mjs").as_uri()
    run = subprocess.run([NODE, "--input-type=module", "-e", FRAME, module],
                         capture_output=True, text=True, check=True)
    got = json.loads(run.stdout)
    assert got["twice"] == 0 and got["bits"] == got["slices"]          # each caster once
    assert got["still"] == "now"                                       # none kept yet: at once


MERGE = """
const M = await import(process.argv[1]);
const g = (p) => ({ attributes: { position: { count: p.length / 3, array: new Float32Array(p) } }, index: null });
const m = (o) => ({ roughness: 0.8, metalness: 0, side: 0, ...o });
console.log(JSON.stringify({
  same: M.signature(g([0, 0, 0, 1, 0, 0])) === M.signature(g([0, 0, 0, 1, 0, 0])),
  other: M.signature(g([0, 0, 0, 1, 0, 0])) === M.signature(g([0, 0, 0, 1, 0, 1])),
  alike: M.alike(m({})) === M.alike(m({ roughness: 0.82 })), shiny: M.alike(m({})) === M.alike(m({ roughness: 0.2 })) }));
"""  # noqa: E501


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_parts_that_differ_only_in_colour_are_known_as_one(tmp_path):
    shutil.copy(VIEWER / "merge.js", tmp_path / "merge.mjs")
    run = subprocess.run([NODE, "--input-type=module", "-e", MERGE,
                          (tmp_path / "merge.mjs").as_uri()],
                         capture_output=True, text=True, check=True)
    assert json.loads(run.stdout) == {"same": True, "other": False, "alike": True, "shiny": False}


def test_visitors_can_take_the_crowd_away_and_ask_for_a_smoother_picture():
    page, words = ((VIEWER / n).read_text() for n in ("explorer.html", "visitor.js"))
    assert 'id="l-crowd"' in page and "crowd, picture" in page
    assert 'id="d-crowd"' in words and "crowd.use(!crowd.on)" in words
    assert "picture.use(k)" in words
    for part in ("lod.js", "merge.js", "frame.js"):                    # and the parts are shipped
        assert f'"{part}"' in (VIEWER.parent / "explorer.py").read_text()


def test_people_out_of_the_picture_are_not_drawn_but_a_still_has_everybody():
    page = (VIEWER / "explorer.html").read_text()
    crowd = (VIEWER / "living" / "crowd.js").read_text()
    assert "lens: () => (exact || steady ? null : camera)" in page
    out, skip, draw = (crowd.index(s) for s in ("p.out = true", "far > ROUND_M", "set.n++"))
    assert out < skip < draw                # cars and sounds still know about them
