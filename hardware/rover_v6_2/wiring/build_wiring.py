#!/usr/bin/env python3
"""Builds ../wiring_diagram.html and wiring.json from parts.py (drawings, pins), netlist.py (wires, steps), router.py, engine.js and template.html.

    ~/UHMANOA/out/rover_v6_2_work/cadenv/bin/python build_wiring.py

Needs numpy and numba. Change a wire in netlist.py, run this, then run `node test_wiring.mjs`.
"""
import json
import re
import sys
from collections import Counter
from html import escape
from pathlib import Path

import netlist as N
import parts as PP
from router import G, Router

HERE = Path(__file__).parent
WIDTH = {12: 7, 14: 6, 16: 5, 18: 4.5, 20: 4, 22: 3.5, 24: 3, 26: 2.6, "USB": 6}


def label_y(y, h):
    """Zone names sit at the top, or at the bottom for the zones the wires come into from above."""
    return y + h - 18 if y > 1500 else y + 18


def number(wires):
    order = {s["id"]: i for i, s in enumerate(N.STEPS)}
    wires.sort(key=lambda w: order[w["step"]])
    n = 0
    for w in wires:
        # the AGX and NX versions of a camera cable share one number
        n += 1
        w["id"] = f"w{n}"
        w["n"] = n
    return wires


def round_path(pts, r=7):
    if len(pts) < 3:
        return "M" + "L".join(f"{x} {y}" for x, y in pts)
    s = f"M{pts[0][0]} {pts[0][1]}"
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        def toward(p, q):
            d = max(abs(q[0] - p[0]), abs(q[1] - p[1]))
            k = min(r, d / 2) / d
            return p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k
        e, f = toward(b, a), toward(b, c)
        s += f"L{e[0]:g} {e[1]:g}Q{b[0]} {b[1]} {f[0]:g} {f[1]:g}"
    return s + f"L{pts[-1][0]} {pts[-1][1]}"


def cells(pts):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(abs(x1 - x0), abs(y1 - y0)) // G
        d = "H" if y0 == y1 else "V"
        for k in range(n + 1):
            yield x0 + (x1 - x0) * k // max(n, 1), y0 + (y1 - y0) * k // max(n, 1), d


def check_drawing(P, wires, paths, zone_boxes):
    """No shared tracks, no wire through a foreign part or a label. Returns a list of problems."""
    bad, by = [], {p.id: p for p in P}
    for variant in ("agx", "nx"):
        seen = {}
        for w in wires:
            if w["only"] and w["only"] != variant:
                continue
            pts = paths[w["id"]]
            ends = {pts[0], pts[-1]}
            mine = {w["a"].split(".")[0], w["b"].split(".")[0]}
            if "D4" in mine:
                mine.add("KS2")
            for x, y, d in cells(pts):
                if (x, y) not in ends:
                    o = seen.setdefault((x, y, d), w["id"])
                    if o != w["id"]:
                        bad.append(f"{variant}: {w['id']} and {o} share a track at {x},{y}")
                    for p in P:
                        if p.id not in mine and not (p.only and p.only != variant) and p.x < x < p.x + p.w and p.y < y < p.y + p.h:
                            bad.append(f"{variant}: {w['id']} crosses {p.id} at {x},{y}")
                for p in P:
                    if p.only and p.only != variant:
                        continue
                    for bx, by_, bw, bh, s in p.block:
                        if (x, y) not in ends and bx < x < bx + bw and by_ < y < by_ + bh:
                            bad.append(f"{variant}: {w['id']} crosses the label {s!r} at {x},{y}")
                for bx, by_, bw, bh in zone_boxes:
                    if bx < x < bx + bw and by_ < y < by_ + bh:
                        bad.append(f"{variant}: {w['id']} crosses a zone label at {x},{y}")
    return sorted(set(bad))


def check_net(P, wires):
    bad, by = [], {p.id: p for p in P}
    for w in wires:
        for e in (w["a"], w["b"]):
            p, k = e.split(".", 1)
            if k not in by[p].pins:
                bad.append(f"{w['id']}: no pin {e}")
        amps = {f[0]: f[3] for f in N.FUSES}
        if w["fuse"] and w["fuse"] != "none" and amps[w["fuse"]] > N.MAX_FUSE[w["awg"]]:
            bad.append(f"{w['id']}: fuse {w['fuse']} {amps[w['fuse']]} A is too big for {w['awg']} AWG")
    return bad


