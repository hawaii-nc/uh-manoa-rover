"""A page you can open to see what the twin built, and which buildings to look at.

Fitting 259 buildings automatically means some of them come out wrong, so the point of
this page is to make those findable in a minute rather than by opening every overlay.
The counts come first, then the buildings that need a look with their overlays inline,
then every building in a sortable table.

The page embeds pictures fitted from UH's floor plans, so it is written into `out/`,
which is not in git, and should not be passed on: UH asks that the plans and what is
derived from them stay with the person who downloaded them.
"""

from __future__ import annotations

import base64
import html
from pathlib import Path

from .data import jload

ORDER = ["ERROR", "REVIEW", "FALLBACK-B", "PASS", "PASS-B", "SKIP-FLAT"]
LABEL = {
    "PASS": "Built from floor plans, through every gate",
    "REVIEW": "Built from plans, needs a look",
    "FALLBACK-B": "Plans did not fit, lidar massing used",
    "PASS-B": "No plans published, lidar massing",
    "SKIP-FLAT": "Flat site (field, court, plaza)",
    "ERROR": "Failed",
}
CSS = """
body{font-family:system-ui,-apple-system,sans-serif;margin:24px;color:#1d1d1f;max-width:1400px}
h1{font-size:22px;margin-bottom:4px}h2{font-size:17px;margin-top:30px}
p.sub{color:#6b6b70;margin-top:0}
.k{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
.k div{border:1px solid #e3e3e6;border-radius:9px;padding:10px 14px;min-width:110px}
.k b{font-size:24px;display:block;line-height:1.1}
.k span{font-size:12px;color:#6b6b70}
table{border-collapse:collapse;width:100%;font-size:13px}
td,th{border-bottom:1px solid #eee;padding:4px 7px;text-align:left}
th{cursor:pointer;background:#fafafa;position:sticky;top:0;user-select:none}
.s-REVIEW td{background:#fff8e6}.s-FALLBACK-B td{background:#f2f2fb}.s-ERROR td{background:#ffecec}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:12px}
figure{margin:0;border:1px solid #e3e3e6;border-radius:9px;overflow:hidden}
figure img{width:100%;display:block}
figcaption{padding:7px 9px;font-size:12px;line-height:1.35}
.note{background:#f7f7f8;border-left:3px solid #c9c9ce;padding:9px 12px;font-size:13px}
"""
SORT_JS = """
document.querySelectorAll('th').forEach((th,i)=>th.onclick=()=>{
 const tb=th.closest('table').tBodies[0],rows=[...tb.rows];
 const d=th.dataset.d=th.dataset.d==='1'?'0':'1';
 rows.sort((a,b)=>{const x=a.cells[i].textContent,y=b.cells[i].textContent;
  const nx=parseFloat(x),ny=parseFloat(y);
  const v=(isNaN(nx)||isNaN(ny))?x.localeCompare(y):nx-ny;return d==='1'?v:-v});
 rows.forEach(r=>tb.appendChild(r))});
"""


def thumb(path, width: int = 360) -> str:
    """An image inlined as a data URI, so the page is one file."""
    import cv2

    im = cv2.imread(str(path))
    if im is None:
        return ""
    if im.shape[1] > width:
        h = int(im.shape[0] * width / im.shape[1])
        im = cv2.resize(im, (width, h), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return "data:image/jpeg;base64," + base64.b64encode(buf).decode() if ok else ""


def write_report(ws, out_path=None) -> Path:
    """Collect every status into one self-contained page."""
    rows = [s for s in (jload(p) for p in sorted(ws.out.glob("*/status.json"))) if s]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.get("status", "?")] = counts.get(r.get("status", "?"), 0) + 1

    def rank(r):
        s = r.get("status", "ERROR")
        return (ORDER.index(s) if s in ORDER else 0, r.get("number", ""))

    body = []
    for r in sorted(rows, key=rank):
        b = r.get("build") or {}
        cells = [html.escape(r.get("number", "")), html.escape(r.get("name", "")),
                 html.escape(r.get("status", "")), r.get("fit_iou", ""),
                 r.get("lidar_iou", r.get("lidar_iou_footprint", "")),
                 r.get("levels", ""), r.get("doors", 0),
                 round(b["main_roof_m"], 1) if b.get("main_roof_m") else "",
                 f"{b.get('faces', 0):,}" if b.get("faces") else "",
                 html.escape(r.get("why") or r.get("fallback") or r.get("error") or "")]
        klass = html.escape(r.get("status", ""))
        body.append(f'<tr class="s-{klass}">'
                    + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")

    cards = []
    for r in sorted(rows, key=rank):
        if r.get("status") not in ("REVIEW", "FALLBACK-B", "ERROR"):
            continue
        img = thumb(ws.out / r["number"] / "overlay.jpg")
        if not img:
            continue
        num = html.escape(r["number"])
        name = html.escape(r.get("name", ""))
        why = html.escape(r.get("why") or r.get("fallback") or r.get("error") or "")
        cards.append(f'<figure><img src="{img}">'
                     f"<figcaption><b>{num}</b> {name}<br>{why}</figcaption></figure>")

    tiles = "".join(f'<div><b>{counts.get(k, 0)}</b><span>{v}</span></div>'
                    for k, v in LABEL.items())
    faces = sum((r.get("build") or {}).get("faces") or 0 for r in rows)
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Campus twin: buildings</title><style>{CSS}</style></head><body>
<h1>Campus twin: buildings</h1>
<p class="sub">{len(rows)} buildings, {faces:,} faces. Built from UH Planning's Space
Inventory drawings and the site's lidar.</p>
<div class="k">{tiles}</div>
<p class="note">These overlays are fitted from UH's floor plans. UH asks that the plans
and anything derived from them are not passed on, so keep this page to yourself.</p>
<h2>Worth a look ({len(cards)})</h2>
<p class="sub">Yellow is UH's mapped footprint, the colours are the floors read off the
plans, white is lidar height every 3 m. A plan sitting square inside the yellow is
right; one rotated out of it, or spilling past it, is not.</p>
<div class="g">{''.join(cards)}</div>
<h2>Every building</h2>
<table><thead><tr><th>#</th><th>Name</th><th>Status</th><th>Plan fit</th>
<th>Lidar IoU</th><th>Floors</th><th>Doors</th><th>Roof m</th><th>Faces</th><th>Note</th>
</tr></thead><tbody>{''.join(body)}</tbody></table>
<script>{SORT_JS}</script></body></html>"""

    target = Path(out_path) if out_path else Path("out") / "twin_report.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page)
    return target
