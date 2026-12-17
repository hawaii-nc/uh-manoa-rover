"""Pictures of every plate and every part on the printer bed, and PRINT_GUIDE.html that holds them all.

    python cad/print_guide_v6_2.py      (after print_v6_2.py)

print/pictures/P01.png ...          each plate as it lies on the bed
print/pictures/part_<name>.png      one part: from above, and from below with the bed side blue and support red
PRINT_GUIDE.html                    one file, pictures inside, opens on a phone
"""
import base64
import html
import io
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parts_data as P  # noqa: E402
import render_cpu as R  # noqa: E402
from print_v6_2 import BED, SET  # noqa: E402

PRINT = os.path.join(ROOT, "print")
PIC = os.path.join(PRINT, "pictures")
TONES = ["#e8833a", "#3f8fd2", "#58a55c", "#b06fc4", "#d8b12f", "#4fb3ad", "#d26a78", "#8a8f98"]
NAMES = {"solid": "Solid", "strong": "Strong", "body": "Body"}


def slab(x0, x1, y0, y1, z0, z1):
    v = np.array([[x, y, z] for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], float)
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return v[np.array(f)]


def bed_parts():
    """The bed, its 32 mm grid, and a strip on the side that faces you."""
    lines = []
    for k in range(9):
        a = k * BED / 8
        lines += [slab(a - 0.35, a + 0.35, 0, BED, -0.4, 0.02), slab(0, BED, a - 0.35, a + 0.35, -0.4, 0.02)]
    return {"_bed": slab(0, BED, 0, BED, -4, 0), "_grid": np.concatenate(lines), "_front": slab(78, 178, -13, -2, -4, 0)}


def on_top(t):
    """A point on an upward face near the middle of the part, for its label line."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    a = np.linalg.norm(n, axis=1)
    c = t.mean(1)
    ok = (n[:, 2] > 0.9 * a) & (a > a.max() * 0.02)
    c = c[ok] if ok.any() else c
    m = t.reshape(-1, 3)
    return c[np.argmin(np.linalg.norm(c[:, :2] - (m.min(0) + m.max(0))[:2] / 2, axis=1) - 0.3 * c[:, 2])]


def plate_picture(p, rows, tri):
    cache = bed_parts()
    items = [dict(name="_bed", color="#4a4f57"), dict(name="_grid", color="#70767f"), dict(name="_front", color="#4a4f57")]
    labels, seen = [], {}
    for j, q in enumerate(p["parts"]):
        i = q["i"]
        seen.setdefault(i, TONES[len(seen) % len(TONES)])
        cache[f"p{j}"] = tri[i] + np.array([q["x"], q["y"], 0])
        items.append(dict(name=f"p{j}", color=seen[i]))
        if len(p["parts"]) > 1 and (i, "l") not in seen:
            seen[(i, "l")] = 1
            n = sum(x["i"] == i for x in p["parts"])
            labels.append(dict(text=rows[i]["label"] + (f" x{n}" if n > 1 else ""), at=(on_top(tri[i]) + [q["x"], q["y"], 0]).tolist()))
    labels.append(dict(text="Front of the printer", at=[128, -8, 0]))
    kind = p["settings"]
    title = f"{p['plate']}   Stage {p['stage']}" + (f"   {p['parts'][0]['label']}" if len(p["parts"]) == 1 else "")
    note = f"{NAMES[kind]}: {SET[kind][0]} walls, {SET[kind][1]} % fill.  Support {'on' if p['support'] else 'off'}.  {p['hours']} h, {p['grams']} g"
    return R.draw(dict(w=1100, h=760, dir=[-0.4, -1.5, 1.35], fov=24, zoom=0.9, items=items, labels=labels, title=title, note=note), "",
                  cache)


def part_picture(r, t):
    """Left: as it lies on the bed. Right: the same from below. Blue touches the bed, red gets support."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    nz = n[:, 2] / np.maximum(np.linalg.norm(n, axis=1), 1e-12)
    z = t[:, :, 2]
    down = (z.max(1) < 0.06)
    hang = (nz < -0.866) & (z.mean(1) > 0.3) & r["support"]
    cache = {"a": t[~down & ~hang], "b": t[down], "c": t[hang], "_mat": slab(t[:, :, 0].min() - 8, t[:, :, 0].max() + 8, t[:, :, 1].min() - 8, t[:, :, 1].max() + 8, -2, 0)}
    it = [dict(name=k, color=c) for k, c in (("a", "#e9a15f"), ("b", "#5c9dff"), ("c", "#ff5348")) if len(cache[k])]
    w, h = 520, 400
    a = R.draw(dict(w=w, h=h, dir=[-1, -1.6, 1.0], fov=22, zoom=0.9, items=[dict(name="_mat", color="#4a4f57"), *it]), "", cache)
    b = R.draw(dict(w=w, h=h, dir=[-1, -1.6, -1.0], fov=22, zoom=0.82, items=it), "", cache)
    im = Image.new("RGB", (2 * w, h + 34), "white")
    im.paste(a, (0, 34))
    im.paste(b, (w, 34))
    d = ImageDraw.Draw(im)
    d.text((12, 17), "On the bed", fill="#333333", font=R.font(18, True), anchor="lm")
    d.text((w + 12, 17), "Same part from below", fill="#333333", font=R.font(18, True), anchor="lm")
    return im