def main():
    P = PP.build()
    wires = number(N.W)
    bad = check_net(P, wires)
    if bad:
        sys.exit("\n".join(bad))
    zone_boxes = [(x + 10, label_y(y, h) - 12, len(t) * 9 + 12, 24) for t, x, y, w, h, _ in PP.ZONES]
    R = Router(P, PP.SIZE, zone_boxes, PP.R, [z[1:5] for z in PP.ZONES])
    print("routing with the hub (AGX)")
    agx = [w for w in wires if w["only"] != "nx"]
    paths, over = R.route(agx, "agx")
    if over:
        print("  still", over, "shared cells")
    R.fixedH[:] = 0
    R.fixedV[:] = 0
    for w in agx:
        if not w["only"]:
            for x, y, d in cells(paths[w["id"]]):
                (R.fixedH if d == "H" else R.fixedV)[y // G, x // G] = 1
    print("routing the camera cables without the hub (NX)")
    more, over2 = R.route([w for w in wires if w["only"] == "nx"], "nx")
    paths.update(more)
    bad = check_drawing(P, wires, paths, zone_boxes)
    print(len(wires), "wires,", len(P), "parts,", sum(len(p.pins) for p in P), "pins;", len(bad), "drawing problems")
    for b in bad[:20]:
        print("  ", b)

    used = Counter(e for w in wires for e in (w["a"], w["b"]))
    parts = []
    for p in P:
        parts.append(dict(id=p.id, name=p.name, sub=p.sub, short=p.short, box=[p.x, p.y, p.w, p.h], what=p.what, does=p.does, conf=p.conf, src=list(p.src), warn=p.warn,
                          prio=p.prio, only=p.only, opt=p.optional, pins={k: [q["x"], q["y"], q["label"], 1 if used[f"{p.id}.{k}"] else 0] for k, q in p.pins.items()}))
    ref = {f"{w['a']}>{w['b']}": w["n"] for w in wires}
    steps = json.loads(re.sub(r"\{([\w.+-]+>[\w.+-]+)\}", lambda m: "no. " + str(ref[m[1]]), json.dumps(N.STEPS)))
    data = dict(size=PP.SIZE, jobs=N.JOBS, parts=parts, links=[list(x) for x in N.links()], steps=steps, faults=N.FAULTS,
                fuses=[dict(id=f[0], a=f[1], b=f[2], amps=f[3], only=f[4], feeds=f[5]) for f in N.FUSES],
                wires=[dict(**{k: v for k, v in w.items()}, pts=[list(q) for q in paths[w["id"]]], width=WIDTH[w["awg"]]) for w in wires],
                settings=N.SETTINGS, review=N.REVIEW, unsure=N.UNSURE, confirmed=N.CONFIRMED, maxfuse={str(k): v for k, v in N.MAX_FUSE.items()})
    (HERE / "wiring.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))

    zones = "".join(f'<g class="zone z-{k}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18"/><text x="{x+16}" y="{label_y(y, h)}" font-size="16" font-weight="650" dominant-baseline="central">{escape(t)}</text></g>'
                    for t, x, y, w, h, k in PP.ZONES)
    art = "".join(f'<g class="part{" v-" + p.only if p.only else ""}" id="p-{p.id}">' + "".join(p.art) + "</g>" for p in sorted(P, key=lambda p: -p.w * p.h))
    over_ = "".join(f'<g class="pins{" v-" + p.only if p.only else ""}" data-p="{p.id}">' + "".join((f'<g class="v-{o}">{s}</g>' if o else s) for _, s, o in p.over) + "</g>" for p in P)
    wl = []
    for w in sorted(wires, key=lambda w: -WIDTH[w["awg"]]):
        d = round_path(paths[w["id"]])
        v = f" v-{w['only']}" if w["only"] else ""
        wl.append(f'<g class="wire j-{w["job"]}{v}" id="{w["id"]}"><path class="cas" d="{d}" stroke-width="{WIDTH[w["awg"]] + 3.4:g}"/><path class="cor" d="{d}" stroke-width="{WIDTH[w["awg"]]:g}"/></g>')
    tags = []
    for w in wires:
        pts = paths[w["id"]]
        a, b = max(zip(pts, pts[1:]), key=lambda s: abs(s[0][0] - s[1][0]) * 1.15 + abs(s[0][1] - s[1][1]))
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        L = len(str(w["n"])) * 6 + 5
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) < L + 4:
            continue
        rot = "" if a[1] == b[1] else f' transform="rotate(-90 {mx:g} {my:g})"'
        v = f" v-{w['only']}" if w["only"] else ""
        tags.append(f'<g class="tag{v}" data-w="{w["id"]}"{rot}><rect x="{mx - L / 2:g}" y="{my - 4.8:g}" width="{L}" height="9.6" rx="2"/><text x="{mx:g}" y="{my + .3:g}" font-size="9" text-anchor="middle" dominant-baseline="central">{w["n"]}</text></g>')
    svg = (f'<svg id="dia" role="group" aria-label="Wiring diagram" xmlns="http://www.w3.org/2000/svg"><g id="cam"><g id="zones">{zones}</g><g id="parts">{art}</g>'
           f'<g id="wires">{"".join(wl)}</g><g id="pins">{over_}</g><g id="tags">{"".join(tags)}</g><g id="marks"></g></g></svg>')
    slim = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    engine = (HERE / "engine.js").read_text().replace('if (typeof module !== "undefined") module.exports = { makeEngine, CAP };', "")
    t = (HERE / "template.html").read_text()
    html = t.replace("/*DATA*/", slim).replace("/*ENGINE*/", engine).replace("<!--SVG-->", svg)
    assert "—" not in html and "–" not in html, "no long dashes"
    (HERE.parent / "wiring_diagram.html").write_text(html)
    print("wrote", HERE.parent / "wiring_diagram.html", f"{len(html)/1024:.0f} KB")


if __name__ == "__main__":
    main()