def uri(im, q=84):
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=q, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


CSS = """
:root{--ink:#15191e;--dim:#59626d;--line:#d9dee4;--bg:#fff;--soft:#f4f6f8;--acc:#b4531a}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 -apple-system,Segoe UI,Arial,sans-serif;color:var(--ink);background:var(--bg)}
main{max-width:1080px;margin:0 auto;padding:28px 18px 80px}h1{font-size:30px;margin:0 0 6px}h2{font-size:22px;margin:44px 0 10px;padding-top:14px;border-top:2px solid var(--ink)}
h3{font-size:17px;margin:0 0 4px}p{margin:6px 0}small,.dim{color:var(--dim)}a{color:var(--acc)}
table{border-collapse:collapse;width:100%;font-size:15px;margin:10px 0}th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}th{background:var(--soft)}
.wide{overflow-x:auto}.plates{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px}
.card{border:1px solid var(--line);border-radius:8px;overflow:hidden;background:#fff}.card img{width:100%;display:block;cursor:zoom-in}.card div{padding:10px 12px;border-top:1px solid var(--line)}
.parts{display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:16px}code{font:13px ui-monospace,Menlo,monospace;background:var(--soft);padding:1px 5px;border-radius:4px;word-break:break-all}
.key b{display:inline-block;width:14px;height:14px;border-radius:3px;vertical-align:-2px;margin:0 5px 0 12px}.warn{background:#fff5df;border-left:4px solid #d99a1c;padding:10px 14px;margin:14px 0}
dialog{border:0;padding:0;max-width:96vw;max-height:96vh}dialog img{max-width:96vw;max-height:94vh;display:block}dialog::backdrop{background:#000b}
@media(max-width:520px){.parts{grid-template-columns:1fr}}@media print{.card{break-inside:avoid}}
"""


def main():
    d = json.load(open(os.path.join(PRINT, "print_list.json")))
    rows, plates = d["parts"], d["plates"]
    bad = [p["plate"] for p in plates if p.get("error") or p.get("warn") or not p.get("hours")]
    if bad:
        raise SystemExit(f"not sliced clean: {bad}")
    for f in os.listdir(PIC):
        os.remove(os.path.join(PIC, f))
    tri = [R.read_stl(os.path.join(PRINT, r["file"])) for r in rows]
    pp, pt = {}, {}
    for p in plates:
        im = plate_picture(p, rows, tri)
        im.save(os.path.join(PIC, p["plate"] + ".png"), optimize=True)
        pp[p["plate"]] = uri(im, 80)
    for i, r in enumerate(rows):
        im = part_picture(r, tri[i])
        im.save(os.path.join(PIC, "part_" + os.path.basename(r["file"])[:-4] + ".png"), optimize=True)
        pt[i] = uri(im, 78)
    e = html.escape
    H, G = sum(p["hours"] for p in plates), sum(p["grams"] for p in plates)
    o = [f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Rover print guide</title><style>{CSS}</style><main>",
         "<h1>Rover v6.2 print guide</h1>",
         f"<p>{len(plates)} plates, {sum(r['qty'] for r in rows)} pieces, {H:.0f} hours on one printer, {G / 1000:.1f} kg of PETG. Hours and grams come from slicing every plate in Bambu Studio "
         "for an A1. Nothing has been printed yet.</p>",
         "<h2 style='border:0;margin-top:20px;padding:0'>How to send a plate</h2><table><tr><th>If you have<th>Use<th>Do this",
         "<tr><td>Bambu Studio<td><code>print/bambu/P01.3mf</code><td>Open it, pick your printer, press Slice, print. Walls, fill and support are already set.",
         "<tr><td>A print shop or lab form that wants STL<td><code>print/plates/P01.stl</code><td>Submit it and copy the settings row below. Tell them: do not rotate.",
         "<tr><td>One part only<td><code>print/parts/</code><td>The number to print is at the end of the name, like <code>_x4</code>. Already turned the right way.</table>",
         "<div class=wide><table><tr><th>Setting<th>Walls<th>Fill<th>Used for"]
    for k, (w, f, t) in SET.items():
        o.append(f"<tr><td><b>{NAMES[k]}</b><td>{w}<td>{f} %<td>{e(t)}")
    o += ["</table></div><p>All plates: PETG, 0.4 mm nozzle, 0.2 mm layers, textured plate, tree support only where the plate says so.</p>",
          "<div class=warn><b>Do not use PLA.</b> It goes soft in a car or in the sun here. PETG or ASA only, and dry the spool first.</div>",
          "<div class=warn><b>Different printer?</b> Every plate fits a 256 mm bed (A1, P1, X1). On a P1 or X1 the front left corner is off limits: if Bambu Studio complains, "
          "drag the plate back a little. An A1 mini is too small.</div>",
          "<p><b>Print in stage order.</b> Stages 1 and 3 hold the wheels, springs and servos: print those first and do not lower their settings. "
          "Measure your servo before plate P02.</p>"]
    for s, name in P.STAGES.items():
        ps = [p for p in plates if p["stage"] == s]
        if not ps:
            if s == 2:
                o.append(f"<h2>Stage {e(name)}</h2><p>Nothing to print. The four spring caps used here are on {next(p['plate'] for p in plates if p['stage'] == 1)}.</p>")
            continue
        o.append(f"<h2>Stage {e(name)}</h2><p class=dim>{len(ps)} plates, {sum(p['hours'] for p in ps):.0f} hours, {sum(p['grams'] for p in ps)} g</p><div class=plates>")
        for p in ps:
            cnt = {}
            for q in p["parts"]:
                cnt[q["label"]] = cnt.get(q["label"], 0) + 1
            o.append(f"<div class=card><img src='{pp[p['plate']]}' alt='Plate {p['plate']} on the bed'><div><h3>{p['plate']}: {e('; '.join(k + (f' x{v}' if v > 1 else '') for k, v in cnt.items()))}</h3>"
                     f"<small>{NAMES[p['settings']]}, support {'on' if p['support'] else 'off'}, {p['hours']} h, {p['grams']} g</small></div></div>")
        o.append("</div>")
    o.append("<h2>Every part, which way up and why</h2><p class=key>In the right hand picture: <b style='background:#3f70b8'></b>touches the bed <b style='background:#b93c34'></b>support goes under here</p>")
    for s, name in P.STAGES.items():
        rs = [(i, r) for i, r in enumerate(rows) if r["stage"] == s]
        if not rs:
            continue
        o.append(f"<h3 style='margin:26px 0 10px'>Stage {e(name)}</h3><div class=parts>")
        for i, r in rs:
            on = sorted({p["plate"] for p in plates for q in p["parts"] if q["i"] == i})
            o.append(f"<div class=card><img src='{pt[i]}' alt='{e(r['label'])} on the bed and from below' loading=lazy><div><h3>{e(r['label'])} x{r['qty']}</h3><p>{e(r['up'])}. {e(r['why'])}.</p>"
                     f"<small>{NAMES[r['settings']]}, support {'on' if r['support'] else 'off'}, {' x '.join(f'{v:g}' for v in r['size_mm'])} mm, plate {', '.join(on)}<br><code>{e(os.path.basename(r['file']))}</code></small></div></div>")
        o.append("</div>")
    o.append("""</main><dialog id=d onclick="this.close()"><img id=z alt=""></dialog><script>document.querySelectorAll('.card img').forEach(i=>i.onclick=()=>{z.src=i.src;z.alt=i.alt;d.showModal()})</script></html>""")
    out = os.path.join(ROOT, "PRINT_GUIDE.html")
    open(out, "w").write("\n".join(o))
    print(len(pp), "plate pictures,", len(pt), "part pictures,", round(os.path.getsize(out) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
